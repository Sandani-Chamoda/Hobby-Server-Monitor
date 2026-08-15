import re
import falcon
import pylxd
from db.database import execute_query
from middleware.auth import RequireAdmin

def get_lxd_client():
    """Establishes connection to the local LXD daemon via pylxd with enhanced error handling."""
    try:
        client = pylxd.Client()
        # Test connection by accessing server info
        _ = client.host_info
        return client
    except pylxd.exceptions.ClientConnectionFailed as e:
        raise falcon.HTTPServiceUnavailable(
            title="LXD Service Unavailable",
            description="LXD daemon is not running or cannot be reached. Please ensure LXD is running."
        )
    except pylxd.exceptions.LXDAPIException as e:
        raise falcon.HTTPInternalServerError(
            title="LXD API Error",
            description=f"LXD API returned an error: {str(e)}"
        )
    except Exception as e:
        raise falcon.HTTPInternalServerError(
            title="LXD Connection Error",
            description=f"Failed to connect to LXD daemon: {str(e)}"
        )

def check_user_quota_limits(user_id, requested_cpu, requested_ram_mb, requested_disk_gb, current_container_id=None):
    """
    Server-side validation: Ensures user does not exceed allocated resource quotas.
    """
    quota = execute_query(
        "SELECT max_cpu_cores, max_ram_mb, max_disk_gb FROM quotas WHERE user_id = ?;",
        (user_id,),
        fetchone=True
    )
    if not quota:
        raise falcon.HTTPForbidden(title="Quota Error", description="User has no resource quota assigned.")

    # Calculate existing container consumption for this user from local SQLite metadata
    query = "SELECT SUM(cpu_cores) as total_cpu, SUM(ram_mb) as total_ram, SUM(disk_gb) as total_disk FROM containers WHERE user_id = ?"
    params = [user_id]

    if current_container_id:
        query += " AND id != ?"
        params.append(current_container_id)

    used = execute_query(query, tuple(params), fetchone=True) or {}
    total_cpu = (used.get("total_cpu") or 0.0) + float(requested_cpu)
    total_ram = (used.get("total_ram") or 0) + int(requested_ram_mb)
    total_disk = (used.get("total_disk") or 0) + int(requested_disk_gb)

    if total_cpu > quota["max_cpu_cores"]:
        raise falcon.HTTPBadRequest(
            title="Quota Exceeded",
            description=f"Requested CPU ({total_cpu} cores) exceeds user quota limit ({quota['max_cpu_cores']} cores)."
        )
    if total_ram > quota["max_ram_mb"]:
        raise falcon.HTTPBadRequest(
            title="Quota Exceeded",
            description=f"Requested RAM ({total_ram} MB) exceeds user quota limit ({quota['max_ram_mb']} MB)."
        )
    if total_disk > quota["max_disk_gb"]:
        raise falcon.HTTPBadRequest(
            title="Quota Exceeded",
            description=f"Requested Disk ({total_disk} GB) exceeds user quota limit ({quota['max_disk_gb']} GB)."
        )


