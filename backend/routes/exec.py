import falcon
import pylxd
from db.database import execute_query

def get_lxd_client():
    """Establishes connection to the local LXD daemon via Unix socket."""
    try:
        return pylxd.Client()
    except Exception as e:
        raise falcon.HTTPInternalServerError(
            title="LXD Error",
            description=f"Could not connect to LXD daemon: {str(e)}"
        )

class ContainerExecResource:
    """
    POST /api/containers/{container_id}/exec
    Executes a command safely inside the container using pylxd.
    """
    def on_post(self, req, resp, container_id):
        user = req.context.user
        data = req.media or {}
        command_str = data.get("command")

        if not command_str or not command_str.strip():
            raise falcon.HTTPBadRequest(
                title="Bad Request",
                description="Command field is required and cannot be empty."
            )

        # 1. Fetch container record from SQLite
        item = execute_query(
            "SELECT * FROM containers WHERE id = ?;",
            (container_id,),
            fetchone=True
        )

        if not item:
            raise falcon.HTTPNotFound(
                title="Not Found",
                description="Container record not found."
            )

        # 2. Strict Authorization Check
        # Admin can access any container; non-admin can only access containers they own
        if user["role"] != "admin" and item["user_id"] != user["id"]:
            raise falcon.HTTPForbidden(
                title="Forbidden",
                description="You do not have authorization to execute commands in this container."
            )

        # 3. Connect to LXD and ensure container is running
        lxd = get_lxd_client()
        try:
            container = lxd.containers.get(item["name"])
            if container.status != "Running":
                raise falcon.HTTPBadRequest(
                    title="Bad Request",
                    description=f"Container '{item['name']}' is currently {container.status}. It must be Running to execute commands."
                )

            # Split command string into a list for execution (e.g., "ls -la" -> ["ls", "-la"])
            cmd_list = command_str.strip().split()

            # 4. Execute safely inside LXD container isolation space
            result = container.execute(cmd_list)

            exit_code = result.exit_code
            stdout = result.stdout
            stderr = result.stderr

        except Exception as e:
            if isinstance(e, falcon.HTTPError):
                raise e
            raise falcon.HTTPInternalServerError(
                title="Execution Error",
                description=f"Failed to execute command inside LXD container: {str(e)}"
            )

        resp.status = falcon.HTTP_200
        resp.media = {
            "container_id": container_id,
            "container_name": item["name"],
            "command": command_str,
            "exit_code": exit_code,
            "stdout": stdout,
            "stderr": stderr
        }