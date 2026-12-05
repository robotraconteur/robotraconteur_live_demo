"""End-to-end test of the JupyterLite site (build/lite) with the rr-v86 kernel, in headless Chromium.

Opens the Reynard tutorial notebook, runs all cells and checks the outputs, the Reynard GUI panel and a GUI message
event. Then opens the UR5e notebook (its own kernel and snapshot), runs it and checks the UR5e 3D panel. Runs in the podman test container (scripts/run_tests.sh tests/test_lite.py); the site is served on the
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


# SUBPATH=name serves the site under /name/, as GitHub Pages does for a project site
SUBPATH = os.environ.get("SUBPATH", "").strip("/")
BASE = f"/{SUBPATH}/" if SUBPATH else "/"


def serve():
    root = LITE
    if SUBPATH:
        import tempfile
        root = tempfile.mkdtemp()
        os.symlink(LITE, os.path.join(root, SUBPATH))
    handler = functools.partial(Handler, directory=root)
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()


JS_NOTEBOOK = """(() => {
    if (!window.jupyterapp) return null;
    for (const w of window.jupyterapp.shell.widgets('main')) {
        if (w.sessionContext && w.content && w.content.widgets) return w;
    }
    return null;
})()"""

JS_KERNEL_IDLE_NAMED = """(name) => {
    const w = """ + JS_NOTEBOOK + """;
    const k = w && w.sessionContext && w.sessionContext.session && w.sessionContext.session.kernel;
    return !!k && k.status === 'idle' && k.name === name;
}"""
JS_KERNEL_IDLE = "() => (" + JS_KERNEL_IDLE_NAMED + ")('python-rr-v86')"

JS_ALL_EXECUTED = """() => {
    const prompts = [...document.querySelectorAll('.jp-Notebook .jp-CodeCell .jp-InputPrompt')]
        .map(p => p.textContent.trim());
    return prompts.length > 0 && prompts.every(p => /^\\[\\d+\\]:$/.test(p));
}"""

JS_TERMINAL = """(() => {
    for (const w of window.jupyterapp.shell.widgets('main')) {
        if (w.content && w.content.session && typeof w.content.session.send === 'function' &&
            w.content.session.model && !w.sessionContext) return w;
    }
    return null;
})()"""

# Collect terminal output in window.__termOut and run a command
JS_TERM_RUN = """async (cmd) => {
    const w = """ + JS_TERMINAL + """;
    const session = w.content.session;
    if (!window.__termHooked || window.__termHooked !== session) {
        window.__termOut = '';
        session.messageReceived.connect((_, m) => { if (m.type === 'stdout') window.__termOut += m.content[0]; });
        window.__termHooked = session;
    }
    session.send({type: 'stdin', content: [cmd + '\\r']});
}"""


JS_MODEL_OUTPUTS = """() => {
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
            if (o.data && o.data['application/vnd.plotly.v1+json']) res.push('<plotly>');
        }
    }
    return res;
}"""


def test_ur5e_notebook(browser):
    """The UR5e notebook starts the UR5e kernel, which opens the UR5e 3D panel (it renders the camera images)"""
    page = browser.new_page(viewport={"width": 1600, "height": 1000})
    page.on("console", lambda m: print(f"[ur5e console] {m.text}")
            if "rr-v86" in m.text or "rrsandbox" in m.text or m.type == "error" else None)
    page.on("pageerror", lambda e: print(f"[ur5e pageerror] {e}"))
    t0 = time.time()
    page.goto(f"http://127.0.0.1:{PORT}{BASE}lab/index.html?path=ur5e_robot.ipynb")
    page.wait_for_function(JS_KERNEL_IDLE_NAMED, arg="python-rr-v86-ur5e", timeout=BOOT_TIMEOUT_MS, polling=1000)
    print(f"UR5e kernel idle in {time.time() - t0:.1f} s")
    panel = page.frame_locator("iframe[src*='ur5e/index.html']")
    expect(panel.locator("#sandbox-status")).to_have_text("Connected", timeout=120000)
    t = time.time()
    page.evaluate("() => { const w = " + JS_NOTEBOOK + "; window.jupyterapp.shell.activateById(w.id); }")
    page.evaluate("() => window.jupyterapp.commands.execute('notebook:run-all-cells')")
    page.wait_for_function(JS_ALL_EXECUTED, timeout=10 * 60 * 1000, polling=1000)
    print(f"UR5e notebook executed in {time.time() - t:.1f} s")
    text = "\n".join(page.evaluate(JS_MODEL_OUTPUTS))
    print(text)
    assert "Error" not in text and "Traceback" not in text, text
    assert "UR5e" in text and "(480, 640, 3)" in text and "<plotly>" in text, text
    frame = page.frame(url=lambda u: "ur5e/index.html" in u)
    pos = frame.evaluate("""() => {
        const m = window.ur5ePanel.blocks.get('green_block');
        const p = new m.position.constructor();
        m.getWorldPosition(p);
        return [p.x, -p.z, p.y];
    }""")
    print("green block at", [round(v, 3) for v in pos])
    assert abs(pos[0] - 0.40) < 0.01 and abs(pos[1] + 0.10) < 0.01 and abs(pos[2] - 0.025) < 0.005, pos
    page.screenshot(path="/work/build/test_lite_ur5e.png")
    page.close()
    print("UR5e notebook ok")


def term_wait(page, text, timeout=120000):
    page.wait_for_function("(t) => (window.__termOut || '').includes(t)", arg=text, timeout=timeout, polling=500)


def main():
    serve()
    browser_name = sys.argv[1] if len(sys.argv) > 1 else "chromium"
    with sync_playwright() as p:
        browser = getattr(p, browser_name).launch()
        page = browser.new_page(viewport={"width": 1600, "height": 1000})
        page.on("console", lambda m: print(f"[console] {m.text}")
                if "rr-v86" in m.text or "rrsandbox" in m.text or m.type == "error" else None)
        t0 = time.time()
        # The site root redirects to the tutorial (scripts/build_lite.sh)
        # The site root is the demo page (tests/test_app.py); its "Open in JupyterLab" link opens this URL
        page.goto(f"http://127.0.0.1:{PORT}{BASE}lab/index.html?path=reynard_the_robot.ipynb")
        page.wait_for_function(JS_KERNEL_IDLE, timeout=BOOT_TIMEOUT_MS, polling=1000)
        print(f"kernel idle in {time.time() - t0:.1f} s")

        reynard = page.frame_locator("iframe[src*='reynard']")
        expect(reynard.locator("#sandbox-status")).to_have_text("Connected to robot sandbox", timeout=120000)
        # The play area keeps its fixed 800x400 size even when the panel is narrower (it scrolls instead)
        box = reynard.locator("#reynard-canvas").bounding_box()
        panel = page.locator("iframe[src*='reynard']").bounding_box()
        print(f"reynard canvas {box['width']:.0f}x{box['height']:.0f}, panel width {panel['width']:.0f}")
        assert abs(box["width"] - 800) < 2 and abs(box["height"] - 400) < 2, box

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
                    if (o.data && o.data['application/vnd.plotly.v1+json']) res.push('<plotly>');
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
        assert "<plotly>" in text, "no plotly figure"

        # plotly.js (jupyterlab-plotly renderer) draws the figure in the page
        page.evaluate("""async () => {
            const w = """ + JS_NOTEBOOK + """;
            const cells = w.content.widgets;
            const i = cells.findIndex(c => c.model.type === 'code' && c.model.sharedModel.source.includes('go.Figure'));
            w.content.activeCellIndex = i;
            await w.content.scrollToItem(i, 'center');
        }""")
        page.wait_for_selector(".jp-Notebook .js-plotly-plot .main-svg", timeout=60000)
        print("plotly rendered")


        expect(reynard.locator("#reynard-output")).to_contain_text("Hello from Jupyter in the browser!",
                                                                    timeout=30000)
        reynard.locator("#reynard-talk-input").fill("Hello from the Reynard panel")
        reynard.locator("#reynard-send-submit").click()
        # Check the notebook model: the cell with the callback may be scrolled out of view (not rendered)
        page.wait_for_function("""() => {
            const w = """ + JS_NOTEBOOK + """;
            for (const cell of w.content.model.cells) {
                if (cell.type !== 'code') continue;
                for (let i = 0; i < cell.outputs.length; i++) {
                    const o = cell.outputs.get(i).toJSON();
                    const t = o.output_type === 'stream' ? [].concat(o.text).join('') : '';
                    if (t.includes('Reynard received: Hello from the Reynard panel')) return true;
                }
            }
            return false;
        }""", timeout=60000, polling=500)
        print("event ok")

        # Time a plot with each library (after the event check: output from a callback thread goes to the most
        # recent execute request, as in Jupyter) (the data comes from the tutorial's xs, ys)
        for name, code in [("plotly", "fig = go.Figure(go.Scatter(x=xs, y=ys, mode='lines+markers'))\n"
                                       "fig.update_layout(title='Reynard path')\nfig.show()"),
                           ("matplotlib", "plt.plot(xs, ys, '.-')\nplt.title('Reynard path')\nplt.show()")]:
            ms = page.evaluate("""async (code) => {
                const w = """ + JS_NOTEBOOK + """;
                const t = performance.now();
                await w.sessionContext.session.kernel.requestExecute({code, silent: false}).done;
                return performance.now() - t;
            }""", code)
            print(f"{name} figure: {ms / 1000:.2f} s")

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

        # Terminal: JupyterLab's terminal runs a shell in the sandbox virtual machine
        assert page.evaluate("() => window.jupyterapp.serviceManager.terminals.isAvailable()"), "terminals unavailable"
        t = time.time()
        page.evaluate("async () => { await window.jupyterapp.commands.execute('terminal:create-new'); }")
        page.wait_for_function("() => { const w = " + JS_TERMINAL + "; "
                               "return !!w && w.content.session.connectionStatus === 'connected'; }",
                               timeout=120000, polling=500)
        # Wait for text that only the command's output contains, not the echoed command line
        page.evaluate(JS_TERM_RUN, "echo term-$((6*7)); cat sync_in.txt; "
                      "python3 -c 'import RobotRaconteur; print(\"rr-import-\" + \"ok\")'")
        term_wait(page, "term-42")
        term_wait(page, "hello from the browser")
        term_wait(page, "rr-import-ok")
        print(f"terminal in {time.time() - t:.1f} s")
        print("terminal ok")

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

        # The open terminal reconnects to a new shell in the restored machine
        term_wait(page, "robot sandbox was restarted")
        page.evaluate(JS_TERM_RUN, "echo after-$((20+1))")
        term_wait(page, "after-21")
        print("terminal after restart ok")
        page.screenshot(path="/work/build/test_lite.png")
        page.close()
        test_ur5e_notebook(browser)
        browser.close()
    print("ALL TESTS PASSED")


if __name__ == "__main__":
    main()
