import io
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch

from couchbridge import player, relay, setup, tv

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
TARGET = ("browser", "122", 317)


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
            patch("builtins.input", return_value=""),
        ):
            self.assertEqual(setup.calibrate("test")["port"], 2)

    def test_no_physical_session(self):
        with (
            patch.object(tv, "shell", return_value=SAMPLE),
            patch.object(
                tv, "session", return_value=tv.Session("example/.Cast", CFG["window"])
            ),
            patch("builtins.input", return_value=""),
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

    def test_timeout(self):
        with patch.object(tv, "adb", side_effect=TimeoutError):
            self.assertFalse(tv.matches(CFG))


class ProtocolTests(unittest.TestCase):
    def exchange(
        self,
        source=True,
        focus=TARGET,
        reply=b"SEND\n",
        testing=False,
        key=b"OK",
        cfg=CFG,
    ):
        conn = Mock()
        stream = io.BytesIO(b"KEY " + key + b"\n" + reply)
        with (
            patch.object(tv, "matches", return_value=source),
            patch.object(player, "foreground", return_value=focus),
            patch.object(player, "send") as emit,
            ThreadPoolExecutor(1) as pool,
        ):
            result = relay.handle(conn, stream, cfg, pool, testing)
            return conn.sendall.call_args.args[0], emit.call_args, result

    def test_approved(self):
        answer, sent, _ = self.exchange()
        self.assertEqual(answer, b"ALLOW\n")
        self.assertEqual(sent.args, (TARGET, "OK"))

    def test_cancel(self):
        self.assertIsNone(self.exchange(reply=b"DROP\n")[1])

    def test_probe_consumes_without_typing(self):
        self.assertEqual(
            self.exchange(testing=True, focus=None), (b"ALLOW\n", None, "OK")
        )

    def test_input_change_and_background(self):
        self.assertEqual(self.exchange(source=False), (b"PASS\n", None, None))
        self.assertEqual(self.exchange(focus=None), (b"PASS\n", None, None))

    def test_remote_cannot_send_custom_commands(self):
        for key in (b"POWER", b"HOME", b"a", b"Ctrl+Alt+T", b"VOLUME_UP"):
            with self.assertRaises(ConnectionError):
                self.exchange(key=key)

    def test_remap(self):
        config = dict(CFG, bindings={"browser": {"OK": "TOGGLE", "LEFT": "OFF"}})
        self.assertEqual(self.exchange(cfg=config)[1].args, (TARGET, "TOGGLE"))
        self.assertEqual(
            self.exchange(key=b"LEFT", cfg=config), (b"PASS\n", None, None)
        )

    def test_focus_changed_before_delivery(self):
        with (
            patch.object(player, "foreground", return_value=("browser", "123", 317)),
            patch.object(player, "run") as run,
        ):
            self.assertFalse(player.send(TARGET, "OK"))
            run.assert_not_called()

    def test_ignores_dialog_or_shell(self):
        for props in (
            'WM_CLASS(STRING) = "x", "xterm"',
            'WM_CLASS(STRING) = "gl", "mpv"\n_NET_WM_WINDOW_TYPE_DIALOG',
        ):
            with patch.object(
                player,
                "run",
                side_effect=["117", props + "\n_NET_WM_PID(CARDINAL) = 234"],
            ):
                self.assertIsNone(player.foreground())

    def test_protocol_truncation(self):
        for line in (b"", b"KEY OK", b"x" * 1200 + b"\n"):
            with self.assertRaises(ConnectionError):
                tv.receive(io.BytesIO(line))
