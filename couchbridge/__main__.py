"""First run pairs a TV. Later runs reuse the pairing and local key map."""

import argparse
import fcntl
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from Xlib.error import ConnectionClosedError, DisplayError

from . import __version__, relay, setup
from .keyboard import Keyboard

ROOT = Path(__file__).resolve().parent.parent
CONFIG = Path.home() / ".config/couchbridge"
KEYS = CONFIG / "keys.conf"
PAIRING = CONFIG / "tv.json"


def main():
    parser = argparse.ArgumentParser(
        prog="couchbridge",
        description="Pair on first run, then send remote buttons to the focused X11 window. Press Ctrl+C to stop.",
    )
    parser.add_argument(
        "--version", action="version", version="CouchBridge " + __version__
    )
    parser.add_argument(
        "command",
        nargs="?",
        choices=["setup"],
        help="Repeat TV setup and start listening",
    )
    args = parser.parse_args()
    if os.environ.get("XDG_SESSION_TYPE") == "wayland" or not os.environ.get("DISPLAY"):
        raise ValueError("Run this from an X11 desktop. Wayland is unsupported.")
    os.umask(0o077)
    CONFIG.mkdir(exist_ok=True, parents=True)
    with (CONFIG / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("CouchBridge is already running.") from None
        if not KEYS.exists():
            shutil.copyfile(ROOT / "keys.conf", KEYS)
        print(f"Edit {KEYS} to change shortcuts. Keys go to the focused window.")
        keyboard = Keyboard(KEYS)
        if args.command == "setup" or not PAIRING.exists():
            cfg = setup.setup(ROOT / "build/CouchBridge.apk")
            relay.serve(cfg)
            tmp = PAIRING.with_suffix(".tmp")
            tmp.write_text(json.dumps(cfg, indent=2) + "\n")
            tmp.replace(PAIRING)
        else:
            cfg = json.loads(PAIRING.read_text())
        relay.run(cfg, keyboard)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (
        OSError,
        ValueError,
        KeyError,
        EOFError,
        DisplayError,
        ConnectionClosedError,
        subprocess.SubprocessError,
    ) as exc:
        sys.exit(f"CouchBridge: {exc}")
