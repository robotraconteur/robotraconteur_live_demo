"""End-to-end test of the demo page (sandbox/index.html in build/lite, reached from the site root menu, or
build/web/index.html), in a headless browser.

Runs the example programs with the Run button and checks the output, the Reynard GUI, plotly plots, input(), events
with Stop, the terminal tab and a virtual machine restart. Runs in the podman test container
(scripts/run_tests.sh tests/test_app.py chromium); the site is served on the container's own loopback interface.

SITE_DIR selects the directory to serve (default build/lite); SUBPATH=name serves it under /name/ like GitHub Pages.
"""

import functools
import http.server
import os
import sys
import tempfile
import threading
import time

from playwright.sync_api import expect, sync_playwright

SITE = os.environ.get("SITE_DIR", "/work/build/lite")
PORT = 8767
BOOT_TIMEOUT_MS = int(os.environ.get("BOOT_TIMEOUT_MS", str(15 * 60 * 1000)))
SUBPATH = os.environ.get("SUBPATH", "").strip("/")
BASE = f"/{SUBPATH}/" if SUBPATH else "/"


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".mjs": "text/javascript",
                      ".wasm": "application/wasm", ".js": "text/javascript"}

    def log_message(self, *a):
        pass


def serve():
    root = SITE
    if SUBPATH:
        root = tempfile.mkdtemp()
        os.symlink(SITE, os.path.join(root, SUBPATH))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Handler, directory=root))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()


def status_state(page):
    return page.locator("#status").get_attribute("data-state")


def run_program(page, timeout=180000, expect_state="done"):
    """Click Run and wait for the program to finish; returns (output text, seconds)"""
    t = time.time()
    page.click("#run")
    page.wait_for_function("() => window.app.running", timeout=10000)
    page.wait_for_function("() => !window.app.running", timeout=timeout)
    took = time.time() - t
    state = status_state(page)
    out = page.locator("#output").inner_text()
    assert state == expect_state, f"status {state}, expected {expect_state}:\n{out}"
    return out, took


def open_file(page, name):
    page.select_option("#file", name)
    page.wait_for_function(f"() => window.app.editor.getModel().uri.path.endsWith('/{name}')")


