# Robot Raconteur + Reynard in the browser with synchronous Python

## Status (2026-12-04): option A prototype works

Option A (v86 with Alpine i386) works end to end. See [../README.md](../README.md) for the architecture, the
measurements and the known issues.

- Synchronous Robot Raconteur Python runs against Reynard in the browser: connect, functions, properties, wire peek,
  events on RR threads, and interrupt. It runs in JupyterLite with a custom kernel extension, a Reynard GUI panel and
  inline matplotlib.
- The automated Playwright tests pass in Chromium, Firefox and WebKit (standalone page), and in Chromium (JupyterLite).
- The snapshot restores in 1–4 s. Simple RR calls take about 40–75 ms, a trivial cell about 0.3–0.5 s, and the full
  tutorial notebook about 40 s.
- Problems found and solved:
  - 9p `cache=loose` with Linux 6.18 cannot exec, so `cache=none` is used.
  - Alpine's OpenBLAS uses SSSE3, which v86 does not emulate, so OpenBLAS is rebuilt for PRESCOTT.
  - The first IPython traceback is slow, so the snapshot is taken after a warm-up.
  - v86's TCP probe needed longer timeouts.
- Gaps: no `input()`, no ipywidgets, no file sync with the JupyterLite file browser, no `%pip`.

## Context
Goal: let novice users run the Reynard the Robot RR tutorial in a browser, using ordinary blocking Python (`c = RRN.ConnectService(url)`, `c.say("hi")`). They install nothing and no per-user server is involved. Today this needs per-user Docker sandboxes on a server, which is bad for security and doesn't scale.

Why Pyodide alone falls short: the Pyodide build is single-threaded. `RobotRaconteurCore/src/RobotRaconteurEmscripten.cpp` maps `io_service::post` to `emscripten_set_timeout`, and `deadline_timer::wait()` throws. A blocking call can't finish while it holds the browser's only thread, so `examples/reynard_the_robot/pyodide/reynard_the_robot_client_pyodide.py` has to use `await`.

**Chosen approach:** run a small 32-bit Linux guest (Alpine on i386) in **v86**. Python + RR run in the guest unmodified, with real threads and blocking calls. The page's JS does all rendering and UI work: the notebook frontend, the Reynard GUI, and display output. Fall back to the other options below if this fails.

## Options considered (record)
| # | Option | Pros | Cons | Status |
|---|---|---|---|---|
| A | **Wasm Linux emulator (v86), with JS doing rendering and UI** | No RR changes, real threads, runs in all browsers, no server | 32-bit only; 10–50× slower CPU; large download; bridge plumbing needed | **Trying first** |
| A2 | Same idea with container2wasm (reuse the Docker image) | Reuses the existing sandbox image; 64-bit via riscv64/aarch64 | Harder to hook JS bridges into; slow x86_64 (Bochs) | Fallback 1 |
| A3 | Same idea with QEMU-wasm (multi-threaded code translation) | 64-bit guests; virtio-serial/9p | Needs COOP/COEP headers; experimental | Fallback 2 |
| A4 | Same idea with WebVM/CheerpX | Fastest emulator (JIT to Wasm); Debian userland | 32-bit; licensing for org use; closed core | Fallback 3 |
| B | Pyodide + JSPI `pyodide.ffi.run_sync`: sync RR stubs in `RobotRaconteurPythonUtil.py` call the existing `stub_async_*`/`Async*` and wrap them with `run_sync`; Reynard runs in-page over `IntraTransport` | Native speed, fast start, clean JupyterLite fit | Needs JSPI (Chromium yes, Firefox/Safari to be checked); JupyterLite kernel must use a JSPI entry point; `time.sleep` needs a patch | Strong alternative |
| C | Pyodide in a worker + SharedArrayBuffer/`Atomics.wait`, a socket worker, and a C++ "pump until reply" loop with a new transport | Works in all browsers including Safari | Needs COOP/COEP; new core transport; much more work | Last resort |
| E | **Emscripten pthreads build of CPython + RR**, following the `johnwason/tesseract_wasm` model: `wasm32-emscripten-pthreads` triplet, `-pthread -fwasm-exceptions`, runs in a Web Worker, COOP/COEP supplied by a service worker on GitHub Pages. Uses CPython's upstream `--enable-wasm-pthreads`, not Pyodide. RR would be built threaded rather than with the single-threaded `RobotRaconteurEmscripten.cpp` shim. | Real threads at near-native speed; blocking calls allowed inside a worker (`Atomics.wait`); tesseract_wasm shows the toolchain and a large Boost/vcpkg stack work | numpy and other packages must be built for this CPython (no Pyodide wheels); browser WebSocket objects must live on a thread that keeps running its event loop (proxy socket ops to the main thread or a dedicated I/O thread); pthread pool must be preallocated (`PTHREAD_POOL_SIZE`), since tesseract_wasm found threads only return to the pool when the main thread yields; JupyterLite kernel integration is custom | Promising medium-term; also suits a combined RR + Tesseract browser stack |
| D | IPython AST transformer that auto-inserts `await` | Needs no special browser features | Breaks inside user `def`s; confusing errors | Not recommended |
| — | Pyodide built with pthreads, or CPython built with Asyncify | — | Not supported or not practical | Rejected |

