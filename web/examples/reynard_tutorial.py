# Reynard the Robot with Robot Raconteur
# =======================================
#
# This Python program runs inside a small Linux virtual machine in your browser.
# Nothing is installed on your computer and no server runs your code.
# Click "Run" (or press Ctrl+Enter) to run the whole file. Edit it and run it again!
#
# This demo uses software emulation and is not reflective of real world
# Robot Raconteur performance.
#
# The Reynard the Robot simulation and its Robot Raconteur service also run
# inside the virtual machine. The panel on the right shows the robot.

from RobotRaconteur.Client import *
import time
import numpy as np

# Connect to Reynard. Robot Raconteur uses URLs to find services.
# The normal synchronous client API works: no async or await needed.
c = RRN.ConnectService('rr+tcp://localhost:29200?service=reynard')

# Say something. Look for the message in the Reynard panel.
c.say("Hello from Python in the browser!")

# Move the robot. Positions are in meters.
c.teleport(0.1, -0.2)
time.sleep(0.5)
print("Robot position:", c.robot_position)

# Move the arm. Joint angles are in radians.
c.setf_arm_position(np.deg2rad(100), np.deg2rad(-30), np.deg2rad(-70))
time.sleep(0.5)
print("Arm angles (degrees):", np.rad2deg(c.getf_arm_position()))

# Read the latest robot state streamed over a "wire".
state, _ = c.state.PeekInValue()
print("State:", state.robot_position, state.arm_position)

# Drive the robot with a velocity command and watch the state change.
# drive_robot(vel_x, vel_y, timeout, wait): with wait=False it returns immediately.
c.drive_robot(0.05, 0.0, 2.0, False)
for i in range(5):
    state, _ = c.state.PeekInValue()
    print(f"t={state.time:.2f} x={state.robot_position[0]:.3f}")
    time.sleep(0.5)

# Change Reynard's color (red, green, blue between 0 and 1).
c.color = [0.2, 0.5, 0.9]

print("Done! Try the other examples in the file menu at the top.")
