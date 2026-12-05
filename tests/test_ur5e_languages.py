"""End-to-end test of the UR5e examples in other languages (Octave, Lua, TypeScript, Racket) on the UR5e page.

For each language: pick it in the language menu and run the tutorial, jog (stopped part way with Stop), joint
trajectories, streaming position commands, the gripper (the green block must end up at its new place; the scene is
reset afterwards) and the camera (rendered by the panel's WebGL view). Then Python must still work. Runs in the podman
test container:

    scripts/run_tests.sh tests/test_ur5e_languages.py chromium
    ONLY=lua,octave scripts/run_tests.sh tests/test_ur5e_languages.py chromium
    SKIP=jog scripts/run_tests.sh tests/test_ur5e_languages.py chromium

SKIP leaves out steps by name. CI leaves out "jog": it checks that the panel shows the base joint moving while the
jog example runs, which depends on the speed of the host (a slow GitHub runner barely moves it in the 8 s jog).

SITE_DIR selects the directory to serve (default build/lite); SUBPATH=name serves it under /name/.
"""

import os
import sys
import time

from playwright.sync_api import expect, sync_playwright

from test_ur5e import BASE, BOOT_TIMEOUT_MS, PORT, SITE, block_position, open_file, run_program, serve, status_state

LANGS = {"octave": "m", "lua": "lua", "typescript": "mts", "racket": "rkt"}
ONLY = [s for s in os.environ.get("ONLY", "").split(",") if s]
SKIP = [s for s in os.environ.get("SKIP", "").split(",") if s]


def select_language(page, lang):
    page.select_option("#lang", lang)
    if lang == "python":  # the Python examples are at the top of the examples folder
        page.wait_for_function("() => document.getElementById('file').value.endsWith('.py')")
    else:
        page.wait_for_function(f"() => document.getElementById('file').value.startsWith('{lang}/')")


def main():
    serve()
    browser_name = sys.argv[1] if len(sys.argv) > 1 else "chromium"
    site_page = "sandbox/ur5e.html" if os.path.isdir(os.path.join(SITE, "sandbox")) else "ur5e.html"
    results = []
    with sync_playwright() as p:
        # Headless Firefox has no WebGL unless forced (software rendering); the camera needs it
        prefs = {"webgl.force-enabled": True, "webgl.disabled": False} if browser_name == "firefox" else None
        browser = getattr(p, browser_name).launch(**({"firefox_user_prefs": prefs} if prefs else {}))
        page = browser.new_page(viewport={"width": 1700, "height": 1000})
        page.add_init_script("localStorage.setItem('rrdemo:intro-hidden', '1')")  # skip the "About this demo" dialog
        page.on("console", lambda m: print(f"[console] {m.text}") if m.type == "error" or "rrdemo" in m.text else None)
        page.on("pageerror", lambda e: print(f"[pageerror] {e}"))
        t0 = time.time()
        page.goto(f"http://127.0.0.1:{PORT}{BASE}{site_page}")
        page.wait_for_function("() => document.getElementById('status').dataset.state === 'ready'",
                               timeout=BOOT_TIMEOUT_MS)
        print(f"sandbox ready in {time.time() - t0:.1f} s")
        panel = page.frame_locator("#ur5e")
        expect(panel.locator("#sandbox-status")).to_have_text("Connected", timeout=120000)
        frame = page.frame(url=lambda u: u.endswith("ur5e/index.html"))
        frame.wait_for_function("() => window.ur5ePanel && window.ur5ePanel.state", timeout=60000)
        expect(page.locator(".lang-picker")).to_be_visible()
        options = page.locator("#lang option").evaluate_all("(os) => os.map((o) => o.value)")
        print("languages:", options)
        page.wait_for_function("() => window.app.langClient", timeout=300000)
        installed = page.evaluate("() => window.app.langClient.languages")

        for lang, ext in LANGS.items():
            if ONLY and lang not in ONLY:
                continue
            assert lang in options, f"{lang} missing from the language menu"
            assert installed.get(lang, {}).get("installed"), f"{lang} is not installed in the sandbox"
            select_language(page, lang)
            print(f"\n===== {lang}")

            def run(name, checks, timeout=600000):
                open_file(page, f"{lang}/{name}.{ext}")
                out, took = run_program(page, timeout=timeout)
                print(f"{name}: {took:.1f} s\n{out[-700:]}")
                for text in checks:
                    assert text in out, f"{lang} {name}: {text!r} missing:\n{out}"
                results.append((lang, name, took))
                return out

            run("ur5e_tutorial", ["UR5e", "shoulder_pan_joint", "Flange position", "Done!"])

            # Jog, stopped part way: Stop ends the program (and the panel shows the robot moving until then)
            if "jog" not in SKIP:
                open_file(page, f"{lang}/ur5e_jog.{ext}")
                t = time.time()
                page.click("#run")
                expect(page.locator("#output")).to_contain_text("base joint", timeout=300000)
                frame.wait_for_function("() => window.ur5ePanel.state && Math.abs(window.ur5ePanel.state.q[0]) > 0.1", timeout=60000)
                page.click("#stop")
                page.wait_for_function("() => !window.app.running", timeout=60000)
                out = page.locator("#output").inner_text()
                print(f"jog + stop: {time.time() - t:.1f} s\n{out[-300:]}")
                assert "■ Stopped." in out and status_state(page) == "error", out
                results.append((lang, "jog + stop", time.time() - t))

            run("ur5e_trajectory", ["Trajectory with 121 waypoints", "double speed", "Done in"])
            run("ur5e_position_command", ["commanded", "actual", "Done"])
            run("ur5e_gripper", ["Gripper: closed, gripping", "Gripper: opened", "Done."])
            pos = block_position(frame, "green_block")
            print("green block now at", [round(v, 3) for v in pos])
            assert abs(pos[0] - 0.45) < 0.01 and abs(pos[1] + 0.05) < 0.01 and abs(pos[2] - 0.025) < 0.005, pos
            panel.locator("#reset-scene").click()
            frame.wait_for_function("""() => {
                const m = window.ur5ePanel.blocks.get('green_block'); return Math.abs(m.position.x - 0.62) < 0.001; }""",
                timeout=30000)
            run("ur5e_camera", ["Image: 640 x 480", "Red pixels:", "Compressed:"])

        # Python still works
        select_language(page, "python")
        open_file(page, "ur5e_tutorial.py")
        out, took = run_program(page)
        assert "Done!" in out, out
        print(f"python tutorial after the other languages: {took:.1f} s")
        page.screenshot(path="/work/build/test_ur5e_languages.png")
        browser.close()

    print("\n===== timings")
    for lang, name, took in results:
        print(f"{lang:<11} {name:<22} {took:6.1f} s")
    print("PASS")


if __name__ == "__main__":
    main()
