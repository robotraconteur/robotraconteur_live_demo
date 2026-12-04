"""End-to-end test of the JupyterLite site (build/lite) with the rr-v86 kernel, in headless Chromium.

Opens the Reynard tutorial notebook, runs all cells and checks the outputs, the Reynard GUI panel and a GUI message
event. Runs in the podman test container (scripts/run_tests.sh tests/test_lite.py); the site is served on the
container's own loopback interface.
"""

import functools
import http.server
import os
import sys
import threading
import time

from playwright.sync_api import expect, sync_playwright

LITE = os.environ.get("LITE_DIR", "/work/build/lite")
PORT = 8766
BOOT_TIMEOUT_MS = int(os.environ.get("BOOT_TIMEOUT_MS", str(15 * 60 * 1000)))


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".mjs": "text/javascript",
                      ".wasm": "application/wasm", ".js": "text/javascript"}

    def log_message(self, *a):
        pass


def serve():
    handler = functools.partial(Handler, directory=LITE)
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()


JS_NOTEBOOK = """(() => {
    if (!window.jupyterapp) return null;
    for (const w of window.jupyterapp.shell.widgets('main')) {
        if (w.sessionContext && w.content && w.content.widgets) return w;
    }
    return null;
})()"""

JS_KERNEL_IDLE = """() => {
    const w = """ + JS_NOTEBOOK + """;
    const k = w && w.sessionContext && w.sessionContext.session && w.sessionContext.session.kernel;
    return !!k && k.status === 'idle' && k.name === 'python-rr-v86';
}"""

JS_ALL_EXECUTED = """() => {
    const prompts = [...document.querySelectorAll('.jp-Notebook .jp-CodeCell .jp-InputPrompt')]
        .map(p => p.textContent.trim());
    return prompts.length > 0 && prompts.every(p => /^\\[\\d+\\]:$/.test(p));
}"""


