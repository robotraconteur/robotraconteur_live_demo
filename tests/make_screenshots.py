"""Make the screenshots of the site root menu (jupyterlite/home/screenshots/) from the built site (build/lite).

Each page is shown in its initial state, as a visitor first sees it: the sandbox ready, the robot panel connected and
nothing run yet. Runs in the podman test container:

    scripts/run_tests.sh tests/make_screenshots.py chromium

ONLY=reynard_demo,ur5e_lab makes a subset. Commit the new images; scripts/build_lite.sh copies them into the site.
"""

import functools
import http.server
import os
import sys
import threading
import time

from playwright.sync_api import expect, sync_playwright

SITE = os.environ.get("SITE_DIR", "/work/build/lite")
OUT = "/work/jupyterlite/home/screenshots"
PORT = 8770
ONLY = [x for x in os.environ.get("ONLY", "").split(",") if x]
VIEWPORT = {"width": 1600, "height": 1000}
SCALE = 0.6  # 960x600 images


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".mjs": "text/javascript",
                      ".wasm": "application/wasm", ".js": "text/javascript", ".glb": "model/gltf-binary"}

    def log_message(self, *a):
        pass


JS_NOTEBOOK = """(() => {
    for (const w of window.jupyterapp.shell.widgets('main')) {
        if (w.sessionContext && w.content && w.content.widgets) return w;
    }
    return null;
})()"""


def demo_page(page, url, wait_panel):
    page.goto(url)
    page.wait_for_function("() => document.getElementById('status').dataset.state === 'ready'", timeout=15 * 60000)
    wait_panel(page)
    page.wait_for_timeout(2000)


def lab_page(page, url, kernel, panel_src, panel_ready):
    page.goto(url)
    page.wait_for_function("""(name) => {
        if (!window.jupyterapp) return false;
        const w = """ + JS_NOTEBOOK + """;
        const k = w && w.sessionContext && w.sessionContext.session && w.sessionContext.session.kernel;
        return !!k && k.status === 'idle' && k.name === name;
    }""", arg=kernel, timeout=15 * 60000, polling=1000)
    expect(page.frame_locator(f"iframe[src*='{panel_src}']").locator("#sandbox-status")).to_have_text(
        panel_ready, timeout=120000)
    page.wait_for_timeout(3000)


def ur5e_panel_ready(page):
    expect(page.frame_locator("#ur5e").locator("#sandbox-status")).to_have_text("Connected", timeout=120000)


def reynard_panel_ready(page):
    expect(page.frame_locator("#reynard").locator("#sandbox-status")).to_have_text("Connected to robot sandbox",
                                                                                   timeout=120000)


SHOTS = {
    "reynard_demo": lambda page, base: demo_page(page, base + "sandbox/index.html", reynard_panel_ready),
    "ur5e_demo": lambda page, base: demo_page(page, base + "sandbox/ur5e.html", ur5e_panel_ready),
    "reynard_lab": lambda page, base: lab_page(page, base + "lab/index.html?path=reynard_the_robot.ipynb",
                                               "python-rr-v86", "reynard", "Connected to robot sandbox"),
    "ur5e_lab": lambda page, base: lab_page(page, base + "lab/index.html?path=ur5e_robot.ipynb",
                                            "python-rr-v86-ur5e", "ur5e/index.html", "Connected"),
}


def main():
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Handler, directory=SITE))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{PORT}/"
    os.makedirs(OUT, exist_ok=True)
    browser_name = sys.argv[1] if len(sys.argv) > 1 else "chromium"
    with sync_playwright() as p:
        browser = getattr(p, browser_name).launch()
        for name, make in SHOTS.items():
            if ONLY and name not in ONLY:
                continue
            t = time.time()
            # A fresh context per page: no saved edits, and only one virtual machine at a time
            ctx = browser.new_context(viewport=VIEWPORT, device_scale_factor=SCALE)
            page = ctx.new_page()
            page.add_init_script("localStorage.setItem('rrdemo:intro-hidden', '1')")  # skip the "About this demo" dialog
            page.on("pageerror", lambda e: print(f"[{name} pageerror] {e}"))
            make(page, base)
            path = f"{OUT}/{name}.jpg"
            page.screenshot(path=path, type="jpeg", quality=80)
            print(f"{name}: {os.path.getsize(path) // 1024} KB in {time.time() - t:.0f} s")
            ctx.close()
        browser.close()
    print("OK")


if __name__ == "__main__":
    main()
