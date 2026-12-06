# Robot Raconteur browser sandbox (v86 + JupyterLite)

This prototype runs ordinary synchronous Robot Raconteur Python and the Reynard the Robot demo entirely in the
browser. No server runs user code, and novices don't need `async`/`await`.

The site root ([jupyterlite/home/](jupyterlite/home/)) is a menu with a screenshot of each of the four pages below
(Reynard or UR5e, demo page or JupyterLab). The front ends share the same virtual machine image:

* **Demo page** (`sandbox/index.html`, [web/index.html](web/index.html)): a code editor ([Monaco](https://microsoft.github.io/monaco-editor/))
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
          rr_lang_runner.py     programs in Octave, Lua, TypeScript, Racket, :9102 (see "Other languages")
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

Everything builds in podman, with `JOBS` parallel jobs (default 10; CI uses 4; OpenBLAS always uses 2). The RR
source is expected at `../robotraconteur`, and the v86 source (for its BIOS files and image tools) at `../ext_v86`.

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

Serve `build/lite` from any static web server. The site root is the menu: `build_lite.sh` writes
[jupyterlite/home/index.html](jupyterlite/home/index.html) there, keeping the config block of JupyterLite's root page
that the JupyterLab app reads. The menu's screenshots in `jupyterlite/home/screenshots/` are committed; remake them
from a built site with `scripts/run_tests.sh tests/make_screenshots.py chromium`. `build/web` on its own works too (demo page without the JupyterLab link). No special
headers (COOP/COEP) are needed.

## Deploy

[.github/workflows/pages.yml](.github/workflows/pages.yml) builds everything on GitHub Actions, runs the browser
tests with the site served from a subpath (as GitHub Pages serves a project site), and publishes `build/lite` to
GitHub Pages. In the repository settings, set Pages → Source to "GitHub Actions". Pushes to other branches run the same build and tests
without publishing. The UR5e page tests (`tests/test_ur5e.py`, `tests/test_ur5e_languages.py`) are not run in CI,
because their robot motion checks depend on the speed of the host; run them locally before merging. The Robot Raconteur and v86 source
commits are pinned in the workflow; the Robot Raconteur wheel and OpenBLAS are cached between runs.

JupyterLite keeps each visitor's copy of a notebook in browser storage, and that copy takes priority over the
notebook shipped with the site. Visitors who opened an older version of the tutorial keep seeing it until they clear
the site's data, so ship major tutorial changes under a new file name.

## Tests

The tests run in a podman Playwright container that serves the site on the container's own loopback:

```sh
scripts/run_tests.sh tests/test_app.py chromium          # site root menu, then the Reynard demo page
scripts/run_tests.sh tests/test_standalone.py chromium
scripts/run_tests.sh tests/test_lite.py chromium
scripts/run_tests.sh tests/test_ur5e.py chromium         # UR5e page (ONLY=camera,gripper runs a subset)
HEADED=1 scripts/run_tests.sh tests/test_ur5e.py firefox  # Firefox needs a (virtual) display for WebGL
scripts/run_ur5e_native_test.sh                          # UR5e simulation without the emulator (fast)
SITE_DIR=/work/build/web scripts/run_tests.sh tests/ur5e_panel_probe.py chromium   # 3D panel alone
SUBPATH=demo scripts/run_tests.sh tests/test_lite.py chromium   # site served under /demo/
```

## Status

The automated tests pass in **Chromium, Firefox and WebKit**: the demo page (all examples, plotly, `input()`,
events and Stop, terminal, restart), the standalone page, and JupyterLite (tutorial notebook, plotly and matplotlib figures, Reynard panel events, file sync, `input()`, terminal, kernel
restart). The UR5e page tests pass in Chromium and Firefox.

Download: v86 2 MB, one snapshot ~50–60 MB per page, guest files fetched lazily (110 MB in total, most never loaded).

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

### Desktop simulator assets

The same panel and scene run in the Robot Raconteur mini training simulator
([examples/mini_training_sim](https://github.com/robotraconteur/robotraconteur/tree/master/examples/mini_training_sim)
in the Robot Raconteur repository), a desktop version of this work cell in a Qt WebEngine window. Its compiled files
ship as the PyPI package `robotraconteur-mini-training-sim-assets`, built here so the Robot Raconteur repository holds
no binaries:

```sh
scripts/build_assets_wheel.sh   # wheel and sdist (builds the scene first if needed)  -> build/assets_wheel/dist
```

The package sources are in [packaging/assets_wheel/](packaging/assets_wheel/); the script adds the panel from
`web/ur5e/`, `guest/ur5e/cell.json`, the scene and the three.js modules the panel loads. The panel reaches the
simulation through [web/ur5e/transport.js](web/ur5e/transport.js): QWebChannel in the desktop window, the
BroadcastChannel here. The [assets_wheel.yml](.github/workflows/assets_wheel.yml) workflow builds the package when
these files change, and publishes it to PyPI (trusted publishing, `pypi` environment) for a tag `assets-v<version>`
that matches `__version__` in `packaging/assets_wheel/robotraconteur_mini_training_sim_assets/__init__.py`.

## Other languages

The Reynard and UR5e demo pages also have examples in **Octave**, **Lua**, **TypeScript** (Node.js) and **Racket**.
The language menu next to the example menu picks the language; it only appears when the page has examples in more than
one language. On the Reynard page each language has the tutorial, events and input examples; on the UR5e page, the
tutorial, jog, joint trajectories, streaming position commands, the vacuum gripper and the camera (the image is analyzed
but not shown: only Python displays images in the output). The UR5e gripper examples use joint angles computed with
inverse kinematics in Python, because only Python has general_robotics_toolbox here.

| Language | Robot Raconteur client | Runs as |
|---|---|---|
| Octave | [robotraconteur_octave](https://github.com/johnwason/robotraconteur_octave): native `.oct` module, MATLAB toolbox API | `octave-cli`, pre-started |
| Lua | [robotraconteur_lua](https://github.com/johnwason/robotraconteur_lua): SWIG module for Lua 5.4 | `lua5.4 file.lua` |
| TypeScript | npm [robotraconteur](https://github.com/robotraconteur/robotraconteur_typescript) + [robotraconteur-node](https://github.com/robotraconteur/robotraconteur_typescript_node) (`rr+tcp`) | `node file.mts` (Node strips the types) |
| Racket | [robotraconteur_racket](https://github.com/johnwason/robotraconteur_racket): pure Racket client | `racket file.rkt` |

```
demo page (app.js) ── LangClient, JSON lines over guest TCP :9102 ──► guest/rr_lang_runner.py
   Run: put_file to /root/work (kernel), then {"type":"run","lang","path"}      one process per Run, on a pty
   Input line: {"type":"stdin"}   Stop: {"type":"interrupt"}                   SIGINT, then SIGTERM/SIGKILL
```

* [guest/rr_lang_runner.py](guest/rr_lang_runner.py) starts a new interpreter process for every Run, in `/root/work`,
  with stdout on a pseudo terminal (so output arrives line by line) and stderr on a pipe. Its messages (`stream`,
  `error`, `execute_reply`) have the same shape as the Python kernel's, so the page shows them the same way. Stop
  sends SIGINT to the process group, then SIGTERM and SIGKILL. A non-zero exit code is reported as an error.
* **Pre-started processes.** Octave, Node.js and Racket take seconds to load their runtime and the Robot Raconteur
  module, so the runner keeps the *next* process of each already started, waiting for one line: the program to run
  (Octave: `run('/root/work/octave/x.m'); exit`; Node and Racket: the file path, read by
  [image/node_prestart.mjs](image/node_prestart.mjs) or a `racket -e` snippet). When it is used, a new one starts in
  the background, and the snapshot contains a ready one of each. Every run still gets a fresh process. If Run comes
  before the replacement is ready, the page shows "Waiting for … to start". Lua starts fast and is not pre-started.
* **Runtimes in squashfs.** The root filesystem is v86's 9p with `cache=none` (see Known issues), so every process
  start re-read its executable and libraries through 9p: about 8 MB/s and ~7 ms per small file, and Octave took 18 s
  to start every time. [image/pack_lang_images.sh](image/pack_lang_images.sh) packs `/opt/octave`, the Node.js
  binary with its packages, and the Racket installation into uncompressed squashfs images, which
  [guest/init.d/rr-langfs](guest/init.d/rr-langfs) loop-mounts at boot. Their reads go through the page cache, which
  keeps them (and is saved in the snapshot), so later starts read from memory (Octave: 18 s → 6 s). The images are not
  compressed because the 9p files are already zstd compressed for download.
* **Input.** Programs in other languages cannot tell the page that they are waiting for input, so an Input line is
  shown under the output while one runs. Enter sends the line; Ctrl+D ends the input.
* **Octave** is built from source by [scripts/build_octave.sh](scripts/build_octave.sh): command line only, no GUI,
  graphics or optional libraries, ~70 MB installed. Alpine's `octave` package pulls in Qt, mesa and LLVM (~650 MB),
  and `octave-cli` alone links 81 libraries (~340 MB) that the browser would have to download. It uses the same
  PRESCOTT OpenBLAS as numpy. Events need `RobotRaconteur.ProcessRequests()` (Octave is single threaded), so the
  events example calls it in a loop.
* **Lua** needs [image/patches/robotraconteur_lua-musl-null-function.patch](image/patches/): musl defines `NULL` as
  `nullptr` in C++, which `boost::function` does not accept.
* **TypeScript.** The npm packages are pinned in [scripts/build_lang_modules.sh](scripts/build_lang_modules.sh) and
  installed in `/opt/rrsandbox/node`, linked from `/root/node_modules`: ES module imports ignore `NODE_PATH`, so
  programs under `/root` find them through the parent folders. The editor highlights TypeScript but does not type
  check it (the TypeScript worker is not bundled).
* **Racket.** Alpine's `racket` (Chez Scheme backend); the collection is linked and compiled with
  `raco setup --no-docs` when the image is built.

**Measured** with `tests/test_languages.py` (headless, in the test container; Chromium / Firefox). The tutorial's
first run uses the pre-started process from the snapshot; a second run right after it waits for the replacement to
start. Times include copying the file and connecting to Reynard.

| Language | Tutorial, 1st run | 2nd run right after | Events example | Input example |
|---|---|---|---|---|
| Octave | 18 / 9 s | 24 / 17 s | 20 / 17 s | 16 / 16 s |
| Lua | 11 / 11 s | 10 / 10 s | 4 / 4 s | 4 / 4 s |
| TypeScript | 27 / 14 s | 48 / 20 s | 38 / 22 s | 28 / 22 s |
| Racket | 35 / 14 s | 55 / 27 s | 27 / 17 s | 27 / 18 s |

The three pre-started processes use about 150 MB of the guest's 512 MB (MemAvailable stays ~230 MB). With the
runtime page cache, the Reynard snapshot is 117 MB compressed (99 MB before the other languages); the UR5e snapshot,
which stops the language runner, is 91 MB.

Build (also in `build_all.sh`); the sources are expected next to this repository (`../robotraconteur_octave`,
`../robotraconteur_lua`, `../robotraconteur_racket`, or `RR_OCTAVE_SRC`, `RR_LUA_SRC`, `RR_RACKET_SRC`):

```sh
scripts/build_octave.sh                                 # small Octave for Alpine i386     -> build/octave
LANGS="octave lua typescript racket" scripts/build_lang_modules.sh   # RR clients           -> build/lang_modules
scripts/run_lang_native_test.sh [lang ...]               # the examples in an i386 container against Reynard (fast)
scripts/run_tests.sh tests/test_languages.py chromium   # in the browser (ONLY=lua,octave runs a subset)
scripts/run_tests.sh tests/test_ur5e_languages.py chromium   # the UR5e page
```

[image/install_lang_runtimes.sh](image/install_lang_runtimes.sh) installs the build outputs, both in the guest image
and in the native test.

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
