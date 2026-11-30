import math
import unittest

import random

from aprs_kiss_app.declutter import spreads, CLOSE_X, CLOSE_Y, DISC_UP, MAX_SHIFT, SWAP_SHIFT, _crosses, from_px, spread, to_px


def overlap(a, b, zoom):
    (ax, ay), (bx, by) = to_px(*a, zoom), to_px(*b, zoom)
    return abs(ax - bx) < CLOSE_X and abs(ay - by) < CLOSE_Y


def shift(a, b, zoom):
    (ax, ay), (bx, by) = to_px(*a, zoom), to_px(*b, zoom)
    return math.hypot(ax - bx, ay - by)


class DeclutterTest(unittest.TestCase):
    def test_pixels_round_trip(self):
        lat, lon = from_px(*to_px(49.7477, 13.3776, 12), 12)
        self.assertAlmostEqual(lat, 49.7477, places=6)
        self.assertAlmostEqual(lon, 13.3776, places=6)

    def test_same_place_is_spread_without_overlap(self):
        for n in range(2, 13):
            points = [(49.7, 13.4)] * n
            shown = spread(points, 14)
            self.assertTrue(all(p != points[0] for p in shown))  # the place is left for its dot
            for i in range(n):
                for j in range(i + 1, n):
                    self.assertFalse(overlap(shown[i], shown[j], 14), (n, i, j))

    def test_far_apart_stay_put(self):
        points = [(49.7, 13.4), (49.8, 13.6)]
        self.assertEqual(spread(points, 12), points)

    def test_spread_only_at_500_m_or_closer(self):
        points = [(49.7000, 13.4000), (49.7002, 13.4002)]
        self.assertTrue(spreads(13.2, 49.7))  # the scale bar: 500 m
        self.assertFalse(spreads(13.0, 49.7))  # 1 km: the markers stay where the stations are
        self.assertTrue(spreads(16, 49.7))
        self.assertFalse(spreads(10, 49.7))
        self.assertNotEqual(spread(points, 14), points)

    def test_never_far_from_its_own_place(self):
        """A long chain of stations a little apart (a town zoomed out): nobody wanders off."""
        points = [(49.70 + 0.004 * k, 13.30 + 0.006 * k) for k in range(40)] + [(49.75, 13.37)] * 6
        for zoom in (9, 10, 11, 12):
            for a, b in zip(spread(points, zoom), points):
                self.assertLessEqual(shift(a, b, zoom), SWAP_SHIFT + 0.5)

    def test_own_station_stays_and_others_go_around(self):
        for n in range(2, 10):
            points = [(49.7, 13.4)] * n
            shown = spread(points, 14, fixed=n - 1)
            self.assertEqual(shown[-1], points[-1])
            for i in range(n):
                for j in range(i + 1, n):
                    self.assertFalse(overlap(shown[i], shown[j], 14), (n, i, j))


    def test_a_moved_stations_dot_is_not_under_another_symbol(self):
        """OK1GHI-1 and OK1GHI-2 a little apart (not one place): the one that stayed covered the other's dot."""
        zoom = 13
        x, y = to_px(49.6600, 13.2300, zoom)
        for dx, dy in ((0, -20), (8, -25), (15, 10), (-25, 0)):
            points = [(49.6600, 13.2300), from_px(x + dx, y + dy, zoom)]
            shown = spread(points, zoom)
            for i, real in enumerate(points):
                if shown[i] == real:
                    continue  # not moved: no dot
                rx, ry = to_px(*real, zoom)
                for j, at in enumerate(shown):
                    if j == i:
                        continue
                    sx, sy = to_px(*at, zoom)
                    disc = (sx, sy - 13)  # the symbol's disc is above the marker's point
                    self.assertGreater(math.hypot(rx - disc[0], ry - disc[1]), 18, (dx, dy, i, j))


    def test_the_lines_do_not_cross(self):
        rnd = random.Random(7)
        zoom = 13
        cx, cy = to_px(49.75, 13.38, zoom)
        for _ in range(60):
            points = [from_px(cx + rnd.uniform(-90, 90), cy + rnd.uniform(-70, 70), zoom)
                      for _ in range(rnd.randint(3, 9))]
            shown = spread(points, zoom)
            lines = []
            for real, at in zip(points, shown):
                if at != real:
                    x, y = to_px(*at, zoom)
                    lines.append(((x, y - DISC_UP), to_px(*real, zoom)))
            for n, a in enumerate(lines):
                for b in lines[n + 1:]:
                    self.assertFalse(_crosses(*a, *b))
            for real, at in zip(points, shown):
                self.assertLessEqual(shift(real, at, zoom), SWAP_SHIFT + 1)

    def test_a_crowd_round_our_own_station_has_no_crossed_lines(self):
        rnd = random.Random(1)
        zoom = 12
        cx, cy = to_px(49.75, 13.38, zoom)
        crossed = 0
        for _ in range(200):
            n = rnd.randint(8, 20)
            points = [from_px(cx + rnd.gauss(0, 60), cy + rnd.gauss(0, 60), zoom) for _ in range(n)]
            points.append((49.75, 13.38))  # us: never moved
            shown = spread(points, zoom, fixed=n)
            self.assertEqual(shown[n], points[n])
            lines = [((to_px(*at, zoom)[0], to_px(*at, zoom)[1] - DISC_UP), to_px(*real, zoom))
                     for real, at in zip(points, shown) if at != real]
            crossed += any(_crosses(*a, *b) for k, a in enumerate(lines) for b in lines[k + 1:])
        self.assertLessEqual(crossed, 2)  # out of 200 crowds of 8 to 20 stations


if __name__ == "__main__":
    unittest.main()


