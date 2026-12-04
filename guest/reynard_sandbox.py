"""Reynard the Robot service for the v86 browser sandbox.

Runs the unmodified reynard_the_robot simulation and Robot Raconteur service (rr+tcp://localhost:29200?service=reynard)
inside the guest. The browser renders the Reynard GUI itself, so instead of serving the web GUI over socket.io to a
browser, the GUI events are relayed as newline-delimited JSON over a TCP port (default 29210) that the page connects
to through the v86 virtual network.

Guest -> browser: {"event": "update"|"teleport"|"arm"|"say"|"color", "data": ...}
Browser -> guest: {"event": "new_message", "data": "text"}
"""

import asyncio
import json
import os
import sys
import threading
import time

RELAY_PORT = int(os.environ.get("REYNARD_RELAY_PORT", "29210"))


def main():
    from reynard_the_robot.reynard import Reynard
    from reynard_the_robot.robotraconteur import ReynardRobotRaconteurService

    reynard = Reynard("localhost", 29201)
    clients = set()

    orig_emit = reynard.socketio.emit

    def broadcast(event, data):
        line = (json.dumps({"event": event, "data": data}, default=float) + "\n").encode("utf-8")
        for w in list(clients):
            try:
                w.write(line)
            except Exception:
                clients.discard(w)

    async def emit(event, data=None, *args, **kwargs):
        broadcast(event, data)
        return await orig_emit(event, data, *args, **kwargs)

    reynard.socketio.emit = emit

    async def handle_client(reader, writer):
        clients.add(writer)
        try:
            # Send the full current state so a newly opened GUI matches the simulation
            pos = reynard._pos
            q = reynard._q
            c = reynard._color
            writer.write((json.dumps({"event": "update", "data": {"x": float(pos[0]), "y": float(pos[1]),
                                      "q1": float(q[0]), "q2": float(q[1]), "q3": float(q[2])}}) + "\n").encode())
            writer.write((json.dumps({"event": "color", "data": {"r": float(c[0]), "g": float(c[1]),
                                      "b": float(c[2])}}) + "\n").encode())
            while True:
                line = await reader.readline()
                if not line:
                    break
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if msg.get("event") == "new_message":
                    reynard._new_message_cb(None, str(msg.get("data", "")))
        except (ConnectionError, OSError):
            pass
        finally:
            clients.discard(writer)
            try:
                writer.close()
            except Exception:
                pass

    reynard.start()
    # Debug mode on a slow emulated CPU only produces "slow callback" noise
    reynard._loop.call_soon_threadsafe(reynard._loop.set_debug, False)

    async def start_relay():
        return await asyncio.start_server(handle_client, "0.0.0.0", RELAY_PORT)

    asyncio.run_coroutine_threadsafe(start_relay(), reynard._loop).result()

    rr_server = ReynardRobotRaconteurService(reynard, sys.argv)
    print(f"Reynard sandbox ready: rr+tcp://localhost:29200?service=reynard, GUI relay port {RELAY_PORT}", flush=True)

    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        rr_server.close()
        reynard.close()


if __name__ == "__main__":
    main()
