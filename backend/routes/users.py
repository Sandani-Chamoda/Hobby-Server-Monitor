import falcon
from db.database import execute_query
from middleware.auth import RequireAdmin

class ContainerAssignmentsResource:
    """
    GET    /api/users/{user_id}/assignments -> Get container assignments for user
    POST   /api/users/{user_id}/assignments -> Assign container to user
    DELETE /api/users/{user_id}/assignments/{container_name} -> Remove assignment
    """
    def on_get(self, req, resp, user_id):
        RequireAdmin().process_resource(req, resp, self, {})
        
        assignments = execute_query(
            "SELECT * FROM container_assignments WHERE user_id = ?;",
            (user_id,),
            fetchall=True
        )
        
        resp.status = falcon.HTTP_200
        resp.media = {"assignments": assignments or []}
    
    def on_post(self, req, resp, user_id):
        RequireAdmin().process_resource(req, resp, self, {})
        data = req.media or {}
        container_name = data.get("container_name")
        
        if not container_name:
            raise falcon.HTTPBadRequest(title="Bad Request", description="container_name is required")
        
        # Check if container exists
        container = execute_query("SELECT * FROM containers WHERE name = ?;", (container_name,), fetchone=True)
        if not container:
            raise falcon.HTTPNotFound(title="Not Found", description="Container not found")
        
        # Check if assignment already exists
        existing = execute_query(
            "SELECT * FROM container_assignments WHERE user_id = ? AND container_name = ?;",
            (user_id, container_name),
            fetchone=True
        )
        if existing:
            raise falcon.HTTPConflict(title="Conflict", description="Container already assigned to this user")
        
        execute_query(
            "INSERT INTO container_assignments (user_id, container_name) VALUES (?, ?);",
            (user_id, container_name),
            commit=True
        )
        
        resp.status = falcon.HTTP_201
        resp.media = {"message": f"Container '{container_name}' assigned to user successfully"}
    
    def on_delete(self, req, resp, user_id, container_name):
        RequireAdmin().process_resource(req, resp, self, {})
        
        execute_query(
            "DELETE FROM container_assignments WHERE user_id = ? AND container_name = ?;",
            (user_id, container_name),
            commit=True
        )
        
        resp.status = falcon.HTTP_200
        resp.media = {"message": "Container assignment removed successfully"}


class UsersCollectionResource:
    """
    GET  /api/users -> List all users and their quotas (Admin only)
    POST /api/users -> Pre-invite a user by email with quotas (Admin only)
    """
    def on_get(self, req, resp):
        RequireAdmin().process_resource(req, resp, self, {})

        users = execute_query("""
            SELECT u.id, u.email, u.role, u.created_at,
                   COALESCE(q.max_cpu_cores, 2.0) as max_cpu_cores,
                   COALESCE(q.max_ram_mb, 2048) as max_ram_mb,
                   COALESCE(q.max_disk_gb, 10) as max_disk_gb
            FROM users u
            LEFT JOIN quotas q ON u.id = q.user_id
            ORDER BY u.id ASC;
        """, fetchall=True)

        resp.status = falcon.HTTP_200
        resp.media = {"users": [dict(u) for u in users] if users else []}

    def on_post(self, req, resp):
        RequireAdmin().process_resource(req, resp, self, {})

        data = req.media or {}
        email = data.get("email", "").strip().lower()
        role = data.get("role", "user").lower()
        max_cpu = data.get("max_cpu_cores", 2.0)
        max_ram = data.get("max_ram_mb", 2048)
        max_disk = data.get("max_disk_gb", 10)

        if not email or "@" not in email:
            raise falcon.HTTPBadRequest(title="Bad Request", description="A valid email address is required.")

        existing = execute_query("SELECT id FROM users WHERE LOWER(email) = ?;", (email,), fetchone=True)
        if existing:
            raise falcon.HTTPConflict(title="Conflict", description="User with this email already exists.")

        user_id = execute_query(
            "INSERT INTO users (email, role) VALUES (?, ?);",
            (email, role),
            commit=True
        )

        execute_query(
            "INSERT INTO quotas (user_id, max_cpu_cores, max_ram_mb, max_disk_gb) VALUES (?, ?, ?, ?);",
            (user_id, max_cpu, max_ram, max_disk),
            commit=True
        )

        resp.status = falcon.HTTP_201
        resp.media = {
            "message": f"Successfully granted access to {email}",
            "user": {
                "id": user_id,
                "email": email,
                "role": role,
                "max_cpu_cores": max_cpu,
                "max_ram_mb": max_ram,
                "max_disk_gb": max_disk
            }
        }