class SharedPlaceTest(unittest.TestCase):
    def test_a_shared_place_is_left_free_for_the_dot(self):
        for n in (2, 3, 5):
            points = [(49.03, 14.0)] * n
            shown = spread(points, 13)
            for p in shown:
                self.assertNotEqual(p, points[0])  # nobody stays on the place
                self.assertFalse(overlap(p, points[0], 13))  # and nobody covers it
            for i in range(n):
                for j in range(i + 1, n):
                    self.assertFalse(overlap(shown[i], shown[j], 13))

    def test_own_station_still_stays(self):
        points = [(49.03, 14.0)] * 3
        shown = spread(points, 13, fixed=2)
        self.assertEqual(shown[2], points[2])


class WideTagsTest(unittest.TestCase):
    """Repeaters with a long second line ("438.525 · 70 cm · D-Star") are much wider than a callsign: their
    tags must not cover each other or a neighbour's (Furth im Wald: four DL2XYZ objects on one mast)."""

    def test_no_tag_covers_another(self):
        from aprs_kiss_app.declutter import GAP, label_size

        stations = [
            ("DL2XYZ-R", 49.3000, 12.8800, "438.525 · 70 cm · C4FM"),
            ("DL2XYZ B", 49.3000, 12.8801, "438.525 · 70 cm · D-Star"),
            ("DL2XYZ-D", 49.3001, 12.8800, "438.525 · 70 cm · DMR"),
            ("DL2XYZ-B", 49.2999, 12.8800, "438.525 · 70 cm · D-Star"),
            ("DB0XYZ-1", 49.2985, 12.9050, None),
            ("DB0XYZ-3", 49.2930, 12.9050, None),
        ]
        for zoom in (11.0, 11.5, 12.0, 13.0):
            sizes = [label_size(c, f) for c, _a, _o, f in stations]
            shown = spread([(a, o) for _c, a, o, _f in stations], zoom, sizes=sizes)
            at = [to_px(*p, zoom) for p in shown]
            for i in range(len(at)):
                for j in range(i + 1, len(at)):
                    (xi, yi), (xj, yj) = at[i], at[j]
                    (wi, hi), (wj, hj) = sizes[i], sizes[j]
                    with self.subTest(zoom=zoom, a=stations[i][0], b=stations[j][0]):
                        self.assertFalse(abs(xi - xj) < (wi + wj) / 2 + GAP - 0.01
                                         and abs(yi - yj) < (hi + hj) / 2 + GAP - 0.01)

    def test_a_crowd_with_larger_text_does_not_overlap(self):
        """The Plzeň screenshot (a phone with larger text, 2 km scale): repeaters' wide two-line tags, two
        weather stations at one place – every tag finds room, none is left under the others."""
        from aprs_kiss_app.declutter import GAP, label_size

        rnd = random.Random(7)
        names = [("OK1UVW B", "438.800 · 70 cm · D-Star"), ("OK1UVW-B", "438.800 · 70 cm · D-Star"),
                 ("OK1PQR B", "438.800 · 70 cm · D-Star"), ("OK1PQR-B", "438.800 · 70 cm · D-Star"),
                 ("OK1UVW R", "438.800 · 70 cm · C4FM"), ("ER-OK0AB", "145.612 · 2 m"), ("OK5ABC-5", "-2,2 °C"),
                 ("OK5ABC-11", "-2,2 °C"), ("OK1PQR-5", "-2,2 °C"), ("LKAB", "-2,2 °C"), ("OK1KLM-20", "-2,2 °C"),
                 ("OK1NOP-10", None), ("OK1STU-3", None), ("OK1STU-1", None), ("OK1GHI-2", None),
                 ("OK1GHI-1", None), ("OK5XYZ-AS", None), ("OK1SIM-15", None)]
        for seed in range(10):
            pts = [(49.72 + rnd.uniform(-0.06, 0.06), 13.30 + rnd.uniform(-0.09, 0.09)) for _ in names]
            pts[7] = pts[6]  # OK5ABC-11 and -5 at one place
            for zoom in (11.0, 12.0):
                sizes = [label_size(n, sub, 1.3) for n, sub in names]
                shown = spread(pts, zoom, fixed=len(pts) - 1, sizes=sizes, scale=1.3)
                at = [to_px(*p, zoom) for p in shown]
                hits = sum(1 for i in range(len(at)) for j in range(i + 1, len(at))
                           if abs(at[i][0] - at[j][0]) < (sizes[i][0] + sizes[j][0]) / 2 + GAP - 0.01
                           and abs(at[i][1] - at[j][1]) < (sizes[i][1] + sizes[j][1]) / 2 + GAP - 0.01)
                # OK1STU-3's dot under OK1PQR-5's symbol: a moved station's line must not end under another marker
                real = [to_px(*p, zoom) for p in pts]
                dots = sum(1 for i in range(len(pts)) if shown[i] != pts[i] for j in range(len(at))
                           if j not in (i, len(pts) - 1) and abs(real[i][0] - at[j][0]) < sizes[j][0] / 2
                           and abs(real[i][1] - at[j][1]) < sizes[j][1] / 2)
                with self.subTest(seed=seed, zoom=zoom):
                    self.assertEqual(hits, 0)
                    self.assertEqual(dots, 0)

    def test_size(self):
        from aprs_kiss_app.declutter import label_size

        short, wide = label_size("OK1ABC"), label_size("DL2XYZ B", "438.525 · 70 cm · D-Star")
        big = label_size("OK1ABC", scale=1.5)  # a phone set to larger text
        self.assertGreater(big[0], short[0] * 1.3)
        self.assertGreater(big[1], short[1])
        self.assertGreater(wide[0], 2 * short[0] - 20)
        self.assertGreater(wide[1], short[1])
