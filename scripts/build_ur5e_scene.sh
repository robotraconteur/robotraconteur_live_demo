#!/bin/sh
# Build the UR5e work cell scene for the browser viewer (podman, native x86_64):
#   build/ur5e_scene/ur5e_scene.glb    tesseract viewer glTF (UR5e, table, camera post, vacuum gripper)
#   build/ur5e_scene/ur5e_cell.urdf    expanded URDF
# and check that the kinematic chain in guest/ur5e/ur5e_robot_info.yml matches the URDF.
# Also fetches the tesseract three.js viewer (three.js r153 vendor files) into build/downloads.
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
DL=$ROOT/build/downloads
OUT=$ROOT/build/ur5e_scene
# Universal_Robots_ROS2_Description (BSD-3-Clause) and the tesseract three.js viewer (Apache-2.0)
UR_DESC_REPO=https://github.com/UniversalRobots/Universal_Robots_ROS2_Description.git
UR_DESC_COMMIT=0eb1a861f7772fceb38510d90fa2f98ec668070c
TVT_REPO=https://github.com/johnwason/tesseract_visualization_threejs.git
TVT_COMMIT=bd6377725048ae52079d034831ad2e44bd2fe8a2
mkdir -p "$DL" "$OUT" "$ROOT/build/pip-cache"

fetch() {  # fetch <repo> <commit> <dir>
    if [ "$(cat "$DL/$3.commit" 2>/dev/null)" != "$2" ]; then
        rm -rf "${DL:?}/$3"
        podman run --rm -v "$DL":/dl --entrypoint sh docker.io/alpine/git:latest -c "
            set -e
            git init -q /dl/$3 && cd /dl/$3
            git remote add origin $1
            git fetch -q --depth 1 origin $2
            git checkout -q FETCH_HEAD
            rm -rf .git"
        echo "$2" > "$DL/$3.commit"
    fi
}
fetch "$UR_DESC_REPO" "$UR_DESC_COMMIT" ur_description
fetch "$TVT_REPO" "$TVT_COMMIT" tesseract_visualization_threejs

podman run --rm -v "$ROOT":/work:ro -v "$OUT":/out -v "$ROOT/build/pip-cache":/pip-cache \
    -e PIP_CACHE_DIR=/pip-cache -e ROS_PACKAGE_PATH=/work/build/downloads \
    -e TESSERACT_RESOURCE_PATH=/work/build/downloads \
    docker.io/library/python:3.12-slim sh -c '
    set -e
    pip install -q --root-user-action=ignore tesseract-robotics==0.35.0 general-robotics-toolbox pyyaml xacro \
        opencv-python-headless aiohttp importlib_resources
    pip install -q --root-user-action=ignore --no-deps tesseract-robotics-viewer==0.35.0
    python3 /work/tools/ur5e_scene/make_scene.py --ur-description /work/build/downloads/ur_description \
        --template /work/tools/ur5e_scene/ur5e_cell.urdf.xacro --cell /work/guest/ur5e/cell.json \
        --robot-info /work/guest/ur5e/ur5e_robot_info.yml --out /out
'
ls -la "$OUT"
