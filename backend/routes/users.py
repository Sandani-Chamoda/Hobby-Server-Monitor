import falcon
from db.database import execute_query
from middleware.auth import RequireAdmin

class UsersCollectionResource:
    """
    GET  /api/users -> List all users and their quotas (Admin only)
    POST /api/users -> Pre-invite a user by email with quotas (Admin only)
    """
    def on_get(self, req, resp):
        RequireAdmin().process_resource(req, resp, self, {})

        users = execute_query("""
            SELECT u.id, u.email, u.role, u.created_at,
                   q.max_cpu_cores, q.max_ram_mb, q.max_disk_gb
            FROM users u
            LEFT JOIN quotas q ON u.id = q.user_id;
        """, fetchall=True)

        resp.status = falcon.HTTP_200
        resp.media = {"users": users}

    def on_post(self, req, resp):
        RequireAdmin().process_resource(req, resp, self, {})

        data = req.media or {}
        email = data.get("email")
        role = data.get("role", "user")
        max_cpu = data.get("max_cpu_cores", 4.0)
        max_ram = data.get("max_ram_mb", 8192)
        max_disk = data.get("max_disk_gb", 50)

        if not email:
            raise falcon.HTTPBadRequest(title="Bad Request", description="Email is required.")

        existing = execute_query("SELECT id FROM users WHERE LOWER(email) = ?;", (email.lower(),), fetchone=True)
        if existing:
            raise falcon.HTTPConflict(title="Conflict", description="User already exists or has been invited.")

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
            "message": "User invited successfully.",
            "user": {
                "id": user_id,
                "email": email,
                "role": role,
                "quotas": {
                    "max_cpu_cores": max_cpu,
                    "max_ram_mb": max_ram,
                    "max_disk_gb": max_disk
                }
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
            execute_query("UPDATE users SET role = ? WHERE id = ?;", (role, user_id), commit=True)

        if max_cpu is not None or max_ram is not None or max_disk is not None:
            execute_query("""
                UPDATE quotas
                SET max_cpu_cores = COALESCE(?, max_cpu_cores),
                    max_ram_mb = COALESCE(?, max_ram_mb),
                    max_disk_gb = COALESCE(?, max_disk_gb)
                WHERE user_id = ?;
            """, (max_cpu, max_ram, max_disk, user_id), commit=True)

        resp.status = falcon.HTTP_200
        resp.media = {"message": f"User {user_id} updated successfully."}

    def on_delete(self, req, resp, user_id):
        RequireAdmin().process_resource(req, resp, self, {})

        db_user = execute_query("SELECT id, email FROM users WHERE id = ?;", (user_id,), fetchone=True)
        if not db_user:
            raise falcon.HTTPNotFound(title="Not Found", description="User not found.")

        if db_user["id"] == req.context.user["id"]:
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