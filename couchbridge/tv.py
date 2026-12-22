"""Read a TV session through Android's existing, locally authorized ADB server."""

import base64
import contextlib
import re
import socket
import subprocess
from dataclasses import dataclass

PACKAGE = "io.github.couchbridge.tv"
SERVICE = "io.github.couchbridge.v1"
# Both helpers write short lines to the same pipe. The order is immaterial.
CHECK = """(dumpsys tv_input | grep -E '^[ ]*(inputId|sessionToken|mainSessionToken):') &
dumpsys window displays | grep 'mCurrentFocus='
wait"""
PORT_PATTERN = r"TvInputHardwareInfo \{id=(\d+),[^}]*?hdmi_port=(\d+)[,}]"


def adb(*args, timeout=10):
    try:
        p = subprocess.run(
            ["adb", *args],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as e:
        raise TimeoutError("ADB timed out") from e
    if p.returncode:
        raise ConnectionError(
            (p.stderr or p.stdout or "ADB command failed").strip()[:400]
        )
    return p.stdout.strip()


def shell(serial, *args, timeout=10):
    return adb("-s", serial, "shell", *args, timeout=timeout)


def discover():
    """Offer only devices already visible to ADB or advertising wireless debugging."""
    entries = {}
    for line in adb("devices", "-l").splitlines():
        item = line.split()
        if len(item) > 1 and item[1] == "device":
            model = next(
                (s[6:] for s in item if s.startswith("model:")), "USB or network"
            )
            entries[item[0]] = model.replace("_", " ")
    try:
        for line in adb("mdns", "services", timeout=3).splitlines():
            fields = line.split()
            if len(fields) == 3 and fields[1].rstrip(".") == "_adb-tls-connect._tcp":
                entries.setdefault(fields[2], "Wireless debugging")
    except OSError:
        pass
    return entries


def identity(serial):
    return shell(serial, "settings", "get", "secure", "android_id", timeout=4)


def reconnect(cfg):
    serial = cfg["serial"]
    try:
        current = identity(serial)
    except OSError:
        if ":" not in serial or serial.endswith("._tcp"):
            raise
        adb("connect", serial, timeout=6)
        current = identity(serial)
    if current != cfg["device"]:
        raise ConnectionError("The TV changed. Run couchbridge setup.")


def ports(dump):
    ids = dict(re.findall(r"^\s*(\d+): (\S+/\S+)\s*$", dump, re.M))
    return {
        int(n): ids[k]
        for k, n in re.findall(PORT_PATTERN, dump)
        if k in ids and int(n) > 0
    }


@dataclass(frozen=True)
class Session:
    source: str
    window: str


def parse(dump):
    sources = {}
    source = main = None
    windows = re.findall(r"mCurrentFocus=Window\{[^}\n]*?\s([\w.$]+/[\w.$]+)\}", dump)
    if len(windows) != 1:
        return None
    for line in dump.splitlines():
        name, _, value = line.strip().partition(": ")
        if name == "inputId":
            source = value
        elif name == "sessionToken" and source:
            sources[value] = source
            source = None
        elif name == "mainSessionToken":
            main = value
    if main and main != "null" and main in sources:
        return Session(sources[main], windows[0])
    return None


def session(serial, timeout=2):
    return parse(adb("-s", serial, "exec-out", CHECK, timeout=timeout))


def matches(cfg):
    try:
        return session(cfg["serial"], 0.245) == Session(cfg["input"], cfg["window"])
    except OSError:
        return False


def receive(stream):
    line = stream.readline(1025)
    if not line or len(line) > 1024 or not line.endswith(b"\n"):
        raise ConnectionError("TV companion disconnected")
    return line[:-1].decode("ascii")


@contextlib.contextmanager
def companion(serial):
    """Use a device-local socket, without public or forwarded TCP ports."""
    with socket.create_connection(("127.0.0.1", 5037), timeout=4) as conn:
        for msg in ("host:transport:" + serial, "localabstract:" + SERVICE):
            data = msg.encode("ascii")
            conn.sendall(b"%04x" % len(data) + data)
            if conn.recv(4, socket.MSG_WAITALL) != b"OKAY":
                raise ConnectionError(
                    "Enable CouchBridge under Accessibility on the TV."
                )
        conn.settimeout(6)
        with conn.makefile("rb") as stream:
            if receive(stream) != "COUCHBRIDGE 1":
                raise ConnectionError("Unexpected TV companion version")
            remotes = {}
            for _ in range(100):
                line = receive(stream)
                if line == "END":
                    break
                m = re.fullmatch(r"DEVICE ([\w.:-]{1,128}) ([A-Za-z0-9+/=]+)", line)
                if not m:
                    raise ConnectionError("Unexpected device record")
                label = base64.b64decode(m[2], validate=True).decode("utf-8", "replace")
                remotes[m[1]] = "".join(c for c in label if c.isprintable())
            else:
                raise ConnectionError("Too many input devices")
            yield conn, stream, remotes
