// Syntax highlighting for GNU Octave / MATLAB in Monaco (Monaco has no built-in language for it)

const KEYWORDS = [
    "break", "case", "catch", "classdef", "continue", "do", "else", "elseif", "end", "end_try_catch",
    "end_unwind_protect", "endclassdef", "endenumeration", "endevents", "endfor", "endfunction", "endif",
    "endmethods", "endparfor", "endproperties", "endswitch", "endwhile", "enumeration", "events", "for", "function",
    "global", "if", "methods", "otherwise", "parfor", "persistent", "properties", "return", "switch", "try", "until",
    "unwind_protect", "unwind_protect_cleanup", "while",
];

const CONSTANTS = ["true", "false", "pi", "Inf", "inf", "NaN", "nan", "eps", "e", "i", "j", "NA"];

export function registerOctave(monaco) {
    if (monaco.languages.getLanguages().some((l) => l.id === "octave")) return;
    monaco.languages.register({ id: "octave", extensions: [".m"], aliases: ["Octave", "MATLAB"] });
    monaco.languages.setLanguageConfiguration("octave", {
        comments: { lineComment: "%", blockComment: ["%{", "%}"] },
        brackets: [["{", "}"], ["[", "]"], ["(", ")"]],
        autoClosingPairs: [
            { open: "{", close: "}" }, { open: "[", close: "]" }, { open: "(", close: ")" },
            { open: "\"", close: "\"", notIn: ["string"] },
        ],
    });
    monaco.languages.setMonarchTokensProvider("octave", {
        keywords: KEYWORDS,
        constants: CONSTANTS,
        tokenizer: {
            root: [
                [/^\s*%\{\s*$/, "comment", "@blockComment"],
                [/[%#].*$/, "comment"],
                // A quote right after an identifier, number or closing bracket is the transpose operator
                [/([a-zA-Z_]\w*)('+)/, [{ cases: { "@keywords": "keyword", "@constants": "number",
                    "@default": "identifier" } }, "operator"]],
                [/[a-zA-Z_]\w*/, { cases: { "@keywords": "keyword", "@constants": "number", "@default": "identifier" } }],
                [/(\d+\.?\d*(?:[eE][-+]?\d+)?[ij]?)('+)/, ["number", "operator"]],
                [/\d+\.?\d*([eE][-+]?\d+)?[ij]?/, "number"],
                [/\.\d+([eE][-+]?\d+)?[ij]?/, "number"],
                [/([)\]}])('+)/, ["@brackets", "operator"]],
                [/"/, "string", "@dstring"],
                [/'/, "string", "@sstring"],
                [/[{}()[\]]/, "@brackets"],
                [/[=<>!~&|+\-*/\\^.:,;@]+/, "operator"],
            ],
            blockComment: [
                [/^\s*%\}\s*$/, "comment", "@pop"],
                [/.*$/, "comment"],
            ],
            dstring: [
                [/\\./, "string.escape"],
                [/""/, "string"],
                [/"/, "string", "@pop"],
                [/[^"\\]+/, "string"],
            ],
            sstring: [
                [/''/, "string"],
                [/'/, "string", "@pop"],
                [/[^']+/, "string"],
            ],
        },
    });
}
