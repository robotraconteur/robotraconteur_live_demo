# Third-party software

This repository is licensed under the Apache License 2.0 (see [LICENSE](LICENSE)). The built site redistributes
the following third-party software under its own license.

## In the web page

| Component | License | Source |
|---|---|---|
| [v86](https://github.com/copy/v86) x86 emulator (`libv86.mjs`, `v86.wasm`) | BSD-2-Clause | npm `v86`, https://github.com/copy/v86 |
| SeaBIOS and VGABIOS images (from v86) | LGPL-3.0 | https://www.seabios.org/, https://github.com/copy/v86/tree/master/bios |
| [JupyterLite](https://github.com/jupyterlite/jupyterlite) and [JupyterLab](https://github.com/jupyterlab/jupyterlab) | BSD-3-Clause | https://github.com/jupyterlite/jupyterlite |
| [jupyterlab-plotly](https://github.com/plotly/plotly.py) renderer, [plotly.js](https://github.com/plotly/plotly.js) | MIT | https://github.com/plotly/plotly.py |
| [paper.js](http://paperjs.org/) | MIT | https://github.com/paperjs/paper.js |
| [Monaco Editor](https://github.com/microsoft/monaco-editor) (demo page) | MIT | npm `monaco-editor` |
| Codicons icon font (bundled with Monaco) | CC-BY-4.0 | https://github.com/microsoft/vscode-codicons |
| [xterm.js](https://github.com/xtermjs/xterm.js) and its fit addon (demo page terminal) | MIT | npm `@xterm/xterm`, `@xterm/addon-fit` |
| [plotly.js](https://github.com/plotly/plotly.js) (`plotly.js-dist-min`, demo page) | MIT | https://github.com/plotly/plotly.js |
| Reynard the Robot artwork, and the Reynard GUI in `web/reynard/`, adapted from its `web_static/app.js` | Apache-2.0 | https://github.com/robotraconteur/reynard-the-robot |
| [three.js](https://threejs.org/) r153 (UR5e page), vendored by the tesseract three.js viewer | MIT | https://github.com/mrdoob/three.js |
| Tesseract three.js viewer: `web/ur5e/tesseract_viewer.js` is derived from its `resources/static/app.js` | Apache-2.0 | https://github.com/johnwason/tesseract_visualization_threejs |
| UR5e meshes in the UR5e scene (`ur5e/ur5e_scene.glb`), converted by `scripts/build_ur5e_scene.sh` from Universal_Robots_ROS2_Description | BSD-3-Clause | https://github.com/UniversalRobots/Universal_Robots_ROS2_Description |

The PyPI package `robotraconteur-mini-training-sim-assets` (built by `scripts/build_assets_wheel.sh`) contains the
UR5e panel and these three of the components above: three.js (only the modules the panel loads), the tesseract
three.js viewer code in `tesseract_viewer.js`, and the UR5e meshes in `ur5e_scene.glb`. Their license texts are in
the package's `LICENSES/` folder.

## In the virtual machine image

The virtual machine is built from [Alpine Linux](https://alpinelinux.org/) 3.24 (i386) packages, including the
Linux kernel (GPL-2.0), BusyBox (GPL-2.0), musl (MIT), bash (GPL-3.0), nano (GPL-3.0), Python and its libraries,
Lua 5.4 (MIT), Node.js (MIT) and Racket (MIT / Apache-2.0).
The exact package list is in [image/Containerfile](image/Containerfile). The source code of every Alpine package,
including the GPL components, is available from the Alpine Linux package repository at
https://gitlab.alpinelinux.org/alpine/aports (branch `3.24-stable`) and https://dl-cdn.alpinelinux.org/alpine/v3.24/.

The image also contains:

| Component | License | Source |
|---|---|---|
| [Robot Raconteur](https://github.com/robotraconteur/robotraconteur) Python package, built from source by `scripts/build_rr_wheel.sh` (commit pinned in `.github/workflows/pages.yml`) | Apache-2.0 | https://github.com/robotraconteur/robotraconteur |
| [OpenBLAS](https://github.com/OpenMathLib/OpenBLAS) 0.3.30, rebuilt for the emulated CPU by `scripts/build_openblas.sh` | BSD-3-Clause | https://github.com/OpenMathLib/OpenBLAS |
| [reynard-the-robot](https://pypi.org/project/reynard-the-robot/) 0.4.0 | Apache-2.0 | https://github.com/robotraconteur/reynard-the-robot |
| [plotly](https://pypi.org/project/plotly/) 7.2.0, narwhals, nbformat, python-socketio and other packages from PyPI | MIT / BSD | https://pypi.org/ |
| [robotraconteur-abstract-robot](https://pypi.org/project/robotraconteur-abstract-robot/) 0.2.4 (UR5e driver base class) | Apache-2.0 | https://github.com/robotraconteur/robotraconteur_abstract_robot_python |
| [RobotRaconteurCompanion](https://pypi.org/project/RobotRaconteurCompanion/) 0.4.1 (standard types and utilities) | Apache-2.0 | https://github.com/robotraconteur/robotraconteur_companion_python |
| [general-robotics-toolbox](https://pypi.org/project/general-robotics-toolbox/) 0.7.3 | BSD-3-Clause | https://github.com/rpiRobotics/rpi_general_robotics_toolbox_py |
| [GNU Octave](https://octave.org/) 11.3.0, built from the unmodified source release by `scripts/build_octave.sh` (`image/build_octave_i386.sh` lists the configure options) | GPL-3.0-or-later | https://ftpmirror.gnu.org/octave/octave-11.3.0.tar.xz |
| [robotraconteur_octave](https://github.com/johnwason/robotraconteur_octave) (`RobotRaconteurOct.oct` and its `.m` files), built by `scripts/build_lang_modules.sh` with a static Robot Raconteur core | Apache-2.0 | https://github.com/johnwason/robotraconteur_octave |
| [robotraconteur_lua](https://github.com/johnwason/robotraconteur_lua) (`robotraconteur.so`), built by `scripts/build_lang_modules.sh` with a static Robot Raconteur core and [lua-compat-5.3](https://github.com/lunarmodules/lua-compat-5.3) (MIT); `image/patches/` has the one change | Apache-2.0 | https://github.com/johnwason/robotraconteur_lua |
| npm [robotraconteur](https://www.npmjs.com/package/robotraconteur) 0.1.2 and [robotraconteur-node](https://www.npmjs.com/package/robotraconteur-node) 0.1.2, with its dependency `ws` (MIT) | Apache-2.0 | https://github.com/robotraconteur/robotraconteur_typescript, https://github.com/robotraconteur/robotraconteur_typescript_node |
| [robotraconteur_racket](https://github.com/johnwason/robotraconteur_racket) (the `robotraconteur` collection) | Apache-2.0 | https://github.com/johnwason/robotraconteur_racket |
