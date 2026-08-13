import time
import threading
import pylxd
from datetime import datetime, timezone
from tinyflux import TinyFlux, Point

# Initialize TinyFlux TSDB database file
tsdb = TinyFlux("metrics.json")

def collect_metrics():
    """
    Background worker loop that polls LXD container stats every 10 seconds 
    and writes metrics to TinyFlux TSDB.
    """
    print("📈 [Collector] Background Metrics Collector thread started.")
    
    while True:
        try:
            client = pylxd.Client()
            containers = client.containers.all()

            for container in containers:
                if container.status != "Running":
                    continue

                state = container.state()
                stats = state.stats

                # 1. Memory stats (used / limit)
                ram_bytes = stats.get("memory", {}).get("usage", 0)
                ram_mb = round(ram_bytes / (1024 * 1024), 2)

                # 2. Network stats (RX / TX)
                network = stats.get("network", {})
                eth0_stats = network.get("eth0", {})
                rx_bytes = eth0_stats.get("counters", {}).get("bytes_received", 0)
                tx_bytes = eth0_stats.get("counters", {}).get("bytes_working", 0)

                # 3. Process count
                processes = stats.get("processes", 0)

                # Construct Time-Series Point
                point = Point(
                    time=datetime.now(timezone.utc),
                    measurement="container_metrics",
                    tags={"container_name": container.name},
                    fields={
                        "ram_mb": ram_mb,
                        "rx_bytes": rx_bytes,
                        "tx_bytes": tx_bytes,
                        "processes": processes,
                        "status": container.status
                    }
                )

                # Insert into TinyFlux TSDB
                tsdb.insert(point)

        except Exception as e:
            # Handle cases where LXD is temporarily down without crashing thread
            print(f"⚠️ [Collector Warning] Failed to poll LXD metrics: {str(e)}")

        # Poll every 10 seconds
        time.sleep(10)


def start_collector_daemon():
    """Spawns the collector as a background daemon thread."""
    thread = threading.Thread(target=collect_metrics, daemon=True)
    thread.start()