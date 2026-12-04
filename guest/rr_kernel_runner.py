"""Minimal Jupyter-like kernel running inside the v86 Linux guest.

The browser connects to this process through the v86 virtual network (emulator.network_adapter.connect(port)).
Messages are newline-delimited JSON in both directions.

Browser -> guest:
    {"type": "execute", "id": str, "code": str, "silent": bool}
    {"type": "complete", "id": str, "code": str, "cursor_pos": int}
    {"type": "inspect", "id": str, "code": str, "cursor_pos": int, "detail_level": int}
    {"type": "interrupt"}
    {"type": "ping", "id": str}
    {"type": "put_file", "id": str, "path": str, "data": base64 str}       (relative to the work directory)
    {"type": "list_files", "id": str}
    {"type": "get_file", "id": str, "path": str}

Guest -> browser:
    {"type": "hello", "python": str, "ipython": str}
    {"type": "status", "id": str, "state": "busy"|"idle"}
    {"type": "stream", "id": str, "name": "stdout"|"stderr", "text": str}
    {"type": "display_data", "id": str, "data": {...}, "metadata": {...}, "transient": {...}, "update": bool}
    {"type": "execute_result", "id": str, "execution_count": int, "data": {...}, "metadata": {...}}
    {"type": "error", "id": str, "ename": str, "evalue": str, "traceback": [str]}
    {"type": "execute_reply", "id": str, "status": "ok"|"error"|"aborted", "execution_count": int}
    {"type": "complete_reply", "id": str, "matches": [...], "cursor_start": int, "cursor_end": int}
    {"type": "inspect_reply", "id": str, "found": bool, "data": {...}}
    {"type": "pong", "id": str}
    {"type": "file_reply", "id": str, "ok": bool, "error": str, "files": [[path, mtime, size]...], "data": base64}

Code runs on the main thread of this process, so ordinary blocking Python (threads, time.sleep, synchronous
Robot Raconteur calls) works. Interrupts are delivered as SIGINT to the process.
"""

import json
import os
import queue
import signal
import socket
import sys
import threading
import time
import traceback

PORT = int(os.environ.get("RR_KERNEL_PORT", "9100"))
WORK_DIR = os.path.realpath(os.environ.get("RR_KERNEL_WORKDIR", "/root/work"))
MAX_SYNC_FILE_SIZE = 20 * 1024 * 1024
DEBUG = bool(os.environ.get("RR_KERNEL_DEBUG"))
MAIN_THREAD_ID = threading.main_thread().ident


def debug(msg):
    if DEBUG:
        sys.__stderr__.write(f"[{time.monotonic():.3f}] {msg}\n")
        sys.__stderr__.flush()


class Channel:
    """One connected browser. Sends are thread safe because user code may print from other threads."""

    def __init__(self, sock):
        self.sock = sock
        self.lock = threading.Lock()
        self.closed = False

    def send(self, msg):
        data = (json.dumps(msg, default=str) + "\n").encode("utf-8")
        with self.lock:
            if self.closed:
                return
            try:
                self.sock.sendall(data)
            except OSError:
                self.closed = True


class Router:
    """Routes output to the currently connected channel, tagged with the current request id."""

    def __init__(self):
        self.channel = None
        self.current_id = None

    def send(self, msg):
        ch = self.channel
        if ch is not None:
            ch.send(msg)


router = Router()


class StdinState:
    """input() support: the main thread sends input_request and waits for the browser's input_reply."""

    def __init__(self):
        self.allowed = False
        self.lock = threading.Lock()
        self.event = None
        self.value = None
        self.channel = None

    def reply(self, channel, value):
        with self.lock:
            if self.event is not None and channel is self.channel:
                self.value = value
                self.event.set()

    def disconnect(self, channel):
        with self.lock:
            if self.event is not None and channel is self.channel:
                self.value = None
                self.event.set()


stdin_state = StdinState()


def _read_stdin(prompt, password):
    from IPython.core.error import StdinNotImplementedError
    if not stdin_state.allowed or router.channel is None:
        raise StdinNotImplementedError("input() is not available in this context")
    sys.stdout.flush()
    sys.stderr.flush()
    ev = threading.Event()
    with stdin_state.lock:
        stdin_state.event = ev
        stdin_state.value = None
        stdin_state.channel = router.channel
    try:
        router.send({"type": "input_request", "id": router.current_id, "prompt": str(prompt),
                     "password": bool(password)})
        # Short waits keep the main thread responsive to KeyboardInterrupt
        while not ev.wait(0.2):
            if stdin_state.channel is None or stdin_state.channel.closed:
                break
        value = stdin_state.value
    finally:
        with stdin_state.lock:
            stdin_state.event = None
            stdin_state.channel = None
    if value is None:
        raise EOFError("stdin closed")
    return value


