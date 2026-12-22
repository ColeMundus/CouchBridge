"""Only consume a remote press when the selected HDMI input is active."""

import logging
import time

from . import tv


def handle(conn, stream, cfg, keyboard):
    line = tv.receive(stream)
    start = time.monotonic()
    if line == "PING":
        conn.sendall(b"READY\n" if tv.matches(cfg) else b"IDLE\n")
        return
    kind, _, button = line.partition(" ")
    if kind != "KEY":
        raise ConnectionError("Unexpected remote message")
    try:
        stroke = button == "OK" if keyboard is None else keyboard.prepare(button)
    except (OSError, ValueError) as exc:
        logging.warning("%s", exc)
        stroke = None
    allowed = stroke and tv.matches(cfg) and time.monotonic() - start < 0.27
    conn.sendall(b"ALLOW\n" if allowed else b"PASS\n")
    # The TV cancels late replies. Never replay a press after a timeout.
    if tv.receive(stream) == "SEND" and allowed and time.monotonic() - start < 0.36:
        if keyboard is None:
            return True
        keyboard.send(stroke)


def serve(cfg, keyboard=None):
    tv.reconnect(cfg)
    with tv.companion(cfg["serial"]) as (conn, stream, remotes):
        chosen = [r for r in cfg["remotes"] if r in remotes]
        if not chosen:
            raise ConnectionError("Wake the selected remote or run couchbridge setup.")
        conn.sendall(("USE " + ",".join(chosen) + "\n").encode("ascii"))
        if keyboard is None:
            print("Press OK on the TV remote to finish setup.", flush=True)
        else:
            print(f"Connected on HDMI {cfg['port']}. Press Ctrl+C to stop.", flush=True)
        end = time.monotonic() + 35
        while True:
            if handle(conn, stream, cfg, keyboard):
                return
            if keyboard is None and time.monotonic() > end:
                raise TimeoutError(
                    "No OK received. Check the HDMI input and selected remote."
                )


def run(cfg, keyboard):
    delay = 1
    while True:
        start = time.monotonic()
        try:
            serve(cfg, keyboard)
        except (OSError, ValueError) as exc:
            if time.monotonic() - start > 10:
                delay = 1
            logging.warning("%s. Retrying in %ds", exc, delay)
            time.sleep(delay)
            delay = min(15, delay * 2)
