import io
import re
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from couchbridge import keyboard, relay, setup, tv

SAMPLE = """    TvInputHardwareInfo {id=37, type=9, hdmi_port=2, cable_connection_status=2}
    TvInputHardwareInfo {id=42, type=9, hdmi_port=4, cable_connection_status=2}
    37: vendor/.Video/HW37
    42: vendor/.Video/HW42
    53: vendor/.Tuner/HW53
    inputId: vendor/.Video/HW37
    sessionToken: android.os.Binder@a
    inputId: example/.Cast
    sessionToken: android.os.Binder@b
  mainSessionToken: android.os.Binder@a
  mCurrentFocus=Window{deadcafe u0 vendor/com.vendor.Player}
"""
CFG = dict(serial="test", input="vendor/.Video/HW37", window="vendor/com.vendor.Player")


class SourceTests(unittest.TestCase):
    def test_physical_mapping(self):
        self.assertEqual(tv.ports(SAMPLE), {2: CFG["input"], 4: "vendor/.Video/HW42"})
        self.assertEqual(tv.parse(SAMPLE), tv.Session(CFG["input"], CFG["window"]))

    def test_wrong_focus_unknown_main_and_multiple_windows(self):
        for sample in [
            "",
            SAMPLE.replace(
                "mainSessionToken: android.os.Binder@a", "mainSessionToken: null"
            ),
            SAMPLE.replace("mCurrentFocus", "wrong"),
            SAMPLE + SAMPLE,
        ]:
            self.assertIsNone(tv.parse(sample))

    def test_reject_airplay_in_same_window(self):
        cast = SAMPLE.replace(
            "mainSessionToken: android.os.Binder@a",
            "mainSessionToken: android.os.Binder@b",
        )
        with patch.object(tv, "adb", return_value=cast):
            self.assertFalse(tv.matches(CFG))

    def test_calibration(self):
        with (
            patch.object(tv, "shell", return_value=SAMPLE),
            patch.object(tv, "adb", return_value=SAMPLE),
        ):
            self.assertEqual(setup.calibrate("test")["port"], 2)

    def test_no_physical_session(self):
        with (
            patch.object(tv, "shell", return_value=SAMPLE),
            patch.object(
                tv, "session", return_value=tv.Session("example/.Cast", CFG["window"])
            ),
        ):
            with self.assertRaises(ValueError):
                setup.calibrate("test")

    def test_serial_change(self):
        with patch.object(tv, "identity", return_value="other"):
            with self.assertRaises(ConnectionError):
                tv.reconnect(dict(CFG, device="paired"))

    def test_discovery(self):
        with patch.object(
            tv,
            "adb",
            side_effect=[
                "abc device model:Example_TV\nxyz offline",
                "tv _adb-tls-connect._tcp. 192.0.2.1:12345",
            ],
        ):
            self.assertEqual(
                tv.discover(),
                {"abc": "Example TV", "192.0.2.1:12345": "Wireless debugging"},
            )

    def test_legacy_adb(self):
        with (
            patch.object(tv, "discover", return_value={"abc": "Test TV"}),
            patch.object(tv, "adb", return_value="connect HOST[:PORT]"),
            patch.object(setup, "menu", return_value=[0]) as menu,
        ):
            self.assertEqual(setup.select_tv(), "abc")
            menu.assert_called_once_with(["Test TV  (abc)", "Enter a TV address"])

    def test_timeout(self):
        with patch.object(tv, "adb", side_effect=TimeoutError):
            self.assertFalse(tv.matches(CFG))


class MappingTests(unittest.TestCase):
    def test_defaults_and_tv_agree(self):
        source = Path("tv/Remote.java").read_text()
        self.assertEqual(
            set(re.findall(r'return "([A-Z_]+)"', source)), keyboard.BUTTONS
        )
        text = Path("keys.conf").read_text()
        self.assertEqual(
            set(keyboard.parse(re.sub(r"^# (?=[A-Z_]+ =)", "", text, flags=re.M))),
            keyboard.BUTTONS,
        )
        self.assertEqual(keyboard.parse(text)["OK"], ["Return"])

    def test_config(self):
        self.assertEqual(
            keyboard.parse(
                "back = Alt+Left # Go back\n# OK = Return\nRED = ctrl+Shift+T"
            ),
            {"BACK": ["Alt_L", "Left"], "RED": ["Control_L", "Shift_L", "t"]},
        )

    def test_invalid(self):
        for line in [
            "OK",
            "OK = ",
            "OK = nope",
            "OK = do+F1",
            "OK = Ctrl+ctrl+t",
            "POWER = q",
            "BACK = F1\nback = F2",
            "OK = x && echo fail",
        ]:
            with self.subTest(line=line), self.assertRaises(ValueError):
                keyboard.parse(line)


class ProtocolTests(unittest.TestCase):
    def exchange(
        self, active=True, mapped=True, reply=b"SEND\n", testing=False, button=b"OK"
    ):
        conn = Mock()
        keys = Mock()
        keys.prepare.return_value = "stroke" if mapped else None
        stream = io.BytesIO(b"KEY " + button + b"\n" + reply)
        with patch.object(tv, "matches", return_value=active):
            result = relay.handle(conn, stream, CFG, None if testing else keys)
        return conn.sendall.call_args.args[0], keys.send.call_args, result

    def test_approved(self):
        answer, sent, _ = self.exchange()
        self.assertEqual(answer, b"ALLOW\n")
        self.assertEqual(sent.args, ("stroke",))

    def test_cancel(self):
        self.assertIsNone(self.exchange(reply=b"DROP\n")[1])

    def test_probe_consumes_without_typing(self):
        self.assertEqual(self.exchange(testing=True), (b"ALLOW\n", None, True))
        self.assertEqual(self.exchange(testing=True, button=b"RIGHT")[0], b"PASS\n")

    def test_pass_to_tv(self):
        for kwargs in (dict(active=False), dict(mapped=False)):
            self.assertEqual(self.exchange(**kwargs), (b"PASS\n", None, None))

    def test_late(self):
        with patch.object(relay.time, "monotonic", side_effect=[0, 0.28]):
            self.assertEqual(self.exchange(), (b"PASS\n", None, None))