def raw_input(prompt=""):
    return _read_stdin(prompt, False)


def getpass_input(prompt="Password: ", stream=None):
    return _read_stdin(prompt, True)


class StreamWriter:
    def __init__(self, name, fallback):
        self.name = name
        self.fallback = fallback
        self.encoding = "utf-8"
        self.errors = "replace"

    def write(self, text):
        if not isinstance(text, str):
            text = str(text)
        if text:
            if router.channel is None:
                self.fallback.write(text)
            else:
                router.send({"type": "stream", "id": router.current_id, "name": self.name, "text": text})
        return len(text)

    def writelines(self, lines):
        for line in lines:
            self.write(line)

    def flush(self):
        pass

    def isatty(self):
        return False

    def fileno(self):
        return self.fallback.fileno()

    @property
    def closed(self):
        return False

    def writable(self):
        return True

    def readable(self):
        return False


def make_shell():
    from IPython.core.interactiveshell import InteractiveShell
    from IPython.core.displaypub import DisplayPublisher
    from IPython.core.displayhook import DisplayHook

    class BridgeDisplayPublisher(DisplayPublisher):
        def publish(self, data, metadata=None, source=None, *, transient=None, update=False, **kwargs):
            router.send({"type": "display_data", "id": router.current_id, "data": data,
                         "metadata": metadata or {}, "transient": transient or {}, "update": bool(update)})

        def clear_output(self, wait=False):
            router.send({"type": "clear_output", "id": router.current_id, "wait": bool(wait)})

    class BridgeDisplayHook(DisplayHook):
        def start_displayhook(self):
            self._data = None

        def write_output_prompt(self):
            pass

        def write_format_data(self, format_dict, md_dict=None):
            self._data = (format_dict, md_dict or {})

        def finish_displayhook(self):
            if self._data is not None:
                format_dict, md_dict = self._data
                router.send({"type": "execute_result", "id": router.current_id,
                             "execution_count": self.shell.execution_count, "data": format_dict,
                             "metadata": md_dict})
            self._data = None

    class BridgeShell(InteractiveShell):
        def _showtraceback(self, etype, evalue, stb):
            router.send({"type": "error", "id": router.current_id, "ename": getattr(etype, "__name__", str(etype)),
                         "evalue": str(evalue), "traceback": list(stb)})

        def enable_gui(self, gui=None):
            pass

    from traitlets.config import Config
    config = Config()
    # The SQLite history database would be written on every cell through the slow 9p filesystem
    config.HistoryManager.hist_file = ":memory:"
    shell = BridgeShell.instance(config=config, colors="Linux")
    shell.display_pub = BridgeDisplayPublisher(shell=shell)
    shell.displayhook = BridgeDisplayHook(shell=shell)
    shell.display_trap.hook = shell.displayhook
    # Show matplotlib figures inline as PNG (like %matplotlib inline in Jupyter)
    try:
        shell.enable_matplotlib("inline")
    except Exception as e:
        os.environ.setdefault("MPLBACKEND", "Agg")
        sys.__stderr__.write(f"matplotlib inline backend not available: {e}\n")
    return shell


def _work_path(rel):
    path = os.path.realpath(os.path.join(WORK_DIR, rel))
    if path != WORK_DIR and not path.startswith(WORK_DIR + os.sep):
        raise ValueError("path outside the work directory")
    return path


def handle_file_request(channel, msg):
    """File sync with the JupyterLite file browser. Runs on the reader thread, so it works during execution."""
    import base64
    reply = {"type": "file_reply", "id": msg.get("id"), "ok": True}
    try:
        t = msg["type"]
        if t == "put_file":
            path = _work_path(msg["path"])
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(base64.b64decode(msg.get("data", "")))
            if "mtime" in msg:
                os.utime(path, (msg["mtime"], msg["mtime"]))
        elif t == "list_files":
            files = []
            for root, dirs, names in os.walk(WORK_DIR):
                dirs[:] = [d for d in dirs if not d.startswith(".") and d != "__pycache__"]
                for n in names:
                    if n.startswith("."):
                        continue
                    full = os.path.join(root, n)
                    try:
                        st = os.stat(full)
                    except OSError:
                        continue
                    files.append([os.path.relpath(full, WORK_DIR), st.st_mtime, st.st_size])
                if len(files) > 2000:
                    break
            reply["files"] = files
        elif t == "get_file":
            path = _work_path(msg["path"])
            if os.path.getsize(path) > MAX_SYNC_FILE_SIZE:
                raise ValueError("file too large to sync")
            with open(path, "rb") as f:
                reply["data"] = base64.b64encode(f.read()).decode("ascii")
    except Exception as e:
        reply["ok"] = False
        reply["error"] = f"{type(e).__name__}: {e}"
    channel.send(reply)


