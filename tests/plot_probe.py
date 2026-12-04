"""Diagnose matplotlib in the guest (diagnostics)."""
import functools, http.server, threading, time
from playwright.sync_api import sync_playwright
WEB = "/work/build/web"; PORT = 8769
h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=WEB); h.log_message = lambda *a: None
threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1", PORT), h).serve_forever, daemon=True).start()
with sync_playwright() as p:
    b = p.chromium.launch(); page = b.new_page()
    page.goto(f"http://127.0.0.1:{PORT}/standalone.html")
    page.wait_for_function("() => document.getElementById('status').dataset.state === 'ready'", timeout=600000)
    for code in ["import matplotlib; print(matplotlib.get_backend())",
                 "import matplotlib.pyplot as plt\nfig = plt.figure()\nprint('fig')",
                 "plt.plot([0, 1], [0, 1])\nprint('plotted')",
                 "import io\nbuf = io.BytesIO()\nfig.savefig(buf, format='png')\nprint(len(buf.getvalue()))",
                 "plt.show()"]:
        print(code.splitlines()[-1], "->", page.evaluate("""async (code) => {
            let out = ''; const t = performance.now();
            const r = await Promise.race([kernel.execute(code, (m) => { out += m.type === 'stream' ? m.text : (m.type + ' '); }),
                new Promise(r => setTimeout(() => r({status: 'TIMEOUT'}), 90000))]);
            return `${r.status} ${(performance.now() - t).toFixed(0)} ms: ${out.slice(0, 200)}`;
        }""", code))
    page.evaluate("() => sandbox.serialSend('ps | grep python; tail -5 /var/log/rr-kernel.log\\n')")
    time.sleep(10)
    print("SERIAL:", page.locator("#serial").text_content()[-1500:])
    b.close()
