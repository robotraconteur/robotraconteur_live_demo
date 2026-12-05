# Find devices by type (FindServiceByType)
# ========================================
#
# Standard types make devices interchangeable: a program can search for "any
# robot" or "any camera" instead of using a fixed URL. Each driver in the
# virtual machine has its own node and port, like separate devices on a network.

from RobotRaconteur.Client import *


def find(service_type):
    # Discovery asks each node for its services with a short timeout. The emulated CPU is slow, so try again if
    # nothing answered in time.
    for attempt in range(3):
        results = RRN.FindServiceByType(service_type, ["rr+local", "rr+tcp"])
        if results:
            return results
    return []


for service_type in ["com.robotraconteur.robotics.robot.Robot",
                     "com.robotraconteur.robotics.tool.Tool",
                     "com.robotraconteur.imaging.Camera"]:
    print(f"Searching for {service_type}...")
    results = find(service_type)
    for info in results:
        print(f"  {info.Name} on node {info.NodeName}")
        # Standard drivers announce attributes such as the device name
        for k, v in info.Attributes.items():
            print(f"    {k}: {v.data if hasattr(v, 'data') else v}")
        print("    URL:", info.ConnectionURL[0])
    if not results:
        print("  none found")

# Connect to the first robot found and print its model
robots = find("com.robotraconteur.robotics.robot.Robot")
c = RRN.ConnectService(robots[0].ConnectionURL)
print()
print("Connected to:", c.robot_info.device_info.model.name)
