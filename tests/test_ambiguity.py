"""Positions sent less exact on purpose (APRS12c ch. 6): decoded, remembered, and a circle on the map."""

import importlib.util
import math
import time
import types
import unittest

from aprs_kiss_core import ambiguity
from aprs_kiss_core.aprs import AMBIGUITY_MINUTES, blur
from aprs_kiss_core.config import Config
from aprs_kiss_core.parser import parse

HAS_FLET = importlib.util.find_spec("flet") is not None and importlib.util.find_spec("flet_map") is not None
if HAS_FLET:
    import flet_map as fm

    from aprs_kiss_app.views.map import MapView


class DecodedTest(unittest.TestCase):
    def test_left_out_in_the_latitude_only(self):
        """Allowed, and it says the same of the longitude: read as if both were rounded off."""
        for info in ("!{}N/{}W-t", "={}N/{}W-t", "/111111z{}N/{}W-t", "@111111z{}N/{}W-t",
                     ";TEST     *111111z{}N/{}W-t", ")TEST!{}N/{}W-t"):
            with self.subTest(info=info):
                both = parse("N0CALL>APRS:" + info.format("4903.  ", "07201.  "))
                one = parse("N0CALL>APRS:" + info.format("4903.  ", "07201.75"))
                self.assertEqual(one["posambiguity"], 2)
                for key in ("latitude", "longitude", "posambiguity", "symbol", "comment", "format"):
                    self.assertEqual(one.get(key), both.get(key), key)

    def test_every_level(self):
        for level, lat in ((1, "4903.5 "), (2, "4903.  "), (3, "490 .  "), (4, "49  .  ")):
            p = parse(f"N0CALL>APRS:!{lat}N/07201.75W-t")
            self.assertEqual(p["posambiguity"], level)
            self.assertAlmostEqual(p["latitude"], blur(49.0585, -72.0292, level)[0], 3)
            self.assertAlmostEqual(p["longitude"], blur(49.0585, -72.0292, level)[1], 3)

    def test_others_as_before(self):
        self.assertFalse(parse("N0CALL>APRS:!4903.50N/07201.75W-t").get("posambiguity"))
        self.assertEqual(parse("N0CALL>APRS:!4903.50N/07201.  W-t")["format"], "unknown")  # the latitude is what counts
        self.assertEqual(parse("N0CALL>APRS:!49x3.  N/07201.75W-t")["format"], "unknown")


class RememberedTest(unittest.TestCase):
    def test_until_an_exact_position(self):
        entry = heard("N0CALL>APRS:!4903.  N/07201.  W-t", "N0CALL>APRS:>a status")
        self.assertEqual(entry["posambiguity"], 2)
        entry = heard("N0CALL>APRS:!4903.  N/07201.  W-t", "N0CALL>APRS:!4903.50N/07201.75W-t")
        self.assertNotIn("posambiguity", entry)


def heard(*lines):
    import pathlib  # noqa: PLC0415
    import tempfile  # noqa: PLC0415

    from aprs_kiss_core.engine import Engine  # noqa: PLC0415

    with tempfile.TemporaryDirectory() as tmp:
        station = Engine(Config(callsign="N1CALL"), pathlib.Path(tmp)).station
        for line in lines:
            station.handle_is_packet({**parse(line), "raw": line, "path": [], "received_at": time.time()})
        return dict(station.heard["N0CALL"])


class CircleTest(unittest.TestCase):
    def test_sizes(self):
        self.assertEqual([round(ambiguity.radius_m(n) / 1852, 1) for n in (0, 1, 2, 3, 4)], [0, .1, 1, 10, 60])
        for wrong in (None, 5, -1, "2"):
            self.assertEqual(ambiguity.radius_m(wrong), 0)
        self.assertAlmostEqual(ambiguity.radius_px(2, 60, 11) / ambiguity.radius_px(2, 60, 10), 2)

    def test_the_station_is_always_inside(self):
        """Also when the circle is drawn a little to one side: wherever in its square the station is."""
        for level, minutes in AMBIGUITY_MINUTES.items():
            if not level:
                continue
            for lat in (0.2, 49.05, -33.9, 69.5):
                mid = blur(lat, 14.02, level)
                for n in range(40):
                    c = ambiguity.shifted(f"N{n % 10}CALL-{n}", *mid, level)
                    for sy in (-1, 1):
                        for sx in (-1, 1):
                            y = (mid[0] + sy * minutes / 120 - c[0]) * 111195
                            x = (mid[1] + sx * minutes / 120 - c[1]) * 111195 * math.cos(math.radians(lat))
                            self.assertLess(math.hypot(x, y), ambiguity.radius_m(level), (level, lat, n))

    def test_always_the_same_side(self):
        a = ambiguity.shifted("N0CALL", 49.05, 14.02, 2)
        self.assertEqual(a, ambiguity.shifted("N0CALL", 49.05, 14.02, 2))
        self.assertNotEqual(a, ambiguity.shifted("N1CALL", 49.05, 14.02, 2))


@unittest.skipUnless(HAS_FLET, "flet not installed")
class DrawnTest(unittest.TestCase):
    def setUp(self):
        self.v = MapView.__new__(MapView)
        self.v._zoom, self.v._vague_cache, self.v.vague_layer = 12, {}, fm.CircleLayer(circles=[])

    def draw(self, ghosts=(), **vague):
        self.v._draw_vague(vague, set(ghosts))
        return self.v.vague_layer.circles

    def test_one_is_in_the_middle_and_stays_the_same_object(self):
        a = (49.05, 14.02, 2, "#112233")
        first, = self.draw(a=a)
        self.assertEqual((first.radius, first.use_radius_in_meter), (1852.0, True))
        self.assertEqual((first.coordinates.latitude, first.coordinates.longitude), a[:2])
        circles = self.v.vague_layer.circles
        self.draw(a=a)
        self.assertIs(self.v.vague_layer.circles, circles)  # nothing to send
        two = self.draw(a=a, b=(50.05, 14.02, 2, "#112233"))
        self.assertIs(two[0], first)  # another one elsewhere: the first is left alone
        self.assertEqual(self.draw(), [])

    def test_the_setting_and_the_size(self):
        self.v.app = types.SimpleNamespace(engine=types.SimpleNamespace(config=Config()))
        vague, exact = {"posambiguity": 2}, {}
        self.assertTrue(self.v._has_circle(vague, 49.05))  # on unless switched off
        self.assertFalse(self.v._has_circle(exact, 49.05))
        self.v._zoom = 4  # smaller than the symbol
        self.assertFalse(self.v._has_circle(vague, 49.05))
        self.v._zoom = 12
        self.v.engine.config = Config.from_dict({**Config().to_dict(), "map_ambiguity": False}).validate()
        self.assertFalse(self.v._has_circle(vague, 49.05))

    def test_at_one_place_all_show(self):
        both = self.draw(a=(49.05, 14.02, 2, "#112233"), b=(49.05, 14.02, 2, "#112233"))
        self.assertNotEqual(*[(c.coordinates.latitude, c.coordinates.longitude) for c in both])

    def test_many_do_not_hide_the_map(self):
        many = self.draw(**{f"s{n}": (49.05, 14.02, 2, "#112233") for n in range(50)})
        clear = 1.0
        for c in many:
            clear *= 1 - float(c.color.split(",")[1])
        self.assertGreater(clear, 0.7)

    def test_zoomed_far_in_only_the_edge(self):
        self.v._zoom = 16
        c, = self.draw(a=(49.05, 14.02, 2, "#112233"))
        self.assertEqual(float(c.color.split(",")[1]), 0)


if __name__ == "__main__":
    unittest.main()
