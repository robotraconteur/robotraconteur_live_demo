// Robot Raconteur live demo page: a code editor, output, terminal and a robot panel (Reynard or the UR5e cell), all
// talking to the v86 sandbox (rrsandbox/bridge.js). "Run" executes the whole file: Python in the sandbox's Python
// process, starting from an empty namespace each time; other languages (Octave, Lua, TypeScript, Racket, ...) as a new
// process of their interpreter (guest/rr_lang_runner.py). Each example in the examples list has a "lang" (default
// "python"); the language menu shows the examples of one language.
//
// The page is configured with data attributes on <body> (defaults are the Reynard page, index.html):
//   data-examples   examples list (JSON), files are relative to it      (examples/examples.json)
//   data-relay      robot panel relay: "reynard" or "ur5e"               (reynard)
//   data-state-file v86 snapshot in images/                              (rrsandbox-state.bin.zst)
//   data-storage    localStorage key prefix for the user's edits        (rrdemo:v1)

import { monaco, Terminal, FitAddon } from "../vendor/app/vendor.js";
import { RRSandbox, startReynardBroadcastRelay, startUr5eBroadcastRelay } from "../rrsandbox/bridge.js";
import { AnsiRenderer } from "./ansi.js";
import { registerOctave } from "./octave_lang.js";

const $ = (id) => document.getElementById(id);
const ui = {
    lang: $("lang"), file: $("file"), run: $("run"), stop: $("stop"), restart: $("restart"), revert: $("revert"),
    download: $("download"), status: $("status"), output: $("output"), clear: $("clear"), jupyter: $("jupyter"),
    stdinBar: $("stdin-bar"), stdin: $("stdin"),
};
const params = new URLSearchParams(location.search);
const pageConfig = {
    examples: document.body.dataset.examples || "examples/examples.json",
    relay: document.body.dataset.relay || "reynard",
    stateFile: document.body.dataset.stateFile || undefined,
    storage: document.body.dataset.storage || "rrdemo:v1",
};
const STORAGE_PREFIX = pageConfig.storage + ":file:";
const STORAGE_CURRENT = pageConfig.storage + ":current";
const STORAGE_LANG = pageConfig.storage + ":lang";
const STORAGE_INTRO_HIDDEN = "rrdemo:intro-hidden";  // shared by the demo pages

// "About this demo" dialog: the delays come from the emulation, not from Robot Raconteur. Shown on every load until
// "Don't show this again" is checked.
(function showIntro() {
    const dialog = document.getElementById("intro");
    if (!dialog || localStorage.getItem(STORAGE_INTRO_HIDDEN) === "1") return;
    dialog.addEventListener("close", () => {
        if (document.getElementById("intro-hide").checked) localStorage.setItem(STORAGE_INTRO_HIDDEN, "1");
    });
    dialog.showModal();
})();
const PLOTLY_MIME = "application/vnd.plotly.v1+json";

// Languages, in menu order. monaco: editor language id; mime: download type; stop: Stop button tooltip.
const LANGS = {
    python: { name: "Python", monaco: "python", mime: "text/x-python",
        stop: "Stop the running program (raises KeyboardInterrupt)" },
    octave: { name: "Octave", monaco: "octave", mime: "text/x-octave", stop: "Stop the running program" },
    lua: { name: "Lua", monaco: "lua", mime: "text/x-lua", stop: "Stop the running program" },
    typescript: { name: "TypeScript", monaco: "typescript", mime: "text/typescript", stop: "Stop the running program" },
    racket: { name: "Racket", monaco: "scheme", mime: "text/x-racket", stop: "Stop the running program" },
};
registerOctave(monaco);

// TypeScript: syntax highlighting only. The TypeScript language service worker is not bundled, so turn off the
// features that would start it (diagnostics, hovers, completion, ...).
for (const defaults of [monaco.typescript?.typescriptDefaults, monaco.languages.typescript?.typescriptDefaults]) {
    if (!defaults) continue;
    try {
        defaults.setModeConfiguration({});
        defaults.setDiagnosticsOptions({ noSemanticValidation: true, noSyntaxValidation: true });
    } catch (e) {
        console.warn("rrdemo: could not configure TypeScript mode", e);
    }
}

