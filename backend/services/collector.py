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
                status_str = str(container.status)
                
                # LXD status can be "Running" or "RUNNING" depending on version
                if status_str.lower() != "running":
                    continue

                state = container.state()

                # Extract raw attributes or dictionaries safely from state
                memory_data = getattr(state, "memory", {}) or {}
                network_data = getattr(state, "network", {}) or {}
                processes = getattr(state, "processes", 0) or 0

                # 1. Memory stats (used / limit)
                ram_bytes = memory_data.get("usage", 0) if isinstance(memory_data, dict) else 0
                ram_mb = round(ram_bytes / (1024 * 1024), 2)

                # 2. Network stats (RX / TX)
                eth0_stats = network_data.get("eth0", {}) if isinstance(network_data, dict) else {}
                counters = eth0_stats.get("counters", {}) if isinstance(eth0_stats, dict) else {}
                
                rx_bytes = counters.get("bytes_received", 0)
                tx_bytes = counters.get("bytes_sent", 0)

                # Construct Time-Series Point
                # ✅ FIX: 'status' moved to tags (where strings belong) so fields remain strictly numeric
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
                        "processes": int(processes)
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