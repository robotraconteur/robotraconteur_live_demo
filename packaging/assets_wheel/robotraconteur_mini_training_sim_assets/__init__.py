"""Compiled web assets for the Robot Raconteur mini training simulator
(https://github.com/robotraconteur/robotraconteur-mini-training-sim): the three.js work cell panel, the UR5e cell
scene (glTF) and the work cell description.

    from robotraconteur_mini_training_sim_assets import web_dir, cell
    web_dir()   # folder with index.html, the panel scripts and ur5e_scene.glb
    cell()      # the parsed cell.json (camera, gripper TCP, table, blocks)
"""

import json
from importlib import resources

__version__ = "0.1.0"


def web_dir():
    """Path of the folder with the panel files. The wheel is installed unzipped, so this is a real directory."""
    return resources.files(__name__).joinpath("web")


def cell():
    """The work cell description shared by the simulation and the panel"""
    return json.loads(web_dir().joinpath("cell.json").read_text(encoding="utf-8"))
