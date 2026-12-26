import unittest

from aprs_kiss_core.drivedetect import SNOOZE_SECONDS, STAND_SECONDS, DriveDetector, StandDetector

LAT, LON = 50.0, 14.0


def drive(d, start, end, step=20, kmh=50.0, speed=True, accuracy=8.0, lat=LAT):
    """Fixes of a drive north from `lat`; the times at which it asked."""
    return [t for t in range(start, end, step)
            if d.update(t, lat + (t - start) * kmh / 3.6 / 111_200, LON, kmh if speed else None, accuracy)]


class DriveTest(unittest.TestCase):
    def test_a_minute_at_speed_asks_once(self):
        for step in (1, 3, 5, 10, 20):
            asked = drive(DriveDetector(), 0, 600, step)
            self.assertEqual(len(asked), 1, step)
            self.assertTrue(60 <= asked[0] <= 80, asked)

    def test_a_bicycle(self):
        for step in (1, 5, 20):
            self.assertEqual(len(drive(DriveDetector(), 0, 600, step, kmh=16)), 1, step)

    def test_no_speed_but_distance(self):
        self.assertEqual(len(drive(DriveDetector(), 0, 600, speed=False, accuracy=30)), 1)
        self.assertEqual(len(drive(DriveDetector(), 0, 600, speed=False, accuracy=None)), 1)

    def test_walking_does_not(self):
        self.assertEqual(drive(DriveDetector(), 0, 3600, kmh=5), [])

    def test_a_phone_picked_up_does_not(self):
        """The night on a mast's position, then the right one 900 m away: one jump, not a journey."""
        for accuracy in (None, 20.0, 90.0, 800.0):
            d = DriveDetector()
            fixes = [(t, LAT + 0.008, accuracy) for t in range(0, 200, 20)] + [(t, LAT, 12.0) for t in range(200, 500, 20)]
            self.assertFalse(any(d.update(t, lat, LON, None, acc) for t, lat, acc in fixes), accuracy)

    def test_a_fix_getting_better_in_two_jumps_does_not(self):
        d = DriveDetector()
        self.assertFalse(any(d.update(t, LAT + (0.008 if t < 100 else 0.004 if t < 140 else 0), LON, None, 40.0)
                             for t in range(0, 400, 20)))

    def test_position_jumping_between_places_does_not(self):
        d = DriveDetector()
        self.assertFalse(any(d.update(t, LAT + (t // 20 % 3) * 0.004, LON, None, 60.0) for t in range(0, 3600, 20)))

    def test_inexact_fixes_do_not_count(self):
        self.assertEqual(drive(DriveDetector(), 0, 600, accuracy=500.0), [])

    def test_one_fix_with_a_speed_does_not(self):
        """The app looks every second, the phone's last fix stays the same for minutes."""
        d = DriveDetector()
        self.assertFalse(any(d.update(100, LAT, LON, 25.0, 15.0) for _ in range(600)))

    def test_speed_without_moving_does_not(self):
        d = DriveDetector()
        self.assertFalse(any(d.update(t, LAT + (t % 40) * 1e-5, LON, 14.0, 30.0) for t in range(0, 1200, 20)))

    def test_not_again_within_the_hour_even_after_a_stop(self):
        d = DriveDetector()
        self.assertEqual(len(drive(d, 0, 120)), 1)
        for t in range(120, 1800, 30):
            d.update(t, LAT, LON, None, 10.0)  # a long stop
        self.assertEqual(drive(d, 1800, SNOOZE_SECONDS - 100), [])

    def test_remembers_the_last_question(self):
        self.assertEqual(drive(DriveDetector(asked_at=0), 100, 1000), [])

    def test_asks_again_after_the_snooze(self):
        d = DriveDetector()
        drive(d, 0, 120)
        later = SNOOZE_SECONDS + 200
        self.assertEqual(len(drive(d, later, later + 120)), 1)

    def test_a_question_put_off_is_dropped_when_the_drive_is_over(self):
        d = DriveDetector()
        self.assertFalse(d.still_driving(0))
        drive(d, 0, 400)
        self.assertTrue(d.still_driving(500))
        self.assertFalse(d.still_driving(8 * 3600))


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
