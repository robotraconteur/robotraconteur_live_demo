# Robot Raconteur browser sandbox (v86 + JupyterLite)

This prototype runs ordinary synchronous Robot Raconteur Python and the Reynard the Robot demo entirely in the
browser. No server runs user code, and novices don't need `async`/`await`.

The site has two front ends that share the same virtual machine image:

* **Demo page** (site root, [web/index.html](web/index.html)): a code editor ([Monaco](https://microsoft.github.io/monaco-editor/))
  with example programs whose explanations are ordinary Python comments, a Run button that runs the whole file, an
  output area (text, Plotly figures, images, `input()`), a Terminal tab and the Reynard panel. Meant for newcomers.
* **JupyterLab** (`lab/index.html?path=reynard_the_robot.ipynb`, linked from the demo page): the tutorial notebook in
  JupyterLite, with a JupyterLab terminal and file browser.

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
