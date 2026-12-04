# Robot Raconteur events and callbacks
# ====================================
#
# Robot Raconteur services can send events to clients. Reynard sends the
# "new_message" event when someone types in the Talk box of the Reynard panel.
#
# Click "Run", then type a message in the Talk box on the right.
# The callback function runs on a Robot Raconteur background thread while the
# main program keeps running. Click "Stop" when you are done.

from RobotRaconteur.Client import *
import time

c = RRN.ConnectService('rr+tcp://localhost:29200?service=reynard')


def new_message(msg):
    print(f"Reynard received: {msg}")
    # Answer back. Calling the service from a callback is fine.
    c.say(f"You said: {msg}")


c.new_message += new_message

print("Type a message in Reynard's Talk box. Click Stop to end.")
c.say("Talk to me!")

# Keep the program running so events can arrive. The "Stop" button
# raises KeyboardInterrupt, which ends the loop.
try:
    while True:
        time.sleep(0.5)
except KeyboardInterrupt:
    print("Stopped.")
