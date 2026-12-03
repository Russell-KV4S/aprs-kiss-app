"""Our APRS icon set for ATAK / WinTAK (issue #44) and the events naming its pictures."""

import io
import unittest
import zipfile
import xml.etree.ElementTree as ET

from aprs_kiss_core import takgate

try:
    from aprs_kiss_app import tak_iconset
except ImportError:  # pragma: no cover
    tak_iconset = None
try:
    import PIL  # noqa: F401 - the overlays are drawn with Pillow (the app's dependency, not the core's)
except ImportError:  # pragma: no cover
    tak_iconset = None

UID = takgate.ICONSET_UID


class IconPathTest(unittest.TestCase):
    def test_paths(self):
        self.assertEqual(takgate.icon_path(">", "/"), f"{UID}/Primary/3e.png")
        self.assertEqual(takgate.icon_path("-", None), f"{UID}/Primary/2d.png")
        self.assertEqual(takgate.icon_path("_", "\\"), f"{UID}/Alternate/5f.png")
        self.assertEqual(takgate.icon_path("&", "I"), f"{UID}/Overlay/49-26.png")  # iGate: its own picture
        self.assertEqual(takgate.icon_path(">", "3"), f"{UID}/Alternate/3e.png")  # other overlays: plain
        for bad in (None, "", "ab", " ", "\x7f"):
            self.assertIsNone(takgate.icon_path(bad, "/"))

    def test_event(self):
        entry = {"call": "N0CALL-9", "latitude": 50.0, "longitude": 14.0, "symbol": ">", "symbol_table": "/",
                 "last_heard": 1000.0}
        plain = takgate.station_event(entry, 1000.0)
        self.assertNotIn(b"usericon", plain)
        root = ET.fromstring(takgate.station_event(entry, 1000.0, icons=True))
        self.assertEqual(root.find("detail/usericon").get("iconsetpath"), f"{UID}/Primary/3e.png")
        no_symbol = takgate.station_event({**entry, "symbol": None}, 1000.0, icons=True)
        self.assertNotIn(b"usericon", no_symbol)


@unittest.skipIf(tak_iconset is None, "the app is not importable")
class IconSetTest(unittest.TestCase):
    def test_zip(self):
        zf = zipfile.ZipFile(io.BytesIO(tak_iconset.build()))
        names = set(zf.namelist())
        head = ET.fromstring(zf.read("iconset.xml"))
        self.assertEqual(head.get("uid"), UID)
        self.assertEqual(head.get("version"), "1")
        self.assertEqual(head.get("defaultGroup"), "Primary")
        self.assertIn("COPYRIGHT.md", names)
        for symbol, table in ((">", "/"), ("-", "/"), ("_", "\\"), ("&", "I"), ("#", "L")):
            path = takgate.icon_path(symbol, table)
            self.assertIn(path.split("/", 1)[1], names, path)
        # every path an event can name is in the set (when our map has a picture of it)
        from aprs_kiss_app.symbols import picture
        for table in ("/", "\\"):
            for c in range(33, 127):
                if picture(table, chr(c)):
                    self.assertIn(takgate.icon_path(chr(c), table).split("/", 1)[1], names)
        self.assertTrue(zf.read("Overlay/49-26.png").startswith(b"\x89PNG"))


if __name__ == "__main__":
    unittest.main()