class ContainersCollectionResource:
    """
    GET  /api/containers -> List containers (Admin sees all; User sees assigned)
    POST /api/containers -> Create a new container (Admin only with quota re-validation)
    """
    def on_get(self, req, resp):
        user = req.context.user
        lxd = get_lxd_client()

        if user["role"] == "admin":
            db_containers = execute_query("SELECT * FROM containers;", fetchall=True) or []
        else:
            # Get containers owned by user OR assigned to user
            db_containers = execute_query("""
                SELECT c.* FROM containers c
                WHERE c.user_id = ?
                UNION
                SELECT c.* FROM containers c
                INNER JOIN container_assignments ca ON c.name = ca.container_name
                WHERE ca.user_id = ?;
            """, (user["id"], user["id"]), fetchall=True) or []

        container_list = []
        for item in db_containers:
            try:
                lxd_instance = lxd.containers.get(item["name"])
                state = lxd_instance.state()
                status = state.status.upper()
                ipv4 = None
                if state.network and "eth0" in state.network:
                    for addr in state.network["eth0"].get("addresses", []):
                        if addr.get("family") == "inet":
                            ipv4 = addr.get("address")
                            break
            except Exception:
                status = "UNKNOWN/DELETED"
                ipv4 = None

            container_list.append({
                "id": item["id"],
                "name": item["name"],
                "user_id": item["user_id"],
                "image": item["image"],
                "status": status,
                "cpu_cores": item["cpu_cores"],
                "ram_mb": item["ram_mb"],
                "disk_gb": item["disk_gb"],
                "ipv4": ipv4,
                "created_at": item["created_at"]
            })

        resp.status = falcon.HTTP_200
        resp.media = {"containers": container_list}

    def on_post(self, req, resp):
        RequireAdmin().process_resource(req, resp, self, {})
        data = req.media or {}

        name = data.get("name")
        image = data.get("image", "ubuntu:22.04")
        user_id = data.get("user_id", req.context.user["id"])
        
        # Parse CPU as int if it's a whole number (e.g., 1 instead of 1.0)
        raw_cpu = float(data.get("cpu_cores", 1.0))
        cpu_cores = int(raw_cpu) if raw_cpu.is_integer() else raw_cpu
        
        ram_mb = int(data.get("ram_mb", 1024))
        disk_gb = int(data.get("disk_gb", 10))
        
        # New optional fields
        network_bridge = data.get("network_bridge", "lxdbr0")
        storage_pool = data.get("storage_pool", "default")
        ephemeral = data.get("ephemeral", False)
        autostart = data.get("autostart", True)
        description = data.get("description", "")

        # ✅ FIX 1: Robust LXD regex that handles 1-char, 2-char, and hyphenated names
        lxd_name_pattern = r'^[a-z0-9]([a-z0-9-]*[a-z0-9])?$'
        if not name or not re.match(lxd_name_pattern, name):
            raise falcon.HTTPBadRequest(
                title="Bad Request",
                description="Container name must consist of lowercase letters, numbers, and hyphens (e.g., my-app-01)."
            )

        # Enforce server-side quota re-validation
        check_user_quota_limits(user_id, cpu_cores, ram_mb, disk_gb)

        lxd = get_lxd_client()
        if lxd.containers.exists(name):
            raise falcon.HTTPConflict(title="Conflict", description=f"Container '{name}' already exists.")

        # Configure LXD instance parameters
        # ✅ FIX 2: Explicit integer format for limits.cpu
        cpu_limit_str = str(int(cpu_cores)) if isinstance(cpu_cores, int) or cpu_cores.is_integer() else str(cpu_cores)

        config = {
            "name": name,
            "source": {"type": "image", "alias": image},
            "config": {
                "limits.cpu": cpu_limit_str,
                "limits.memory": f"{ram_mb}MB"
            },
            "devices": {
                "root": {
                    "path": "/",
                    "pool": storage_pool,
                    "type": "disk",
                    "size": f"{disk_gb}GB"
                },
                "eth0": {
                    "type": "nic",
                    "nictype": "bridged",
                    "parent": network_bridge,
                    "name": "eth0"
                }
            },
            "ephemeral": ephemeral
        }

        # Set autostart config
        if autostart:
            config["config"]["boot.autostart"] = "true"

        try:
            container = lxd.containers.create(config, wait=True)
            container.start(wait=True)
        except Exception as e:
            raise falcon.HTTPInternalServerError(
                title="LXD Container Creation Error",
                description=str(e)
            )

        container_id = execute_query(
            "INSERT INTO containers (name, user_id, image, cpu_cores, ram_mb, disk_gb) VALUES (?, ?, ?, ?, ?, ?);",
            (name, user_id, image, cpu_cores, ram_mb, disk_gb),
            commit=True
        )

        resp.status = falcon.HTTP_201
        resp.media = {
            "message": f"Container '{name}' created and started successfully.",
            "container": {
                "id": container_id,
                "name": name,
                "user_id": user_id,
                "status": "RUNNING",
                "cpu_cores": cpu_cores,
                "ram_mb": ram_mb,
                "disk_gb": disk_gb,
                "network_bridge": network_bridge,
                "storage_pool": storage_pool,
                "ephemeral": ephemeral,
                "autostart": autostart,
                "description": description
            }
        }

