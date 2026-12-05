# Robot Raconteur browser sandbox (v86 + JupyterLite)

This prototype runs ordinary synchronous Robot Raconteur Python and the Reynard the Robot demo entirely in the
browser. No server runs user code, and novices don't need `async`/`await`.

The site has two front ends that share the same virtual machine image:

* **Demo page** (site root, [web/index.html](web/index.html)): a code editor ([Monaco](https://microsoft.github.io/monaco-editor/))
  with example programs whose explanations are ordinary Python comments, a Run button that runs the whole file, an
  output area (text, Plotly figures, images, `input()`), a Terminal tab and the Reynard panel. Meant for newcomers.
* **JupyterLab** (`lab/index.html?path=reynard_the_robot.ipynb`, linked from the demo page): the tutorial notebook in
  JupyterLite, with a JupyterLab terminal and file browser.
* **UR5e page** (`sandbox/ur5e.html`, [web/ur5e.html](web/ur5e.html), linked from the demo page): the same editor with
  a simulated UR5e robot, vacuum gripper and overhead camera that use the Robot Raconteur **standard types**, shown in
  a three.js 3D view. Its notebook is `lab/index.html?path=ur5e_robot.ipynb`. See [UR5e page](#ur5e-page).

Python, Robot Raconteur and Reynard run in a small 32-bit Alpine Linux virtual machine, emulated by
[v86](https://github.com/copy/v86) in WebAssembly. Inside the guest, threads work normally, so the regular RR Python
library and the unmodified `reynard-the-robot` package run as-is. The page's JavaScript draws the notebook and the
Reynard GUI.

This is option A of [docs/PLAN.md](docs/PLAN.md), which also lists the alternatives that were considered.

## Architecture

```
Browser page (static files only)
 ├─ demo page (web/app) or JupyterLite + rr-v86-kernel extension ─┐  JSON lines over guest TCP :9100
 ├─ Reynard GUI panel (iframe, paper.js) ◄─┐       │
 │       BroadcastChannel "rrsandbox-reynard"      │
 └─ v86 emulator (restored from a snapshot)        │
     ├─ virtio-net + v86 "fetch" adapter: JS TCP stack ── emulator.network_adapter.connect(port)
     └─ Alpine i386 guest (9p root filesystem, files fetched lazily)
          rr_kernel_runner.py   IPython InteractiveShell, :9100
          reynard_sandbox.py    Reynard sim + RR service rr+tcp://localhost:29200, GUI relay :29210
          rr_terminal_server.py shells on pseudo terminals for JupyterLab terminals, :9101
```

* [guest/rr_kernel_runner.py](guest/rr_kernel_runner.py): a minimal Jupyter-like kernel. It handles execute,
  complete, inspect, interrupt (SIGINT), `input()` and file sync, and sends back rich display data such as inline
  matplotlib.
* [guest/rr_terminal_server.py](guest/rr_terminal_server.py): one bash shell on a pseudo terminal per connection, for
  the JupyterLab Terminal (launcher, File → New → Terminal). It runs as root inside the user's own virtual machine
  and starts in `/root/work`. The extension provides JupyterLab's terminal service
  ([src/terminal.ts](jupyterlite/rr-v86-kernel/src/terminal.ts)) in place of the server-based one.
* [guest/reynard_sandbox.py](guest/reynard_sandbox.py): runs the unmodified Reynard simulation and RR service. The GUI
  socket.io events are relayed as JSON lines.
* [web/rrsandbox/bridge.js](web/rrsandbox/bridge.js): loads v86 and restores the snapshot. It also provides the kernel
  and Reynard clients over the v86 virtual TCP stack.
* [web/reynard/](web/reynard/): the Reynard GUI, adapted from the package's `web_static/app.js`.
* [jupyterlite/rr-v86-kernel](jupyterlite/rr-v86-kernel): the JupyterLite kernel extension. It provides the
  "Python (Robot Raconteur sandbox)" kernel, opens the Reynard panel, and wires up interrupt.
* [web/index.html](web/index.html), [web/app/](web/app/): the demo page. Each Run disconnects the previous run's Robot
  Raconteur clients and subscriptions and empties the Python namespace (imported modules stay loaded), so every run
  starts fresh but quickly. The current file is also copied to `/root/work` for the terminal. Edits are saved in the
  browser's `localStorage`; Revert restores the shipped example. Tracebacks use IPython's Plain mode, because the
  verbose ones take seconds to build on the emulated CPU.
* [web/examples/](web/examples/): the example programs and their list (`examples.json`).
* [web/app/vendor/](web/app/vendor/): pinned npm versions of Monaco, xterm.js and plotly.js, bundled with esbuild by
  [scripts/build_app_vendor.sh](scripts/build_app_vendor.sh) (called by `assemble_web.sh`).
* [web/standalone.html](web/standalone.html): a minimal page without an editor, for debugging.

## Build

Everything builds in podman with `-j2`. The RR source is expected at `../robotraconteur`, and the v86 source (for its
BIOS files and image tools) at `../ext_v86`.

```sh
scripts/build_rr_wheel.sh   # RR Python wheel for Alpine i386 (cp314, musl)    -> build/wheels
scripts/build_openblas.sh   # OpenBLAS for the v86 CPU (SSE3 only)             -> build/openblas
scripts/assemble_web.sh     # v86 runtime, BIOS, paper.js, Reynard artwork,
                            # demo page and its bundled libraries             -> build/web
scripts/build_image.sh      # guest rootfs (image/Containerfile) -> v86 9p     -> build/web/images
scripts/build_state.sh      # boot under node, warm up, save snapshot          -> build/web/images/rrsandbox-state.bin.zst
scripts/assemble_web.sh     # (again, to pick up web changes)
scripts/build_lite.sh       # kernel extension + JupyterLite site              -> build/lite (sandbox assets in build/lite/sandbox)
```

The UR5e page needs two more steps (also in `build_all.sh`):

```sh
scripts/build_ur5e_scene.sh            # UR5e cell glTF scene (tesseract, native x86_64)  -> build/ur5e_scene
PROFILE=ur5e scripts/build_state.sh    # UR5e snapshot                                     -> build/web/images/rrsandbox-ur5e-state.bin.zst
```

`scripts/build_all.sh` runs all of these steps in order. The wheel and OpenBLAS steps are skipped if their outputs already exist.

Serve `build/lite` from any static web server. The site root is the demo page: `build_lite.sh` serves
`sandbox/index.html` there with a `<base href="./sandbox/">`, and keeps the config block of JupyterLite's root page
that the JupyterLab app reads. `build/web` on its own works too (demo page without the JupyterLab link). No special
headers (COOP/COEP) are needed.

## Deploy

[.github/workflows/pages.yml](.github/workflows/pages.yml) builds everything on GitHub Actions, runs the browser
test with the site served from a subpath (as GitHub Pages serves a project site), and publishes `build/lite` to
GitHub Pages. In the repository settings, set Pages → Source to "GitHub Actions". The Robot Raconteur and v86 source
commits are pinned in the workflow; the Robot Raconteur wheel and OpenBLAS are cached between runs.

JupyterLite keeps each visitor's copy of a notebook in browser storage, and that copy takes priority over the
notebook shipped with the site. Visitors who opened an older version of the tutorial keep seeing it until they clear
the site's data, so ship major tutorial changes under a new file name.

## Tests

The tests run in a podman Playwright container that serves the site on the container's own loopback:

```sh
scripts/run_tests.sh tests/test_app.py chromium          # demo page at the root of build/lite
scripts/run_tests.sh tests/test_standalone.py chromium
scripts/run_tests.sh tests/test_lite.py chromium
scripts/run_tests.sh tests/test_ur5e.py chromium         # UR5e page (ONLY=camera,gripper runs a subset)
HEADED=1 scripts/run_tests.sh tests/test_ur5e.py firefox  # Firefox needs a (virtual) display for WebGL
scripts/run_ur5e_native_test.sh                          # UR5e simulation without the emulator (fast)
SITE_DIR=/work/build/web scripts/run_tests.sh tests/ur5e_panel_probe.py chromium   # 3D panel alone
SUBPATH=demo scripts/run_tests.sh tests/test_lite.py chromium   # site served under /demo/
```

## Status and measurements

The automated tests pass in **Chromium, Firefox and WebKit**: the demo page (all examples, plotly, `input()`,
events and Stop, terminal, restart), the standalone page, and JupyterLite (tutorial notebook, plotly and matplotlib figures, Reynard panel events, file sync, `input()`, terminal, kernel
restart). All numbers below come from a local static server.

| | Chromium | Firefox | WebKit |
|---|---|---|---|
| Snapshot restore to kernel ready (standalone) | 1.3 s | 2.1 s | 3.7 s |
| `RRN.ConnectService` to Reynard | 1.6–1.9 s | 1.0 s | 1.3 s |
| Simple property read (`c.robot_position`) | 60–76 ms | 46 ms | 39 ms |
| JupyterLite page load to idle kernel | 4.1 s | 5.6 s | 8.2 s |
| Tutorial notebook, all cells (includes one matplotlib figure) | 50 s | 52 s | 53 s |
| Plotly figure (drawn by plotly.js in the page) | 0.4–0.6 s | 0.5 s | 0.6 s |
| Same figure with matplotlib (drawn in the guest) | 22 s | 37 s | 34 s |
| Kernel restart (restores the snapshot) | 2.0 s | 3.1 s | 4.4 s |
| Demo page: load to ready | 1.4 s | 1.8 s | 3.6 s |
| Demo page: run the tutorial example (includes 3.5 s of `sleep`) | 6–10 s | 6 s | 8 s |
| Demo page: Run of a short program that raises an error | 0.9 s | | |
| Demo page: Restart | 1.5 s | 1.7 s | 3.1 s |

Further numbers, measured in Chromium:

| | |
|---|---|
| Kernel channel round trip (ping) | 10–40 ms |
| Trivial cell (`1`) | 0.3–0.7 s (IPython overhead: emulated CPython runs ~50–100× slower than native) |
| Interrupt a `time.sleep` loop / a busy loop | ~6 s / ~1.6 s (KeyboardInterrupt traceback formatting) |
| Cold boot without the snapshot | ~6 min |
| Download | v86 2 MB, snapshot ~50 MB, guest files fetched lazily (110 MB in total, most never loaded) |

## UR5e page

The UR5e page shows the Robot Raconteur standard robotics types with a work cell modeled on
[robotraconteur_training_sim](https://github.com/robotraconteur-contrib/robotraconteur_training_sim), but without
Gazebo. It uses the same guest image as the Reynard page, restored from its own snapshot, in which
[guest/ur5e_sandbox.py](guest/ur5e_sandbox.py) runs instead of Reynard. The ports, node names and service names match
the training sim, so its example clients work with small changes:

| Device | URL | Type |
|---|---|---|
| UR5e robot | `rr+tcp://localhost:52511?service=robot` | `com.robotraconteur.robotics.robot.Robot` |
| Vacuum gripper | `rr+tcp://localhost:52521?service=gripper` | `com.robotraconteur.robotics.tool.Tool` |
| Overhead camera | `rr+tcp://localhost:59823?service=camera` | `com.robotraconteur.imaging.Camera` |

```
ur5e.html (demo page: web/app/app.js with <body data-relay="ur5e" ...>)
 ├─ UR5e panel iframe (web/ur5e/): three.js view, blocks, jog/teach controls, camera rendering
 │      BroadcastChannel "rrsandbox-ur5e"  ◄──►  startUr5eBroadcastRelay() in bridge.js
 └─ v86 guest, snapshot rrsandbox-ur5e-state.bin.zst
     ur5e_sandbox.py (one process, three Robot Raconteur nodes sharing the simulated world)
        robot   :52511  SimUR5e, a robotraconteur_abstract_robot AbstractRobot subclass
        gripper :52521  vacuum gripper: close() picks the block touching the suction cup
        camera  :59823  capture_frame / capture_frame_compressed / streaming pipes
        relay   :29220  JSON lines: robot state and blocks to the page, camera requests, jog/gripper buttons
```

* **Robot driver.** `SimUR5e` implements the abstract robot's feedback and command hooks; the base class provides
  jog, trajectory and position-command modes, the state wires and the trajectory generator. The joints move toward the
  command at up to the joint velocity limits. The driver loop runs at 20 Hz (`UR5E_UPDATE_PERIOD`), slower than a real
  driver, because of the emulated CPU. The robot info is [guest/ur5e/ur5e_robot_info.yml](guest/ur5e/ur5e_robot_info.yml);
  its kinematic chain is checked against the UR5e URDF by `build_ur5e_scene.sh`.
* **Camera.** The browser renders the camera images. The guest's camera service asks the page for a frame over the
  relay; the panel renders the scene from the camera's frame with a second WebGL renderer and returns a JPEG.
  `capture_frame()` decodes it with Pillow (encoding `rgb888`; `ImageUtil.image_to_array` returns it in OpenCV's BGR
  order). The intrinsics come from the field of view in [guest/ur5e/cell.json](guest/ur5e/cell.json), which also
  holds the camera pose, the gripper TCP and the blocks. The 3D panel must be open to capture images.
* **3D view.** [web/ur5e/tesseract_viewer.js](web/ur5e/tesseract_viewer.js) is derived from the
  [tesseract three.js viewer](https://github.com/johnwason/tesseract_visualization_threejs). The scene is a glTF made
  by `tesseract_robotics_viewer` from the UR5e URDF of
  [Universal_Robots_ROS2_Description](https://github.com/UniversalRobots/Universal_Robots_ROS2_Description) plus the
  table, camera post and gripper in [tools/ur5e_scene/](tools/ur5e_scene/). The page sets the joint angles directly
  and interpolates between the state messages (about 15 per second).
* **Jog/teach panel.** Holding a jog button switches the robot from halt to jog mode and calls the driver's
  `jog_joint`. The panel also turns the gripper on and off, halts, enables/disables, and resets the scene.
* **JupyterLab.** The "Python (Robot Raconteur UR5e sandbox)" kernel uses the UR5e snapshot and opens the UR5e panel.
  Each profile has its own virtual machine, so opening both notebooks in one JupyterLab tab runs two machines.

Measurements for the UR5e page (headless Chromium, and Firefox on a virtual X display, in the podman test container, `tests/test_ur5e.py` and
`tests/test_lite.py`; each example's time includes its own robot motion):

| | Chromium | Firefox |
|---|---|---|
| Demo page: load to ready (UR5e snapshot, 61 MB compressed) | 3–4 s | 3–5 s |
| Tutorial example (connect, robot info, state, a short jog) | 18 s | 15–16 s |
| Camera example (`capture_frame` 640x480 + compressed capture + display) | 11–12 s | 8 s |
| Camera streaming example (`start_streaming`, 3 frames received) | 17–18 s | 18 s |
| Pick and place with the camera (two picks, two captures) | 50 s | 113 s |
| Restart (restores the snapshot) | 3.2 s | 2.0 s |
| JupyterLite: UR5e notebook page load to idle kernel / all cells | 6.4 s / 50 s | |

## Known issues and notes

* **CPU features.** v86 emulates a Pentium 4 class CPU (SSE3, no SSSE3/SSE4/AVX). Alpine's i386 OpenBLAS contains
  SSSE3 (`palignr`) in generic routines, so any `numpy.linalg` call or matplotlib drawing killed Python with SIGILL.
  `scripts/build_openblas.sh` builds OpenBLAS for `TARGET=PRESCOTT` and the image replaces Alpine's copy. Other
  libraries that contain newer instructions (OpenSSL, libwebp, libjpeg-turbo, liblzma, blake2) choose their code
  paths at runtime from CPUID. When adding native packages, check `dmesg` for `trap invalid opcode`.
* **Plotting.** Prefer [Plotly](https://plotly.com/python/): Python only builds the figure description, which is sent
  as `application/vnd.plotly.v1+json` (`PLOTLY_RENDERER=plotly_mimetype` in the guest), and the jupyterlab-plotly
  renderer draws it with plotly.js in the page, about 40–70× faster than matplotlib here. Matplotlib still works but
  rasterizes on the emulated CPU. Plotly's renderer requires `nbformat`, which the image installs with Alpine's
  `jsonschema` and `rpds-py` packages. The plotly version in the guest (`image/Containerfile`) and in the site build
  (`jupyterlite/Containerfile.build`) must match.
* If the guest Python process crashes, `supervise-daemon` restarts it. The JupyterLite kernel reports `KernelDied`
  and reconnects.
* The first traceback of a session takes ~20 s on the emulated CPU (IPython imports pygments and stack_data), so the
  snapshot is taken after warming up tracebacks, interrupts and a matplotlib figure.

* Linux 6.18 cannot `exec` from v86's 9p with `cache=loose` (`switch_root: can't execute '/sbin/init': Permission
  denied`), so the root filesystem is mounted with `cache=none`.
* v86's JS TCP stack only keeps one segment in flight. It works fine for this message size.
* `input()` and `getpass.getpass()` work through the notebook's stdin prompt. ipywidgets (comms) and `%pip install`
  are not supported yet.
* **Files.** The notebook's folder in the JupyterLite file browser is synced with the guest's working directory
  (`/root/work`). Before each cell, new or changed browser files are copied into the guest. After each cell, files the
  guest created or changed are copied back to the file browser. Notebooks are not copied. Limits: 500 files, 20 MB
  per file. See [src/filesync.ts](jupyterlite/rr-v86-kernel/src/filesync.ts).
* **Terminal.** The virtual machine has no internet access (the v86 "fetch" adapter only relays plain HTTP through the
  browser), so `pip install` and `apk add` don't work. Files created in the terminal reach the file browser after the
  next notebook cell runs (file sync runs around cells). A kernel restart restores the snapshot, and open terminals
  reconnect to a new shell. A new `python3` process in the terminal does not share the warmed-up kernel, so its first
  imports can take tens of seconds.
* One virtual machine is shared by all notebooks and terminals on the page. A kernel restart restores the snapshot, which also
  resets Reynard.

## License

Apache License 2.0, see [LICENSE](LICENSE). The site and the virtual machine image include third-party software
under other licenses, listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
