"""Android and iOS are told the same; what the app says to each, and which of them makes the sound."""

import pathlib
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

try:
    from aprs_kiss_app import android_notify, ios_notify, phone_notify, sounds
    from aprs_kiss_app.app import App
    from aprs_kiss_core.engine import Engine
except ImportError as err:  # no flet
    raise unittest.SkipTest(str(err)) from err


class Conf(types.SimpleNamespace):
    sound_messages, sound_chat, sound_meet, sos_alerts, sound_road = True, True, True, True, True


class FakeApp:
    """A phone app off screen."""

    def __init__(self, ios=True, foreground=False):
        self.ios, self.android, self.mobile, self._foreground, self._window_away = ios, not ios, True, foreground, False
        self.played, self.current_key, self._open_pending, self.dialogs, self.opened = [], "map", "", [], []
        self.engine = types.SimpleNamespace(config=Conf(), ota=[], ota_unread=lambda: 0, party=Engine.party, messages=[])
        self.page = types.SimpleNamespace(web=False, run_task=lambda _f, kind: self.played.append(kind))
        self.sounds = sounds.Sounds(self)
        self.messages = types.SimpleNamespace(
            selected=None, unread={}, unread_total=0, panel=types.SimpleNamespace(chat="CQ"),
            open_conversation=lambda call: self.opened.append(call), open_chat=lambda chat: self.opened.append(chat))
        self._noticed, self.NOTICES = {}, App.NOTICES
        for name in ("_away", "screen_hidden", "_system_notify", "_notify_message", "_notify_chat", "_station_alert",
                     "_emergency", "_file_offer", "_bell", "_unread_notice", "unread_changed", "_open_notified",
                     "_message_notice_for", "_newest_notice", "_notify_mesnet", "notice_seen", "_notice_tapped"):
            setattr(self, name, types.MethodType(getattr(App, name), self))

    def got(self, sender, text, group=None):
        """The engine and the messages screen have it, then the notification is asked for."""
        message = {"direction": "in", "from": sender, "to": "N9CALL", "text": text,
                   "time": float(len(self.engine.messages))}
        if group:
            message["group"] = group
        self.engine.messages.append(message)
        call = Engine.party(message)
        self.messages.unread[call] = self.messages.unread.get(call, 0) + 1
        self._notify_message(message)

    def select(self, key):
        self.current_key = key
        self.opened.append(key)

    def t(self, key, **_kw):
        return key

    def has_view(self, _key):
        return True

    def view(self, _key):
        return self.messages

    def show_dialog(self, dialog):
        self.dialogs.append(dialog)

    def toast(self, *_a, **_kw):
        pass

    def _refresh_sos_bar(self):
        pass


