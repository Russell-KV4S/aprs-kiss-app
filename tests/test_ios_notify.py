"""iPhone: the "Tracker stopped" reminder, put off while the app runs and shown by iOS once it does not."""

import pathlib
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from aprs_kiss_app import ios_notify  # noqa: E402
from aprs_kiss_app.i18n import TEXTS  # noqa: E402


class TrackerReminderTest(unittest.TestCase):
    def setUp(self):
        self.now, self.hidden = 1000.0, False
        self.calls = []
        for name, call in (("cancel", lambda: self.calls.append("cancel")),
                           ("remind_in", lambda s, title, text: self.calls.append((s, title, text)) or True)):
            patcher = mock.patch.object(ios_notify, name, call)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(ios_notify.time, "time", lambda: self.now)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.gps = types.SimpleNamespace(background=True, wanted=True, healthy=True, fix_at=0.0)
        self.config = types.SimpleNamespace(tracker_on=True)
        self.app = types.SimpleNamespace(ios=True, phone_gps=self.gps, t=lambda key: key,
                                         screen_hidden=lambda: self.hidden,
                                         engine=types.SimpleNamespace(config=self.config))
        self.reminder = ios_notify.TrackerReminder(self.app)

    SET = (ios_notify.AFTER_SECONDS, "tracker_stopped_title", "tracker_stopped_text")

    def run_for(self, seconds):
        """The app runs: a check every 5 seconds."""
        for _ in range(int(seconds / 5)):
            self.now += 5
            self.reminder.check()

    def off_screen(self):
        self.reminder.check()
        self.hidden = True
        self.calls.clear()
        self.reminder.check()

    def test_on_screen_drops_one_from_the_last_run(self):
        self.run_for(20)
        self.assertEqual(self.calls, ["cancel"])

    def test_set_at_once_off_screen_and_put_off_while_running(self):
        self.off_screen()
        self.assertEqual(self.calls, [self.SET])
        for _ in range(200):
            self.run_for(5)
            self.assertGreater(self.reminder.due, self.now + 200)  # it never comes due
        self.assertLess(len(self.calls), 20)  # but not set again every 5 seconds

    def test_back_on_screen_or_tracker_off_drops_it(self):
        self.off_screen()
        self.hidden = False
        self.reminder.check()
        self.assertEqual(self.calls[-1], "cancel")
        self.off_screen()
        self.config.tracker_on = False
        self.run_for(20)
        self.assertEqual(self.calls, [self.SET, "cancel"])

    def test_no_location_while_the_app_still_runs(self):
        """Not put off then, so it tells after 5 minutes; and only once."""
        self.off_screen()
        self.gps.healthy = False
        self.run_for(3600)
        self.assertEqual(self.calls, [self.SET])

    def test_woken_after_it_was_shown(self):
        self.off_screen()
        self.now += 1800  # iOS had suspended the app
        self.run_for(20)
        self.assertEqual(self.calls, [self.SET])  # it stays: no position since
        self.gps.fix_at = self.now
        self.run_for(5)
        self.assertEqual(self.calls, [self.SET, "cancel", self.SET])  # positions again: taken back, and set anew

    def test_only_for_the_tracker_in_the_background_on_ios(self):
        self.off_screen()
        for obj, name in ((self.gps, "background"), (self.gps, "wanted"), (self.app, "ios")):
            setattr(obj, name, False)
            self.reminder = ios_notify.TrackerReminder(self.app)
            self.calls.clear()
            self.run_for(20)
            self.assertNotIn(self.SET, self.calls, name)
            setattr(obj, name, True)

    def test_nothing_happens_elsewhere(self):
        with mock.patch.object(sys, "platform", "linux"):
            self.assertFalse(ios_notify._with_center(self.fail))

    def test_texts_fit_a_notification(self):
        for code, texts in TEXTS.items():
            self.assertLess(len(texts["tracker_stopped_title"]), 40, code)


class FakeObjC:
    """Notes what would be said to iOS."""

    def __init__(self, new_ios=True):
        self.said, self.new_ios = {}, new_ios
        self.lib = mock.MagicMock()

    def cls(self, name):
        return name

    def text(self, text):
        return text

    def knows(self, _target, _selector):
        return self.new_ios

    def send(self, _target, selector, *args):
        self.said[selector] = [value for _kind, value in args]
        return selector

    def string(self, text):
        return text


