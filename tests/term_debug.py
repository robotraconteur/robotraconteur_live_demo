"""Diagnostic: open a JupyterLab terminal in the JupyterLite site and print its state and output."""
import sys
import time

from playwright.sync_api import sync_playwright

import test_lite as T


def main():
    T.serve()
    with sync_playwright() as p:
        browser = getattr(p, sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else "chromium").launch()
        page = browser.new_page(viewport={"width": 1600, "height": 1000})
        page.on("console", lambda m: print(f"[console] {m.type}: {m.text}"))
        if "--notebook" in sys.argv:
            # Open the tutorial first so the sandbox is already running when the terminal opens
            page.goto(f"http://127.0.0.1:{T.PORT}/lab/index.html?path=reynard_the_robot.ipynb")
            page.wait_for_function(T.JS_KERNEL_IDLE, timeout=T.BOOT_TIMEOUT_MS, polling=1000)
        else:
            page.goto(f"http://127.0.0.1:{T.PORT}/lab/index.html")
            page.wait_for_function("() => !!window.jupyterapp", timeout=60000)
        time.sleep(5)
        print("available:", page.evaluate("() => window.jupyterapp.serviceManager.terminals.isAvailable()"))
        print("manager:", page.evaluate("() => window.jupyterapp.serviceManager.terminals.constructor.name"))
        page.evaluate("async () => { await window.jupyterapp.commands.execute('terminal:create-new'); }")
        for i in range(60):
            info = page.evaluate("""() => window.jupyterapp.shell.widgets('main') ? [...window.jupyterapp.shell.widgets('main')].map(w => ({
                id: w.id, cls: w.constructor.name, ccls: w.content && w.content.constructor.name,
                hasSession: !!(w.content && w.content.session),
                status: w.content && w.content.session && w.content.session.connectionStatus,
                sc: !!w.sessionContext})) : null""")
            print(i, info)
            if any(x.get("status") == "connected" for x in info):
                break
            time.sleep(5)
        page.evaluate(T.JS_TERM_RUN, "echo term-$((6*7)); python3 -c 'import RobotRaconteur; print(\"rr-import-ok\")'")
        for i in range(12):
            time.sleep(5)
            out = page.evaluate("() => window.__termOut")
            print(f"output after {5 * (i + 1)} s: {out!r}")
            if "rr-import-ok" in out:
                break
        page.screenshot(path="/work/build/term_debug.png")
        browser.close()


if __name__ == "__main__":
    main()