### Notes on tesseract_wasm (https://github.com/johnwason/tesseract_wasm)
- **What it is:** Tesseract, tesseract_planning and trajopt compiled with Emscripten 6.0.13 into a pthreads build. Bindings are embind (`createTesseract()`), the module runs in a Web Worker, and the viewer is three.js. Live demo: https://johnwason.github.io/tesseract_wasm/
- **How it handles long-running planners:** they run on a C++ thread, and JS polls `startPlanJoint` → `jobDone()` → `takeJobResult()`.
- **Useful for option A:**
  1. Heavy-compute offload: guest Python could call tesseract_wasm in the page over the bridge (`jsbridge.call("plan", ...)`), which matches the "call back to JS for complex work" idea.
  2. Its iframe viewer plus service worker (`sw.js` serving scene/trajectory from the Cache API, with `postMessage` updates) is a template for the Reynard GUI path (a) in phase 1.
- **Useful for option E:** it proves the pthreads, wasm-exceptions, static-vcpkg, COOP/COEP service worker toolchain, and its triplet and patches can be reused.

## Architecture (option A)
```
Browser page
 ├─ JupyterLite frontend ── custom "rr-v86" JS kernel ──┐
 ├─ Reynard GUI (iframe/panel, rendered in JS)          │
 └─ v86 emulator (Alpine i386, restored from snapshot)  │
     ├─ ttyS0: console (debug, optional xterm.js)       │
     ├─ ttyS1: kernel channel (JSON lines) ◄────────────┘
     ├─ NIC (fetch backend, JS TCP stack): page → guest :29201 Reynard GUI
     └─ guest processes: rr_kernel_runner.py (IPython InteractiveShell, threads)
                         reynard-the-robot service (RR on localhost:29200, GUI :29201)
```
v86 facts used (from `v86.d.ts` and the docs):
- **Serial:** `serial_send_bytes(n, Uint8Array)`, `add_listener("serial1-output-byte", ...)`, `uart1: true`.
- **9p:** `create_file` / `read_file`.
- **Snapshots:** `save_state()` / `restore_state()` / `initial_state`, plus `preserve_mac_from_state_image`.
- **Network:** `net_device: {type: "virtio", relay_url: "fetch"}`. JS can reach a TCP listener in the guest; see `examples/tcp_terminal.html` and PR #1233.
- **Alpine image build:** `tools/docker/alpine/` (`build.sh`, `build-state.js`).
- **Limits:** 32-bit only, Pentium 4 + SSE3 level CPU.

## Rules (from the user; apply to every step)
- **File access:** only `/home/wasonj/scratch/rr_jupyter_multithread/` (this folder), `/tmp`, and the session scratchpad. No reading or writing elsewhere, so nothing in `~`, no global npm/pip installs, and no system caches. Clones of external repos (v86, tesseract_wasm if needed) go under this folder.
- **No local network access.**
  - No talking to LAN hosts, and no host-side servers that the host browser connects to.
  - Browser and Playwright tests run *inside* a podman container that serves the site on its own loopback. Don't publish container ports (`-p`).
  - Internet downloads for builds (apk/pip/npm/git) are allowed.
- **All builds in podman** (rootless; not docker, not on the host). Adapt v86's `tools/docker/alpine/build.sh`, which uses docker, to podman. i386 containers run natively on the x86_64 host with `--platform linux/386`.
- **Parallelism `-j2` everywhere** (`cmake --build . -- -j2`, `make -j2`, `MAKEFLAGS=-j2`, `CMAKE_BUILD_PARALLEL_LEVEL=2`, `npm`/`cargo` jobs = 2), to avoid out-of-memory crashes. The existing `sid_i386_build.sh` uses `-j 4`; don't copy that.

## Work location
New directory `/home/wasonj/scratch/rr_jupyter_multithread/rr_v86_jupyterlite/`, a sibling of the RR clone. RR source is used from `../robotraconteur`.
```
rr_v86_jupyterlite/
  image/      Dockerfile (i386/alpine), build.sh, build-state.js (adapted from v86 tools/docker/alpine)
  guest/      rr_kernel_runner.py, OpenRC init scripts, reynard autostart
  web/        standalone.html + bridge.js (phase 1 harness)
  jupyterlite-rr-v86-kernel/   JupyterLite federated kernel extension (phase 2)
  tests/      Playwright end-to-end tests
```

## Steps