class NotifyTest(unittest.TestCase):
    def setUp(self):
        self.objc, self.now = FakeObjC(), 1000.0
        for patcher in (mock.patch.object(ios_notify, "_with_center", lambda act: act(self.objc, "center") or True),
                        mock.patch.object(ios_notify.time, "time", lambda: self.now),
                        mock.patch.dict(ios_notify._ends, clear=True)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def request(self):
        return self.objc.said["requestWithIdentifier:content:trigger:"]

    def test_a_message(self):
        self.assertTrue(ios_notify.notify("N0CALL", "Hello", 4250, sub="3 unread"))
        said = self.objc.said
        self.assertEqual([said[f"set{x}:"] for x in ("Title", "Body", "Subtitle")], [["N0CALL"], ["Hello"], ["3 unread"]])
        self.assertIn("setSound:", said)
        self.assertEqual((self.request()[0], self.request()[2]), ("aprs_kiss_4250", None))  # at once
        self.assertNotIn("setInterruptionLevel:", said)

    def test_without_a_sound_and_quiet(self):
        ios_notify.notify("a", "b", 1, sound=False)
        self.assertNotIn("setSound:", self.objc.said)
        ios_notify.notify("a", "b", 1, quiet=True)
        self.assertNotIn("setSound:", self.objc.said)
        self.assertEqual(self.objc.said["setInterruptionLevel:"], [0])
        self.objc = FakeObjC(new_ios=False)
        self.assertTrue(ios_notify.notify("a", "b", 1, quiet=True))
        self.assertNotIn("setInterruptionLevel:", self.objc.said)

    def test_the_reminder_keeps_its_own_place(self):
        self.assertTrue(ios_notify.remind_in(300, "a", "b"))
        self.assertEqual(self.request()[0], ios_notify.IDENTIFIER)
        self.assertEqual(self.objc.said["triggerWithTimeInterval:repeats:"], [300.0, False])
        ios_notify.cancel()
        self.assertEqual(self.objc.said["arrayWithObject:"], [ios_notify.IDENTIFIER])
        ios_notify.cancel(7)
        self.assertEqual(self.objc.said["arrayWithObject:"], ["aprs_kiss_7"])

    def test_a_link_makes_it_another_one(self):
        ios_notify.notify("a", "b", 4250, link="messages/N0CALL", key="1.5")
        self.assertEqual(self.request()[0], "aprs_kiss_4250/messages/N0CALL/1.5")
        self.assertEqual(self.objc.said["setThreadIdentifier:"], ["messages/N0CALL"])

    def test_a_read_conversation_takes_all_of_its_own(self):
        shown = iter([("a/1", "messages/N0CALL"), ("b/1", "messages/N0CALL-9"), ("a/2", "messages/N0CALL"), ("c", "")])
        gone = []

        def send(target, selector, *args):
            if selector == "nextObject":
                return next(shown, None)
            if selector == "addObject:":
                gone.append(args[0][1])
            return selector

        with mock.patch.object(ios_notify, "_clear", lambda link: ios_notify._read.add(link) or True):
            ios_notify.cancel(4250, "messages/N0CALL")
        with mock.patch.object(self.objc, "send", send), mock.patch.object(ios_notify, "_thread", lambda _o, n: n):
            ios_notify._listed(0, "array")
            self.assertEqual(gone, ["a/1", "a/2"])
        self.objc.said.clear()
        ios_notify._listed(0, "array")  # once
        self.assertEqual(self.objc.said, {})

    def test_one_that_no_longer_holds_is_taken_back(self):
        ios_notify.notify("a", "b", 7, timeout_ms=60_000)
        ios_notify.notify("a", "b", 8)
        self.now += 59
        ios_notify.expire()
        self.assertNotIn("arrayWithObject:", self.objc.said)
        self.now += 1
        ios_notify.expire()
        self.assertEqual(self.objc.said.pop("arrayWithObject:"), ["aprs_kiss_7"])
        ios_notify.expire()  # once
        self.assertNotIn("arrayWithObject:", self.objc.said)


if __name__ == "__main__":
    unittest.main()