def main():
    serve()
    browser_name = sys.argv[1] if len(sys.argv) > 1 else "chromium"
    with sync_playwright() as p:
        browser = getattr(p, browser_name).launch()
        page = browser.new_page(viewport={"width": 1700, "height": 1000})
        page.on("console", lambda m: print(f"[console] {m.text}") if m.type == "error" or "rrdemo" in m.text else None)
        page.on("pageerror", lambda e: print(f"[pageerror] {e}"))
        t0 = time.time()
        page.goto(f"http://127.0.0.1:{PORT}{BASE}")
        expect(page).to_have_title("Robot Raconteur Live Demo")
        lite = os.path.isdir(os.path.join(SITE, "sandbox"))
        if lite:
            # The site root is the menu: four pages, each with a screenshot
            cards = page.locator("a.card")
            expect(cards).to_have_count(4)
            hrefs = [cards.nth(i).get_attribute("href") for i in range(4)]
            print("menu:", hrefs)
            assert hrefs == ["sandbox/index.html", "lab/index.html?path=reynard_the_robot.ipynb",
                             "sandbox/ur5e.html", "lab/index.html?path=ur5e_robot.ipynb"], hrefs
            page.wait_for_function("() => [...document.querySelectorAll('a.card img')].every("
                                   "(i) => i.complete && i.naturalWidth > 0)", timeout=30000)
            page.screenshot(path="/work/build/test_menu.png")
            cards.nth(0).click()
            page.wait_for_url("**/sandbox/index.html")
        # The "About this demo" dialog explains the emulation delays; "Don't show this again" is remembered
        intro = page.locator("#intro")
        expect(intro).to_be_visible(timeout=60000)
        expect(intro).to_contain_text("does not represent the real-world performance of Robot Raconteur")
        page.check("#intro-hide")
        page.click("#intro-ok")
        expect(intro).to_be_hidden()
        # Saved by the dialog's "close" event, which the browser fires a moment after the dialog hides
        page.wait_for_function("() => localStorage.getItem('rrdemo:intro-hidden') === '1'", timeout=10000)
        page.wait_for_function("() => document.getElementById('status').dataset.state === 'ready'",
                               timeout=BOOT_TIMEOUT_MS)
        print(f"sandbox ready in {time.time() - t0:.1f} s ({page.locator('#status').inner_text()})")
        assert page.locator(".monaco-editor").count() == 1, "Monaco editor not created"
        assert "reynard_tutorial.py" in page.locator("#file").input_value()
        gui = page.frame_locator("#reynard")
        expect(gui.locator("#sandbox-status")).to_have_text("Connected to robot sandbox", timeout=120000)
        box = gui.locator("#reynard-canvas").bounding_box()
        assert box and round(box["width"]) == 800 and round(box["height"]) == 400, box
        jupyter_visible = page.locator("#jupyter").is_visible()
        print("JupyterLab link visible:", jupyter_visible)
        if lite:
            expect(page.locator("#jupyter")).to_be_visible()
            expect(page.locator("#home")).to_be_visible()
            assert page.locator("#home").evaluate("(a) => a.href") == f"http://127.0.0.1:{PORT}{BASE}index.html"

        # The tutorial
        out, took = run_program(page)
        print(f"tutorial: {took:.1f} s\n{out}")
        assert "Robot position:" in out and "Done!" in out and "✓ Finished" in out, out
        expect(gui.locator("#reynard-output")).to_contain_text("Hello from Python in the browser!", timeout=30000)

        # Each run starts from an empty namespace; errors are shown with the traceback
        page.evaluate("window.app.editor.setValue(\"print('c defined:', 'c' in globals())\\n1/0\\n\")")
        out, took = run_program(page, expect_state="error")
        print(f"reset/error: {took:.1f} s\n{out}")
        assert "c defined: False" in out and "ZeroDivisionError" in out, out
        assert "edited" in page.locator("#file option:checked").inner_text()
        assert page.evaluate("localStorage.getItem('rrdemo:v1:file:reynard_tutorial.py')") is not None
        page.once("dialog", lambda d: d.accept())
        page.click("#revert")
        page.wait_for_function("() => !window.app.editor.getValue().includes('1/0')")
        assert page.evaluate("localStorage.getItem('rrdemo:v1:file:reynard_tutorial.py')") is None

        # Plotly
        open_file(page, "reynard_plot.py")
        out, took = run_program(page)
        print(f"plot: {took:.1f} s\n{out}")
        assert "Recorded" in out, out
        expect(page.locator("#output .js-plotly-plot .main-svg").first).to_be_visible(timeout=60000)

        # input()
        open_file(page, "reynard_input.py")
        page.click("#run")
        inp = page.locator("#output .input-row input")
        expect(inp).to_be_visible(timeout=120000)
        inp.fill("say hi from input")
        inp.press("Enter")
        expect(page.locator("#output")).to_contain_text("OK", timeout=60000)
        expect(gui.locator("#reynard-output")).to_contain_text("hi from input", timeout=30000)
        inp = page.locator("#output .input-row input")
        expect(inp).to_be_visible(timeout=60000)
        inp.press("Enter")
        page.wait_for_function("() => !window.app.running", timeout=60000)
        out = page.locator("#output").inner_text()
        print(f"input:\n{out}")
        assert "Bye!" in out and status_state(page) == "done", out

        # Events from the GUI, then Stop
        open_file(page, "reynard_events.py")
        page.click("#run")
        expect(page.locator("#output")).to_contain_text("Type a message", timeout=120000)
        gui.locator("#reynard-talk-input").fill("Hi from the GUI")
        gui.locator("#reynard-send-submit").click()
        expect(page.locator("#output")).to_contain_text("Reynard received: Hi from the GUI", timeout=60000)
        page.click("#stop")
        page.wait_for_function("() => !window.app.running", timeout=60000)
        out = page.locator("#output").inner_text()
        print(f"events:\n{out}")
        assert "Stopped." in out, out

        # Discovery
        open_file(page, "reynard_find_service.py")
        out, took = run_program(page)
        print(f"find service: {took:.1f} s\n{out}")
        assert "Found 1 service(s)" in out and "Connected! Reynard is at" in out, out
        expect(gui.locator("#reynard-output")).to_contain_text("You found me!", timeout=30000)
        open_file(page, "reynard_subscribe_service.py")
        out, took = run_program(page)
        print(f"subscribe service: {took:.1f} s\n{out}")
        assert "Connected to reynard" in out and "Reynard is at" in out and "Subscription closed" in out, out
        expect(gui.locator("#reynard-output")).to_contain_text("Connected by a subscription!", timeout=30000)

        # Terminal: the last program was copied to the work directory
        page.click("[data-tab=terminal]")
        rows = page.locator("#terminal .xterm-rows")
        expect(rows).to_contain_text("#", timeout=120000)
        page.keyboard.type("ls; echo term-$((6*7))\n")
        expect(rows).to_contain_text("term-42", timeout=60000)
        expect(rows).to_contain_text("reynard_subscribe_service.py", timeout=10000)
        page.click("[data-tab=output]")

        # Restart the virtual machine
        t = time.time()
        page.click("#restart")
        page.wait_for_function("() => document.getElementById('status').dataset.state === 'ready'", timeout=300000)
        print(f"restart: {time.time() - t:.1f} s")
        open_file(page, "reynard_tutorial.py")
        out, took = run_program(page)
        assert "Done!" in out, out
        print(f"tutorial after restart: {took:.1f} s")
        page.click("[data-tab=terminal]")
        expect(rows).to_contain_text("restarted", timeout=120000)

        page.click("[data-tab=output]")
        page.screenshot(path="/work/build/test_app.png")
        browser.close()
    print("PASS")


if __name__ == "__main__":
    main()