### Phase 0: feasibility spikes (stop and report if any fails)
1. **RR on Alpine i386.** In `podman run --rm --platform linux/386 -v /home/wasonj/scratch/rr_jupyter_multithread:/work docker.io/i386/alpine` (build with `-j2`), install the build deps (boost-dev, openssl-dev, swig, cmake, g++, python3-dev, py3-numpy, linux-headers). Then build with `-DBUILD_PYTHON3=ON -DBUILD_GEN=OFF -DBUILD_TESTING=OFF`, with USB/Bluetooth/DBus off if they don't build on musl. Model it on `robotraconteur/tools/build_files/sid_i386_build/sid_i386_build.sh`. Run `pip install reynard-the-robot` and confirm that the service and a sync client run in the container. If musl causes trouble, fall back to a Debian i386 guest; v86 has `tools/docker/debian`.
2. **Boot in v86.** Clone v86 (or use its npm release) and build the Alpine image with our packages. Boot it in Chromium, and time cold boot vs. snapshot restore, `import RobotRaconteur`, and a ConnectService round trip.
3. **Bridges.** Check that ttyS1 JSON lines go both ways, and that the page can fetch `http://<guest>:29201/` through the fetch backend's TCP listener API. Also check how the Reynard GUI talks to its service (HTTP polling or WebSocket), because that decides the GUI path in phase 1.

### Phase 1: standalone page (`web/standalone.html`)
- `bridge.js` loads v86 with `initial_state`, opens a JSON-lines channel on serial1, and exposes `execute(code)` that returns streamed stdout/stderr, display bundles, and errors.
- `guest/rr_kernel_runner.py` reads `/dev/ttyS1` and runs code in `IPython.core.interactiveshell.InteractiveShell`. It captures stdout/stderr and `display_data` mime bundles (using matplotlib's Agg backend to produce PNGs). An `interrupt` message triggers `_thread.interrupt_main()` from a reader thread. Binary data travels as base64. The runner is started by OpenRC before the snapshot is taken.
- **Reynard GUI**, depending on the spike result:
  - (a) Tunnel the GUI's HTTP into guest :29201 through the v86 TCP API. A service worker serves the iframe's `/reynard/*` requests. WebSocket needs a small shim that replaces `WebSocket` in the iframe.
  - (b) If that's too fragile: a guest `reynard_gui_bridge.py` RR client streams state as JSON over serial2, and a lightweight JS/Canvas Reynard view in the page draws it and sends `say`/`teleport` commands back.
- The page has a textarea and run button plus an output area. This proves the whole pipeline before JupyterLite is involved.

### Phase 2: JupyterLite kernel
- A federated extension, modeled on `@jupyterlite/pyodide-kernel`, that subclasses `BaseKernel` from `@jupyterlite/kernel`.
  - It maps `executeRequest` to `bridge.execute` and emits `stream`, `display_data` and `execute_result` messages.
  - It maps interrupt and restart to runner messages or `restore_state`.
  - It supports `completeRequest`/`inspectRequest` through `InteractiveShell.complete`, if time allows.
- Ship the v86 Wasm, BIOS and image/state (`.zst`) as static assets, with lazy fetch and a cache. Show a "booting robot sandbox…" status.
- Add a Reynard GUI panel next to the notebook (Lumino widget), using the phase-1 GUI path.
- Bundle the tutorial notebooks, using the existing synchronous Reynard examples unchanged. Build with `jupyter lite build` and host on a static site.

### Phase 3: polish
- Snapshot right after boot with services already running, aiming for a start under 10 s on cached reload.
- Minimize the image: `virt` kernel, no compilers, strip test files, aiming for ≤ 60 MB compressed.
- Document the browser and memory requirements (`memory_size` 256–512 MB).

## Exit criteria and fallback triggers
- Move to **A2/A3** if: RR or numpy can't run on i386/musl, or the Debian fallback is too large; a snapshot restore plus `ConnectService` takes more than about 30 s; or simple calls take more than about 200 ms.
- Move to **E** if emulation is too slow and threaded native-speed Python is still required. Reuse tesseract_wasm's toolchain and triplet.
- Move to **B** if every emulator option is too slow or heavy for novices and Chromium-only (JSPI) is acceptable.
- Phase 1 and 2 (the bridge, the IPython runner and the GUI path) stay reusable with A2/A3/A4; only the emulator loader changes.

## Verification
- All tests run in a podman "test" container (Playwright + Chromium, from `mcr.microsoft.com/playwright/python`). It serves `build/web` on the container's own `127.0.0.1`. No ports are published to the host and nothing on the LAN is used.
- Phase 0: script the timings and smoke tests (`import RobotRaconteur`; a sync connect/say/teleport/PeekInValue against Reynard in the guest).
- Phase 1/2: a Playwright test in `tests/`, modeled on `robotraconteur/test/emscripten/test_reynard_client_emscripten.py`. It loads the page or the JupyterLite site, runs cells that connect, teleport, read state and call `say`, then checks the cell outputs and the Reynard GUI (position text and message log). It also runs a cell with `time.sleep(2)` plus an RR event callback, to confirm threads work, and checks that interrupt stops a `while True` loop.
- Run Playwright with Chromium and Firefox inside the container. Manual checks in Chrome, Firefox and Safari are left to the user, from the built static site.
