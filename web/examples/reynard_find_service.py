# Find services with FindServiceByType
# ====================================
#
# Instead of typing a URL, a Robot Raconteur client can search for services
# of a given type. FindServiceByType listens for announcements on the
# transports you list and returns everything it found.
#
# Here the search runs inside the virtual machine, so it finds the Reynard
# service running next to this program. On a real network it finds robots
# and devices on your local network the same way.

from RobotRaconteur.Client import *

service_type = "experimental.reynard_the_robot.Reynard"

# Search on the local (same computer) and TCP transports.
# The search waits a couple of seconds for announcements.
print(f"Searching for {service_type}...")
results = RRN.FindServiceByType(service_type, ["rr+local", "rr+tcp"])

print(f"Found {len(results)} service(s):")
for info in results:
    print()
    print("  Name:      ", info.Name)
    print("  Type:      ", info.RootObjectType)
    print("  Node name: ", info.NodeName)
    print("  Node ID:   ", info.NodeID)
    print("  URLs:")
    for url in info.ConnectionURL:
        print("    ", url)

if not results:
    raise RuntimeError("No Reynard service found")

# Connect using the URLs from the first result. ConnectService accepts a list
# of URLs and uses the first one that works.
c = RRN.ConnectService(results[0].ConnectionURL)
c.say("You found me!")
print()
print("Connected! Reynard is at", c.robot_position)
