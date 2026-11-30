"""What a station's tag says under its callsign (Map › Station tags), and the arrow of a moving station."""

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from aprs_kiss_core import maptags, units  # noqa: E402


class MapTagsTest(unittest.TestCase):
    def setUp(self):
        self.old = units.current
        units.current = units.Units()  # km, °C

    def tearDown(self):
        units.current = self.old

    def test_chosen(self):
        self.assertEqual(maptags.chosen("age, speed,nonsense"), {"age", "speed"})
        self.assertEqual(maptags.joined({"age", "speed"}), "speed,age")  # the tag's order
        self.assertEqual(maptags.chosen(maptags.DEFAULT), {"weather"})

    def test_course(self):
        now = 10_000.0
        moving = {"speed": 45.0, "course": 50, "last_heard": now - 60}
        self.assertEqual(maptags.course_of(moving, now), 50.0)
        self.assertEqual(maptags.arrow(50), "↗")
        self.assertEqual(maptags.arrow(360), "↑")
        self.assertIsNone(maptags.course_of({**moving, "speed": 1.0}, now))  # standing
        self.assertIsNone(maptags.course_of({**moving, "course": 0}, now))  # APRS: course unknown
        self.assertIsNone(maptags.course_of({**moving, "last_heard": now - 3600}, now))  # long ago
        self.assertIsNone(maptags.course_of({"last_heard": now}, now))

    def test_line(self):
        now = 10_000.0
        e = {"speed": 45.2, "course": 90, "altitude": 350.4, "weather": {"temperature": 4.8}, "last_heard": now - 720}
        self.assertEqual(maptags.line(e, {"speed", "altitude", "weather", "age"}, now), "45 km/h → · 350 m · 4.8 °C · 12 min")
        self.assertEqual(maptags.line(e, {"weather"}, now), "4.8 °C")  # as before
        self.assertIsNone(maptags.line({"last_heard": now}, {"speed", "altitude", "weather"}, now))  # nothing sent
        self.assertIsNone(maptags.line(e, set(), now))
        self.assertEqual(maptags.age_text(3 * 3600 + 5), "3 h")
        self.assertEqual(maptags.age_text(3 * 86400), "3 d")


if __name__ == "__main__":
    unittest.main()
