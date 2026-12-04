import datetime as dt
import time
import unittest

try:
    import flet  # noqa: F401
except ImportError:
    raise unittest.SkipTest("flet is not installed")

from aprs_kiss_app.views import base  # noqa: E402


def t(key, **_kw):
    return {"day_today": "Today", "day_yesterday": "Yesterday"}[key]


class DayDividerTest(unittest.TestCase):
    def test_labels(self):
        now = time.time()
        today = dt.date.today()
        self.assertEqual(base.day_label(t, now), "Today")
        self.assertEqual(base.day_label(t, now - 86400, today), "Yesterday")
        old = time.mktime(dt.datetime(today.year - 1, 3, 5, 12).timetuple())
        self.assertIn(str(today.year - 1), base.day_label(t, old))

    def test_divider_before_each_new_day(self):
        now = time.time()
        items = [{"time": now - 3 * 86400}, {"time": now - 3 * 86400 + 60}, {"time": now}, {"time": None}]
        out = base.with_days(t, items, lambda e: "item")
        self.assertEqual([x == "item" for x in out], [False, True, True, False, True, True])

    def test_cached_dividers_kept(self):
        now = time.time()
        cache: dict = {}
        first = base.with_days(t, [{"time": now}], lambda e: "item", dividers=cache)
        second = base.with_days(t, [{"time": now}], lambda e: "item", dividers=cache)
        self.assertIs(first[0], second[0])


if __name__ == "__main__":
    unittest.main()