def reader_thread(channel, requests):
    buf = b""
    sock = channel.sock
    try:
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                if not line.strip():
                    continue
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                t = msg.get("type")
                if t == "interrupt":
                    debug("interrupt received")
                    # Signal the main thread directly so a blocking call in it (sleep, select) returns EINTR
                    signal.pthread_kill(MAIN_THREAD_ID, signal.SIGINT)
                elif t == "ping":
                    channel.send({"type": "pong", "id": msg.get("id")})
                elif t == "input_reply":
                    stdin_state.reply(channel, str(msg.get("value", "")))
                elif t in ("put_file", "list_files", "get_file"):
                    handle_file_request(channel, msg)
                else:
                    requests.put((channel, msg))
    except OSError:
        pass
    finally:
        channel.closed = True
        stdin_state.disconnect(channel)
        requests.put((channel, {"type": "_disconnect"}))


def accept_thread(server, requests):
    while True:
        sock, _ = server.accept()
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        ch = Channel(sock)
        # The newest connection takes over output (a page reload reconnects)
        old = router.channel
        router.channel = ch
        if old is not None:
            old.closed = True
            try:
                old.sock.close()
            except OSError:
                pass
        import IPython
        ch.send({"type": "hello", "python": sys.version, "ipython": IPython.__version__})
        threading.Thread(target=reader_thread, args=(ch, requests), daemon=True).start()


def handle_execute(shell, channel, msg):
    rid = msg.get("id")
    router.current_id = rid
    channel.send({"type": "status", "id": rid, "state": "busy"})
    status = "ok"
    count = shell.execution_count
    stdin_state.allowed = bool(msg.get("allow_stdin", False))
    try:
        result = shell.run_cell(msg.get("code", ""), store_history=not msg.get("silent", False),
                                silent=msg.get("silent", False))
        if not result.success:
            status = "error"
    except KeyboardInterrupt:
        status = "error"
        router.send({"type": "error", "id": rid, "ename": "KeyboardInterrupt", "evalue": "",
                     "traceback": ["KeyboardInterrupt"]})
    except BaseException:
        status = "error"
        router.send({"type": "error", "id": rid, "ename": "InternalError", "evalue": "",
                     "traceback": traceback.format_exc().splitlines()})
    stdin_state.allowed = False
    sys.stdout.flush()
    sys.stderr.flush()
    channel.send({"type": "execute_reply", "id": rid, "status": status,
                  "execution_count": count})
    channel.send({"type": "status", "id": rid, "state": "idle"})


def handle_complete(shell, channel, msg):
    code = msg.get("code", "")
    pos = msg.get("cursor_pos", len(code))
    try:
        # Line based completion: the IPython completer works on the text before the cursor
        line_start = code.rfind("\n", 0, pos) + 1
        line = code[line_start:pos]
        text, matches = shell.complete("", line, len(line))
        cursor_start = pos - len(text)
    except Exception:
        matches, cursor_start = [], pos
    channel.send({"type": "complete_reply", "id": msg.get("id"), "matches": list(matches),
                  "cursor_start": cursor_start, "cursor_end": pos})


def handle_inspect(shell, channel, msg):
    code = msg.get("code", "")
    pos = msg.get("cursor_pos", len(code))
    found, data = False, {}
    try:
        from IPython.utils.tokenutil import token_at_cursor
        name = token_at_cursor(code, pos)
        bundle = shell.object_inspect_mime(name, detail_level=msg.get("detail_level", 0))
        data = {"text/plain": bundle.get("text/plain", "")}
        found = True
    except Exception:
        pass
    channel.send({"type": "inspect_reply", "id": msg.get("id"), "found": found, "data": data})


def main():
    real_stdout, real_stderr = sys.stdout, sys.stderr
    shell = make_shell()
    sys.stdout = StreamWriter("stdout", real_stdout)
    sys.stderr = StreamWriter("stderr", real_stderr)
    import builtins
    import getpass
    builtins.input = raw_input
    getpass.getpass = getpass_input

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("0.0.0.0", PORT))
    server.listen(4)

    requests = queue.Queue()
    threading.Thread(target=accept_thread, args=(server, requests), daemon=True).start()
    real_stdout.write(f"rr_kernel_runner listening on port {PORT}\n")
    real_stdout.flush()

    while True:
        try:
            channel, msg = requests.get()
            t = msg.get("type")
            if channel.closed and t != "_disconnect":
                continue
            if t == "execute":
                handle_execute(shell, channel, msg)
            elif t == "complete":
                handle_complete(shell, channel, msg)
            elif t == "inspect":
                handle_inspect(shell, channel, msg)
        except KeyboardInterrupt:
            # Interrupt arrived while idle
            continue


if __name__ == "__main__":
    main()
