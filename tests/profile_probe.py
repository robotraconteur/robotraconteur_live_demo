"""Profile IPython run_cell inside the guest (diagnostics)."""
import functools, http.server, threading
from playwright.sync_api import sync_playwright
WEB = "/work/build/web"; PORT = 8770
h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=WEB); h.log_message = lambda *a: None
threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1", PORT), h).serve_forever, daemon=True).start()
CODE = """import cProfile, pstats, io, sys
pr = cProfile.Profile()
ip = get_ipython()
pr.enable()
for i in range(3): ip.run_cell('1', store_history=True)
pr.disable()
s = io.StringIO(); pstats.Stats(pr, stream=s).sort_stats('tottime').print_stats(18); sys.__stdout__.write('')
print(s.getvalue()[-3500:])"""
with sync_playwright() as p:
    b = p.chromium.launch(); page = b.new_page()
    page.goto(f"http://127.0.0.1:{PORT}/standalone.html")
    page.wait_for_function("() => document.getElementById('status').dataset.state === 'ready'", timeout=600000)
    print(page.evaluate("""async (code) => { let out = ''; await kernel.execute(code, (m) => { if (m.type === 'stream') out += m.text; }); return out; }""", CODE))
    b.close()
