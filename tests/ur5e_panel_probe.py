"""Check the UR5e panel (web/ur5e) on its own, without the emulator: a second page of the same site plays the
sandbox relay on the BroadcastChannel, sends robot states, picks a block and asks for a camera image.
Screenshots go to build/test-output/. Runs in the podman test container:

    scripts/run_tests.sh tests/ur5e_panel_probe.py chromium     (SITE_DIR defaults to build/web)
"""

import base64
import functools
import http.server
import os
import sys
import threading

from playwright.sync_api import sync_playwright

SITE = os.environ.get("SITE_DIR", "/work/build/web")
OUT = "/work/build/test-output"
PORT = 8768


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".mjs": "text/javascript",
                      ".wasm": "application/wasm", ".js": "text/javascript", ".glb": "model/gltf-binary"}

    def log_message(self, *a):
        pass


def main():
    browser_name = sys.argv[1] if len(sys.argv) > 1 else "chromium"
    os.makedirs(OUT, exist_ok=True)
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Handler, directory=SITE))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{PORT}/"
    with sync_playwright() as p:
        # Headless Firefox has no WebGL unless forced (software rendering)
        prefs = {"webgl.force-enabled": True, "webgl.disabled": False} if browser_name == "firefox" else None
        opts = {"firefox_user_prefs": prefs} if prefs else {}
        if os.environ.get("HEADED") == "1":
            opts["headless"] = False  # run under xvfb-run (scripts/run_tests.sh with HEADED=1)
        browser = getattr(p, browser_name).launch(**opts)
        ctx = browser.new_context(viewport={"width": 900, "height": 800})
        panel = ctx.new_page()
        panel.on("console", lambda m: print("panel:", m.text) if m.type in ("error", "warning") else None)
        panel.on("pageerror", lambda e: print("panel error:", e))
        panel.goto(base + "ur5e/index.html")
        panel.wait_for_selector("body[data-ready=true]", timeout=60000)
        relay = ctx.new_page()
        relay.goto(base + "ur5e/cell.json")
        relay.evaluate("""() => {
            window.bc = new BroadcastChannel("rrsandbox-ur5e");
            window.got = [];
            bc.onmessage = (ev) => window.got.push(ev.data);
            bc.postMessage({event: "sandbox_ready", data: true});
        }""")
        q = [0.4, -1.2, 1.4, -1.8, -1.5708, 0.2]
        relay.evaluate("""(q) => bc.postMessage({event: "state", data: {q, mode: "jog", enabled: true, ready: true,
            error: false, tcp: [0.5, -0.2, 0.3], gripper: {closed: false, attached: null}}})""", q)
        panel.wait_for_timeout(1000)
        shown = panel.evaluate("() => window.ur5ePanel.q")
        print("panel joints", [round(v, 3) for v in shown])
        assert max(abs(a - b) for a, b in zip(shown, q)) < 1e-3
        panel.screenshot(path=f"{OUT}/ur5e_panel.png")
        relay.evaluate("""() => bc.postMessage({event: "capture", data: {id: 7, width: 640, height: 480,
            quality: 0.9}})""")
        relay.wait_for_function("() => window.got.some((m) => m.event === 'frame' && m.data.id === 7)",
                                timeout=30000)
        jpeg = relay.evaluate("() => window.got.find((m) => m.event === 'frame').data.jpeg")
        data = base64.b64decode(jpeg)
        open(f"{OUT}/ur5e_camera.jpg", "wb").write(data)
        print("camera jpeg bytes", len(data))
        events = relay.evaluate("() => [...new Set(window.got.map((m) => m.event))]")
        print("panel events", events)
        assert "panel_alive" in events
        browser.close()
    print("OK")


if __name__ == "__main__":
    main()