// Runs once per Python process: track Robot Raconteur clients and subscriptions so the next run can close them
const PRELUDE = String.raw`
def _rrdemo_setup():
    import sys, types
    if "_rrdemo" in sys.modules:
        return
    # Plain tracebacks, like "python file.py" (the default verbose ones take seconds to build in the emulator)
    ip = get_ipython()
    try:
        ip.InteractiveTB.set_mode("Plain")
    except Exception:
        pass
    try:
        ip.run_line_magic("colors", "lightbg")
    except Exception:
        pass
    m = types.ModuleType("_rrdemo")
    m.objs = []
    def cleanup():
        objs = list(m.objs)
        m.objs.clear()
        node_cls = sys.modules.get("RobotRaconteur") and sys.modules["RobotRaconteur"].RobotRaconteurNode
        for name, o in reversed(objs):
            try:
                if name == "ConnectService":
                    node_cls.s.DisconnectService(o)
                else:
                    o.Close()
            except Exception:
                pass
        plt = sys.modules.get("matplotlib.pyplot")
        if plt is not None:
            try:
                plt.close("all")
            except Exception:
                pass
    m.cleanup = cleanup
    import RobotRaconteur as RR
    N = RR.RobotRaconteurNode
    def wrap(name):
        orig = getattr(N, name)
        def f(self, *args, **kwargs):
            r = orig(self, *args, **kwargs)
            m.objs.append((name, r))
            return r
        f.__name__ = name
        f.__doc__ = orig.__doc__
        setattr(N, name, f)
    for name in ("ConnectService", "SubscribeService", "SubscribeServiceByType", "SubscribeServiceInfo2"):
        if hasattr(N, name):
            wrap(name)
    sys.modules["_rrdemo"] = m
_rrdemo_setup()
del _rrdemo_setup
`;

// Before each run: disconnect the previous run's clients and empty the namespace (imported modules stay loaded,
// so the next run starts quickly). IPython's reset() is not used: its garbage collection takes seconds in the
// emulator.
const RESET = String.raw`
def _rrdemo_reset():
    import sys
    if "_rrdemo" in sys.modules:
        sys.modules["_rrdemo"].cleanup()
    ip = get_ipython()
    ns, hidden = ip.user_ns, ip.user_ns_hidden
    for k in [k for k in ns if k not in hidden]:
        del ns[k]
    for k in ("_oh", "Out"):
        if isinstance(ns.get(k), dict):
            ns[k].clear()
    for k in ("_", "__", "___"):
        ns.pop(k, None)
_rrdemo_reset()
`;

// ---------------------------------------------------------------------------------------------------------------
// Status

function setStatus(text, state) {
    ui.status.textContent = text;
    ui.status.dataset.state = state;
}

function seconds(t0) {
    return ((performance.now() - t0) / 1000).toFixed(1) + " s";
}

// ---------------------------------------------------------------------------------------------------------------
// Example files: the shipped version, plus the user's edits saved in localStorage

let examples = [];
const originals = new Map();
const models = new Map();
let current = null;

async function loadExamples() {
    const listUrl = new URL(pageConfig.examples, document.baseURI);
    examples = (await (await fetch(listUrl)).json()).map((ex) => ({ ...ex, lang: ex.lang || "python" }))
        .filter((ex) => LANGS[ex.lang]);
    await Promise.all(examples.map(async (ex) => {
        const r = await fetch(new URL(ex.file, listUrl));
        originals.set(ex.file, await r.text());
    }));
    for (const ex of examples) {
        const saved = localStorage.getItem(STORAGE_PREFIX + ex.file);
        const model = monaco.editor.createModel(saved ?? originals.get(ex.file), LANGS[ex.lang].monaco,
            monaco.Uri.parse("file:///root/work/" + ex.file));
        let timer = null;
        model.onDidChangeContent(() => {
            clearTimeout(timer);
            timer = setTimeout(() => saveFile(ex.file), 400);
            updateEdited(ex.file);
        });
        models.set(ex.file, model);
    }
    // Language menu: only languages that have examples on this page
    for (const [lang, l] of Object.entries(LANGS)) {
        if (!examples.some((ex) => ex.lang === lang)) continue;
        const opt = document.createElement("option");
        opt.value = lang;
        opt.textContent = l.name;
        ui.lang.appendChild(opt);
    }
    ui.lang.closest("label").hidden = ui.lang.options.length < 2;
}

