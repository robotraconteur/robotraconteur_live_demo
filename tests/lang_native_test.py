"""Runs the example programs of the other languages through guest/rr_lang_runner.py against the Reynard service,
natively in an i386 Alpine container (scripts/run_lang_native_test.sh). Much faster than the emulator.

Usage: python3 lang_native_test.py [lang ...]   (default: every language whose interpreter is installed)
"""

import json
import os
import socket
import subprocess
import sys
import threading
import time

GUEST = "/work/guest"
EXAMPLES = "/work/web/examples"
WORK = "/root/work"


def wait_port(port, timeout=120):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            socket.create_connection(("127.0.0.1", port), 1).close()
            return
        except OSError:
            time.sleep(0.5)
    raise RuntimeError(f"port {port} did not open")


class Lang:
    def __init__(self):
        self.sock = socket.create_connection(("127.0.0.1", 9102))
        self.buf = b""
        self.hello = json.loads(self.readline(None))
        self.n = 0

    def readline(self, timeout):
        """One line, or None if nothing complete arrived within timeout seconds"""
        self.sock.settimeout(timeout)
        while b"\n" not in self.buf:
            try:
                data = self.sock.recv(65536)
            except (socket.timeout, TimeoutError):
                return None
            if not data:
                raise RuntimeError("runner closed the connection")
            self.buf += data
        line, self.buf = self.buf.split(b"\n", 1)
        return line

    def send(self, m):
        self.sock.sendall((json.dumps(m) + "\n").encode())

    def run(self, lang, path, actions=(), timeout=300):
        """actions: [(trigger, message)]: trigger is a delay in seconds or a string to wait for in stdout"""
        self.n += 1
        rid = f"t{self.n}"
        self.send({"type": "run", "id": rid, "lang": lang, "path": path})
        out, errors, t0 = "", [], time.time()
        pending = list(actions)
        while True:
            if time.time() - t0 > timeout:
                raise RuntimeError(f"{path}: timeout; output so far:\n{out}")
            while pending and (isinstance(pending[0][0], (int, float)) and time.time() - t0 >= pending[0][0]
                               or isinstance(pending[0][0], str) and pending[0][0] in out):
                act = pending.pop(0)[1]
                act() if callable(act) else self.send(act)
            line = self.readline(0.2)
            if line is None:
                continue
            m = json.loads(line)
            if m.get("id") != rid:
                continue
            if m["type"] == "stream":
                out += m["text"]
                sys.stdout.write(m["text"])
                sys.stdout.flush()
            elif m["type"] == "error":
                errors.append(m)
            elif m["type"] == "execute_reply":
                return m["status"], out, errors, time.time() - t0


def reynard_talk(text):
    def send():
        s = socket.create_connection(("127.0.0.1", 29210))
        s.sendall((json.dumps({"event": "new_message", "data": text}) + "\n").encode())
        time.sleep(0.5)
        s.close()
    return send


EXT = {"octave": "m", "lua": "lua", "typescript": "mts", "racket": "rkt", "cpp": "cpp"}


def main():
    os.makedirs(WORK, exist_ok=True)
    subprocess.run(["cp", "-r"] + [os.path.join(EXAMPLES, d) for d in EXT if os.path.isdir(os.path.join(EXAMPLES, d))]
                   + [WORK], check=True)
    env = dict(os.environ, RR_LANG_DEBUG="1")
    subprocess.Popen([sys.executable, os.path.join(GUEST, "reynard_sandbox.py")], cwd="/root")
    wait_port(29200)
    wait_port(29210)
    subprocess.Popen([sys.executable, os.path.join(GUEST, "rr_lang_runner.py")], cwd=WORK, env=env)
    wait_port(9102)
    lc = Lang()
    print("hello:", lc.hello)
    langs = sys.argv[1:] or [l for l, i in lc.hello["languages"].items() if i["installed"]]
    results = []
    for lang in langs:
        ext = EXT[lang]
        d = lang
        print(f"\n===== {lang}: tutorial")
        st, out, errs, dt = lc.run(lang, f"{d}/reynard_tutorial.{ext}")
        ok = st == "ok" and "Robot position" in out and "Done!" in out
        results.append((lang, "tutorial", ok, dt))
        print(f"\n===== {lang}: tutorial again (fresh process)")
        st, out, errs, dt = lc.run(lang, f"{d}/reynard_tutorial.{ext}")
        results.append((lang, "tutorial again", st == "ok" and "Done!" in out, dt))

        print(f"\n===== {lang}: events")
        st, out, errs, dt = lc.run(lang, f"{d}/reynard_events.{ext}", [
            ("Click Stop", reynard_talk("hello robot")),
            ("Reynard received: hello robot", lambda: time.sleep(1)),
            ("Reynard received: hello robot", {"type": "interrupt"}),
        ], timeout=120)
        ok = "Reynard received: hello robot" in out and any(e["ename"] == "KeyboardInterrupt" for e in errs)
        results.append((lang, "events + stop", ok, dt))

        print(f"\n===== {lang}: input")
        st, out, errs, dt = lc.run(lang, f"{d}/reynard_input.{ext}", [
            ("Command: ", {"type": "stdin", "data": "say hi from the test\n"}),
            ("OK", {"type": "stdin", "data": "go 0.2 0.1\n"}),
            ("OK\nCommand: OK", {"type": "stdin", "data": "bogus\n"}),
            ("Unknown command", {"type": "stdin", "data": "\n"}),
        ], timeout=120)
        ok = st == "ok" and out.count("OK") >= 2 and "Unknown command" in out and "Bye!" in out
        results.append((lang, "input", ok, dt))

        print(f"\n===== {lang}: stop right away")
        st, out, errs, dt = lc.run(lang, f"{d}/reynard_events.{ext}", [(0.05, {"type": "interrupt"})], timeout=60)
        results.append((lang, "stop at start", any(e["ename"] == "KeyboardInterrupt" for e in errs), dt))

    print("\n===== results")
    for lang, name, ok, dt in results:
        print(f"{'PASS' if ok else 'FAIL'}  {lang:<11} {name:<16} {dt:6.1f} s")
    sys.exit(0 if all(r[2] for r in results) else 1)


if __name__ == "__main__":
    main()
