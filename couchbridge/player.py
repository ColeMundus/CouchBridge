"""HTPC side. Only accept a fixed set of named controls and known foreground apps."""

import os
import re
import subprocess

os.environ.setdefault(
    "DBUS_SESSION_BUS_ADDRESS", "unix:path=/run/user/%s/bus" % os.getuid()
)

CLASSES = {
    "mpv": "mpv",
    "vlc": "vlc",
    "plex htpc": "plex",
    "plexhtpc": "plex",
    "plex-htpc": "plex",
    "tv.plex.plexhtpc": "plex",
    "helium": "browser",
    "net.imput.helium": "browser",
    "chromium": "browser",
    "google-chrome": "browser",
    "firefox": "browser",
    "brave-browser": "browser",
}
BASE = dict(
    UP="Up",
    DOWN="Down",
    LEFT="Left",
    RIGHT="Right",
    OK="Return",
    BACK="Escape",
    PGUP="Page_Up",
    PGDN="Page_Down",
    TOGGLE="space",
    PLAY="XF86AudioPlay",
    PAUSE="XF86AudioPause",
    REW="Left",
    FF="Right",
    NEXT="XF86AudioNext",
    PREV="XF86AudioPrev",
)
MAPS = {
    "plex": BASE,
    "mpv": dict(BASE, OK="space", NEXT="greater", PREV="less"),
    "vlc": dict(BASE, OK="space", REW="alt+Left", FF="alt+Right", NEXT="n", PREV="p"),
    "browser": dict(
        BASE, LEFT="shift+Tab", RIGHT="Tab", BACK="alt+Left", TOGGLE="XF86AudioPlay"
    ),
}
MEDIA = dict(
    TOGGLE="PlayPause",
    OK="PlayPause",
    PLAY="Play",
    PAUSE="Pause",
    NEXT="Next",
    PREV="Previous",
    FF="Seek",
    REW="Seek",
    RIGHT="Seek",
    LEFT="Seek",
)


def run(*args):
    return subprocess.check_output(
        args, text=True, stderr=subprocess.DEVNULL, timeout=0.4
    ).strip()


def foreground():
    try:
        win = run("xdotool", "getactivewindow")
        props = run(
            "xprop", "-id", win, "WM_CLASS", "_NET_WM_PID", "_NET_WM_WINDOW_TYPE"
        )
        cls = re.search(r'WM_CLASS\(STRING\) = "[^"]*", "([^"]+)"', props)
        pid = re.search(r"_NET_WM_PID\(CARDINAL\) = (\d+)", props)
        if (
            not cls
            or not pid
            or re.search(r"_TYPE_(DIALOG|UTILITY|MENU|POPUP_MENU|SPLASH)", props)
        ):
            return None
        mode = CLASSES.get(cls[1].lower())
        return (mode, win, int(pid[1])) if mode else None
    except (OSError, subprocess.SubprocessError):
        return None


paused_by_remote = None


def browser_media(pid, key):
    """Use the active browser's media session to avoid sending Space to a form."""
    global paused_by_remote
    resume = paused_by_remote == pid and key == "OK"
    paused_by_remote = None
    if key not in MEDIA:
        return False
    from gi.repository import Gio, GLib

    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION)

        def call(name, path, iface, fn, params=None):
            return bus.call_sync(
                name,
                path,
                iface,
                fn,
                params,
                None,
                Gio.DBusCallFlags.NO_AUTO_START,
                120,
                None,
            ).unpack()

        def dbus(fn, params=None):
            return call(
                "org.freedesktop.DBus",
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus",
                fn,
                params,
            )[0]

        for name in dbus("ListNames"):
            if not name.startswith("org.mpris.MediaPlayer2."):
                continue
            if dbus("GetConnectionUnixProcessID", GLib.Variant("(s)", (name,))) != pid:
                continue
            path = "/org/mpris/MediaPlayer2"
            iface = "org.mpris.MediaPlayer2.Player"
            state = call(
                name,
                path,
                "org.freedesktop.DBus.Properties",
                "Get",
                GLib.Variant("(ss)", (iface, "PlaybackStatus")),
            )[0]
            if state not in ("Playing", "Paused"):
                continue
            # Once paused, let the arrows and Enter navigate the web page again.
            if key in ("LEFT", "RIGHT", "OK") and state != "Playing" and not resume:
                continue
            arg = None
            if MEDIA[key] == "Seek":
                seconds = 10 if key in ("RIGHT", "FF") else -10
                arg = GLib.Variant("(x)", (seconds * 1000000,))
            call(name, path, iface, MEDIA[key], arg)
            if state == "Playing" and key in ("OK", "TOGGLE", "PAUSE"):
                paused_by_remote = pid
            return True
    except GLib.Error:
        pass
    return False


def send(target, key):
    if not target or target != foreground():
        return False
    mode, win, pid = target
    stroke = MAPS[mode].get(key)
    if not stroke:
        return False
    try:
        if run("xdotool", "getactivewindow") != win:
            return False
        # Do not send keys into the desktop while a physical modifier is held.
        import gi

        gi.require_version("Gdk", "3.0")
        from gi.repository import Gdk

        display = Gdk.Display.get_default()
        if not display:
            return False
        mods = Gdk.Keymap.get_for_display(display).get_modifier_state()
        blocked = (
            Gdk.ModifierType.SHIFT_MASK
            | Gdk.ModifierType.CONTROL_MASK
            | Gdk.ModifierType.MOD1_MASK
            | Gdk.ModifierType.MOD4_MASK
        )
        if mods & blocked:
            return False
        if foreground() != target:
            return False
        if mode == "browser" and browser_media(pid, key):
            return True
        if run("xdotool", "getactivewindow") != win:
            return False
        run("xdotool", "key", "--delay", "10", stroke)
        return True
    except (OSError, subprocess.SubprocessError):
        return False
