import unittest

from aprs_kiss_core.drivedetect import SNOOZE_SECONDS, STAND_SECONDS, DriveDetector, StandDetector

LAT, LON = 50.0, 14.0


class DriveTest(unittest.TestCase):
    def test_a_minute_at_speed_asks_once(self):
        d = DriveDetector()
        asked = [d.update(t, LAT, LON + t * 0.00001, 40.0) for t in range(0, 120, 5)]  # speed, little distance
        self.assertEqual(asked.count(True), 1)
        self.assertGreaterEqual(asked.index(True) * 5, 60)

    def test_walking_or_a_jumpy_fix_does_not(self):
        d = DriveDetector()
        self.assertFalse(any(d.update(t, LAT, LON + (t % 2) * 0.0002, 4.0) for t in range(0, 600, 5)))

    def test_no_speed_but_distance(self):
        d = DriveDetector()
        self.assertTrue(any(d.update(t, LAT + t * 0.00004, LON, None) for t in range(0, 180, 5)))

    def test_not_again_within_the_hour_even_after_a_stop(self):
        d = DriveDetector()
        for t in range(0, 120, 5):
            d.update(t, LAT, LON, 50.0)
        for t in range(120, 1800, 30):
            d.update(t, LAT, LON, 0.0)  # a long stop
        self.assertFalse(any(d.update(t, LAT, LON, 50.0) for t in range(1800, SNOOZE_SECONDS - 100, 5)))

    def test_remembers_the_last_question(self):
        d = DriveDetector(asked_at=0)
        self.assertFalse(any(d.update(t, LAT, LON, 50.0) for t in range(100, 400, 5)))

    def test_asks_again_after_the_snooze(self):
        d = DriveDetector()
        for t in range(0, 120, 5):
            d.update(t, LAT, LON, 50.0)
        later = SNOOZE_SECONDS + 200
        self.assertTrue(any(d.update(t, LAT, LON, 50.0) for t in range(later, later + 60, 5)))


class StandTest(unittest.TestCase):
    def test_long_stop_asks_once(self):
        d = StandDetector()
        lat, lon = 49.7, 13.1
        jitter = lambda k: (lat + ((k * 7) % 5 - 2) * 0.0005, lon + ((k * 3) % 5 - 2) * 0.0007)  # noqa: E731 – ±100 m
        asked = [t for t in range(0, STAND_SECONDS + 600, 60) if d.update(t, *jitter(t // 60))]
        self.assertEqual(len(asked), 1)  # once, when the stop has lasted long enough
        self.assertGreaterEqual(asked[0], STAND_SECONDS)
        self.assertFalse(d.update(STAND_SECONDS * 3, lat, lon))  # "keep it on": not again during this stop

    def test_moving_on_starts_a_new_stop(self):
        d = StandDetector()
        d.update(0, 49.7, 13.1)
        self.assertTrue(d.update(STAND_SECONDS, 49.7, 13.1))
        d.update(STAND_SECONDS + 60, 49.71, 13.1)  # a kilometre further…
        self.assertFalse(d.update(STAND_SECONDS + 120, 49.71, 13.1))  # …for a minute: a new stop from here
        self.assertFalse(d.update(2 * STAND_SECONDS + 60, 49.71, 13.1))
        self.assertTrue(d.update(2 * STAND_SECONDS + 120, 49.71, 13.1))

    def test_wild_first_fix_and_a_jump(self):
        d = StandDetector()
        d.update(0, 49.7015, 13.1)  # the first fix 170 m off
        for t in range(60, STAND_SECONDS - 600, 60):
            self.assertFalse(d.update(t, 49.7, 13.1))
        d.update(STAND_SECONDS - 540, 49.705, 13.1)  # one wild fix half a kilometre away: still the same stop
        self.assertTrue(any(d.update(t, 49.7, 13.1) for t in range(STAND_SECONDS - 480, STAND_SECONDS + 120, 60)))

    def test_driving_never_asks(self):
        d = StandDetector()
        self.assertFalse(any(d.update(t, 49.7 + t * 0.0001, 13.1) for t in range(0, 4 * STAND_SECONDS, 30)))


if __name__ == "__main__":
    unittest.main()
