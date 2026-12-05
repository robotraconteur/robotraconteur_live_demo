"""End-to-end test of the examples in other languages (Octave, Lua, TypeScript, Racket) on the Reynard demo page.

For each language: pick it in the language menu, run the tutorial (twice, so the second run uses a new process),
the events example with a message from the Reynard panel and Stop, the input example through the Input line, an
error, and Stop right after Run. Then Python must still work. Runs in the podman test container:

    scripts/run_tests.sh tests/test_languages.py chromium
    ONLY=lua,octave scripts/run_tests.sh tests/test_languages.py chromium

SITE_DIR selects the directory to serve (default build/lite); SUBPATH=name serves it under /name/.
"""

import os
import sys
import time

from playwright.sync_api import expect, sync_playwright

from test_app import BASE, BOOT_TIMEOUT_MS, PORT, SITE, open_file, run_program, serve, status_state

# language: (folder, extension, an error program, the error text expected)
LANGS = {
    "octave": ("octave", "m", "x = [1 2 3];\nx(5)\n", "out of bound"),
    "lua": ("lua", "lua", "local t = nil\nprint(t.x)\n", "attempt to index"),
    "typescript": ("typescript", "mts", "const x: number = 1;\nthrow new Error('boom ' + x);\n", "boom 1"),
    "racket": ("racket", "rkt", "#lang racket/base\n(car '())\n", "car: contract violation"),
}
ONLY = [s for s in os.environ.get("ONLY", "").split(",") if s]


def select_language(page, lang):
    page.select_option("#lang", lang)
    if lang == "python":  # the Python examples are at the top of the examples folder
        page.wait_for_function("() => document.getElementById('file').value.endsWith('.py')")
    else:
        page.wait_for_function(f"() => document.getElementById('file').value.startsWith('{LANGS[lang][0]}/')")


def main():
    serve()
    browser_name = sys.argv[1] if len(sys.argv) > 1 else "chromium"
    results = []
    with sync_playwright() as p:
        browser = p.__getattribute__(browser_name).launch()
        page = browser.new_page(viewport={"width": 1700, "height": 1000})
        page.add_init_script("localStorage.setItem('rrdemo:intro-hidden', '1')")  # skip the "About this demo" dialog
        page.on("console", lambda m: print(f"[console] {m.text}") if m.type == "error" or "rrdemo" in m.text else None)
        page.on("pageerror", lambda e: print(f"[pageerror] {e}"))
        t0 = time.time()
        lite = os.path.isdir(os.path.join(SITE, "sandbox"))
        page.goto(f"http://127.0.0.1:{PORT}{BASE}{'sandbox/' if lite else ''}index.html")
        page.wait_for_function("() => document.getElementById('status').dataset.state === 'ready'",
                               timeout=BOOT_TIMEOUT_MS)
        print(f"sandbox ready in {time.time() - t0:.1f} s")
        gui = page.frame_locator("#reynard")
        expect(gui.locator("#sandbox-status")).to_have_text("Connected to robot sandbox", timeout=120000)
        expect(page.locator(".lang-picker")).to_be_visible()
        options = page.locator("#lang option").evaluate_all("(os) => os.map((o) => o.value)")
        print("languages:", options)
        page.wait_for_function("() => window.app.langClient", timeout=300000)
        installed = page.evaluate("() => window.app.langClient.languages")
        print("installed in the sandbox:", installed)

        for lang, (folder, ext, bad_code, bad_text) in LANGS.items():
            if ONLY and lang not in ONLY:
                continue
            assert lang in options, f"{lang} missing from the language menu"
            assert installed.get(lang, {}).get("installed"), f"{lang} is not installed in the sandbox"
            select_language(page, lang)
            model_lang = page.evaluate("() => window.app.editor.getModel().getLanguageId()")
            print(f"\n===== {lang} (editor language {model_lang})")

            # Tutorial, twice
            open_file(page, f"{folder}/reynard_tutorial.{ext}")
            for n in (1, 2):
                out, took = run_program(page, timeout=600000)
                print(f"tutorial run {n}: {took:.1f} s\n{out}")
                assert "Robot position" in out and "Done!" in out and "✓ Finished" in out, out
                results.append((lang, f"tutorial {n}", took))
            expect(gui.locator("#reynard-output")).to_contain_text(f"Hello from", timeout=30000)

            # Events from the GUI, then Stop
            open_file(page, f"{folder}/reynard_events.{ext}")
            t = time.time()
            page.click("#run")
            expect(page.locator("#output")).to_contain_text("Type a message", timeout=300000)
            gui.locator("#reynard-talk-input").fill(f"Hi {lang}")
            gui.locator("#reynard-send-submit").click()
            expect(page.locator("#output")).to_contain_text(f"Reynard received: Hi {lang}", timeout=60000)
            expect(gui.locator("#reynard-output")).to_contain_text(f"You said: Hi {lang}", timeout=60000)
            page.click("#stop")
            page.wait_for_function("() => !window.app.running", timeout=60000)
            out = page.locator("#output").inner_text()
            print(f"events: {time.time() - t:.1f} s\n{out}")
            assert "■ Stopped." in out and status_state(page) == "error", out
            results.append((lang, "events + stop", time.time() - t))

            # Input line
            open_file(page, f"{folder}/reynard_input.{ext}")
            t = time.time()
            page.click("#run")
            stdin = page.locator("#stdin")
            expect(stdin).to_be_visible(timeout=10000)
            expect(page.locator("#output")).to_contain_text("Command:", timeout=300000)
            stdin.fill(f"say {lang} input")
            stdin.press("Enter")
            expect(page.locator("#output")).to_contain_text("OK", timeout=60000)
            expect(gui.locator("#reynard-output")).to_contain_text(f"{lang} input", timeout=30000)
            stdin.press("Enter")
            page.wait_for_function("() => !window.app.running", timeout=60000)
            out = page.locator("#output").inner_text()
            print(f"input: {time.time() - t:.1f} s\n{out}")
            assert "Bye!" in out and status_state(page) == "done", out
            assert f"say {lang} input" in out, out  # the echo of the typed line
            expect(stdin).to_be_hidden()
            results.append((lang, "input", time.time() - t))

            # An error, in an edited tutorial; then revert
            open_file(page, f"{folder}/reynard_tutorial.{ext}")
            page.evaluate(f"window.app.editor.setValue({bad_code!r})")
            out, took = run_program(page, timeout=300000, expect_state="error")
            print(f"error: {took:.1f} s\n{out}")
            assert bad_text in out and "✗ Ended with an error" in out, out
            page.once("dialog", lambda d: d.accept())
            page.click("#revert")

            # Stop right after Run
            open_file(page, f"{folder}/reynard_events.{ext}")
            page.click("#run")
            page.wait_for_function("() => window.app.running", timeout=10000)
            page.click("#stop")
            page.wait_for_function("() => !window.app.running", timeout=60000)
            out = page.locator("#output").inner_text()
            print(f"stop at start:\n{out}")
            assert "■ Stopped." in out, out

        # Python still works, and the language choice is remembered per page
        select_language(page, "python")
        open_file(page, "reynard_tutorial.py")
        out, took = run_program(page)
        assert "Done!" in out, out
        print(f"python tutorial after the other languages: {took:.1f} s")
        page.screenshot(path="/work/build/test_languages.png")
        browser.close()

    print("\n===== timings")
    for lang, name, took in results:
        print(f"{lang:<11} {name:<16} {took:6.1f} s")
    print("PASS")


if __name__ == "__main__":
    main()
