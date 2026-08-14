from pylxd import Client

try:
    client = Client()
    print("✅ Connected to LXD Daemon successfully!")
    print(f"LXD Version: {client.host_info['environment']['driver_version']}")
    
    containers = client.containers.all()
    print(f"Total Containers on Host: {len(containers)}")
    for c in containers:
        print(f" - {c.name} ({c.status})")

except Exception as e:
    print("❌ Failed to connect to LXD:", e)