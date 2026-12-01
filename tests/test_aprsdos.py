"""APRSdos maps: the example from its MAPMAKIN.TXT (a trivial map of Colorado), and odd files."""

import tempfile
import unittest
from pathlib import Path

from aprs_kiss_core import aprsdos

COLORADO = """41.0, latitude origin
110.0, longitude origin
60, pixels per degree
39, center latitude
105.5, center longitude
200, map range
0,(reserved)
*Colorado state map - a trivial example
0,0
6,state line
59,0
59,240
479,240
479,0
59,0
0,0
14,Denver city limits
300,68
289,77
300,85
311,77
300,68
0,-1
0,Comments or notes... etc
Colorado,40,105,200
Denver,39,104,100
$VEANC,61.2,149.9,50
"""


class AprsDosTest(unittest.TestCase):
    def test_colorado(self):
        m = aprsdos.parse(COLORADO, "COLORADO.MAP")
        self.assertEqual([(f.color, f.name, len(f.points)) for f in m.features],
                         [(6, "state line", 5), (14, "Denver city limits", 5)])
        lat, lon = m.features[0].points[0]
        self.assertAlmostEqual(lat, 41.0)
        self.assertAlmostEqual(lon, -109.0167, places=3)  # 109°01' W: Colorado's west edge
        lat, lon = m.features[0].points[2]
        self.assertAlmostEqual(lat, 37.0)  # its south-east corner
        self.assertAlmostEqual(lon, -102.0167, places=3)
        self.assertEqual([(lb.text, lb.lat, lb.lon) for lb in m.labels[:2]],
                         [("Colorado", 40.0, -105.0), ("Denver", 39.0, -104.0)])
        self.assertEqual((m.labels[2].text, m.labels[2].symbol, m.labels[2].color), ("ANC", "V", 14))
        self.assertAlmostEqual(m.bounds[0], -149.9)
        self.assertIn("2 lines", m.describe())

    def test_east_of_greenwich(self):
        # a European map: longitude negative (APRSdos counts west positive)
        text = "50.5,\n-12.0,\n120,\n0,\n0,\n50,\n0,\n*\n0,0\n12,road\n120,60\n240,60\n0,-1\n0,\nPlzen,49.75,-13.37,30\n"
        m = aprsdos.parse(text)
        self.assertEqual(m.features[0].points, [(50.0, 13.0), (50.0, 14.0)])
        self.assertEqual((m.labels[0].lat, m.labels[0].lon), (49.75, 13.37))

    def test_not_a_map(self):
        for bad in ("hello world\n", "", "41,\n"):
            with self.assertRaises(aprsdos.DosMapError):
                aprsdos.parse(bad)

    def test_import(self):
        import zipfile

        from aprs_kiss_core import tilemaps
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            src = tmp / "CO.MAP"
            src.write_text(COLORADO)
            self.assertEqual(tilemaps.import_file(src, tmp / "maps", keep_in_place=True), [src])
            bad = tmp / "MAPLIST.MAP"
            bad.write_text("not a map\n")
            with self.assertRaises(tilemaps.MapError):
                tilemaps.import_file(bad, tmp / "maps", keep_in_place=True)
            with zipfile.ZipFile(tmp / "maps.zip", "w") as z:
                z.writestr("APRS/CO.MAP", COLORADO)
                z.writestr("APRS/MAPLIST.MAP", "not a map\n")  # left out
                z.writestr("APRS/README.TXT", "x")
            found = tilemaps.import_file(tmp / "maps.zip", tmp / "maps", keep_in_place=True)
            self.assertEqual([p.name for p in found], ["CO.MAP"])
            self.assertEqual(len(aprsdos.load(found[0]).features), 2)

    def test_load_dos_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "CO.MAP"
            p.write_bytes(COLORADO.replace("\n", "\r\n").encode("cp437") + b"\x1a")
            self.assertEqual(len(aprsdos.load(p).features), 2)
        self.assertTrue(aprsdos.is_dos_map("x/CO.MAP"))
        self.assertLess(aprsdos.min_zoom(200), aprsdos.min_zoom(10))

    def test_header_comment_before_8th_line_and_non_finite_label(self):
        with_comment = "*Leading header comment\n" + COLORADO
        m = aprsdos.parse(with_comment, "COLORADO.MAP")
        self.assertEqual(len(m.features), 2)
        self.assertAlmostEqual(m.features[0].points[0][0], 41.0)

        nan_label = "50.5,\n-12.0,\n120,\n0,\n0,\n50,\n0,\n*\n0,-1\n0,\nBad,49.75,nan,30\nGood,49.75,-13.37,30\n"
        m2 = aprsdos.parse(nan_label)
        self.assertEqual([lb.text for lb in m2.labels], ["Good"])


if __name__ == "__main__":
    unittest.main()
