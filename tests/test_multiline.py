"""Multiline objects: the areas of weather warnings (issue #27)."""

import time
import unittest

import aprslib

from aprs_kiss_core import multiline
from aprs_kiss_core.station import Station, StationConfig

SAMPLE = "SPCSVR>APRS:;SPCS1528z*262100z3500.00NS07730.00WWSvr TStormWatch #174 }e0]FgcBS6:W{QFSAA"


class ParseTest(unittest.TestCase):
    def test_spec_example(self):
        # the example of the protocol page: a watch box around North Carolina, 0.1° units, north and west positive
        shape = multiline.parse("Svr TStormWatch #174 }e0]FgcBS6:W{QFSAA", 35.0, -77.5)
        self.assertEqual((shape.style, shape.closed, shape.color, shape.pattern), ("e", True, "yellow", "dashed"))
        self.assertEqual(shape.points, [(34.2, -80.0), (37.1, -76.3), (35.5, -75.1), (33.0, -78.4)])
        self.assertEqual(shape.text, "Svr TStormWatch #174")
        self.assertEqual(shape.sequence, "QFSAA")

    def test_scale(self):
        self.assertAlmostEqual(multiline.scale("!"), 0.0001)
        self.assertAlmostEqual(multiline.scale("5"), 0.001)
        self.assertAlmostEqual(multiline.scale("I"), 0.01)
        self.assertAlmostEqual(multiline.scale("q"), 1.0)

    def test_line_and_nothing(self):
        line = multiline.parse("Front }k1INNXX{AAAAA", 50.0, 14.0)  # a line, 0.01°: (0,0) to (+10, +10)
        self.assertFalse(line.closed)
        self.assertEqual(line.points, [(50.0, 14.0), (50.1, 13.9)])
        for comment in ("", "Just a comment", "a } b", "x }e0]F{AAAAA"):  # one point is no shape
            self.assertIsNone(multiline.parse(comment, 35.0, -77.5))

    def test_contains(self):
        box = [(34.2, -80.0), (37.1, -76.3), (35.5, -75.1), (33.0, -78.4)]
        self.assertTrue(multiline.contains(box, 35.0, -77.5))
        self.assertFalse(multiline.contains(box, 40.0, -77.5))


class StationTest(unittest.TestCase):
    def test_kept_and_killed(self):
        st = Station(StationConfig("N0CALL", [], "/-", ""), lambda *_: None, aprslib.parse,
                     lambda *_: None, lambda *_: None, lambda *_: None, lambda: "1")
        st._remember_station({**aprslib.parse(SAMPLE), "raw": SAMPLE, "path": []}, time.time(), "is")
        entry = st.heard["SPCS1528z"]
        self.assertEqual(entry["comment"], "Svr TStormWatch #174")
        self.assertEqual(entry["shape"]["style"], "e")
        self.assertEqual(len(entry["shape"]["points"]), 4)
        killed = SAMPLE.replace("SPCS1528z*", "SPCS1528z_")
        st._remember_station({**aprslib.parse(killed), "raw": killed, "path": []}, time.time(), "is")
        self.assertNotIn("SPCS1528z", st.heard)


if __name__ == "__main__":
    unittest.main()
