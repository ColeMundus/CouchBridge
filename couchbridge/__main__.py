"""CouchBridge command line and per-user service management."""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import __version__, player, relay, setup, tv

HOME = Path.home()
DATA = HOME / ".local/share/couchbridge/app"
BIN = HOME / ".local/bin/couchbridge"
CONFIG = HOME / ".config/couchbridge/config.json"
LOGIN = HOME / ".config/autostart/couchbridge.desktop"
UNIT = "couchbridge.service"


def save(cfg):
    CONFIG.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
    tmp = CONFIG.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2) + "\n")
    tmp.chmod(0o600)
    tmp.replace(CONFIG)


def load():
    if not CONFIG.exists():
        raise ValueError("Run couchbridge setup first.")
    return json.loads(CONFIG.read_text())


def running():
    return (
        subprocess.run(["systemctl", "--user", "is-active", "--quiet", UNIT]).returncode
        == 0
    )


def stop():
    if running():
        subprocess.run(["systemctl", "--user", "stop", UNIT], check=True)


def desktop():
    if os.environ.get("XDG_SESSION_TYPE") == "wayland" or not os.environ.get("DISPLAY"):
        raise ValueError(
            "Use a local Linux X11 session. Wayland is not supported in this preview."
        )
    for tool in ("adb", "xprop", "xdotool", "systemd-run", "systemctl"):
        if not shutil.which(tool):
            raise ValueError(f"Missing {tool}. See the installation guide.")
    import gi

    gi.require_version("Gdk", "3.0")
    subprocess.run(
        ["xprop", "-root", "_NET_ACTIVE_WINDOW"], stdout=subprocess.DEVNULL, check=True
    )


def start():
    desktop()
    load()
    if running():
        return
    args = [
        "systemd-run",
        "--user",
        "--collect",
        "--unit=" + UNIT,
        "--property=Restart=on-failure",
        "--property=RestartSec=5",
    ]
    for name in (
        "HOME",
        "DISPLAY",
        "XAUTHORITY",
        "XDG_SESSION_TYPE",
        "DBUS_SESSION_BUS_ADDRESS",
    ):
        if name in os.environ:
            args.append("--setenv=" + name + "=" + os.environ[name])
    subprocess.run([*args, str(BIN), "run"], check=True)


def login():
    LOGIN.parent.mkdir(parents=True, exist_ok=True)
    path = str(BIN).replace("%", "%%")
    for special in ("\\", '"', "$", "`"):
        path = path.replace(special, "\\" + special)
    path = path.replace("\\", "\\\\")
    LOGIN.write_text(f"""[Desktop Entry]
Name=CouchBridge
Type=Application
Comment=Control media apps with the selected TV remote
Exec="{path}" start
Terminal=false
""")


def doctor():
    desktop()
    print("✓ X11 and desktop tools")
    cfg = load()
    tv.reconnect(cfg)
    print("✓ Paired TV reachable")
    print(
        f"HDMI {cfg['port']} is",
        "active" if tv.matches(cfg) else "inactive or covered by a TV menu",
    )
    print("Service", "running" if running() else "stopped")
    print("Login startup", "enabled" if LOGIN.exists() else "disabled")
    if not running():
        with tv.companion(cfg["serial"]) as (conn, _, devices):
            conn.sendall(b"QUIT\n")
            print("✓ Companion online")
            if not set(devices).intersection(cfg["remotes"]):
                raise ValueError("Wake or reselect your remote.")
            print("✓ Selected remote present")
    else:
        print(
            "For live connection details run journalctl --user -u couchbridge.service -n 10"
        )


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(
        prog="couchbridge", description="Use a TV remote with your media PC"
    )
    parser.add_argument(
        "--version", action="version", version="CouchBridge " + __version__
    )
    subs = parser.add_subparsers(dest="cmd", required=True)
    for cmd, helptext in dict(
        setup="Pair a TV and select an HDMI input",
        test="Verify the OK button without sending PC keys",
        start="Start the user service",
        stop="Stop until next login",
        run="Run in the foreground",
        doctor="Check dependencies and connection",
        uninstall="Remove desktop files and optionally the paired TV app",
    ).items():
        subs.add_parser(cmd, help=helptext)
    sub = subs.add_parser("bind", help="Remap a button for a player")
    sub.add_argument("mode", choices=player.MAPS)
    sub.add_argument("button", choices=player.BASE)
    sub.add_argument("action", choices=[*player.BASE, "OFF", "DEFAULT"])
    sub = subs.add_parser("autostart", help="Choose whether to start at desktop login")
    sub.add_argument("state", choices=["on", "off"])
    args = parser.parse_args()
    if args.cmd == "run":
        desktop()
        relay.run(load())
    elif args.cmd == "autostart":
        if args.state == "on":
            login()
        else:
            LOGIN.unlink(missing_ok=True)
    elif args.cmd == "start":
        start()
    elif args.cmd == "stop":
        stop()
    elif args.cmd == "doctor":
        doctor()
    elif args.cmd == "bind":
        cfg = load()
        buttons = cfg.setdefault("bindings", {}).setdefault(args.mode, {})
        if args.action == "DEFAULT":
            buttons.pop(args.button, None)
        else:
            buttons[args.button] = args.action
        save(cfg)
        if running():
            stop()
            start()
    elif args.cmd == "uninstall":
        stop()
        LOGIN.unlink(missing_ok=True)
        if CONFIG.exists() and input(
            "Also remove CouchBridge from the paired TV? [y/N] "
        ).lower() in ("y", "yes"):
            cfg = load()
            tv.reconnect(cfg)
            print(tv.adb("-s", cfg["serial"], "uninstall", tv.PACKAGE))
        CONFIG.unlink(missing_ok=True)
        if DATA.exists():
            shutil.rmtree(DATA)
        BIN.unlink(missing_ok=True)
        print(
            "Removed CouchBridge. ADB pairing and any developer signing keys are unchanged."
        )
    else:
        desktop()
        was_running = running()
        stop()
        try:
            if args.cmd == "setup":
                cfg = setup.setup(
                    DATA / "CouchBridge.apk", load() if CONFIG.exists() else {}
                )
            else:
                cfg = load()
            relay.serve(cfg, testing=True)
            if args.cmd == "setup":
                save(cfg)
        finally:
            if was_running:
                start()
        if args.cmd == "setup":
            if input("Start CouchBridge at desktop login? [Y/n] ").lower() in (
                "",
                "y",
                "yes",
            ):
                login()
            else:
                LOGIN.unlink(missing_ok=True)
            start()
            print("Ready. Open mpv or a browser and try the remote.")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        sys.exit("Cancelled.")
    except (
        OSError,
        ValueError,
        KeyError,
        ImportError,
        subprocess.SubprocessError,
    ) as exc:
        sys.exit(f"CouchBridge: {exc}")