class ContainerLimitsResource:
    """
    PUT /api/containers/{container_id}/limits -> Update resource limits on running container
    """
    def on_put(self, req, resp, container_id):
        user = req.context.user
        data = req.media or {}

        item = execute_query("SELECT * FROM containers WHERE id = ?;", (container_id,), fetchone=True)
        if not item:
            raise falcon.HTTPNotFound(title="Not Found", description="Container record not found.")

        # Check authorization: Admin or owner
        if user["role"] != "admin" and item["user_id"] != user["id"]:
            raise falcon.HTTPForbidden(title="Forbidden", description="You do not have access to this container.")

        # Parse new limits
        new_cpu = data.get("cpu_cores")
        new_ram = data.get("ram_mb")
        new_disk = data.get("disk_gb")

        if new_cpu is None and new_ram is None and new_disk is None:
            raise falcon.HTTPBadRequest(title="Bad Request", description="At least one limit must be provided.")

        # Validate quota if limits are being increased
        if new_cpu is not None or new_ram is not None or new_disk is not None:
            current_cpu = float(new_cpu) if new_cpu is not None else item["cpu_cores"]
            current_ram = int(new_ram) if new_ram is not None else item["ram_mb"]
            current_disk = int(new_disk) if new_disk is not None else item["disk_gb"]
            check_user_quota_limits(item["user_id"], current_cpu, current_ram, current_disk, current_container_id=container_id)

        lxd = get_lxd_client()
        try:
            container = lxd.containers.get(item["name"])
            
            # Build config updates
            config_updates = {}
            if new_cpu is not None:
                cpu_limit_str = str(int(new_cpu)) if isinstance(new_cpu, int) or float(new_cpu).is_integer() else str(new_cpu)
                config_updates["limits.cpu"] = cpu_limit_str
            if new_ram is not None:
                config_updates["limits.memory"] = f"{new_ram}MB"
            
            # Apply config updates if any
            if config_updates:
                container.config.update(config_updates)
                container.save(wait=True)
            
            # Update disk size if requested (requires restart)
            if new_disk is not None:
                container.devices["root"]["size"] = f"{new_disk}GB"
                container.save(wait=True)

            # Update SQLite record
            update_fields = []
            update_params = []
            if new_cpu is not None:
                update_fields.append("cpu_cores = ?")
                update_params.append(float(new_cpu))
            if new_ram is not None:
                update_fields.append("ram_mb = ?")
                update_params.append(int(new_ram))
            if new_disk is not None:
                update_fields.append("disk_gb = ?")
                update_params.append(int(new_disk))
            
            update_params.append(container_id)
            execute_query(
                f"UPDATE containers SET {', '.join(update_fields)} WHERE id = ?;",
                tuple(update_params),
                commit=True
            )

        except Exception as e:
            raise falcon.HTTPInternalServerError(title="LXD Update Error", description=str(e))

        resp.status = falcon.HTTP_200
        resp.media = {"message": f"Container '{item['name']}' limits updated successfully."}


class SingleContainerResource:
    """
    GET    /api/containers/{container_id}        -> Detailed status & metrics
    PUT    /api/containers/{container_id}/state  -> Change state (start, stop, restart, freeze)
    DELETE /api/containers/{container_id}        -> Delete container
    """
    def on_put(self, req, resp, container_id):
        user = req.context.user
        data = req.media or {}
        action = data.get("action")  # start, stop, restart, freeze

        item = execute_query("SELECT * FROM containers WHERE id = ?;", (container_id,), fetchone=True)
        if not item:
            raise falcon.HTTPNotFound(title="Not Found", description="Container record not found.")

        # Check authorization: Admin or owner
        if user["role"] != "admin" and item["user_id"] != user["id"]:
            raise falcon.HTTPForbidden(title="Forbidden", description="You do not have access to this container.")

        lxd = get_lxd_client()
        try:
            container = lxd.containers.get(item["name"])
            if action == "start":
                container.start(wait=True)
            elif action == "stop":
                container.stop(wait=True)
            elif action == "restart":
                container.restart(wait=True)
            elif action == "freeze":
                container.freeze(wait=True)
            else:
                raise falcon.HTTPBadRequest(title="Bad Request", description="Invalid action specified.")
        except Exception as e:
            raise falcon.HTTPInternalServerError(title="LXD Action Error", description=str(e))

        resp.status = falcon.HTTP_200
        resp.media = {"message": f"Action '{action}' executed on container '{item['name']}' successfully."}

    def on_delete(self, req, resp, container_id):
        RequireAdmin().process_resource(req, resp, self, {})

        item = execute_query("SELECT * FROM containers WHERE id = ?;", (container_id,), fetchone=True)
        if not item:
            raise falcon.HTTPNotFound(title="Not Found", description="Container record not found.")

        lxd = get_lxd_client()
        try:
            if lxd.containers.exists(item["name"]):
                container = lxd.containers.get(item["name"])
                if container.status == "Running":
                    container.stop(wait=True)
                container.delete(wait=True)
        except Exception as e:
            raise falcon.HTTPInternalServerError(title="LXD Deletion Error", description=str(e))

        execute_query("DELETE FROM containers WHERE id = ?;", (container_id,), commit=True)

        resp.status = falcon.HTTP_200
        resp.media = {"message": f"Container '{item['name']}' deleted successfully."}