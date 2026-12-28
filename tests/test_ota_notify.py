"""The APRS OTA bot's answers come as a notification (or a bar on another screen), like messages."""

import pathlib
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

try:
    from aprs_kiss_app import android_notify
    from aprs_kiss_app.app import App
except ImportError as err:  # no flet
    raise unittest.SkipTest(str(err)) from err


class FakeApp:
    _notify_ota = App._notify_ota
    _ota_notice = App._ota_notice

    def __init__(self, away, current="map"):
        self.android, self.mobile, self.current_key, self.away = True, True, current, away
        self.engine = types.SimpleNamespace(ota=[{"kind": "in", "text": "QSL DE N0CALL"}], ota_unread=lambda: 1)
        self.sounds = types.SimpleNamespace(play=lambda _s: None)
        self.toasts, self.notified, self.links = [], [], []

    def has_view(self, key):
        return key == "ota"

    def _away(self):
        return self.away

    def toast(self, text, **_kw):
        self.toasts.append(text)

    def _system_notify(self, title, text, nid, unread=0, link="", **_kw):
        self.links.append(link)
        self.notified.append((title, text, nid, unread))
        return True


class OtaNotifyTest(unittest.TestCase):
    def test_away_notifies_and_opens_ota(self):
        app = FakeApp(away=True)
        app._notify_ota({"kind": "in", "text": "N0CALL chased you"})
        self.assertEqual(app.notified, [("APRS OTA", "N0CALL chased you", android_notify.OTA_MSG_ID, 0)])
        self.assertEqual(app.links, ["ota"])  # what a tap opens

    def test_other_screen_shows_a_bar(self):
        app = FakeApp(away=False)
        app._notify_ota({"kind": "in", "text": "QSL"})
        self.assertEqual(app.notified, [])
        self.assertEqual(len(app.toasts), 1)

    def test_ota_open_stays_quiet(self):
        app = FakeApp(away=False, current="ota")
        app._notify_ota({"kind": "in", "text": "QSL"})
        self.assertEqual((app.notified, app.toasts), ([], []))

    def test_nothing_unread_cancels(self):
        app = FakeApp(away=True)
        app.engine.ota_unread = lambda: 0
        with mock.patch.object(android_notify, "cancel") as cancel:
            app._ota_notice()
        cancel.assert_called_once_with(android_notify.OTA_MSG_ID, "ota")


if __name__ == "__main__":
    unittest.main()
