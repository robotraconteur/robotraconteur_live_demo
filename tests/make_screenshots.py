"""Make the screenshots of the site root menu (jupyterlite/home/screenshots/) from the built site (build/lite).

Each page runs something first so the screenshot shows results: the Reynard tutorial example, the UR5e pick and place
example, and all cells of each notebook. Runs in the podman test container:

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


def demo_page(page, url, example, wait_panel):
    page.goto(url)
    page.wait_for_function("() => document.getElementById('status').dataset.state === 'ready'", timeout=15 * 60000)
    wait_panel(page)
    page.select_option("#file", example)
    page.wait_for_function(f"() => window.app.editor.getModel().uri.path.endsWith('/{example}')")
    page.click("#run")
    page.wait_for_function("() => window.app.running", timeout=10000)
    page.wait_for_function("() => !window.app.running", timeout=10 * 60000)
    assert page.locator("#status").get_attribute("data-state") == "done", page.locator("#output").inner_text()
    page.wait_for_timeout(1500)


def lab_page(page, url, kernel, panel_src, panel_ready, focus):
    page.goto(url)
    page.wait_for_function("""(name) => {
        if (!window.jupyterapp) return false;
        const w = """ + JS_NOTEBOOK + """;
        const k = w && w.sessionContext && w.sessionContext.session && w.sessionContext.session.kernel;
        return !!k && k.status === 'idle' && k.name === name;
    }""", arg=kernel, timeout=15 * 60000, polling=1000)
    expect(page.frame_locator(f"iframe[src*='{panel_src}']").locator("#sandbox-status")).to_have_text(
        panel_ready, timeout=120000)
    page.evaluate("() => { const w = " + JS_NOTEBOOK + "; window.jupyterapp.shell.activateById(w.id); }")
    page.evaluate("() => window.jupyterapp.commands.execute('notebook:run-all-cells')")
    page.wait_for_function("""() => {
        const prompts = [...document.querySelectorAll('.jp-Notebook .jp-CodeCell .jp-InputPrompt')]
            .map(p => p.textContent.trim());
        return prompts.length > 0 && prompts.every(p => /^\\[\\d+\\]:$/.test(p));
    }""", timeout=10 * 60000, polling=1000)
    # Show the cell with a figure
    page.evaluate("""async (text) => {
        const w = """ + JS_NOTEBOOK + """;
        const i = w.content.widgets.findIndex(c => c.model.type === 'code' && c.model.sharedModel.source.includes(text));
        w.content.activeCellIndex = i;
        await w.content.scrollToItem(i, 'start');
    }""", focus)
    page.wait_for_timeout(3000)


def ur5e_panel_ready(page):
    expect(page.frame_locator("#ur5e").locator("#sandbox-status")).to_have_text("Connected", timeout=120000)


def reynard_panel_ready(page):
    expect(page.frame_locator("#reynard").locator("#sandbox-status")).to_have_text("Connected to robot sandbox",
                                                                                   timeout=120000)


SHOTS = {
    "reynard_demo": lambda page, base: demo_page(page, base + "sandbox/index.html", "reynard_tutorial.py",
                                                 reynard_panel_ready),
    "ur5e_demo": lambda page, base: demo_page(page, base + "sandbox/ur5e.html", "ur5e_pick_place.py",
                                              ur5e_panel_ready),
    "reynard_lab": lambda page, base: lab_page(page, base + "lab/index.html?path=reynard_the_robot.ipynb",
                                               "python-rr-v86", "reynard", "Connected to robot sandbox",
                                               "go.Figure"),
    "ur5e_lab": lambda page, base: lab_page(page, base + "lab/index.html?path=ur5e_robot.ipynb",
                                            "python-rr-v86-ur5e", "ur5e/index.html", "Connected", "go.Image"),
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
