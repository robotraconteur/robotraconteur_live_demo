"""End-to-end test of the UR5e page (ur5e.html in build/lite/sandbox, or build/web), in a headless browser.

Runs every UR5e example with the Run button and checks the output, the 3D panel (joint angles, blocks, camera
images rendered by WebGL), the jog buttons, the gripper button and a virtual machine restart. Runs in the podman
test container (scripts/run_tests.sh tests/test_ur5e.py chromium); the site is served on the container's loopback.

SITE_DIR selects the directory to serve (default build/lite); SUBPATH=name serves it under /name/ like GitHub Pages.
Screenshots: build/test-output/test_ur5e_*.png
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
PORT = 8769
BOOT_TIMEOUT_MS = int(os.environ.get("BOOT_TIMEOUT_MS", str(15 * 60 * 1000)))
SUBPATH = os.environ.get("SUBPATH", "").strip("/")
BASE = f"/{SUBPATH}/" if SUBPATH else "/"
OUT = "/work/build/test-output"
ONLY = [x for x in os.environ.get("ONLY", "").split(",") if x]


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".mjs": "text/javascript",
                      ".wasm": "application/wasm", ".js": "text/javascript", ".glb": "model/gltf-binary"}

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


def run_program(page, timeout=300000, expect_state="done"):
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


def panel_q(frame):
    return frame.evaluate("() => window.ur5ePanel.q")


def block_position(frame, name):
    return frame.evaluate(f"""() => {{
        const m = window.ur5ePanel.blocks.get('{name}');
        const p = new m.position.constructor();
        m.getWorldPosition(p);
        // world (three, Y up) -> cell frame (Z up)
        return [p.x, -p.z, p.y];
    }}""")


def wants(name):
    return not ONLY or name in ONLY


def main():
    serve()
    os.makedirs(OUT, exist_ok=True)
    browser_name = sys.argv[1] if len(sys.argv) > 1 else "chromium"
    site_page = "sandbox/ur5e.html" if os.path.isdir(os.path.join(SITE, "sandbox")) else "ur5e.html"
    with sync_playwright() as p:
        # Headless Firefox has no WebGL unless forced (software rendering)
        prefs = {"webgl.force-enabled": True, "webgl.disabled": False} if browser_name == "firefox" else None
        opts = {"firefox_user_prefs": prefs} if prefs else {}
        if os.environ.get("HEADED") == "1":
            opts["headless"] = False  # run under xvfb-run (scripts/run_tests.sh with HEADED=1)
        browser = getattr(p, browser_name).launch(**opts)
        page = browser.new_page(viewport={"width": 1700, "height": 1000})
        page.add_init_script("localStorage.setItem('rrdemo:intro-hidden', '1')")  # skip the "About this demo" dialog
        page.on("console", lambda m: print(f"[console] {m.text}") if m.type == "error" or "rrdemo" in m.text else None)
        page.on("pageerror", lambda e: print(f"[pageerror] {e}"))
        t0 = time.time()
        page.goto(f"http://127.0.0.1:{PORT}{BASE}{site_page}")
        expect(page).to_have_title("Robot Raconteur Live Demo: UR5e")
        page.wait_for_function("() => document.getElementById('status').dataset.state === 'ready'",
                               timeout=BOOT_TIMEOUT_MS)
        print(f"sandbox ready in {time.time() - t0:.1f} s ({page.locator('#status').inner_text()})")
        assert "ur5e_tutorial.py" in page.locator("#file").input_value()
        panel = page.frame_locator("#ur5e")
        expect(panel.locator("#sandbox-status")).to_have_text("Connected", timeout=120000)
        frame = page.frame(url=lambda u: u.endswith("ur5e/index.html"))
        frame.wait_for_function("() => window.ur5ePanel && window.ur5ePanel.state", timeout=60000)
        expect(panel.locator("#mode")).to_have_text("halt", timeout=30000)
        q0 = panel_q(frame)
        print("panel joints at start:", [round(v, 3) for v in q0])

        if wants("tutorial"):
            out, took = run_program(page)
            print(f"tutorial: {took:.1f} s\n{out}")
            assert "UR5e" in out and "shoulder_pan_joint" in out and "Flange position" in out and "Done!" in out, out

        if wants("jog"):
            open_file(page, "ur5e_jog.py")
            out, took = run_program(page)
            print(f"jog: {took:.1f} s\n{out[-600:]}")
            assert "base joint" in out and "Done" in out, out

        if wants("trajectory"):
            open_file(page, "ur5e_trajectory.py")
            # The panel follows the motion: record the largest base joint angle in the robot states it receives while
            # the program runs. (The drawn angle, ur5ePanel.q, only changes when a frame is rendered, which can be a
            # few times a second with software WebGL, and the base passes 0.3 rad only briefly.)
            frame.evaluate("""() => { window.__maxBase = 0; clearInterval(window.__maxBaseTimer);
                window.__maxBaseTimer = setInterval(() => { const s = window.ur5ePanel.state;
                    if (s) window.__maxBase = Math.max(window.__maxBase, Math.abs(s.q[0])); }, 20); }""")
            page.click("#run")
            page.wait_for_function("() => window.app.running", timeout=30000)
            page.wait_for_function("() => !window.app.running", timeout=300000)
            max_base = frame.evaluate("() => { clearInterval(window.__maxBaseTimer); return window.__maxBase; }")
            out = page.locator("#output").inner_text()
            print(f"trajectory (panel base joint reached {max_base:.2f} rad):\n{out[-800:]}")
            assert status_state(page) == "done" and "double speed" in out and "Done in" in out, out
            assert max_base > 0.3, f"the panel did not follow the trajectory (base joint at most {max_base:.2f} rad)"

        if wants("position_command"):
            open_file(page, "ur5e_position_command.py")
            out, took = run_program(page)
            print(f"position command: {took:.1f} s\n{out[-500:]}")
            assert "commanded" in out and "Done" in out, out

        if wants("gripper"):
            open_file(page, "ur5e_gripper.py")
            out, took = run_program(page)
            print(f"gripper: {took:.1f} s\n{out}")
            assert "Gripper: closed, gripping" in out and "Gripper: opened" in out, out
            pos = block_position(frame, "green_block")
            print("green block now at", [round(v, 3) for v in pos])
            assert abs(pos[0] - 0.45) < 0.01 and abs(pos[1] + 0.05) < 0.01 and abs(pos[2] - 0.025) < 0.005, pos
            panel.locator("#reset-scene").click()
            frame.wait_for_function("""() => {
                const m = window.ur5ePanel.blocks.get('green_block'); return Math.abs(m.position.x - 0.62) < 0.001; }""",
                timeout=30000)

        if wants("camera"):
            open_file(page, "ur5e_camera.py")
            out, took = run_program(page)
            print(f"camera: {took:.1f} s\n{out}")
            assert "Array shape: (480, 640, 3)" in out and "Red pixels:" in out and "Compressed:" in out, out
            red = int(out.split("Red pixels: ")[1].split(",")[0])
            assert red > 200, out
            expect(page.locator("#output img").first).to_be_visible()
            expect(panel.locator("#camera-preview")).to_be_visible()

        if wants("camera_stream"):
            open_file(page, "ur5e_camera_stream.py")
            out, took = run_program(page)
            print(f"camera stream: {took:.1f} s\n{out}")
            n = int(out.split("Received ")[1].split(" ")[0])
            assert n >= 2, out

        if wants("pick_place"):
            panel.locator("#reset-scene").click()
            page.wait_for_timeout(1000)
            open_file(page, "ur5e_pick_place.py")
            out, took = run_program(page, timeout=600000)
            print(f"pick and place: {took:.1f} s\n{out}")
            assert "red   block" in out and "Done" in out, out
            red = block_position(frame, "red_block")
            green = block_position(frame, "green_block")
            print("red", [round(v, 3) for v in red], "green", [round(v, 3) for v in green])
            assert abs(red[0] - 0.30) < 0.02 and abs(red[1] + 0.35) < 0.02 and abs(red[2] - 0.025) < 0.005, red
            assert abs(green[0] - 0.30) < 0.03 and abs(green[1] + 0.35) < 0.03 and abs(green[2] - 0.075) < 0.005, green
            page.screenshot(path=f"{OUT}/test_ur5e_pick_place.png")
            panel.locator("#reset-scene").click()

        if wants("find_service"):
            open_file(page, "ur5e_find_service.py")
            out, took = run_program(page)
            print(f"find service: {took:.1f} s\n{out}")
            assert "robot on node ur5e_robot" in out and "gripper on node ur5e_gripper" in out, out
            assert "camera on node" in out and "Connected to: UR5e" in out, out

        if wants("jog_buttons"):
            # Hold "+" for the base joint
            q_before = panel_q(frame)[0]
            btn = panel.locator("#jog button[data-joint='0'][data-dir='1']")
            btn.hover()
            page.mouse.down()
            page.wait_for_timeout(2500)
            page.mouse.up()
            frame.wait_for_function(f"() => window.ur5ePanel.q[0] > {q_before + 0.2}", timeout=30000)
            expect(panel.locator("#mode")).to_have_text("jog", timeout=10000)
            print(f"jog button: base joint {q_before:.2f} -> {panel_q(frame)[0]:.2f}")
            panel.locator("#halt").click()
            expect(panel.locator("#mode")).to_have_text("halt", timeout=10000)
            panel.locator("#gripper-toggle").click()
            expect(panel.locator("#gripper-state")).to_contain_text("on", timeout=10000)
            panel.locator("#gripper-toggle").click()
            expect(panel.locator("#gripper-state")).to_have_text("off", timeout=10000)
            panel.locator("#reset-scene").click()

        if wants("restart"):
            t = time.time()
            page.click("#restart")
            page.wait_for_function("() => document.getElementById('status').dataset.state === 'ready'",
                                   timeout=300000)
            print(f"restart: {time.time() - t:.1f} s")
            open_file(page, "ur5e_tutorial.py")
            out, took = run_program(page)
            assert "Done!" in out, out
            print(f"tutorial after restart: {took:.1f} s")

        page.screenshot(path=f"{OUT}/test_ur5e.png")
        browser.close()
    print("PASS")


if __name__ == "__main__":
    main()
