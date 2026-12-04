// Minimal ANSI SGR (color) rendering for program output and IPython tracebacks
const BASIC = ["#000000", "#c62828", "#2e7d32", "#9a6700", "#1565c0", "#8e24aa", "#00838f", "#616161"];
const BRIGHT = ["#757575", "#e53935", "#43a047", "#b58900", "#1e88e5", "#ab47bc", "#00acc1", "#9e9e9e"];

// Colors for a dark background that would be invisible on the white output area: use the default text color
function readable(color, n) {
    return n === 7 || n === 15 || n >= 250 ? null : color;
}

function color256(n) {
    if (n < 8) return BASIC[n];
    if (n < 16) return BRIGHT[n - 8];
    if (n < 232) {
        n -= 16;
        const v = (x) => (x === 0 ? 0 : 55 + x * 40);
        return `rgb(${v(Math.floor(n / 36))},${v(Math.floor(n / 6) % 6)},${v(n % 6)})`;
    }
    const g = 8 + (n - 232) * 10;
    return `rgb(${g},${g},${g})`;
}

export class AnsiRenderer {
    constructor() {
        this.states = new WeakMap();
    }

    /** Append text containing ANSI escape codes to element el as styled spans */
    append(el, text) {
        let st = this.states.get(el) || { fg: null, bg: null, bold: false, pending: "" };
        text = st.pending + text;
        st.pending = "";
        const re = /\x1b\[([0-9;]*)([A-Za-z])/g;
        let last = 0;
        let m;
        const emit = (s) => {
            if (!s) return;
            if (!st.fg && !st.bg && !st.bold) {
                el.append(s);
                return;
            }
            const span = document.createElement("span");
            span.textContent = s;
            if (st.fg) span.style.color = st.fg;
            if (st.bg) span.style.backgroundColor = st.bg;
            if (st.bold) span.style.fontWeight = "bold";
            el.append(span);
        };
        while ((m = re.exec(text))) {
            emit(text.slice(last, m.index));
            last = re.lastIndex;
            if (m[2] !== "m") continue;
            const codes = m[1] === "" ? [0] : m[1].split(";").map(Number);
            for (let i = 0; i < codes.length; i++) {
                const c = codes[i];
                if (c === 0) st = { ...st, fg: null, bg: null, bold: false };
                else if (c === 1) st.bold = true;
                else if (c === 22) st.bold = false;
                else if (c >= 30 && c <= 37) st.fg = readable(BASIC[c - 30], c - 30);
                else if (c >= 90 && c <= 97) st.fg = readable(BRIGHT[c - 90], c - 82);
                else if (c === 39) st.fg = null;
                else if (c >= 40 && c <= 47) st.bg = BASIC[c - 40];
                else if (c === 49) st.bg = null;
                else if ((c === 38 || c === 48) && codes[i + 1] === 5) {
                    const col = readable(color256(codes[i + 2] || 0), codes[i + 2] || 0);
                    if (c === 38) st.fg = col; else st.bg = col;
                    i += 2;
                } else if ((c === 38 || c === 48) && codes[i + 1] === 2) {
                    const col = `rgb(${codes[i + 2] || 0},${codes[i + 3] || 0},${codes[i + 4] || 0})`;
                    if (c === 38) st.fg = col; else st.bg = col;
                    i += 4;
                }
            }
        }
        let rest = text.slice(last);
        // An escape sequence split across two chunks: keep the start for the next call
        const esc = rest.lastIndexOf("\x1b");
        if (esc >= 0 && !/[A-Za-z]/.test(rest.slice(esc + 1))) {
            st.pending = rest.slice(esc);
            rest = rest.slice(0, esc);
        }
        emit(rest);
        this.states.set(el, st);
    }
}
