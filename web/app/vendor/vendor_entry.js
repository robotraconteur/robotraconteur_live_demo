// Third-party libraries for the live demo page (web/index.html), bundled into build/web/vendor/app/ by
// scripts/build_app_vendor.sh. Languages other than Python are split into chunks that are only loaded on use.
import * as monaco from "monaco-editor";
import { Terminal } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import "@xterm/xterm/css/xterm.css";

self.MonacoEnvironment = {
    getWorker(_id, _label) {
        return new Worker(new URL("./editor.worker.js", import.meta.url), { type: "module" });
    },
};

export { monaco, Terminal, FitAddon };