function langOf(file) {
    return examples.find((e) => e.file === file).lang;
}

// Fill the example menu with the examples of one language
function showExamples(lang) {
    ui.lang.value = lang;
    ui.file.textContent = "";
    for (const ex of examples.filter((e) => e.lang === lang)) {
        const opt = document.createElement("option");
        opt.value = ex.file;
        ui.file.appendChild(opt);
        updateEdited(ex.file);
    }
}

function selectLanguage(lang) {
    if (!examples.some((e) => e.lang === lang)) lang = examples[0].lang;
    const last = localStorage.getItem(STORAGE_CURRENT + ":" + lang);
    const first = examples.find((e) => e.lang === lang).file;
    openFile(last && models.has(last) && langOf(last) === lang ? last : first);
}

function isEdited(file) {
    return models.get(file).getValue() !== originals.get(file);
}

function updateEdited(file) {
    const ex = examples.find((e) => e.file === file);
    const opt = [...ui.file.options].find((o) => o.value === file);
    if (opt) opt.textContent = `${ex.title} (${file})${isEdited(file) ? " • edited" : ""}`;
    if (file === current) ui.revert.disabled = !isEdited(file);
}

function saveFile(file) {
    const text = models.get(file).getValue();
    try {
        if (text === originals.get(file)) localStorage.removeItem(STORAGE_PREFIX + file);
        else localStorage.setItem(STORAGE_PREFIX + file, text);
    } catch (e) {
        console.warn("rrdemo: could not save", file, e);
    }
}

function openFile(file) {
    if (!models.has(file)) file = examples[0].file;
    const lang = langOf(file);
    if (ui.lang.value !== lang || ui.file.options.length === 0 || langOf(ui.file.options[0].value) !== lang) {
        showExamples(lang);
    }
    current = file;
    ui.file.value = file;
    editor.setModel(models.get(file));
    localStorage.setItem(STORAGE_CURRENT, file);
    localStorage.setItem(STORAGE_CURRENT + ":" + lang, file);
    localStorage.setItem(STORAGE_LANG, lang);
    ui.stop.title = LANGS[lang].stop;
    updateEdited(file);
    editor.focus();
}

// ---------------------------------------------------------------------------------------------------------------
// Editor

const editor = monaco.editor.create($("editor"), {
    language: "python",
    automaticLayout: true,
    fontSize: 14,
    minimap: { enabled: false },
    scrollBeyondLastLine: false,
    renderWhitespace: "selection",
    tabSize: 4,
    insertSpaces: true,
    quickSuggestions: false,
    wordBasedSuggestions: "off",
    suggestOnTriggerCharacters: true,
    fixedOverflowWidgets: true,
});
editor.addCommand(monaco.KeyMod.CtrlCmd | monaco.KeyCode.Enter, () => run());
editor.addCommand(monaco.KeyMod.Shift | monaco.KeyCode.Enter, () => run());

// Completions from the Python process (names from the last run); typing "." or Ctrl+Space asks for them
monaco.languages.registerCompletionItemProvider("python", {
    triggerCharacters: ["."],
    async provideCompletionItems(model, position) {
        if (!kernel || running) return { suggestions: [] };
        const code = model.getValue();
        const offset = model.getOffsetAt(position);
        let reply;
        try {
            reply = await Promise.race([kernel.complete(code, offset),
                new Promise((_, reject) => setTimeout(() => reject(new Error("timeout")), 5000))]);
        } catch (e) {
            return { suggestions: [] };
        }
        const start = model.getPositionAt(reply.cursor_start);
        const range = new monaco.Range(start.lineNumber, start.column, position.lineNumber, position.column);
        return {
            suggestions: reply.matches.map((m) => ({
                label: m, insertText: m, range, kind: monaco.languages.CompletionItemKind.Variable,
            })),
        };
    },
});

// ---------------------------------------------------------------------------------------------------------------
// Output area

