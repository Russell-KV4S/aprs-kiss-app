"""Imported offline maps over one place: the most detailed on top, or the user's order (issue #1)."""

import unittest
from pathlib import Path

from aprs_kiss_core.tilemaps import TileSource, draw_order


def src(name, max_zoom, bounds=None):
    return TileSource(path=Path(name), name=name, max_zoom=max_zoom, bounds=bounds)


class DrawOrderTest(unittest.TestCase):
    def test_detailed_on_top(self):
        broad = src("country", 13, (12.0, 48.5, 19.0, 51.1))
        detailed = src("town", 17, (13.3, 49.7, 13.5, 49.8))
        # whichever was imported first, the detailed one is drawn last (on top)
        self.assertEqual(draw_order([detailed, broad]), [1, 0])
        self.assertEqual(draw_order([broad, detailed]), [0, 1])

    def test_same_zoom_smaller_on_top(self):
        world = src("world", 15)  # no bounds: as if the world
        area = src("area", 15, (13.0, 49.0, 14.0, 50.0))
        self.assertEqual(draw_order([area, world]), [1, 0])

    def test_users_order(self):
        maps = [src("a", 10), src("b", 17), src("c", 12)]
        self.assertEqual(draw_order(maps, auto=False), [2, 1, 0])  # the first in the list on top


if __name__ == "__main__":
    unittest.main()
