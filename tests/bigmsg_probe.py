"""Check large guest -> JS messages over the v86 TCP stack (diagnostics)."""
import functools, http.server, threading
from playwright.sync_api import sync_playwright
WEB = "/work/build/web"; PORT = 8768
h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=WEB); h.log_message = lambda *a: None
threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1", PORT), h).serve_forever, daemon=True).start()
with sync_playwright() as p:
    b = p.chromium.launch(); page = b.new_page()
    page.on("console", lambda m: print("[console]", m.text) if m.type == "error" else None)
    page.goto(f"http://127.0.0.1:{PORT}/standalone.html")
    page.wait_for_function("() => document.getElementById('status').dataset.state === 'ready'", timeout=600000)
    for n in [1000, 10000, 50000, 200000]:
        print(page.evaluate("""async (n) => {
            let len = 0; const t = performance.now();
            const r = await Promise.race([kernel.execute(`print('x' * ${n})`, (m) => { if (m.type === 'stream') len += m.text.length; }),
                new Promise(r => setTimeout(() => r({status: 'TIMEOUT'}), 60000))]);
            return `${n}: ${r.status} got ${len} chars in ${(performance.now() - t).toFixed(0)} ms`;
        }""", n))
    b.close()
