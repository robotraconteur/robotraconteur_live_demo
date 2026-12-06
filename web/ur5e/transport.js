// Message transport between the UR5e panel and the simulation.
//
// In a Qt WebEngine window (the mini_training_sim desktop app) the page has qt.webChannelTransport: messages go
// through QWebChannel to the "panel" object that the app registers, as JSON strings. In the browser sandbox they go
// over the BroadcastChannel to the page that runs the v86 guest (startUr5eBroadcastRelay in rrsandbox/bridge.js).
//
// openTransport() resolves to { send(msg), onmessage }, with msg a plain object such as { event, data }.

function loadScript(src) {
    return new Promise((resolve, reject) => {
        const s = document.createElement("script");
        s.src = src;
        s.onload = resolve;
        s.onerror = () => reject(new Error("could not load " + src));
        document.head.appendChild(s);
    });
}

async function openQtTransport() {
    // The desktop app serves Qt's qwebchannel.js next to the panel
    if (typeof QWebChannel === "undefined") await loadScript("qwebchannel.js");
    const panel = await new Promise((resolve) => {
        // eslint-disable-next-line no-undef
        new QWebChannel(qt.webChannelTransport, (channel) => resolve(channel.objects.panel));
    });
    const t = {
        onmessage: null,
        send: (msg) => panel.send(JSON.stringify(msg)),
    };
    panel.message.connect((text) => {
        if (t.onmessage) t.onmessage(JSON.parse(text));
    });
    return t;
}

function openBroadcastTransport(channelName) {
    const bc = new BroadcastChannel(channelName);
    const t = {
        onmessage: null,
        send: (msg) => bc.postMessage(msg),
    };
    bc.onmessage = (ev) => {
        if (ev.data && t.onmessage) t.onmessage(ev.data);
    };
    return t;
}

export async function openTransport(channelName) {
    if (window.qt && window.qt.webChannelTransport) return openQtTransport();
    return openBroadcastTransport(channelName);
}
