"""End-to-end test of the standalone sandbox page (build/web/standalone.html) in headless Chromium.

Runs inside the podman test container (scripts/run_tests.sh); the static site is served on the container's own
loopback interface. Checks that synchronous Robot Raconteur calls work against Reynard running in the v86 guest,
that the Reynard GUI follows the robot, and that GUI messages arrive as Robot Raconteur events.
"""

import functools
import http.server
import os
import sys
import threading
import time

from playwright.sync_api import expect, sync_playwright

WEB = os.environ.get("WEB_DIR", "/work/build/web")
PORT = 8765
BOOT_TIMEOUT_MS = int(os.environ.get("BOOT_TIMEOUT_MS", str(15 * 60 * 1000)))


def serve():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=WEB)
    handler.log_message = lambda *a: None
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def run_cell(page, code, timeout=120000):
    page.fill("#code", code)
    page.click("#run")
    page.wait_for_function("() => document.getElementById('status').textContent.startsWith('Done')",
                           timeout=timeout)
    return page.locator("#output").inner_text(), page.locator("#status").inner_text()


def main():
    serve()
    browser_name = sys.argv[1] if len(sys.argv) > 1 else "chromium"
    with sync_playwright() as p:
        browser = getattr(p, browser_name).launch()
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        page.on("console", lambda m: print(f"[console] {m.text}") if "rrsandbox" in m.text or m.type == "error" else None)
        t0 = time.time()
        page.goto(f"http://127.0.0.1:{PORT}/standalone.html" + os.environ.get("PAGE_QUERY", ""))
        page.wait_for_function("() => document.getElementById('status').dataset.state === 'ready'",
                               timeout=BOOT_TIMEOUT_MS)
        print(f"sandbox ready in {time.time() - t0:.1f} s")

        gui = page.frame_locator("iframe")
        expect(gui.locator("#sandbox-status")).to_have_text("Connected to robot sandbox", timeout=120000)

        t = time.time()
        out, status = run_cell(page, "from RobotRaconteur.Client import *\nimport time\n"
                               "c = RRN.ConnectService('rr+tcp://localhost:29200?service=reynard')\nprint('connected')")
        print(f"connect: {status} ({time.time() - t:.1f} s)\n{out}")
        assert "connected" in out, out

        t = time.time()
        out, status = run_cell(page, "c.say('Hello from the test')\nc.teleport(0.1, -0.2)\ntime.sleep(0.5)\n"
                               "print(list(c.robot_position))")
        print(f"say/teleport: {status} ({time.time() - t:.1f} s)\n{out}")
        assert "0.1" in out and "-0.2" in out, out
        expect(gui.locator("#reynard-output")).to_contain_text("Hello from the test", timeout=30000)

        # Timing of individual synchronous calls
        out, status = run_cell(page, "t=time.perf_counter()\nfor i in range(20): c.robot_position\n"
                               "print(f'robot_position: {(time.perf_counter()-t)/20*1000:.1f} ms per call')")
        print(out)

        # Events from the GUI arrive on a Robot Raconteur thread while the main thread sleeps
        page.fill("#code", "msgs=[]\nc.new_message += lambda m: msgs.append(m)\n"
                  "t0=time.time()\nwhile not msgs and time.time()-t0 < 60: time.sleep(0.1)\nprint('got', msgs)")
        page.click("#run")
        time.sleep(3)
        gui.locator("#reynard-talk-input").fill("Hi from the GUI")
        gui.locator("#reynard-send-submit").click()
        page.wait_for_function("() => document.getElementById('status').textContent.startsWith('Done')",
                               timeout=120000)
        out = page.locator("#output").inner_text()
        print(f"event: {out}")
        assert "Hi from the GUI" in out, out

        # Interrupt a busy loop
        page.fill("#code", "while True: time.sleep(0.1)")
        page.click("#run")
        time.sleep(3)
        page.click("#interrupt")
        page.wait_for_function("() => document.getElementById('status').textContent.startsWith('Done')",
                               timeout=60000)
        out = page.locator("#output").inner_text()
        assert "KeyboardInterrupt" in out, out
        print("interrupt ok")

        page.screenshot(path="/work/build/test_standalone.png")
        browser.close()
    print("ALL TESTS PASSED")


if __name__ == "__main__":
    main()