class WhatIsSaid(unittest.TestCase):
    def setUp(self):
        self.shown = []
        for platform in ("ios", "android"):
            self.record(platform)

    def record(self, platform):
        module = ios_notify if platform == "ios" else android_notify
        for name in ("notify", "cancel"):
            def call(*args, _name=name, **kw):
                self.shown.append((platform, _name, args, kw))
                return True
            patcher = mock.patch.object(module, name, call)
            patcher.start()
            self.addCleanup(patcher.stop)

    def on(self, platform):
        patcher = mock.patch.object(phone_notify.sys, "platform", platform)
        patcher.start()
        self.addCleanup(patcher.stop)
        return FakeApp(ios=platform == "ios")

    def test_everything_android_announces(self):
        chat = {"from": "N0CALL", "text": "Hi"}
        for platform in ("linux", "ios"):  # Python on Android says linux
            app = self.on(platform)
            told = "ios" if platform == "ios" else "android"
            for say in (lambda: app.got("N0CALL", "Hi"), lambda: app._notify_chat(chat),
                        lambda: app._station_alert({"call": "N0CALL", "kind": "near", "km": 1}),
                        lambda: app._emergency({"call": "N0CALL"}), lambda: app._bell("N0CALL"),
                        lambda: app._file_offer({"remote": "N0CALL", "name": "a.txt", "size": 10})):
                self.shown.clear()
                say()
                self.assertEqual([(x[0], x[1]) for x in self.shown], [(told, "notify")])

    def names(self, what="notify"):
        return [x[3].get("link") if what == "notify" else x[2][1] for x in self.shown if x[1] == what]

    def test_each_message_has_its_own(self):
        for platform in ("linux", "ios"):
            app = self.on(platform)
            self.shown.clear()
            app.got("N1CALL", "one")
            app.got("N2CALL", "two")
            app.got("N1CALL", "three")
            app.got("N3CALL", "to all", group="CQ")
            self.assertEqual(self.names(), ["messages/N1CALL", "messages/N2CALL", "messages/N1CALL", "messages/CQ"])
            self.assertEqual([x[2][1] for x in self.shown], ["one", "two", "three", "to all"])
            self.assertEqual(len({(x[3]["link"], x[3]["key"]) for x in self.shown}), 4)

    def test_a_tap_opens_that_conversation_and_the_others_stay(self):
        app = self.on("ios")
        app.got("N1CALL", "one")
        app.got("N2CALL", "two")
        app._notice_tapped("messages/N1CALL")
        self.assertEqual(app.opened, [])  # not on screen yet
        app._foreground = True
        app._open_notified()
        self.assertEqual(app.opened, ["N1CALL", "messages"])
        app._open_notified()  # once
        self.assertEqual(len(app.opened), 2)
        del app.messages.unread["N1CALL"]  # read
        app.unread_changed()
        app.unread_changed()
        self.assertEqual(self.names("cancel"), ["messages/N1CALL"])

    def test_all_unread_of_a_conversation_when_leaving(self):
        app = self.on("ios")
        for text in ("one", "two", "three"):
            app.got("N1CALL", text)
        app._noticed["N1CALL"].clear()  # an earlier run announced them
        app.messages.unread["N1CALL"] = 2  # "one" was read
        self.shown.clear()
        app._unread_notice()
        self.assertEqual([x[2][1] for x in self.shown], ["two", "three"])

    def test_a_tap_on_the_others(self):
        app = self.on("ios")
        app._foreground = True
        for link in ("chat", "ota", "mesnet/N1CALL", ""):
            app._notice_tapped(link)
        self.assertEqual(app.opened, ["chat", "ota", "mesnet", "N1CALL"])

    def test_the_chat_on_screen_takes_its_notification_away(self):
        app = self.on("ios")
        app.current_key = "chat"
        app.notice_seen()  # off screen
        self.assertEqual(self.names("cancel"), [])
        app._foreground = True
        app.notice_seen()
        app.current_key = "mesnet"
        app.notice_seen()
        self.assertEqual(self.names("cancel"), ["chat", "mesnet/CQ"])

    def test_androids_route(self):
        for link in ("messages/N0CALL-9", "mesnet/A B/#", "chat"):
            self.assertEqual(android_notify.tapped(android_notify._uri(link)), link)
        self.assertNotEqual(android_notify._uri("chat"), android_notify._uri("chat"))
        for route in ("/", "", None, "/display"):
            self.assertEqual(android_notify.tapped(route), "")

    def test_the_sound_comes_from_one_of_them(self):
        app = self.on("ios")
        for kind in ("message", "chat", "sos"):
            app.sounds.play(kind)
        app._station_alert({"call": "N0CALL", "kind": "near"})
        self.assertEqual(app.played, [])
        self.assertTrue(self.shown[0][3]["sound"])
        app.sounds.play("road")  # nothing else says it
        self.assertEqual(app.played, ["road"])
        app._foreground = True
        app.sounds.play("message")
        self.assertEqual(app.played, ["road", "message"])
        app = self.on("linux")
        app.sounds.play("message")
        self.assertEqual(app.played, ["message"])  # Android: silent notifications, the app beeps

    def test_sounds_switched_off(self):
        app = self.on("ios")
        app.engine.config.sound_messages = False
        app.got("N0CALL", "Hi")
        self.assertFalse(self.shown[0][3]["sound"])
        app._notify_chat({"from": "N0CALL", "text": "Hi"})
        self.assertTrue(self.shown[1][3]["sound"])

    def test_unread_when_leaving_is_quiet_and_goes_when_read(self):
        app = self.on("ios")
        for n in range(12):
            app.engine.messages.append({"direction": "in", "from": f"N0CALL-{n}", "to": "N9CALL", "text": str(n),
                                        "time": float(n)})
            app.messages.unread[f"N0CALL-{n}"] = 1
        del app.messages.unread["N0CALL-11"]
        app._unread_notice()
        self.assertEqual(self.names(), [f"messages/N0CALL-{n}" for n in range(1, 11)])  # the ten newest, in order
        self.assertTrue(all(x[3]["quiet"] for x in self.shown))
        app._unread_notice()  # once
        self.assertEqual(len(self.names()), 10)
        app.messages.unread.clear()
        app.unread_changed()
        self.assertEqual(len(self.names("cancel")), 10)


if __name__ == "__main__":
    unittest.main()
