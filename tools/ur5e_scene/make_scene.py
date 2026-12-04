"""Build the UR5e work cell scene for the browser viewer and check the robot kinematics used by the guest driver.

Runs natively (x86_64) in podman, see scripts/build_ur5e_scene.sh. Inputs:
  --ur-description  Universal_Robots_ROS2_Description checkout (in a directory named ur_description)
  --cell            guest/ur5e/cell.json (camera pose, gripper TCP)
  --robot-info      guest/ur5e/ur5e_robot_info.yml (its kinematic chain is compared with the URDF)
  --out             output directory: ur5e_scene.glb, ur5e_cell.urdf, ur5e_kinematics.yml

The tesseract viewer glTF layout: link_<name> nodes, jointparent_<joint> (fixed origin) and joint_<joint> nodes with
extras.tesseract_joint = {name, axis, type}; the browser applies joint angles itself.
"""

import argparse
import json
import os
import re
import sys
import tempfile

import numpy as np
import yaml

JOINTS = ["shoulder_pan_joint", "shoulder_lift_joint", "elbow_joint", "wrist_1_joint", "wrist_2_joint",
          "wrist_3_joint"]


def expand_xacro(template, ur_desc, cell):
    import xacro

    tmp = tempfile.mkdtemp()
    # pip xacro cannot resolve $(find pkg); substitute the absolute path in a copy of the description's xacro files
    os.makedirs(os.path.join(tmp, "urdf", "inc"))
    for rel in ["urdf/ur_macro.xacro", "urdf/inc/ur_common.xacro", "urdf/inc/ur_transmissions.xacro",
                "urdf/inc/ur_joint_control.xacro", "urdf/inc/ur_sensors.xacro"]:
        src = os.path.join(ur_desc, rel)
        if not os.path.exists(src):
            continue
        text = open(src).read().replace("$(find ur_description)", ur_desc)
        open(os.path.join(tmp, rel), "w").write(text)
    cam = cell["camera"]["position"]
    text = open(template).read()
    text = text.replace("UR_DESCRIPTION/urdf", os.path.join(tmp, "urdf"))
    text = text.replace("UR_DESCRIPTION", ur_desc)
    text = text.replace("CAMERA_X", repr(cam[0])).replace("CAMERA_Y", repr(cam[1])).replace("CAMERA_Z", repr(cam[2]))
    text = text.replace("GRIPPER_TCP_Z", repr(cell["gripper_tcp_z"]))
    path = os.path.join(tmp, "ur5e_cell.urdf.xacro")
    open(path, "w").write(text)
    doc = xacro.process_file(path)
    urdf = doc.toprettyxml(indent="  ")
    # The ros2_control block needs ROS packages and is irrelevant here
    urdf = re.sub(r"<ros2_control.*?</ros2_control>", "", urdf, flags=re.S)
    # Required by tesseract >= 0.30 (only used for collision geometry, which the viewer ignores)
    urdf = re.sub(r"<robot ", '<robot xmlns:tesseract="http://ros.org/wiki/tesseract" tesseract:make_convex="true" ',
                  urdf, count=1)
    return urdf


def load_env(urdf):
    from tesseract_robotics.tesseract_common import GeneralResourceLocator
    from tesseract_robotics.tesseract_environment import Environment

    env = Environment()
    locator = GeneralResourceLocator()
    ok = env.init(urdf, locator)
    assert ok, "tesseract Environment.init failed"
    return env


def link_transforms(env, q):
    env.setState(JOINTS, np.asarray(q, dtype=np.float64))
    state = env.getState()
    # Copy now: the SWIG map is owned by the state object
    lt = state.link_transforms
    return {k: np.array(lt[k].matrix()) for k in list(lt.keys())}


def tf_matrix(t):
    return t


def compute_chain(env):
    """H, P and flange orientation of the UR5e in the base_link frame, at q = 0 (general_robotics_toolbox form)"""
    lt = link_transforms(env, np.zeros(6))
    T_base = tf_matrix(lt["base_link"])
    T_base_inv = np.linalg.inv(T_base)
    H, origins = [], []
    for jn in JOINTS:
        j = env.getJoint(jn)
        T_child = T_base_inv @ tf_matrix(lt[j.child_link_name])
        axis = np.asarray(j.axis, dtype=np.float64).flatten()
        H.append(T_child[:3, :3] @ axis)
        origins.append(T_child[:3, 3])
    T_tool = T_base_inv @ tf_matrix(lt["tool0"])
    P = [origins[0]]
    for i in range(1, 6):
        P.append(origins[i] - origins[i - 1])
    P.append(T_tool[:3, 3] - origins[5])
    return np.array(H), np.array(P), T_tool[:3, :3]


