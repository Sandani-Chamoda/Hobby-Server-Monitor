import falcon
from dotenv import load_dotenv

# Load environment variables FIRST before importing routes
load_dotenv()

from wsgiref.simple_server import make_server
from db.database import execute_query
from middleware.auth import AuthMiddleware
from routes.auth import OAuthLoginResource, OAuthCallbackResource
from routes.users import UsersCollectionResource, SingleUserResource, MeUserResource, ContainerAssignmentsResource, AuditLogsResource, UsageAccountingResource
from routes.containers import ContainersCollectionResource, SingleContainerResource, ContainerLimitsResource
from services.collector import start_collector_daemon
from routes.exec import ContainerExecResource
from routes.metrics import ContainerMetricsResource


# ---------------------------------------------------------
# CORS Middleware to handle cross-origin browser headers
# ---------------------------------------------------------
class CORSMiddleware:
    def process_request(self, req, resp):
        # Respond immediately to HTTP OPTIONS preflight requests
        if req.method == 'OPTIONS':
            resp.set_header('Access-Control-Allow-Origin', 'http://localhost:4321')
            resp.set_header('Access-Control-Allow-Headers', 'Authorization, Content-Type')
            resp.set_header('Access-Control-Allow-Methods', 'GET, POST, PUT, DELETE, OPTIONS')
            resp.set_header('Access-Control-Allow-Credentials', 'true')
            resp.status = falcon.HTTP_200
            resp.complete = True

    def process_response(self, req, resp, resource, req_succeeded):
        resp.set_header('Access-Control-Allow-Origin', 'http://localhost:4321')
        resp.set_header('Access-Control-Allow-Headers', 'Authorization, Content-Type')
        resp.set_header('Access-Control-Allow-Methods', 'GET, POST, PUT, DELETE, OPTIONS')
        resp.set_header('Access-Control-Allow-Credentials', 'true')


def init_db():
    """Initializes SQLite tables cleanly without dropping existing data."""
    execute_query("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            role TEXT CHECK(role IN ('admin', 'user')) NOT NULL DEFAULT 'user',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """, commit=True)

    execute_query("""
        CREATE TABLE IF NOT EXISTS quotas (
            user_id INTEGER PRIMARY KEY,
            max_cpu_cores REAL DEFAULT 4.0,
            max_ram_mb INTEGER DEFAULT 8192,
            max_disk_gb INTEGER DEFAULT 50,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );
    """, commit=True)

    execute_query("""
        CREATE TABLE IF NOT EXISTS containers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            user_id INTEGER NOT NULL,
            image TEXT NOT NULL DEFAULT 'ubuntu:22.04',
            cpu_cores REAL NOT NULL DEFAULT 1.0,
            ram_mb INTEGER NOT NULL DEFAULT 1024,
            disk_gb INTEGER NOT NULL DEFAULT 10,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );
    """, commit=True)

    execute_query("""
        CREATE TABLE IF NOT EXISTS container_assignments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            container_name TEXT NOT NULL,
            assigned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            UNIQUE(user_id, container_name)
        );
    """, commit=True)

    execute_query("""
        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_email TEXT NOT NULL,
            action TEXT NOT NULL,
            target_container TEXT,
            details TEXT,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """, commit=True)

class HealthResource:
    def on_get(self, req, resp):
        try:
            result = execute_query("SELECT count(*) as count FROM users;", fetchone=True)
            db_status = "healthy"
        except Exception as e:
            db_status = f"unhealthy: {str(e)}"

        resp.status = falcon.HTTP_200
        resp.media = {
            "status": "online",
            "database": db_status,
            "message": "Hobby Server Monitor Backend is running!"
        }


# Run database initialization
init_db()

# Initialize Falcon Application with CORS and Auth Middleware
app = falcon.App(middleware=[
    CORSMiddleware(),
    AuthMiddleware()
])

# Register Routes
app.add_route('/api/health', HealthResource())
app.add_route('/api/auth/login', OAuthLoginResource())
app.add_route('/api/auth/callback', OAuthCallbackResource())
app.add_route("/api/users/me", MeUserResource())
app.add_route("/api/users", UsersCollectionResource())
app.add_route("/api/users/{user_id}", SingleUserResource())
app.add_route("/api/users/{user_id}/assignments", ContainerAssignmentsResource())
app.add_route("/api/users/{user_id}/assignments/{container_name}", ContainerAssignmentsResource())
app.add_route("/api/audit-logs", AuditLogsResource())
app.add_route("/api/usage-accounting", UsageAccountingResource())
app.add_route("/api/containers", ContainersCollectionResource())
app.add_route("/api/containers/{container_id}", SingleContainerResource())
app.add_route("/api/containers/{container_id}/limits", ContainerLimitsResource())
app.add_route("/api/containers/{container_id}/exec", ContainerExecResource())
app.add_route("/api/containers/{container_id}/metrics", ContainerMetricsResource())

if __name__ == '__main__':
    # Start background metrics polling thread
    start_collector_daemon()

    print("🚀 Starting Falcon Server on http://0.0.0.0:8000 ...")
    httpd = make_server('0.0.0.0', 8000, app)
    httpd.serve_forever()