# Vacuum gripper (com.robotraconteur.robotics.tool.Tool)
# ======================================================
#
# The gripper is a separate Robot Raconteur service: a standard "Tool".
# close() turns the suction on and open() turns it off. The suction cup picks
# a block when it touches the block's top face.
#
# tool_info.tcp is the tool center point (the cup face) relative to the robot
# flange. To put the cup on a block, compute the flange pose from the cup pose
# and solve the inverse kinematics (general_robotics_toolbox ur_invkin).

from RobotRaconteur.Client import *
from RobotRaconteurCompanion.Util.GeometryUtil import GeometryUtil
from RobotRaconteurCompanion.Util.RobotUtil import RobotUtil
import general_robotics_toolbox as rox
from general_robotics_toolbox.general_robotics_toolbox_invkin import ur_invkin
import numpy as np
import time

robot = RRN.ConnectService('rr+tcp://localhost:52511?service=robot')
gripper = RRN.ConnectService('rr+tcp://localhost:52521?service=gripper')

tool_const = RRN.GetConstants("com.robotraconteur.robotics.tool", gripper)
tool_flags = tool_const["ToolStateFlags"]
robot_const = RRN.GetConstants("com.robotraconteur.robotics.robot", robot)
mode = robot_const["RobotCommandMode"]

geom = GeometryUtil(client_obj=gripper)
T_tcp = geom.transform_to_rox_transform(gripper.tool_info.tcp)
print("Gripper:", gripper.device_info.user_description)
print("TCP offset from the flange (m):", T_tcp.p)

# Kinematics of the robot from robot_info, as a general_robotics_toolbox Robot
rox_robot = RobotUtil(client_obj=robot).robot_info_to_rox_robot(robot.robot_info, 0)


def move_cup_to(position, yaw=0.0, speed=1.0):
    """Move the suction cup to a position (m), pointing straight down"""
    R = rox.rot([1, 0, 0], np.pi) @ rox.rot([0, 0, 1], yaw)
    T_flange = rox.Transform(R, position) * T_tcp.inv()
    q_now = robot.robot_state.PeekInValue()[0].joint_position
    solutions = ur_invkin(rox_robot, T_flange, q_now)
    q = min(solutions, key=lambda s: np.linalg.norm(s - q_now))
    robot.jog_freespace(q, np.ones(6) * speed, True)


def gripper_state():
    time.sleep(0.3)  # the tool_state wire updates 10 times per second: wait for a fresh value
    f = gripper.tool_state.PeekInValue()[0].tool_state_flags
    names = [n for n in ("opened", "closed", "gripping", "missed") if f & tool_flags[n]]
    return ", ".join(names)


robot.command_mode = mode["halt"]
robot.command_mode = mode["jog"]

# The green block: 5 cm cube on the table at x=0.62, y=0.12 (world = robot base frame)
block = np.array([0.62, 0.12, 0.025])
top = block + [0, 0, 0.025]

move_cup_to(top + [0, 0, 0.10])     # 10 cm above the block
move_cup_to(top, speed=0.5)         # touch the top face
gripper.close()                     # suction on
print("Gripper:", gripper_state())

move_cup_to(top + [0, 0, 0.15])     # lift
move_cup_to([0.45, -0.05, 0.20])    # carry
move_cup_to([0.45, -0.05, 0.05], speed=0.5)
gripper.open()                      # suction off: the block drops onto the table
print("Gripper:", gripper_state())
move_cup_to([0.45, -0.05, 0.20])

robot.command_mode = mode["halt"]
print("Done. Use 'Reset scene' in the panel to put the blocks back.")
