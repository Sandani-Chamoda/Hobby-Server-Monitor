import falcon
from datetime import datetime, timedelta, timezone
from tinyflux import TinyFlux, TagQuery, TimeQuery
from db.database import execute_query
from middleware.auth import RequireAdmin

# Connect to the same TinyFlux TSDB database used by collector.py
tsdb = TinyFlux("metrics.json")

class ContainerMetricsResource:
    """
    GET /api/containers/{container_id}/metrics?period=15m|1h|24h
    Serves historical time-series metric points from TinyFlux TSDB.
    """
    def on_get(self, req, resp, container_id):
        user = req.context.user

        # 1. Fetch container metadata from SQLite to check authorization & get container name
        container = execute_query(
            "SELECT * FROM containers WHERE id = ?;",
            (container_id,),
            fetchone=True
        )

        if not container:
            raise falcon.HTTPNotFound(
                title="Not Found",
                description=f"Container with ID {container_id} not found."
            )

        # 2. RBAC Access Control (Admin can view all; User can view only their own)
        if user["role"] != "admin" and container["user_id"] != user["id"]:
            raise falcon.HTTPForbidden(
                title="Forbidden",
                description="You do not have permission to view metrics for this container."
            )

        # 3. Determine timeframe filter (default: 1 hour)
        period = req.get_param('period', default='1h')
        now = datetime.now(timezone.utc)

        if period == '15m':
            start_time = now - timedelta(minutes=15)
        elif period == '24h':
            start_time = now - timedelta(hours=24)
        else:
            start_time = now - timedelta(hours=1)

        # 4. Query TinyFlux TSDB
        Tag = TagQuery()
        Time = TimeQuery()

        # Query points matching container name & time range
        results = tsdb.search(
            (Tag.container_name == container["name"]) & (Time >= start_time)
        )

        metrics_data = []
        for point in results:
            # point.time is a datetime object in TinyFlux
            time_str = point.time.isoformat() if hasattr(point.time, 'isoformat') else str(point.time)
            
            metrics_data.append({
                "timestamp": time_str,
                "ram_mb": point.fields.get("ram_mb", 0.0),
                "rx_bytes": point.fields.get("rx_bytes", 0),
                "tx_bytes": point.fields.get("tx_bytes", 0),
                "processes": point.fields.get("processes", 0)
            })

        resp.status = falcon.HTTP_200
        resp.media = {
            "status": "success",
            "container_id": container["id"],
            "container_name": container["name"],
            "period": period,
            "count": len(metrics_data),
            "metrics": metrics_data
        }