const ansi = new AnsiRenderer();
let lastStream = null;
let clearPending = false;
const displays = new Map();
let plotlyPromise = null;

// Keep the newest output in view unless the user scrolled up to read something
let follow = true;
ui.output.addEventListener("scroll", () => {
    const o = ui.output;
    follow = o.scrollHeight - o.scrollTop - o.clientHeight < 40;
});

function scrollOutput() {
    if (follow) ui.output.scrollTop = ui.output.scrollHeight;
}

function append(el) {
    if (clearPending) {
        clearPending = false;
        clearOutput();
    }
    ui.output.appendChild(el);
    scrollOutput();
    return el;
}

function clearOutput() {
    ui.output.textContent = "";
    lastStream = null;
    displays.clear();
}

function info(text, cls = "") {
    const div = document.createElement("div");
    div.className = "info " + cls;
    div.textContent = text;
    lastStream = null;
    return append(div);
}

function appendStream(text, name) {
    if (!lastStream || lastStream.dataset.name !== name || !lastStream.isConnected) {
        lastStream = document.createElement("pre");
        lastStream.className = name;
        lastStream.dataset.name = name;
        append(lastStream);
    }
    ansi.append(lastStream, text);
    scrollOutput();
}

function loadPlotly() {
    if (!plotlyPromise) {
        plotlyPromise = new Promise((resolve, reject) => {
            const s = document.createElement("script");
            s.src = new URL("../vendor/plotly.min.js", import.meta.url).href;
            s.onload = () => resolve(window.Plotly);
            s.onerror = () => reject(new Error("could not load plotly.js"));
            document.head.appendChild(s);
        });
    }
    return plotlyPromise;
}

function renderBundle(data) {
    const div = document.createElement("div");
    div.className = "display";
    if (data[PLOTLY_MIME]) {
        const fig = data[PLOTLY_MIME];
        const plot = document.createElement("div");
        plot.className = "plot";
        div.appendChild(plot);
        loadPlotly().then((Plotly) => Plotly.newPlot(plot, fig.data || [], fig.layout || {},
            { responsive: true, displaylogo: false, ...(fig.config || {}) })).then(scrollOutput)
            .catch((e) => { plot.textContent = String(e); });
    } else if (data["image/png"] || data["image/jpeg"]) {
        const img = document.createElement("img");
        img.src = data["image/png"] ? "data:image/png;base64," + data["image/png"]
            : "data:image/jpeg;base64," + data["image/jpeg"];
        img.onload = scrollOutput;
        div.appendChild(img);
    } else if (data["image/svg+xml"]) {
        const img = document.createElement("img");
        img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(data["image/svg+xml"]);
        div.appendChild(img);
    } else {
        const pre = document.createElement("pre");
        ansi.append(pre, data["text/plain"] ?? "");
        div.appendChild(pre);
    }
    return div;
}

function handleMessage(msg) {
    switch (msg.type) {
        case "stream":
            appendStream(msg.text, msg.name);
            break;
        case "display_data":
        case "execute_result": {
            const id = msg.transient && msg.transient.display_id;
            const el = renderBundle(msg.data || {});
            if (msg.update && id && displays.has(id)) {
                const old = displays.get(id);
                old.replaceWith(el);
                displays.set(id, el);
            } else {
                lastStream = null;
                append(el);
                if (id) displays.set(id, el);
            }
            break;
        }
        case "clear_output":
            if (msg.wait) clearPending = true;
            else clearOutput();
            break;
        case "error":
            if (msg.ename === "KeyboardInterrupt") {
                info(msg.id && msg.id.startsWith("l") ? "■ Stopped." : "■ Stopped (KeyboardInterrupt)", "warn");
            } else {
                const pre = document.createElement("pre");
                pre.className = "error";
                ansi.append(pre, (msg.traceback || [`${msg.ename}: ${msg.evalue}`]).join("\n") + "\n");
                lastStream = null;
                append(pre);
            }
            break;
        case "input_request":
            showInput(msg.prompt || "", !!msg.password);
            break;
    }
}

let inputRow = null;

