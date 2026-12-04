"""Terminal server for the browser sandbox: one shell on a pseudo terminal per TCP connection.

The JupyterLite extension connects through the v86 virtual network (guest port 9101) and speaks newline-delimited
JSON:

  browser -> guest   {"type": "open", "rows": 24, "cols": 80, "cwd": "sub/dir"}   (first message)
                     {"type": "stdin", "data": "ls\\r"}
                     {"type": "resize", "rows": 40, "cols": 120}
  guest -> browser   {"type": "stdout", "data": "..."}
                     {"type": "exit"}

Everything runs inside the user's own virtual machine, so the shell has full root access to it.
"""

import codecs
import fcntl
import json
import os
import pty
import select
import signal
import socket
import struct
import sys
import termios
import threading
import time

PORT = int(os.environ.get("RR_TERMINAL_PORT", "9101"))
WORK_DIR = os.environ.get("RR_KERNEL_WORKDIR", "/root/work")
SHELL = next((s for s in ("/bin/bash", "/bin/ash", "/bin/sh") if os.path.exists(s)), "/bin/sh")


def set_size(fd, rows, cols):
    try:
        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", max(1, int(rows)), max(1, int(cols)), 0, 0))
    except (OSError, ValueError, TypeError):
        pass


def start_dir(rel):
    if rel:
        path = os.path.realpath(os.path.join(WORK_DIR, str(rel).lstrip("/")))
        if (path == WORK_DIR or path.startswith(WORK_DIR + os.sep)) and os.path.isdir(path):
            return path
    return WORK_DIR if os.path.isdir(WORK_DIR) else "/root"


def wait_exit(pid, timeout):
    """Reap the shell; returns False if it is still running after timeout seconds"""
    deadline = time.monotonic() + timeout
    while True:
        try:
            done, _ = os.waitpid(pid, os.WNOHANG)
        except ChildProcessError:
            return True
        if done:
            return True
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)


def send(sock, lock, msg):
    data = (json.dumps(msg) + "\n").encode("utf-8")
    with lock:
        sock.sendall(data)


def session(sock):
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    lock = threading.Lock()
    reader = sock.makefile("rb")
    try:
        first = json.loads(reader.readline() or b"{}")
    except ValueError:
        first = {}
    cwd = start_dir(first.get("cwd"))

    pid, fd = pty.fork()
    if pid == 0:
        os.chdir(cwd)
        env = dict(os.environ, TERM="xterm-256color", HOME="/root", USER="root", LOGNAME="root", SHELL=SHELL,
                   PS1=r"\u@sandbox:\w\$ ", LANG="C.UTF-8")
        env.pop("RR_KERNEL_DEBUG", None)
        os.execve(SHELL, [os.path.basename(SHELL), "-l"], env)
    set_size(fd, first.get("rows", 24), first.get("cols", 80))

    def pump_output():
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        try:
            while True:
                r, _, _ = select.select([fd], [], [])
                try:
                    data = os.read(fd, 65536)
                except OSError:
                    break
                if not data:
                    break
                text = decoder.decode(data)
                if text:
                    send(sock, lock, {"type": "stdout", "data": text})
        except OSError:
            pass
        try:
            send(sock, lock, {"type": "exit"})
        except OSError:
            pass
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    out_thread = threading.Thread(target=pump_output, daemon=True)
    out_thread.start()
    try:
        for line in reader:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            t = msg.get("type")
            if t == "stdin":
                data = str(msg.get("data", "")).encode("utf-8")
                while data:
                    n = os.write(fd, data)
                    data = data[n:]
            elif t == "resize":
                set_size(fd, msg.get("rows", 24), msg.get("cols", 80))
    except OSError:
        pass
    finally:
        # The browser closed the terminal: end the shell and everything it started
        for sig in (signal.SIGHUP, signal.SIGKILL):
            try:
                os.killpg(pid, sig)
            except OSError:
                pass
            if wait_exit(pid, 2.0):
                break
        out_thread.join(2)
        try:
            os.close(fd)
        except OSError:
            pass
        sock.close()


def main():
    signal.signal(signal.SIGCHLD, signal.SIG_DFL)
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("0.0.0.0", PORT))
    server.listen(8)
    sys.stdout.write(f"rr_terminal_server listening on port {PORT}\n")
    sys.stdout.flush()
    while True:
        sock, _ = server.accept()
        threading.Thread(target=session, args=(sock,), daemon=True).start()


if __name__ == "__main__":
    main()
