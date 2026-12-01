"""Navigation in the app (arrow and distance, following a way) and routes from GPX/KML/KMZ files."""

import io
import pathlib
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from aprs_kiss_core import navigate, routes  # noqa: E402

GPX = b"""<?xml version="1.0"?>
<gpx version="1.1" xmlns="http://www.topografix.com/GPX/1/1">
  <metadata><name>Hill walk</name></metadata>
  <wpt lat="49.7100" lon="13.1000"><name>Summit</name></wpt>
  <trk><name>Walk</name><trkseg>
    <trkpt lat="49.7000" lon="13.1000"/><trkpt lat="49.7050" lon="13.1000"/><trkpt lat="49.7100" lon="13.1000"/>
  </trkseg></trk>
  <rte><rtept lat="49.70" lon="13.20"/><rtept lat="49.71" lon="13.20"/></rte>
</gpx>"""

KML = b"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2" xmlns:gx="http://www.google.com/kml/ext/2.2"><Document><name>Race</name>
  <Placemark><name>Start</name><Point><coordinates>13.1,49.7,0</coordinates></Point></Placemark>
  <Placemark><name>Course</name><LineString><coordinates>13.1,49.7,0 13.1,49.71,0
    13.11,49.71,0</coordinates></LineString></Placemark>
  <Placemark><gx:Track><gx:coord>13.2 49.7 300</gx:coord><gx:coord>13.2 49.71 300</gx:coord></gx:Track></Placemark>
</Document></kml>"""


class RoutesTest(unittest.TestCase):
    def test_gpx(self):
        r = routes.parse(GPX, "walk.gpx")
        self.assertEqual(r.name, "Hill walk")
        self.assertEqual([len(line) for line in r.lines], [3, 2])  # the track and the route
        self.assertEqual(r.points, [(49.71, 13.1, "Summit")])
        self.assertAlmostEqual(r.length_m(), 1112 + 1112, delta=20)

    def test_kml_and_kmz(self):
        r = routes.parse(KML, "race.kml")
        self.assertEqual(r.name, "Race")
        self.assertEqual([len(line) for line in r.lines], [3, 2])  # LineString and gx:Track
        self.assertEqual(r.points, [(49.7, 13.1, "Start")])
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("doc.kml", KML)
        self.assertEqual(len(routes.parse(buf.getvalue(), "race.kmz").lines), 2)

    def test_not_a_route(self):
        for data in (b"hello", b"<html/>", b'<gpx xmlns="http://www.topografix.com/GPX/1/1"/>', b"PK\x03\x04broken"):
            with self.assertRaises(routes.RouteError):
                routes.parse(data)

    def test_library_and_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = routes.Library(pathlib.Path(tmp))
            item = lib.add("walk.gpx", GPX)
            self.assertTrue(item["shown"])
            lib.update(item["id"], shown=False, color="#000000")
            again = routes.Library(pathlib.Path(tmp))  # kept over a restart
            self.assertEqual(again.get(item["id"])["color"], "#000000")
            self.assertEqual(again.shown(), [])
            self.assertEqual(len(again.route(item["id"]).lines), 2)
            again.remove(item["id"])
            self.assertEqual(routes.Library(pathlib.Path(tmp)).items, [])

    def test_kmz_size_limit_and_case_insensitive_doc_kml(self):
        # Case-insensitive DOC.KML selection still works
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("other.kml", b"<kml/>")
            z.writestr("DOC.KML", KML)
        self.assertEqual(len(routes.parse(buf.getvalue(), "race.kmz").lines), 2)

        # Oversized decompressed KML inside KMZ is rejected
        big_kml = b"<kml><Document><Placemark><LineString><coordinates>" + (b"0,0 " * 50) + b"</coordinates></LineString></Placemark></Document></kml>"
        big_buf = io.BytesIO()
        with zipfile.ZipFile(big_buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("doc.kml", big_kml)
        orig_limit = routes.MAX_KMZ_BYTES
        routes.MAX_KMZ_BYTES = 100
        try:
            with self.assertRaises(routes.RouteError):
                routes.parse(big_buf.getvalue(), "big.kmz")
        finally:
            routes.MAX_KMZ_BYTES = orig_limit

    def test_library_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as outer:
            outer_path = pathlib.Path(outer)
            secret = outer_path / "secret.gpx"
            secret.write_bytes(GPX)
            lib_dir = outer_path / "routes"
            lib_dir.mkdir()
            (lib_dir / "index.json").write_text(
                '[{"id": "evil", "name": "Evil", "file": "../secret.gpx", "shown": true},'
                ' {"id": "dot", "name": "Dot", "file": ".", "shown": true}]'
            )
            lib = routes.Library(lib_dir)
            self.assertEqual(lib.items, [])
            # Even if manually injected after init, route() and remove() will not escape folder
            lib.items.append({"id": "evil", "name": "Evil", "file": "../secret.gpx", "shown": True})
            self.assertIsNone(lib.route("evil"))
            lib.remove("evil")
            self.assertTrue(secret.is_file())
        gpx = routes.to_gpx("My way <1>", [(0, 49.7, 13.1), (60, 49.701, 13.1)])
        back = routes.parse(gpx)
        self.assertEqual(back.name, "My way <1>")
        self.assertEqual(back.lines, [[(49.7, 13.1), (49.701, 13.1)]])

    def test_thinned(self):
        line = [(49.0 + i * 1e-5, 13.0) for i in range(10000)]
        short = routes.thinned(line, 100)
        self.assertEqual(len(short), 100)
        self.assertEqual((short[0], short[-1]), (line[0], line[-1]))


class NavigateTest(unittest.TestCase):
    def test_place(self):
        nav = navigate.Navigator()
        here, there = (49.70, 13.10), (49.71, 13.11)
        s = nav.to_place(here, there, course=None, speed_kmh=None)
        self.assertAlmostEqual(s.metres, 1332, delta=10)
        self.assertEqual(navigate.compass(s.bearing), "NE")
        self.assertIsNone(s.turn)  # standing: no "from where we go"
        moving = nav.to_place(here, there, course=90, speed_kmh=36)
        self.assertAlmostEqual(moving.turn, s.bearing - 90, delta=0.01)  # to the left of going east
        self.assertAlmostEqual(moving.eta, s.metres / 10, delta=1)
        self.assertEqual(nav.to_place((49.71, 13.1099), there, None, None).event, "arrived")
        self.assertEqual(nav.to_place((49.71, 13.1099), there, None, None).event, "")  # told once

    def test_way(self):
        way = navigate.Way([(49.70, 13.10), (49.71, 13.10), (49.71, 13.12)])  # north, then east
        nav = navigate.Navigator()
        s = nav.on_way((49.705, 13.1001), way, course=0, speed_kmh=5)
        self.assertLess(s.off, 10)
        self.assertAlmostEqual(s.metres, way.total - 556, delta=15)
        self.assertLess(abs(s.turn), 10)  # straight on, north
        self.assertEqual(s.event, "")
        off = nav.on_way((49.705, 13.102), way, course=0, speed_kmh=5)  # 145 m east of the way
        self.assertEqual(off.event, "off")
        self.assertEqual(navigate.compass(off.bearing), "W")  # back to it
        self.assertEqual(nav.on_way((49.706, 13.1001), way, 0, 5).event, "back")
        self.assertEqual(nav.on_way((49.71, 13.1199), way, 90, 5).event, "end")

    def test_turn(self):
        self.assertEqual(navigate.turn(10, 350), 20)
        self.assertEqual(navigate.turn(350, 10), -20)
        self.assertIsNone(navigate.eta(100, 1))


if __name__ == "__main__":
    unittest.main()