function showInput(prompt, password) {
    selectTab("output");
    const row = document.createElement("div");
    row.className = "input-row";
    const label = document.createElement("pre");
    label.textContent = prompt;
    const input = document.createElement("input");
    input.type = password ? "password" : "text";
    input.autocomplete = "off";
    input.spellcheck = false;
    input.setAttribute("aria-label", prompt || "Input for the running program");
    row.append(label, input);
    lastStream = null;
    append(row);
    inputRow = row;
    input.addEventListener("keydown", (e) => {
        if (e.key !== "Enter") return;
        e.preventDefault();
        const value = input.value;
        const echo = document.createElement("pre");
        echo.append(prompt);
        const v = document.createElement("span");
        v.className = "input-echo";
        v.textContent = password ? "•".repeat(value.length) : value;
        echo.append(v);
        row.replaceWith(echo);
        inputRow = null;
        if (kernel) kernel.inputReply(value);
    });
    input.focus();
}

function dropInput() {
    if (inputRow) {
        inputRow.remove();
        inputRow = null;
    }
    ui.stdinBar.hidden = true;
}

// Other languages: programs cannot tell the page that they wait for input, so a line for the program's standard
// input is shown while it runs. Enter sends the line (with a newline); Ctrl+D closes the input.
function showStdinBar() {
    ui.stdin.value = "";
    ui.stdinBar.hidden = false;
}

ui.stdin.addEventListener("keydown", (e) => {
    if (!running || !langClient) return;
    if (e.key === "Enter") {
        e.preventDefault();
        const value = ui.stdin.value;
        ui.stdin.value = "";
        appendStream(value + "\n", "stdin-echo");
        langClient.stdin(value + "\n");
    } else if (e.key === "d" && e.ctrlKey) {
        e.preventDefault();
        langClient.stdin("", true);
    }
});

// ---------------------------------------------------------------------------------------------------------------
// Sandbox, kernel and running code

let sandbox = null;
let kernel = null;
let langClient = null;
let langPromise = null;
let relay = null;
let running = false;
let stopRequested = false;
let runGen = 0;
let starting = true;
const restartListeners = new Set();

function updateButtons() {
    ui.run.disabled = starting || running || !kernel;
    ui.stop.disabled = !running;
    ui.restart.disabled = starting;
}

async function connectKernel() {
    const k = await sandbox.kernel();
    kernel = k;
    k.onOrphan = handleMessage;
    k.onClose = () => {
        if (kernel !== k) return;
        if (!starting) info("The Python process in the sandbox stopped; it is restarted automatically. Run again.", "err");
        kernel = null;
        // The guest service manager restarts the runner; reconnect when it is back
        if (!starting) reconnectKernel();
    };
    // Not awaited: requests are handled in order, so a quick Run waits for this behind the scenes
    k.execute(PRELUDE, () => {}, true).catch((e) => console.warn("rrdemo: prelude failed", e));
}

async function reconnectKernel() {
    updateButtons();
    try {
        await connectKernel();
    } catch (e) {
        console.error("rrdemo: kernel reconnect failed", e);
    }
    updateButtons();
}

// The language runner: connected in the background after start-up, awaited by the first non-Python run
function connectLang() {
    const sb = sandbox;
    const p = sb.lang().then((c) => {
        if (sandbox !== sb) {
            c.conn.close();
            return null;
        }
        langClient = c;
        c.onClose = () => {
            if (langClient !== c) return;
            langClient = null;
            langPromise = null;
        };
        return c;
    });
    p.catch((e) => {
        console.warn("rrdemo: language runner not available", e);
        if (langPromise === p) langPromise = null;
    });
    langPromise = p;
    return p;
}

