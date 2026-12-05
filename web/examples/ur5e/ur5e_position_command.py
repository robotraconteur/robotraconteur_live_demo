# Stream joint commands (position_command wire)
# =============================================
#
# Adapted from robotraconteur_training_sim ur5_client_position_command.py.
# In "position_command" mode the client streams a joint command for every
# update, like a real-time controller. Each command carries:
#   seqno        increasing command counter
#   state_seqno  seqno of the latest robot_state: the driver ignores stale
#                commands (a safety check if the client falls behind)
#
# The emulated computer is slow, so this loop runs at about 10 Hz instead of
# the usual 100 Hz or more.

from RobotRaconteur.Client import *
import numpy as np
import time

c = RRN.ConnectService('rr+tcp://localhost:52511?service=robot')
robot_const = RRN.GetConstants("com.robotraconteur.robotics.robot", c)
halt_mode = robot_const["RobotCommandMode"]["halt"]
position_mode = robot_const["RobotCommandMode"]["position_command"]
RobotJointCommand = RRN.GetStructureType("com.robotraconteur.robotics.robot.RobotJointCommand", c)

c.command_mode = halt_mode
c.command_mode = position_mode

# Connect the wires: commands out, state in
cmd_w = c.position_command.Connect()
state_w = c.robot_state.Connect()
state_w.WaitInValueValid()

seqno = 1
q0 = state_w.InValue.joint_position
t0 = time.time()
while time.time() - t0 < 8:
    t = time.time() - t0
    state = state_w.InValue
    seqno += 1
    cmd = RobotJointCommand()
    cmd.seqno = seqno
    cmd.state_seqno = state.seqno
    # Circle-ish motion with the shoulder and elbow
    cmd.command = q0 + np.array([0.3 * np.sin(t), 0.2 * np.sin(t) , 0.2 * np.cos(t) - 0.2, 0, 0, 0])
    cmd_w.OutValue = cmd
    if seqno % 10 == 0:
        print(f"t={t:4.1f} s  commanded {np.round(np.rad2deg(cmd.command[:3]), 1)}"
              f"  actual {np.round(np.rad2deg(state.joint_position[:3]), 1)}")
    time.sleep(0.1)

cmd_w.Close()
state_w.Close()
c.command_mode = halt_mode
print("Done")