class SingleUserResource:
    """
    PUT    /api/users/{user_id} -> Update user role or quotas (Admin only)
    DELETE /api/users/{user_id} -> Revoke user access (Admin only)
    """
    def on_put(self, req, resp, user_id):
        RequireAdmin().process_resource(req, resp, self, {})

        data = req.media or {}
        role = data.get("role")
        max_cpu = data.get("max_cpu_cores")
        max_ram = data.get("max_ram_mb")
        max_disk = data.get("max_disk_gb")

        db_user = execute_query("SELECT id FROM users WHERE id = ?;", (user_id,), fetchone=True)
        if not db_user:
            raise falcon.HTTPNotFound(title="Not Found", description="User not found.")

        if role:
            execute_query("UPDATE users SET role = ? WHERE id = ?;", (role.lower(), user_id), commit=True)

        if max_cpu is not None or max_ram is not None or max_disk is not None:
            execute_query("""
                INSERT INTO quotas (user_id, max_cpu_cores, max_ram_mb, max_disk_gb)
                VALUES (?, COALESCE(?, 2.0), COALESCE(?, 2048), COALESCE(?, 10))
                ON CONFLICT(user_id) DO UPDATE SET
                    max_cpu_cores = COALESCE(excluded.max_cpu_cores, max_cpu_cores),
                    max_ram_mb = COALESCE(excluded.max_ram_mb, max_ram_mb),
                    max_disk_gb = COALESCE(excluded.max_disk_gb, max_disk_gb);
            """, (user_id, max_cpu, max_ram, max_disk), commit=True)

        resp.status = falcon.HTTP_200
        resp.media = {"message": f"User {user_id} updated successfully."}

    def on_delete(self, req, resp, user_id):
        RequireAdmin().process_resource(req, resp, self, {})

        db_user = execute_query("SELECT id, email FROM users WHERE id = ?;", (user_id,), fetchone=True)
        if not db_user:
            raise falcon.HTTPNotFound(title="Not Found", description="User not found.")

        if str(db_user["id"]) == str(req.context.user["id"]):
            raise falcon.HTTPBadRequest(title="Bad Request", description="You cannot revoke your own admin account.")

        execute_query("DELETE FROM users WHERE id = ?;", (user_id,), commit=True)

        resp.status = falcon.HTTP_200
        resp.media = {"message": f"User {db_user['email']} access revoked successfully."}


class MeUserResource:
    """
    GET /api/users/me -> Return current authenticated user details and quotas
    """
    def on_get(self, req, resp):
        user = getattr(req.context, "user", None)
        
        if not user:
            raise falcon.HTTPUnauthorized(
                title="Unauthorized", 
                description="Valid authentication token required."
            )

        db_user = execute_query("""
            SELECT u.id, u.email, u.role, u.created_at,
                   q.max_cpu_cores, q.max_ram_mb, q.max_disk_gb
            FROM users u
            LEFT JOIN quotas q ON u.id = q.user_id
            WHERE u.id = ?;
        """, (user["id"],), fetchone=True)

        if not db_user:
            raise falcon.HTTPNotFound(title="Not Found", description="User not found.")

        resp.status = falcon.HTTP_200
        resp.media = {
            "user": {
                "id": db_user["id"],
                "email": db_user["email"],
                "role": db_user["role"],
                "created_at": db_user["created_at"],
                "quota": {
                    "max_cpu_cores": db_user["max_cpu_cores"],
                    "max_ram_mb": db_user["max_ram_mb"],
                    "max_disk_gb": db_user["max_disk_gb"]
                }
            }
        }


class AuditLogsResource:
    """
    GET /api/audit-logs -> List all audit logs (Admin only)
    """
    def on_get(self, req, resp):
        RequireAdmin().process_resource(req, resp, self, {})
        
        logs = execute_query("""
            SELECT al.*, u.email as user_email 
            FROM audit_logs al
            LEFT JOIN users u ON al.user_id = u.id
            ORDER BY al.timestamp DESC
            LIMIT 100;
        """, fetchall=True)
        
        resp.status = falcon.HTTP_200
        resp.media = {"logs": logs or []}


class UsageAccountingResource:
    """
    GET /api/usage-accounting -> Get resource usage statistics (Admin only)
    """
    def on_get(self, req, resp):
        RequireAdmin().process_resource(req, resp, self, {})
        
        # Get total allocated resources
        total_allocated = execute_query("""
            SELECT 
                SUM(cpu_cores) as total_cpu,
                SUM(ram_mb) as total_ram,
                SUM(disk_gb) as total_disk,
                COUNT(*) as total_containers
            FROM containers;
        """, fetchone=True) or {}
        
        # Get per-user usage
        user_usage = execute_query("""
            SELECT 
                u.id,
                u.email,
                u.role,
                q.max_cpu_cores,
                q.max_ram_mb,
                q.max_disk_gb,
                COALESCE(SUM(c.cpu_cores), 0) as used_cpu,
                COALESCE(SUM(c.ram_mb), 0) as used_ram,
                COALESCE(SUM(c.disk_gb), 0) as used_disk,
                COUNT(c.id) as container_count
            FROM users u
            LEFT JOIN quotas q ON u.id = q.user_id
            LEFT JOIN containers c ON u.id = c.user_id
            GROUP BY u.id, u.email, u.role, q.max_cpu_cores, q.max_ram_mb, q.max_disk_gb
            ORDER BY u.id;
        """, fetchall=True) or []
        
        resp.status = falcon.HTTP_200
        resp.media = {
            "total_allocated": {
                "cpu_cores": total_allocated.get("total_cpu", 0),
                "ram_mb": total_allocated.get("total_ram", 0),
                "disk_gb": total_allocated.get("total_disk", 0),
                "container_count": total_allocated.get("total_containers", 0)
            },
            "user_usage": [dict(u) for u in user_usage]
        }