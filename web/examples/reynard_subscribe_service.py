# Subscribe to services with SubscribeServiceByType
# =================================================
#
# A subscription keeps searching for services of a type, connects to them
# automatically, and reconnects if the connection is lost. This is the
# recommended way to connect to devices that can come and go.
#
# Click "Run" and watch Reynard move between a few positions. The program
# ends by itself after 10 seconds, or click "Stop" to end it early.

from RobotRaconteur.Client import *
import time

service_type = "experimental.reynard_the_robot.Reynard"


def client_connected(sub, subscription_id, client):
    print(f"Connected to {subscription_id.ServiceName} on node {subscription_id.NodeID}")


def client_disconnected(sub, subscription_id, client):
    print(f"Disconnected from {subscription_id.ServiceName}")


# Start the subscription. It runs in the background from now on.
sub = RRN.SubscribeServiceByType([service_type])
sub.ClientConnected += client_connected
sub.ClientDisconnected += client_disconnected

# Wait up to 10 seconds for the first connection
print(f"Waiting for {service_type}...")
c = sub.GetDefaultClientWait(10)
c.say("Connected by a subscription!")

# Use the "default client" whenever you need the robot. If the connection was
# lost and came back, you automatically get the new one.
try:
    for i in range(10):
        ok, c = sub.TryGetDefaultClient()
        if ok:
            x, y = c.robot_position
            print(f"Reynard is at x={x:.3f} y={y:.3f}")
            c.teleport(0.3 * ((i % 5) - 2) / 2, 0.0)
        else:
            print("No connection right now")
        time.sleep(1)
except KeyboardInterrupt:
    print("Stopped.")

sub.Close()
print("Subscription closed")