def rot_to_quat(R):
    import general_robotics_toolbox as rox
    return rox.R2q(R)


def clean(v, digits=9):
    v = float(round(float(v), digits))
    return 0.0 if v == 0 else v


def check_robot_info(env, robot_info_path, H, P, R_flange):
    import general_robotics_toolbox as rox

    info = yaml.safe_load(open(robot_info_path))
    chain = info["chains"][0]
    Hy = np.array([[h["x"], h["y"], h["z"]] for h in chain["H"]])
    Py = np.array([[p["x"], p["y"], p["z"]] for p in chain["P"]])
    fo = chain["flange_pose"]["orientation"]
    Rf = rox.q2R([fo["w"], fo["x"], fo["y"], fo["z"]])
    robot = rox.Robot(Hy.T, Py.T, [0] * 6, R_tool=Rf, p_tool=np.zeros(3))
    lt0 = link_transforms(env, np.zeros(6))
    T_base_inv = np.linalg.inv(tf_matrix(lt0["base_link"]))
    rng = np.random.default_rng(1)
    worst = 0.0
    for _ in range(20):
        q = rng.uniform(-np.pi, np.pi, 6)
        T = T_base_inv @ tf_matrix(link_transforms(env, q)["tool0"])
        fk = rox.fwdkin(robot, q)
        worst = max(worst, np.max(np.abs(fk.p - T[:3, 3])), np.max(np.abs(fk.R - T[:3, :3])))
    print(f"robot info FK vs URDF FK: max error {worst:.2e}")
    return worst < 1e-6


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ur-description", required=True)
    ap.add_argument("--template", required=True)
    ap.add_argument("--cell", required=True)
    ap.add_argument("--robot-info", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    cell = json.load(open(args.cell))
    os.makedirs(args.out, exist_ok=True)
    urdf = expand_xacro(args.template, os.path.abspath(args.ur_description), cell)
    open(os.path.join(args.out, "ur5e_cell.urdf"), "w").write(urdf)

    env = load_env(urdf)

    H, P, R_flange = compute_chain(env)
    q = rot_to_quat(R_flange)
    kin = {
        "H": [{"x": clean(h[0]), "y": clean(h[1]), "z": clean(h[2])} for h in H],
        "P": [{"x": clean(p[0]), "y": clean(p[1]), "z": clean(p[2])} for p in P],
        "flange_pose": {"orientation": {"w": clean(q[0]), "x": clean(q[1]), "y": clean(q[2]), "z": clean(q[3])},
                        "position": {"x": 0.0, "y": 0.0, "z": 0.0}},
    }
    with open(os.path.join(args.out, "ur5e_kinematics.yml"), "w") as f:
        yaml.safe_dump(kin, f, sort_keys=False)
    print(yaml.safe_dump(kin, sort_keys=False))

    # Camera pose check: the camera_optical frame in the URDF must match cell.json (the browser renders from it)
    lt = link_transforms(env, np.zeros(6))
    T_cam = tf_matrix(lt["camera_optical"])
    print("camera_optical position", T_cam[:3, 3], "z axis", T_cam[:3, 2])

    from tesseract_robotics_viewer.tesseract_env_to_gltf import tesseract_env_to_glb
    env.setState(JOINTS, np.array([0.0, -1.5708, 1.5708, -1.5708, -1.5708, 0.0]))
    glb = tesseract_env_to_glb(env)
    out = os.path.join(args.out, "ur5e_scene.glb")
    open(out, "wb").write(glb)
    print(f"wrote {out} ({len(glb) / 1e6:.1f} MB)")

    if not check_robot_info(env, args.robot_info, H, P, R_flange):
        print("ERROR: the kinematic chain in", args.robot_info, "does not match the URDF; copy it from",
              os.path.join(args.out, "ur5e_kinematics.yml"), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
