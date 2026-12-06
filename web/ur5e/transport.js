// Message transport between the UR5e panel and the simulation: the BroadcastChannel to the page that runs the v86
// guest (startUr5eBroadcastRelay in rrsandbox/bridge.js).
//
// openTransport() resolves to { send(msg), onmessage }, with msg a plain object such as { event, data }.

export async function openTransport(channelName) {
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
