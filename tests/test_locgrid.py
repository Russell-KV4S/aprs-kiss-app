"""The locator grid on the map."""

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from aprs_kiss_core import locgrid  # noqa: E402
from aprs_kiss_core.geotext import position_to_locator  # noqa: E402


class LocGridTest(unittest.TestCase):
    def test_names(self):
        self.assertEqual(locgrid.name(49.7475, 13.3776, 6), "JN69qr")
        self.assertEqual(locgrid.name(49.7475, 13.3776, 6).upper(), position_to_locator(49.7475, 13.3776))
        self.assertEqual(locgrid.name(49.7475, 13.3776, 4), "JN69")
        self.assertEqual(locgrid.name(49.7475, 13.3776, 2), "JN")

    def test_levels(self):
        self.assertEqual([locgrid.level(z) for z in (3, 8, 12)], [2, 4, 6])

    def test_grid(self):
        lines, labels = locgrid.grid(49.5, 13.0, 50.5, 15.0, 4)  # JN69, JN79 and JO60, JO70 north of them
        names = sorted(n for _la, _lo, n in labels)
        self.assertEqual(names, ["JN69", "JN79", "JO60", "JO70"])
        self.assertIn((50.0, 13.0, "JN69"), labels)  # JN69 (49–50°, 12–14°): the corner of its part in view
        self.assertIn((50.5, 14.0, "JO70"), labels)
        self.assertTrue(any(a == (49.5, 14.0) and b == (50.5, 14.0) for a, b in lines))  # the line between them
        fine_lines, fine = locgrid.grid(49.70, 13.30, 49.80, 13.50, 6)
        self.assertIn("JN69qr", [n for *_p, n in fine])
        self.assertEqual(locgrid.grid(0, -180, 80, 180, 6), ([], []))  # far too many: nothing
        many_lines, no_names = locgrid.grid(30, -10, 60, 40, 4)  # 25 × 30 squares: lines, but no names
        self.assertEqual((len(many_lines) > 0, no_names), (True, []))
        self.assertEqual(locgrid.grid(50, 13, 49, 14, 4), ([], []))


if __name__ == "__main__":
    unittest.main()
