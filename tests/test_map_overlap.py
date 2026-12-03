"""Markers over each other: with spreading off every station stays on its place, and a tap offers them all."""

import pathlib
import sys
import types
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

try:
    from aprs_kiss_app.declutter import from_px, to_px  # noqa: E402
    from aprs_kiss_app.views.map import MapView  # noqa: E402
except ImportError:
    raise unittest.SkipTest("flet is not installed")


class FakeMap:
    overlapping = MapView.overlapping
    _spreading = MapView._spreading

    def __init__(self, spread=True):
        self.engine = types.SimpleNamespace(config=types.SimpleNamespace(map_spread=spread))
        self.text_scale = 1.0
        self._zoom = 15.0


class OverlapTest(unittest.TestCase):
    def test_spreading_can_be_switched_off(self):
        self.assertTrue(FakeMap(True)._spreading(17, 50.0))
        self.assertFalse(FakeMap(True)._spreading(8, 50.0))  # zoomed out: never
        self.assertFalse(FakeMap(False)._spreading(17, 50.0))

    def test_tap_offers_the_stations_under_it(self):
        m = FakeMap(False)
        x, y = to_px(50.0, 13.0, m._zoom)
        m._drawn = {"N0CALL-1": ((50.0, 13.0), "a"),
                    "N0CALL-2": (from_px(x + 10, y, m._zoom), "b"),
                    "N0CALL-3": (from_px(x + 5, y + 3, m._zoom), "c"),
                    "N0CALL-4": (from_px(x + 200, y, m._zoom), "d")}
        self.assertEqual(m.overlapping("N0CALL-1"), ["N0CALL-1", "N0CALL-3", "N0CALL-2"])
        self.assertEqual(m.overlapping("N0CALL-4"), ["N0CALL-4"])
        self.assertEqual(m.overlapping("N0CALL-9"), ["N0CALL-9"])  # not drawn (just gone): itself


if __name__ == "__main__":
    unittest.main()