def main():
    serve()
    browser_name = sys.argv[1] if len(sys.argv) > 1 else "chromium"
    with sync_playwright() as p:
        browser = getattr(p, browser_name).launch()
        page = browser.new_page(viewport={"width": 1600, "height": 1000})
        page.on("console", lambda m: print(f"[console] {m.text}")
                if "rr-v86" in m.text or "rrsandbox" in m.text or m.type == "error" else None)
        t0 = time.time()
        page.goto(f"http://127.0.0.1:{PORT}/lab/index.html?path=reynard_the_robot.ipynb")
        page.wait_for_function(JS_KERNEL_IDLE, timeout=BOOT_TIMEOUT_MS, polling=1000)
        print(f"kernel idle in {time.time() - t0:.1f} s")

        reynard = page.frame_locator("iframe[src*='reynard']")
        expect(reynard.locator("#sandbox-status")).to_have_text("Connected to robot sandbox", timeout=120000)

        t = time.time()
        page.evaluate("() => { const w = " + JS_NOTEBOOK + "; window.jupyterapp.shell.activateById(w.id); }")
        page.evaluate("() => window.jupyterapp.commands.execute('notebook:run-all-cells')")
        page.wait_for_function(JS_ALL_EXECUTED, timeout=10 * 60 * 1000, polling=1000)
        print(f"all cells executed in {time.time() - t:.1f} s")

        # Read outputs from the notebook model (the DOM may be virtualized or not laid out in every browser)
        model_outputs = page.evaluate("""() => {
            const w = """ + JS_NOTEBOOK + """;
            const res = [];
            for (const cell of w.content.model.cells) {
                if (cell.type !== 'code') continue;
                for (let i = 0; i < cell.outputs.length; i++) {
                    const o = cell.outputs.get(i).toJSON();
                    if (o.output_type === 'stream') res.push(Array.isArray(o.text) ? o.text.join('') : o.text);
                    else if (o.output_type === 'error') res.push('Error: ' + o.ename + ': ' + o.evalue);
                    else if (o.data && o.data['text/plain']) res.push(String(o.data['text/plain']));
                    if (o.data && o.data['image/png']) res.push('<image/png>');
                }
            }
            return res;
        }""")
        dom_text = "\n".join(page.locator(".jp-Notebook .jp-OutputArea").all_inner_texts())
        print(f"DOM output text length: {len(dom_text)}")
        text = "\n".join(model_outputs)
        print(text)
        assert "Error" not in text and "Traceback" not in text, text
        assert "0.1" in text and "-0.2" in text, text
        assert "<image/png>" in text, "no matplotlib figure"

        expect(reynard.locator("#reynard-output")).to_contain_text("Hello from Jupyter in the browser!",
                                                                    timeout=30000)
        reynard.locator("#reynard-talk-input").fill("Hello from the Reynard panel")
        reynard.locator("#reynard-send-submit").click()
        expect(page.locator(".jp-Notebook")).to_contain_text("Reynard received: Hello from the Reynard panel",
                                                             timeout=60000)
        print("event ok")

        # File sync: a file saved in the file browser is readable from Python, and files Python writes appear in
        # the file browser
        result = page.evaluate("""async () => {
            const contents = window.jupyterapp.serviceManager.contents;
            await contents.save('sync_in.txt', {type: 'file', format: 'text', content: 'hello from the browser\\n'});
            const w = """ + JS_NOTEBOOK + """;
            const future = w.sessionContext.session.kernel.requestExecute({code:
                "import os\\nprint(open('sync_in.txt').read().strip())\\nos.makedirs('out', exist_ok=True)\\n" +
                "open('out/result.txt','w').write('written in the sandbox')\\n" +
                "open('out/data.bin','wb').write(bytes(range(256)))"});
            let out = '';
            future.onIOPub = (msg) => { if (msg.header.msg_type === 'stream') out += msg.content.text; };
            await future.done;
            const txt = await contents.get('out/result.txt', {content: true});
            const bin = await contents.get('out/data.bin', {content: true, format: 'base64', type: 'file'});
            return {out, txt: txt.content, binlen: atob(bin.content).length};
        }""")
        print(f"file sync: {result}")
        assert "hello from the browser" in result["out"], result
        assert result["txt"] == "written in the sandbox", result
        assert result["binlen"] == 256, result
        print("file sync ok")

        # input(): the kernel sends input_request on the stdin channel and resumes with the reply
        result = page.evaluate("""async () => {
            const w = """ + JS_NOTEBOOK + """;
            const kernel = w.sessionContext.session.kernel;
            const future = kernel.requestExecute({allow_stdin: true, code:
                "name = input('Your name: ')\\nimport getpass\\npw = getpass.getpass()\\n" +
                "print(f'Hello {name}, password has {len(pw)} characters')"});
            const prompts = [];
            let out = '';
            future.onStdin = (msg) => {
                if (msg.header.msg_type !== 'input_request') return;
                prompts.push([msg.content.prompt, msg.content.password]);
                kernel.sendInputReply({status: 'ok', value: msg.content.password ? 'secret' : 'Reynard'},
                                      msg.header);
            };
            future.onIOPub = (msg) => { if (msg.header.msg_type === 'stream') out += msg.content.text; };
            await future.done;
            return {out, prompts};
        }""")
        print(f"input: {result}")
        assert "Hello Reynard, password has 6 characters" in result["out"], result
        assert result["prompts"] == [["Your name: ", False], ["Password: ", True]], result
        print("input ok")

        # Kernel restart restores the sandbox snapshot: variables are gone and Reynard works again
        t = time.time()
        page.evaluate("async () => { const w = " + JS_NOTEBOOK + "; await w.sessionContext.session.kernel.restart(); }")
        page.wait_for_function(JS_KERNEL_IDLE, timeout=BOOT_TIMEOUT_MS, polling=1000)
        print(f"restart in {time.time() - t:.1f} s")
        result = page.evaluate("""async () => {
            const w = """ + JS_NOTEBOOK + """;
            const future = w.sessionContext.session.kernel.requestExecute({code:
                "print('c' in dir())\\nfrom RobotRaconteur.Client import *\\n" +
                "c2 = RRN.ConnectService('rr+tcp://localhost:29200?service=reynard')\\nprint(c2.robot_position.tolist())"});
            let out = '';
            future.onIOPub = (msg) => { if (msg.header.msg_type === 'stream') out += msg.content.text; };
            await future.done;
            return out;
        }""")
        print(f"after restart: {result}")
        assert result.startswith("False") and "[0.0, 0.0]" in result, result
        page.screenshot(path="/work/build/test_lite.png")
        browser.close()
    print("ALL TESTS PASSED")


if __name__ == "__main__":
    main()
