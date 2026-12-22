"""Run under xvfb-run on an isolated display."""

import os
import tempfile
import unittest
from pathlib import Path

from Xlib import XK, X, display
from Xlib.ext import xtest

from couchbridge.keyboard import Keyboard, parse


@unittest.skipUnless(
    os.environ.get("COUCHBRIDGE_TEST_X11"), "requires a private X server"
)
class DesktopTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "keys.conf"
        self.path.write_text(Path("keys.conf").read_text())
        self.kb = Keyboard(self.path)
        self.addCleanup(self.kb.display.close)
        self.client = display.Display()
        self.addCleanup(self.client.close)
        self.focus_window()

    def focus_window(self):
        win = self.client.screen().root.create_window(
            0,
            0,
            200,
            200,
            0,
            X.CopyFromParent,
            event_mask=X.KeyPressMask | X.KeyReleaseMask,
        )
        win.map()
        win.set_input_focus(X.RevertToParent, X.CurrentTime)
        self.client.sync()

    def events(self):
        self.client.sync()
        result = []
        while self.client.pending_events():
            e = self.client.next_event()
            if e.type in (X.KeyPress, X.KeyRelease):
                result.append((e.type, self.client.keycode_to_keysym(e.detail, 0)))
        return result

    def test_defaults_reload_and_release(self):
        for button in parse(self.path.read_text()):
            self.assertIsNotNone(self.kb.prepare(button))
        self.kb.send(self.kb.prepare("OK"))
        self.assertEqual(
            self.events(), [(X.KeyPress, XK.XK_Return), (X.KeyRelease, XK.XK_Return)]
        )
        self.path.write_text("OK = Alt+Left")
        self.assertIsNone(self.kb.prepare("UP"))
        self.kb.send(self.kb.prepare("OK"))
        self.assertEqual(
            self.events(),
            [
                (X.KeyPress, XK.XK_Alt_L),
                (X.KeyPress, XK.XK_Left),
                (X.KeyRelease, XK.XK_Left),
                (X.KeyRelease, XK.XK_Alt_L),
            ],
        )
        self.path.write_text("OK = unknown")
        with self.assertRaises(ValueError):
            self.kb.prepare("OK")
        self.path.write_text("OK = F11")
        self.kb.send(self.kb.prepare("OK"))
        self.assertEqual(self.events()[0], (X.KeyPress, XK.XK_F11))

    def test_changed_focus(self):
        stroke = self.kb.prepare("OK")
        self.focus_window()
        self.kb.send(stroke)
        self.assertEqual(self.events(), [])

    def test_held_modifier(self):
        ctrl = self.client.keysym_to_keycode(XK.XK_Control_L)
        xtest.fake_input(self.client, X.KeyPress, ctrl)
        self.client.sync()
        try:
            self.kb.send(self.kb.prepare("OK"))
            self.assertEqual(self.events(), [(X.KeyPress, XK.XK_Control_L)])
        finally:
            xtest.fake_input(self.client, X.KeyRelease, ctrl)
            self.client.sync()
