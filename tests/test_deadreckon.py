"""Dead reckoning: where a moving station would be now, from its last position, course and speed."""

import math
import time
import unittest

from aprs_kiss_core import deadreckon as dr
from aprs_kiss_core import station as st
from aprs_kiss_core.parser import parse


def _km(a, b):
    """Great-circle distance between two (lat, lon), km."""
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dl = math.radians(b[1] - a[1])
    return dr.EARTH_KM * math.acos(min(1.0, math.sin(p1) * math.sin(p2) + math.cos(p1) * math.cos(p2) * math.cos(dl)))


def _station():
    return st.Station(st.StationConfig("OK1SIM-7", [], "/-", ""), lambda *_: None, parse,
                      lambda *_: None, lambda *_: None, lambda: None, lambda: 1)


def _hear(s, raw):
    for e in s.heard.values():  # heard a while ago: not taken as another iGate's copy of the same packet
        e["last_is"] = e["last_is"] - 60
    s.handle_is_packet({**parse(raw), "raw": raw})


class EstimateTest(unittest.TestCase):
    def test_where_it_would_be(self):
        entry = {"dr": [1000.0, 50.0, 14.0, 60.0, 90.0]}  # 60 km/h due east
        est = dr.estimate(entry, 1000.0 + 300)  # 5 minutes on: 5 km east
        self.assertAlmostEqual(est.km, 5.0)
        self.assertAlmostEqual(_km(est.start, est.end), 5.0, places=3)
        self.assertAlmostEqual(est.end[0], 50.0, places=3)  # east: the latitude stays
        self.assertGreater(est.end[1], 14.0)
        self.assertAlmostEqual(est.span, 90.0)  # a quarter circle after 5 minutes

    def test_north_and_south(self):
        north = dr.destination(50.0, 14.0, 0.0, 111.2)
        self.assertAlmostEqual(north[0], 51.0, places=2)
        self.assertAlmostEqual(north[1], 14.0, places=6)
        south = dr.destination(50.0, 14.0, 180.0, 111.2)
        self.assertAlmostEqual(south[0], 49.0, places=2)

    def test_across_the_date_line(self):
        lat, lon = dr.destination(0.0, 179.9, 90.0, 50)
        self.assertLess(lon, -179.0)

    def test_only_for_ten_minutes(self):
        entry = {"dr": [1000.0, 50.0, 14.0, 60.0, 90.0]}
        self.assertIsNotNone(dr.estimate(entry, 1000.0 + dr.DR_SECONDS))
        self.assertIsNone(dr.estimate(entry, 1000.0 + dr.DR_SECONDS + 1))
        self.assertIsNone(dr.estimate(entry, 999.0))  # a clock that went back: nothing
        self.assertIsNone(dr.estimate({}, 1000.0))
        self.assertIsNone(dr.estimate({"dr": "bad"}, 1000.0))

    def test_arc_widens(self):
        entry = {"dr": [0.0, 50.0, 14.0, 60.0, 90.0]}
        self.assertEqual(dr.estimate(entry, 0.0).arc(), [])  # just heard: nothing to be unsure of
        est = dr.estimate(entry, 600.0)
        self.assertAlmostEqual(est.span, 180.0)  # after 10 minutes: half a circle
        arc = est.arc()
        for p in arc:  # every point as far from the last position as the estimate
            self.assertAlmostEqual(_km(est.start, p), est.km, places=3)
        self.assertGreater(arc[0][0], 50.0 + 0.05)  # from the north (90° - 90°)…
        self.assertLess(arc[-1][0], 50.0 - 0.05)  # …to the south (90° + 90°)
        self.assertLess(min(_km(p, est.end) for p in arc), 0.2)  # through the estimate
        self.assertAlmostEqual(dr.estimate(entry, 1200.0, limit=3600).span, 360.0)  # never more than a circle


class FixTest(unittest.TestCase):
    def test_what_can_be_used(self):
        base = {"latitude": 50.0, "longitude": 14.0, "speed": 40.0, "course": 270}
        self.assertEqual(dr.fix(base, 5.0), [5.0, 50.0, 14.0, 40.0, 270.0])
        self.assertEqual(dr.fix({**base, "course": 360}, 5.0)[4], 0.0)  # 360 is north
        self.assertIsNone(dr.fix({**base, "course": 0}, 5.0))  # 0: course unknown
        self.assertIsNone(dr.fix({**base, "speed": 1.0}, 5.0))  # standing
        self.assertIsNone(dr.fix({**base, "speed": None}, 5.0))
        self.assertIsNone(dr.fix({**base, "posambiguity": 2}, 5.0))  # an ambiguous position
        self.assertIsNone(dr.fix({**base, "weather": {"temperature": 3}}, 5.0))  # course/speed are the wind
        self.assertIsNone(dr.fix({"speed": 40.0, "course": 90}, 5.0))  # no position


class StationKeepsTheFixTest(unittest.TestCase):
    def test_kept_and_dropped(self):
        s = _station()
        before = time.time()
        _hear(s, "OK1ABC-9>APRS,TCPIP*:!5000.00N/01400.00E>090/032moving")  # 32 knots east
        fix = s.heard["OK1ABC-9"]["dr"]
        self.assertGreaterEqual(fix[0], before)
        self.assertAlmostEqual(fix[3], 32 * 1.852, places=1)  # km/h
        self.assertEqual(fix[4], 90.0)
        _hear(s, "OK1ABC-9>APRS,TCPIP*:>a status, no position")
        self.assertIn("dr", s.heard["OK1ABC-9"])  # a status says nothing about where it is
        _hear(s, "OK1ABC-9>APRS,TCPIP*:!5000.10N/01400.10E>parked")  # a position without course and speed
        self.assertNotIn("dr", s.heard["OK1ABC-9"])  # its old speed does not count any more


if __name__ == "__main__":
    unittest.main()