async function startSandbox(restart = false) {
    starting = true;
    kernel = null;
    langClient = null;
    langPromise = null;
    updateButtons();
    const t0 = performance.now();
    if (sandbox) {
        const old = sandbox;
        sandbox = null;
        if (relay) {
            relay.close();
            relay = null;
        }
        old.destroy();
    }
    setStatus(restart ? "Restarting..." : "Starting...", "starting");
    sandbox = new RRSandbox({
        base: new URL("../", import.meta.url).href,
        memoryMB: parseInt(params.get("mem") || "512"),
        stateFile: pageConfig.stateFile,
        onStatus: (s) => {
            if (s !== "Ready") setStatus(s, "starting");
            console.log("rrsandbox:", s, seconds(t0));
        },
    });
    window.sandbox = sandbox;
    try {
        await sandbox.start();
        await connectKernel();
        window.kernel = kernel;
        connectLang().catch(() => {});
        const startRelay = pageConfig.relay === "ur5e" ? startUr5eBroadcastRelay : startReynardBroadcastRelay;
        startRelay(sandbox).then((bc) => { relay = bc; })
            .catch((e) => console.error("rrdemo: robot panel relay failed", e));
        starting = false;
        setStatus(`Ready (${seconds(t0)})`, "ready");
        for (const cb of [...restartListeners]) cb(restart);
    } catch (e) {
        starting = false;
        setStatus("Failed to start", "failed");
        info("The robot sandbox failed to start: " + e + ". Reload the page to try again.", "err");
        console.error(e);
    }
    updateButtons();
}

function b64encode(text) {
    const bytes = new TextEncoder().encode(text);
    let s = "";
    for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    return btoa(s);
}

async function run() {
    if (running || starting || !kernel) return;
    const file = current;
    const lang = langOf(file);
    const code = editor.getValue();
    saveFile(file);
    running = true;
    stopRequested = false;
    const gen = ++runGen;
    updateButtons();
    selectTab("output");
    clearOutput();
    follow = true;
    info(`▶ Running ${file}`);
    setStatus("Running...", "running");
    const t0 = performance.now();
    let status = "error";
    try {
        if (lang === "python") {
            // A copy in the work directory, so the terminal sees the same program (python3 <file>)
            kernel.putFile(file, b64encode(code), Date.now() / 1000).catch(() => {});
            await kernel.execute(RESET, () => {}, true);
            const reply = await kernel.execute(code, handleMessage, false, true);
            status = reply.status;
        } else {
            // The file goes to the work directory and the language runner starts its interpreter on it
            await kernel.putFile(file, b64encode(code), Date.now() / 1000);
            const lc = langClient || await (langPromise || connectLang());
            if (gen !== runGen) return;
            if (!lc) throw new Error("The language runner is not available");
            const info_ = lc.languages[lang];
            if (info_ && !info_.installed) throw new Error(`${LANGS[lang].name} is not installed in this sandbox`);
            if (lc.states[lang] === "starting") info(`Waiting for ${LANGS[lang].name} to start...`);
            showStdinBar();
            const replyPromise = lc.run(lang, file, handleMessage);
            if (stopRequested) lc.interrupt();  // Stop was clicked while the file was being copied
            const reply = await replyPromise;
            status = reply.status;
        }
    } catch (e) {
        info(String(e.message || e), "err");
    }
    if (gen !== runGen) return;  // the virtual machine was restarted meanwhile
    dropInput();
    running = false;
    const took = seconds(t0);
    if (status === "ok") {
        info(`✓ Finished in ${took}`, "ok");
        setStatus(`Finished (${took})`, "done");
    } else {
        info(`✗ Ended with an error after ${took}`, "err");
        setStatus("Error", "error");
    }
    updateButtons();
}

function stop() {
    if (!running) return;
    stopRequested = true;
    if (langOf(current) !== "python" || !kernel) {
        if (langClient) langClient.interrupt();
    } else {
        kernel.interrupt();
    }
}

async function restart() {
    if (starting) return;
    if (running) {
        running = false;
        runGen++;
        dropInput();
    }
    clearOutput();
    info("Restarting the virtual machine...", "warn");
    await startSandbox(true);
    info("The virtual machine was restarted. Everything is back to its starting state.", "ok");
}

// ---------------------------------------------------------------------------------------------------------------
// Terminal tab (bash in the sandbox, guest/rr_terminal_server.py)

let term = null;
let fit = null;
let termConn = null;
let termGen = 0;
let termExited = false;

