import time
import threading
import pylxd
import os
from datetime import datetime, timezone, timedelta
from tinyflux import TinyFlux, Point, TimeQuery

# Initialize TSDB with absolute path (go up to backend directory)
backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
tsdb_path = os.path.join(backend_dir, "metrics.json")
tsdb = TinyFlux(tsdb_path)

def cleanup_old_metrics():
    """Prunes TSDB records older than 24 hours to keep metrics.json small."""
    try:
        cutoff_time = datetime.now(timezone.utc) - timedelta(hours=24)
        Time = TimeQuery()
        # Remove old points
        tsdb.remove(Time < cutoff_time)
    except Exception as e:
        print(f"⚠️ [Collector Warning] Cleanup failed: {str(e)}")

def collect_metrics():
    print("📈 [Collector] Background Metrics Collector thread started.")
    
    tick_count = 0
    while True:
        try:
            client = pylxd.Client()
            containers = client.containers.all()

            for container in containers:
                status_str = str(container.status)
                if status_str.lower() != "running":
                    continue

                state = container.state()
                memory_data = getattr(state, "memory", {}) or {}
                network_data = getattr(state, "network", {}) or {}
                cpu_data = getattr(state, "cpu", {}) or {}
                disk_data = getattr(state, "disk", {}) or {}
                processes = getattr(state, "processes", 0) or 0

                ram_bytes = memory_data.get("usage", 0) if isinstance(memory_data, dict) else 0
                ram_mb = round(ram_bytes / (1024 * 1024), 2)

                eth0_stats = network_data.get("eth0", {}) if isinstance(network_data, dict) else {}
                counters = eth0_stats.get("counters", {}) if isinstance(eth0_stats, dict) else {}
                
                rx_bytes = counters.get("bytes_received", 0)
                tx_bytes = counters.get("bytes_sent", 0)

                # CPU usage percentage
                cpu_usage = cpu_data.get("usage", 0) if isinstance(cpu_data, dict) else 0

                # Disk usage
                rootfs_data = disk_data.get("root", {}) if isinstance(disk_data, dict) else {}
                disk_bytes = rootfs_data.get("usage", 0) if isinstance(rootfs_data, dict) else 0
                disk_mb = round(disk_bytes / (1024 * 1024), 2)

                # Uptime in seconds
                uptime = state.uptime if hasattr(state, "uptime") else 0

                point = Point(
                    time=datetime.now(timezone.utc),
                    measurement="container_metrics",
                    tags={
                        "container_name": container.name,
                        "status": status_str
                    },
                    fields={
                        "ram_mb": float(ram_mb),
                        "rx_bytes": int(rx_bytes),
                        "tx_bytes": int(tx_bytes),
                        "processes": int(processes),
                        "cpu_percent": float(cpu_usage),
                        "disk_mb": float(disk_mb),
                        "uptime_seconds": int(uptime)
                    }
                )
                tsdb.insert(point)

            # Run cleanup every ~1 hour (360 * 10 seconds)
            tick_count += 1
            if tick_count >= 360:
                cleanup_old_metrics()
                tick_count = 0

        except Exception as e:
            print(f"⚠️ [Collector Warning] Failed to poll LXD metrics: {str(e)}")

        time.sleep(10)

# ⬇️ ADD THIS AT THE VERY BOTTOM ⬇️
def start_collector_daemon():
    """Spawns the collector as a background daemon thread."""
    thread = threading.Thread(target=collect_metrics, daemon=True)
    thread.start()