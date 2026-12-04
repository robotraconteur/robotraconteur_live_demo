"""Measure JS <-> guest channel latency and interrupt latency on the standalone page (diagnostics)."""
import functools, http.server, threading, time, sys
from playwright.sync_api import sync_playwright
WEB = "/work/build/web"; PORT = 8767
h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=WEB); h.log_message = lambda *a: None
threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1", PORT), h).serve_forever, daemon=True).start()
with sync_playwright() as p:
    b = p.chromium.launch(); page = b.new_page()
    page.goto(f"http://127.0.0.1:{PORT}/standalone.html")
    page.wait_for_function("() => document.getElementById('status').dataset.state === 'ready'", timeout=600000)
    print(page.evaluate("""async () => {
        const r = [];
        for (let i = 0; i < 10; i++) { const t = performance.now(); await kernel.ping(); r.push((performance.now() - t).toFixed(0)); }
        return 'ping ms: ' + r.join(' ');
    }"""))
    print(page.evaluate("""async () => {
        const r = [];
        for (let i = 0; i < 5; i++) { const t = performance.now(); await kernel.execute('1', () => {}); r.push((performance.now() - t).toFixed(0)); }
        return 'execute 1 ms: ' + r.join(' ');
    }"""))
    print(page.evaluate("""async () => {
        const p = kernel.execute('import time\\nwhile True: time.sleep(0.1)', () => {});
        await new Promise(r => setTimeout(r, 2000));
        const t = performance.now(); kernel.interrupt(); await p;
        const t_done = performance.now();
        let out = '';
        await kernel.execute('print(time.monotonic())\\nprint(open("/var/log/rr-kernel.log").read()[-200:])', (m) => { if (m.type === 'stream') out += m.text; });
        return 'interrupt ms: ' + (t_done - t).toFixed(0) + ' (JS: sent ' + ((performance.now() - t) / 1000).toFixed(2) + ' s before guest time below)\\n' + out;
    }"""))
    print(page.evaluate("""async () => {
        let out = '';
        await kernel.execute('import time\\nprint(time.monotonic())\\nprint(open("/var/log/rr-kernel.log").read()[-300:])', (m) => { if (m.type === 'stream') out += m.text; });
        return 'guest log: ' + out;
    }"""))
    print(page.evaluate("""async () => {
        const p = kernel.execute('import time\\nwhile True: pass', () => {});
        await new Promise(r => setTimeout(r, 2000));
        const t = performance.now(); kernel.interrupt(); await p;
        return 'interrupt busy loop ms: ' + (performance.now() - t).toFixed(0);
    }"""))
    b.close()
