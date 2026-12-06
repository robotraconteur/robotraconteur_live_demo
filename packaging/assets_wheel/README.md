# robotraconteur-mini-training-sim-assets

Compiled web assets for the Robot Raconteur mini training simulator
([examples/mini_training_sim](https://github.com/robotraconteur/robotraconteur/tree/master/examples/mini_training_sim)):

* the three.js work cell panel (`index.html`, `ur5e_panel.js`, `tesseract_viewer.js`, `transport.js`, `ur5e.css`),
  shared with the UR5e page of the [Robot Raconteur live demo](https://github.com/robotraconteur/robotraconteur_live_demo)
* `ur5e_scene.glb`: the UR5e work cell (robot, table, camera post, vacuum gripper), built with Tesseract from
  Universal_Robots_ROS2_Description
* `cell.json`: the work cell description shared by the simulation and the panel
* the three.js r153 modules the panel loads

This package contains no simulation code. It is installed as a dependency of `robotraconteur-mini-training-sim`,
which draws the work cell with Qt Quick 3D from `ur5e_scene.glb` and `cell.json`.

```python
from robotraconteur_mini_training_sim_assets import web_dir, cell
```

## Licenses

Apache-2.0 for the panel (see `LICENSE`). Third-party files, in `LICENSES/`:

| Files | License | Source |
|---|---|---|
| `web/vendor/three/` (three.js r153) | MIT | https://github.com/mrdoob/three.js |
| `web/tesseract_viewer.js`, derived from the Tesseract three.js viewer | Apache-2.0 | https://github.com/johnwason/tesseract_visualization_threejs |
| UR5e meshes in `web/ur5e_scene.glb` | BSD-3-Clause | https://github.com/UniversalRobots/Universal_Robots_ROS2_Description |

## Building

The package is built from the live demo repository by `scripts/build_assets_wheel.sh`, which copies the panel from
`web/ur5e/`, `cell.json` from `guest/ur5e/`, the scene built by `scripts/build_ur5e_scene.sh` and the three.js files
next to this README, then builds the wheel and sdist in `build/assets_wheel/dist`. Release by pushing a tag
`assets-v<version>` matching `__version__` in `robotraconteur_mini_training_sim_assets/__init__.py`; the
`assets_wheel.yml` workflow publishes it to PyPI.
