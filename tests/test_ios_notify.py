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
        for name, call in (("ask_permission", lambda: self.calls.append("ask")),
                           ("cancel", lambda: self.calls.append("cancel")),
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

    def test_on_screen_asks_once_and_drops_one_from_the_last_run(self):
        self.run_for(20)
        self.assertEqual(self.calls, ["cancel", "ask"])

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


if __name__ == "__main__":
    unittest.main()
