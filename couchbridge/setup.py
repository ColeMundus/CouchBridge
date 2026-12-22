"""Interactive calibration. Learn the actual, selected HDMI session, not a port guessed from its name."""

import re
import subprocess
import time
from pathlib import Path

from . import tv


def menu(items, multiple=False):
    for n, label in enumerate(items, 1):
        print(f"  {n}. {label}")
    while True:
        answer = input(
            "Choose number(s), separated by commas > "
            if multiple
            else "Choose number > "
        )
        values = answer.split(",") if multiple else [answer]
        if all(v.strip().isdigit() and 0 < int(v) <= len(items) for v in values):
            return [int(v) - 1 for v in values]


def endpoint(prompt):
    address = input(prompt + " (IP:port) > ").strip()
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]*:[1-9][0-9]{0,4}", address):
        raise ValueError(
            "Use the address and port displayed by the TV, for example 192.0.2.1:5555."
        )
    return address


def select_tv():
    print("Enable developer options and wireless or network debugging on your TV.")
    devices = tv.discover()
    choices = [f"{model}  ({key})" for key, model in devices.items()]
    choices += ["Enter a TV address", "Pair using a wireless debugging code"]
    index = menu(choices)[0]
    if index < len(devices):
        serial = list(devices)[index]
        if devices[serial] != "Wireless debugging":
            return serial
    else:
        if index == len(devices) + 1:
            address = endpoint("Pairing address from the TV")
            subprocess.run(["adb", "pair", address], check=True)
            print(
                "Use the main wireless debugging screen for the connection port. It can differ from the pairing port."
            )
        serial = endpoint("Connection address")
    print("Approve this computer on the TV if prompted.")
    print(tv.adb("connect", serial))
    return serial


def calibrate(serial):
    print(
        "Switch your TV to the HDMI port showing this computer and close all TV menus."
    )
    input("When you see this terminal on the TV, press Enter > ")
    dump = tv.shell(serial, "dumpsys", "tv_input")
    candidates = tv.ports(dump)
    current = tv.session(serial)
    if not current or current.source not in candidates.values():
        raise ValueError(
            "No active physical HDMI session found. Check TV input and close menus. This firmware may be unsupported."
        )
    port = next(n for n, value in candidates.items() if current.source == value)
    print(f"Detected HDMI {port} with {current.window}.")
    if input("Use this input? [Y/n] ").strip().lower() not in ("", "y", "yes"):
        raise ValueError("Setup cancelled. Switch inputs and run setup again.")
    if tv.session(serial) != current:
        raise ValueError("The TV changed input or focus during setup. Run setup again.")
    return {"port": port, "window": current.window, "input": current.source}


def setup(apk, previous):
    serial = select_tv()
    device = tv.identity(serial)
    if not re.fullmatch("[a-fA-F0-9]{1,32}", device):
        raise ValueError("Cannot identify this TV. Check ADB authorization.")
    inputs = tv.ports(tv.shell(serial, "dumpsys", "tv_input"))
    if not inputs:
        raise ValueError(
            "No usable HDMI inputs detected. This version requires a compatible TV with built-in Android or Google TV."
        )
    print("HDMI ports found:", ", ".join(map(str, sorted(inputs))))
    print(
        "CouchBridge needs Accessibility to filter navigation and media buttons. It cannot read screen contents."
    )
    model = tv.shell(serial, "getprop", "ro.product.model")
    if input(
        f"Install or update the signed companion on {model} ({serial})? [y/N] "
    ).strip().lower() not in ("y", "yes"):
        raise ValueError("No installation requested.")
    if not Path(apk).is_file():
        raise ValueError(
            "Companion APK missing. Use the release bundle or build the APK first."
        )
    print(tv.adb("-s", serial, "install", "-r", str(apk), timeout=90))
    if tv.shell(serial, "getprop", "ro.product.manufacturer").lower() == "tcl":
        if input(
            "TCL can prevent background startup. Allow auto-start for CouchBridge? [Y/n] "
        ).lower() in ("", "y", "yes"):
            try:
                tv.shell(
                    serial, "cmd", "appops", "set", tv.PACKAGE, "AUTO_START", "allow"
                )
            except OSError:
                print(
                    "Check auto-start in TV settings if the companion does not start."
                )
    print(
        "On the TV, enable CouchBridge under Settings → Accessibility, "
        "then return to the PC HDMI input. You can revoke it in Accessibility at any time."
    )
    try:
        tv.shell(serial, "am", "start", "-a", "android.settings.ACCESSIBILITY_SETTINGS")
    except OSError:
        print("Open Accessibility manually on the TV.")
    input("Return to the PC HDMI input, wake the remote, then press Enter here > ")
    time.sleep(0.5)
    with tv.companion(serial) as (conn, stream, remotes):
        conn.sendall(b"QUIT\n")
    if not remotes:
        raise ValueError(
            "No compatible non-typing remote detected. Try waking the remote first."
        )
    print("Choose your remote. Select both Bluetooth and IR if you use both.")
    selected = menu(list(remotes.values()), True)
    config = {
        "device": device,
        "serial": serial,
        "remotes": [list(remotes)[i] for i in selected],
        "bindings": previous.get("bindings", {}),
    }
    config.update(calibrate(serial))
    return config
