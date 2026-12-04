# UR5e robot with the Robot Raconteur standard types
# ===================================================
#
# This program runs inside a small Linux virtual machine in your browser.
# Click "Run" (or press Ctrl+Enter) to run the whole file. Edit it and run it again!
#
# A simulated UR5e robot, a vacuum gripper and an overhead camera run in the same
# virtual machine. Their drivers use the Robot Raconteur *standard types*
# (com.robotraconteur.robotics.robot.Robot, ...), so this program would work
# the same way with a real robot that has a Robot Raconteur driver: only the URL
# changes. The panel on the right shows the robot.
#
# This demo uses software emulation and is not reflective of real world
# Robot Raconteur performance.

from RobotRaconteur.Client import *
from RobotRaconteurCompanion.Util.GeometryUtil import GeometryUtil
import numpy as np
import time

# Connect to the robot driver
c = RRN.ConnectService('rr+tcp://localhost:52511?service=robot')

# robot_info describes the robot: device information, joints and kinematics
info = c.robot_info
print("Robot:", info.device_info.model.name, "-", info.device_info.user_description)
for j in info.joint_info:
    lim = j.joint_limits
    print(f"  {j.joint_identifier.name:20s} {np.rad2deg(lim.lower):7.1f} to "
          f"{np.rad2deg(lim.upper):6.1f} deg, max {lim.velocity:.2f} rad/s")

# Enum constants such as RobotCommandMode come from the service definition
robot_const = RRN.GetConstants("com.robotraconteur.robotics.robot", c)
mode = robot_const["RobotCommandMode"]
flags = robot_const["RobotStateFlags"]

# robot_state is a "wire": the driver streams the latest state.
# PeekInValue() returns (value, timestamp)
state = c.robot_state.PeekInValue()[0]
print("Command mode:", state.command_mode, "(halt =", mode["halt"], ")")
print("Joint angles (deg):", np.round(np.rad2deg(state.joint_position), 1))
print("Enabled:", bool(state.robot_state_flags & flags["enabled"]))

# To move, select a command mode. Always switch to "halt" first.
c.command_mode = mode["halt"]
c.command_mode = mode["jog"]

# jog_freespace moves to joint angles (radians) with a maximum joint speed.
# The last argument (wait=True) returns when the move is finished.
home = np.deg2rad([0, -90, 90, -90, -90, 0])
c.jog_freespace(home + np.deg2rad([30, 15, -20, 0, 0, 0]), np.ones(6), True)
c.jog_freespace(home + np.deg2rad([-30, 0, 0, 30, 0, 90]), np.ones(6), True)
c.jog_freespace(home, np.ones(6), True)

# The state also has the pose of the robot flange (tool0), relative to the
# robot base. GeometryUtil (from the RobotRaconteurCompanion package) converts
# the Pose to a transform with a rotation matrix R and a position p in meters.
state = c.robot_state.PeekInValue()[0]
geom = GeometryUtil(client_obj=c)
T = geom.pose_to_rox_transform(state.kin_chain_tcp[0])
print("Flange position (m):", np.round(T.p, 3))
print("Flange z axis (tool direction):", np.round(T.R[:, 2], 3))

# Back to halt
c.command_mode = mode["halt"]
print("Done! Try the other examples in the file menu at the top.")
