"""Bounded key handoff. The TV has final say on whether a key was consumed."""

import logging
import time
from concurrent.futures import ThreadPoolExecutor

from . import player, tv


def action(config, target, button):
    if not target or button not in player.BASE:
        return None
    mode = target[0]
    if mode not in player.MAPS:
        return None
    mapped = config.get("bindings", {}).get(mode, {}).get(button, button)
    return mapped if mapped in player.MAPS[mode] else None


def handle(conn, stream, cfg, pool, testing=False):
    line = tv.receive(stream)
    start = time.monotonic()
    if line == "PING":
        ready = (testing or player.foreground() is not None) and tv.matches(cfg)
        conn.sendall(b"READY\n" if ready else b"IDLE\n")
        return
    kind, _, key = line.partition(" ")
    if kind != "KEY" or key not in player.BASE:
        raise ConnectionError("Unexpected remote message")
    check = pool.submit(tv.matches, cfg)
    target = None if testing else player.foreground()
    mapped = key if testing else action(cfg, target, key)
    allowed = check.result() and mapped and time.monotonic() - start < 0.27
    conn.sendall(b"ALLOW\n" if allowed else b"PASS\n")
    reply = tv.receive(stream)
    if reply not in ("SEND", "DROP"):
        raise ConnectionError("Unexpected remote reply")
    if allowed and reply == "SEND" and time.monotonic() - start < 0.36:
        if testing:
            return key
        player.send(target, mapped)


def serve(cfg, testing=False):
    tv.reconnect(cfg)
    with (
        tv.companion(cfg["serial"]) as (conn, stream, remotes),
        ThreadPoolExecutor(1) as pool,
    ):
        chosen = [token for token in cfg["remotes"] if token in remotes]
        if not chosen:
            raise ConnectionError(
                "Selected remote not connected. Wake it and run setup if necessary."
            )
        conn.sendall(("USE " + ",".join(chosen) + "\n").encode("ascii"))
        logging.info("TV companion connected")
        if testing:
            print(
                "Switch to the selected HDMI input. Press OK within 35 seconds to test. No PC keys will be sent.",
                flush=True,
            )
        end = time.monotonic() + 35
        while True:
            key = handle(conn, stream, cfg, pool, testing)
            if testing:
                if key:
                    print("Received", key, flush=True)
                    if key == "OK":
                        return
                if time.monotonic() > end:
                    raise TimeoutError(
                        "No OK received. Check HDMI, the selected remote and TV menus."
                    )


def run(cfg):
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    delay = 1
    while True:
        start = time.monotonic()
        try:
            serve(cfg)
        except (OSError, ValueError) as exc:
            if time.monotonic() - start > 10:
                delay = 1
            logging.warning("%s. Retrying in %ds", exc, delay)
            time.sleep(delay)
            delay = min(15, delay * 2)
