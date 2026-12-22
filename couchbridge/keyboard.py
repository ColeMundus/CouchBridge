"""Translate a local shortcut into X11 key events for the focused window."""

from Xlib import XK, X, display
from Xlib.ext import xtest

XK.load_keysym_group("xf86")
MODIFIERS = {
    "ctrl": "Control_L",
    "alt": "Alt_L",
    "shift": "Shift_L",
    "super": "Super_L",
}
ALIASES = {"enter": "Return", "esc": "Escape", "space": "space"}
BUTTONS = set(
    "UP DOWN LEFT RIGHT OK BACK PLAY_PAUSE PLAY PAUSE REWIND FAST_FORWARD "
    "NEXT PREVIOUS CHANNEL_UP CHANNEL_DOWN MENU RED GREEN YELLOW BLUE".split()
)


def parse(text):
    mappings = {}
    for number, line in enumerate(text.splitlines(), 1):
        line = line.partition("#")[0].strip()
        if not line:
            continue
        button, sep, value = line.partition("=")
        button = button.strip().upper()
        if not sep or button not in BUTTONS or button in mappings:
            raise ValueError(
                f"keys.conf line {number} needs a unique remote button and '='"
            )
        parts = [p.strip() for p in value.split("+")]
        key = parts.pop()
        mods = [m.lower() for m in parts]
        if any(m not in MODIFIERS for m in mods) or len(set(mods)) != len(mods):
            raise ValueError(f"keys.conf line {number} has invalid modifiers")
        key = ALIASES.get(key.lower(), key.lower() if len(key) == 1 else key)
        if key.startswith("XF86") and not key.startswith("XF86_"):
            key = "XF86_" + key[4:]
        if not key or not XK.string_to_keysym(key):
            raise ValueError(f"keys.conf line {number} has an unknown X11 key")
        mappings[button] = [MODIFIERS[m] for m in mods] + [key]
    return mappings


class Keyboard:
    def __init__(self, path):
        self.path = path
        self.display = display.Display()
        if not self.display.has_extension("XTEST"):
            raise ValueError("This X server lacks XTEST keyboard support.")
        parse(self.path.read_text())

    def focus(self):
        focus = self.display.get_input_focus().focus
        return getattr(focus, "id", None)

    def prepare(self, button):
        keys = parse(self.path.read_text()).get(button)
        target = self.focus()
        if not keys or not target:
            return None
        codes = []
        for key in keys:
            options = self.display.keysym_to_keycodes(XK.string_to_keysym(key))
            pair = next(
                ((code, level) for code, level in options if level in (0, 1)), None
            )
            if not pair:
                raise ValueError(f"{key} is unavailable on this keyboard layout")
            code, level = pair
            if level and "Shift_L" not in keys:
                codes.append(self.display.keysym_to_keycode(XK.XK_Shift_L))
            codes.append(code)
        return target, codes

    def send(self, stroke):
        target, codes = stroke
        # Don't combine a remote press with a physical modifier or a focus change.
        state = self.display.screen().root.query_pointer().mask
        if state & (X.ControlMask | X.Mod1Mask | X.Mod4Mask | X.Mod5Mask | X.ShiftMask):
            return
        if target != self.focus():
            return
        for code in codes:
            xtest.fake_input(self.display, X.KeyPress, code)
        for code in reversed(codes):
            xtest.fake_input(self.display, X.KeyRelease, code)
        self.display.sync()
