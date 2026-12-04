"""Debug JupyterLite kernel startup (diagnostics)."""
import sys, time
sys.path.insert(0, "/work/tests")
import test_lite
test_lite.serve()
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(); page = b.new_page()
    page.on("console", lambda m: print(f"[{m.type}] {m.text[:300]}"))
    page.on("pageerror", lambda e: print("[pageerror]", e))
    page.goto(f"http://127.0.0.1:{test_lite.PORT}/lab/index.html?path=reynard_the_robot.ipynb")
    for i in range(6):
        time.sleep(10)
        print(i, page.evaluate("""() => {
            if (!window.jupyterapp) return 'no jupyterapp';
            const out = [];
            for (const w of window.jupyterapp.shell.widgets('main')) {
                const k = w.sessionContext && w.sessionContext.session && w.sessionContext.session.kernel;
                out.push(`${w.constructor.name}:${w.title.label}:${k ? k.name + '/' + k.status + '/' + k.connectionStatus : 'nokernel'}`);
            }
            return out.join(' | ');
        }"""))
    b.close()