function initTerminal() {
    if (term) return;
    term = new Terminal({
        fontFamily: getComputedStyle(document.body).getPropertyValue("--mono"),
        fontSize: 13,
        cursorBlink: true,
        theme: { background: "#1e1e1e" },
    });
    fit = new FitAddon();
    term.loadAddon(fit);
    term.open($("terminal"));
    fit.fit();
    term.onData((data) => {
        if (termExited) {
            if (data.includes("\r")) connectTerminal(false);
            return;
        }
        if (termConn && !termConn.closed) termConn.send({ type: "stdin", data });
    });
    term.onResize(({ rows, cols }) => {
        if (termConn && !termConn.closed) termConn.send({ type: "resize", rows, cols });
    });
    new ResizeObserver(() => {
        if (!$("terminal").hidden) fit.fit();
    }).observe($("terminal"));
    restartListeners.add((restarted) => connectTerminal(restarted));
    if (!starting) connectTerminal(false);
    else term.write("Waiting for the robot sandbox to start...\r\n");
}

async function connectTerminal(restarted) {
    const gen = ++termGen;
    termExited = false;
    if (termConn) {
        const old = termConn;
        termConn = null;
        old.close();
    }
    if (!sandbox || starting) return;
    let conn;
    try {
        conn = await sandbox.terminal(term.rows, term.cols, "");
    } catch (e) {
        if (gen === termGen) term.write(`\r\n\x1b[31m[Could not open a shell: ${e.message || e}]\x1b[0m\r\n`);
        return;
    }
    if (gen !== termGen) {
        conn.close();
        return;
    }
    termConn = conn;
    let exited = false;
    if (restarted) term.write("\r\n\x1b[33m[The robot sandbox was restarted: new shell]\x1b[0m\r\n");
    conn.onMessage((msg) => {
        if (msg.type === "stdout") term.write(msg.data);
        else if (msg.type === "exit") exited = true;
    });
    conn.onClose(() => {
        if (termConn !== conn) return;
        termConn = null;
        if (exited) {
            termExited = true;
            term.write("\r\n\x1b[33m[The shell exited. Press Enter to start a new one.]\x1b[0m\r\n");
        }
    });
}

// ---------------------------------------------------------------------------------------------------------------
// Tabs, toolbar

function selectTab(name) {
    for (const t of document.querySelectorAll(".tabs [role=tab]")) {
        t.setAttribute("aria-selected", String(t.dataset.tab === name));
    }
    for (const p of document.querySelectorAll(".tab-panel")) p.hidden = p.dataset.panel !== name;
    ui.clear.hidden = name !== "output";
    if (name === "terminal") {
        initTerminal();
        requestAnimationFrame(() => {
            fit.fit();
            term.focus();
        });
    }
}

for (const t of document.querySelectorAll(".tabs [role=tab]")) t.addEventListener("click", () => selectTab(t.dataset.tab));
ui.run.addEventListener("click", () => run());
ui.stop.addEventListener("click", () => stop());
ui.restart.addEventListener("click", () => restart());
ui.clear.addEventListener("click", () => clearOutput());
ui.file.addEventListener("change", () => openFile(ui.file.value));
ui.lang.addEventListener("change", () => selectLanguage(ui.lang.value));
ui.revert.addEventListener("click", () => {
    if (!isEdited(current)) return;
    if (!confirm(`Discard your changes to ${current}?`)) return;
    models.get(current).setValue(originals.get(current));
    saveFile(current);
});
ui.download.addEventListener("click", () => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([editor.getValue()], { type: LANGS[langOf(current)].mime }));
    a.download = current;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
});
document.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && !e.defaultPrevented && document.activeElement?.closest("#output, #toolbar")) {
        e.preventDefault();
        run();
    }
});

// Show the JupyterLab link only when the site includes JupyterLab
// The JupyterLab and "All demos" links only exist in the JupyterLite site (build/lite), not in build/web
fetch(ui.jupyter.href, { method: "HEAD" }).then((r) => {
    ui.jupyter.hidden = !r.ok;
    $("home").hidden = !r.ok;
}).catch(() => {});

// For tests and debugging
window.app = { editor, monaco, run, stop, restart, openFile, selectLanguage, selectTab, get kernel() { return kernel; },
    get langClient() { return langClient; }, get running() { return running; } };

await loadExamples();
if (params.get("lang") && !params.get("file")) selectLanguage(params.get("lang"));
else openFile(params.get("file") || localStorage.getItem(STORAGE_CURRENT) || examples[0].file);
updateButtons();
startSandbox(false);
