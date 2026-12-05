# Pick and place with the camera
# ==============================
#
# Puts together the robot, the gripper and the camera:
#   1. move the arm out of the camera's view
#   2. find the colored blocks in a camera image
#   3. turn pixel positions into table positions with the camera calibration
#   4. pick the red block, place it in the blue square, and stack the green
#      block on top of it
#
# Click "Reset scene" in the panel to run it again.

from RobotRaconteur.Client import *
from RobotRaconteurCompanion.Util.GeometryUtil import GeometryUtil
from RobotRaconteurCompanion.Util.ImageUtil import ImageUtil
from RobotRaconteurCompanion.Util.RobotUtil import RobotUtil
from IPython.display import display, Image as ShowImage
import general_robotics_toolbox as rox
from general_robotics_toolbox.general_robotics_toolbox_invkin import ur_invkin
import numpy as np
import time

robot = RRN.ConnectService('rr+tcp://localhost:52511?service=robot')
gripper = RRN.ConnectService('rr+tcp://localhost:52521?service=gripper')
cam = RRN.ConnectService('rr+tcp://localhost:59823?service=camera')

mode = RRN.GetConstants("com.robotraconteur.robotics.robot", robot)["RobotCommandMode"]
tool_flags = RRN.GetConstants("com.robotraconteur.robotics.tool", gripper)["ToolStateFlags"]
geom = GeometryUtil(client_obj=robot)
rox_robot = RobotUtil(client_obj=robot).robot_info_to_rox_robot(robot.robot_info, 0)
T_tcp = geom.transform_to_rox_transform(gripper.tool_info.tcp)
BLOCK = 0.05            # block size (m)
PLACE = [0.30, -0.35]   # center of the blue square on the table

robot.command_mode = mode["halt"]
robot.command_mode = mode["jog"]


def move_joints(q, speed=1.5):
    robot.jog_freespace(np.asarray(q, dtype=np.float64), np.ones(6) * speed, True)


def move_cup_to(position, speed=1.5):
    """Move the suction cup to a position (m), pointing down. Inverse kinematics picks the closest solution."""
    T_flange = rox.Transform(rox.rot([1, 0, 0], np.pi), position) * T_tcp.inv()
    q_now = robot.robot_state.PeekInValue()[0].joint_position
    q = min(ur_invkin(rox_robot, T_flange, q_now), key=lambda s: np.linalg.norm(s - q_now))
    move_joints(q, speed)


# 1. Out of the camera's view: turn the arm around, behind the robot
home = np.deg2rad([0, -90, 90, -90, -90, 0])
move_joints(home)
move_joints(np.deg2rad([180, -90, 90, -90, -90, 0]))

# 2. Find the blocks by color
bgr = ImageUtil(client_obj=cam).image_to_array(cam.capture_frame())
r, g, b = (bgr[:, :, i].astype(int) for i in (2, 1, 0))
masks = {
    "red": (r > 150) & (r - g > 70) & (r - b > 70),
    "green": (g > 120) & (g - r > 50) & (g - b > 50),
    "blue": (b > 150) & (b - r > 70) & (b - g > 40),
}

# 3. Pixel -> table position. A pixel (u, v) is a ray from the camera:
#    direction = R_camera * inv(K) * [u, v, 1]. Intersect it with the plane
#    of the block tops (z = BLOCK).
calib = cam.camera_info.calibration
T_cam = geom.named_pose_to_rox_transform(calib.camera_pose)
K_inv = np.linalg.inv(calib.K)


def pixel_to_table(u, v, z):
    d = T_cam.R @ (K_inv @ [u, v, 1.0])
    s = (z - T_cam.p[2]) / d[2]
    return T_cam.p + s * d


blocks = {}
for color, mask in masks.items():
    rows, cols = np.nonzero(mask)
    if len(rows) < 30:
        print(f"{color}: not found")
        continue
    p = pixel_to_table(cols.mean(), rows.mean(), BLOCK)
    blocks[color] = p
    print(f"{color:5s} block: pixel ({cols.mean():5.1f}, {rows.mean():5.1f}) -> x={p[0]:.3f} y={p[1]:.3f} m")

# 4. Pick and place
def pick(p):
    move_cup_to([p[0], p[1], BLOCK + 0.10])
    move_cup_to([p[0], p[1], BLOCK + 0.002], speed=0.5)
    gripper.close()
    time.sleep(0.3)  # the tool_state wire updates 10 times per second
    if not gripper.tool_state.PeekInValue()[0].tool_state_flags & tool_flags["gripping"]:
        raise RuntimeError("The suction cup missed the block")
    move_cup_to([p[0], p[1], BLOCK + 0.15])


def place(x, y, height):
    move_cup_to([x, y, height + 0.10])
    move_cup_to([x, y, height + 0.005], speed=0.5)
    gripper.open()
    move_cup_to([x, y, height + 0.10])


move_joints(home)
pick(blocks["red"])
place(PLACE[0], PLACE[1], BLOCK)
if "green" in blocks:
    pick(blocks["green"])
    place(PLACE[0], PLACE[1], 2 * BLOCK)

# Look again
move_joints(np.deg2rad([180, -90, 90, -90, -90, 0]))
display(ShowImage(data=cam.capture_frame_compressed().data.tobytes(), format="jpeg", width=400))
move_joints(home)
robot.command_mode = mode["halt"]
print("Done")
