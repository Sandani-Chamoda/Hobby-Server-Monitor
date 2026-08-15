import falcon
from datetime import datetime, timezone, timedelta
from tinyflux import TimeQuery, TinyFlux
from db.database import execute_query
import os

# Initialize TSDB with absolute path (go up to backend directory)
backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
tsdb_path = os.path.join(backend_dir, "metrics.json")

# Create TSDB if it doesn't exist
try:
    tsdb = TinyFlux(tsdb_path)
except Exception as e:
    print(f"⚠️ Failed to initialize TSDB: {e}")
    tsdb = None

class ContainerMetricsResource:
    """
    GET /api/containers/{container_id}/metrics?window=15m|1h|24h
    Queries TinyFlux TSDB for historical container metrics.
    """
    def on_get(self, req, resp, container_id):
        user = req.context.user

        item = execute_query("SELECT * FROM containers WHERE id = ?;", (container_id,), fetchone=True)
        if not item:
            raise falcon.HTTPNotFound(title="Not Found", description="Container record not found.")

        # Access control check - admin or owner or assigned user
        if user["role"] != "admin" and item["user_id"] != user["id"]:
            # Check if container is assigned to this user
            assignment = execute_query(
                "SELECT * FROM container_assignments WHERE user_id = ? AND container_name = ?;",
                (user["id"], item["name"]),
                fetchone=True
            )
            if not assignment:
                raise falcon.HTTPForbidden(title="Forbidden", description="Access denied to container metrics.")

        window_param = req.get_param("window", default="1h")
        window_minutes = {"15m": 15, "1h": 60, "24h": 1440}.get(window_param, 60)

        cutoff = datetime.now(timezone.utc) - timedelta(minutes=window_minutes)
        Time = TimeQuery()

        metrics_history = []
        
        # Check if TSDB is initialized
        if tsdb is None:
            print("⚠️ TSDB not initialized, returning empty metrics")
            resp.status = falcon.HTTP_200
            resp.media = {
                "container_id": container_id,
                "container_name": item["name"],
                "window": window_param,
                "data": []
            }
            return
        
        try:
            points = tsdb.search((Time >= cutoff) & (TimeQuery().tags.container_name == item["name"]))
            for p in points:
                metrics_history.append({
                    "timestamp": p.time.isoformat(),
                    "ram_mb": p.fields.get("ram_mb", 0),
                    "rx_bytes": p.fields.get("rx_bytes", 0),
                    "tx_bytes": p.fields.get("tx_bytes", 0),
                    "processes": p.fields.get("processes", 0),
                    "cpu_percent": p.fields.get("cpu_percent", 0),
                    "disk_mb": p.fields.get("disk_mb", 0),
                    "uptime_seconds": p.fields.get("uptime_seconds", 0)
                })
        except Exception as e:
            print(f"⚠️ Metrics query error: {e}")
            # Return empty metrics if TSDB query fails
            metrics_history = []

        resp.status = falcon.HTTP_200
        resp.media = {
            "container_id": container_id,
            "container_name": item["name"],
            "window": window_param,
            "data": metrics_history
        }