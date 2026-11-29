"""Stations heard survive a restart (heard.json), and the map tag's colour by how a station was heard."""

import json
import tempfile
import time
import unittest
from pathlib import Path

from aprs_kiss_core import station as st
from aprs_kiss_core.config import load_heard, save_heard
from aprs_kiss_core.parser import parse


def new_station():
    return st.Station(st.StationConfig("OK1SIM-7", [], "/-", ""), lambda *_: None, parse,
                      lambda *_: None, lambda *_: None, lambda: None, lambda: 1)


class KeptTest(unittest.TestCase):
    def test_a_day_of_stations_comes_back(self):
        s = new_station()
        for raw in ("OK1ABC-9>APRS,TCPIP*:!4930.00N/01300.00E>car",
                    "OK2XYZ>APRS,TCPIP*:!4931.00N/01301.00E-home"):
            s.handle_is_packet({**parse(raw), "raw": raw})
        now = time.time()
        s.heard["OK2XYZ"]["last_heard"] = now - st.HEARD_KEEP - 60  # older than a day: not kept
        with tempfile.TemporaryDirectory() as tmp:
            save_heard(s.heard_state(now), Path(tmp))
            saved = json.loads((Path(tmp) / "heard.json").read_text(encoding="utf-8"))
            self.assertEqual([e["call"] for e in saved], ["OK1ABC-9"])
            again = new_station()
            again.handle_is_packet({**parse("OK1DEF>APRS,TCPIP*:>status"), "raw": "OK1DEF>APRS,TCPIP*:>status"})
            self.assertEqual(again.restore_heard(load_heard(Path(tmp)), now), 1)
        self.assertEqual(list(again.heard), ["OK1ABC-9", "OK1DEF"])  # the one heard since the start stays newest
        self.assertAlmostEqual(again.heard["OK1ABC-9"]["latitude"], 49.5)

    def test_a_broken_file_is_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "heard.json").write_text("{broken", encoding="utf-8")
            self.assertEqual(load_heard(Path(tmp)), [])
            self.assertEqual(load_heard(Path(tmp) / "missing"), [])


class TagTest(unittest.TestCase):
    def setUp(self):
        try:
            import flet  # noqa: F401
        except ImportError:
            self.skipTest("flet is not installed")

    def test_radio_both_internet(self):
        from aprs_kiss_app.legend import heard_via

        now = 10_000.0
        self.assertEqual(heard_via({"last_rf": now - 60}, now), "rf")
        self.assertEqual(heard_via({"last_rf": now - 60, "last_is": now - 30}, now), "both")
        self.assertEqual(heard_via({"last_is": now - 30}, now), "is")
        self.assertEqual(heard_via({"last_rf": now - 7200, "last_is": now - 60}, now), "is")  # radio over an hour ago
        self.assertEqual(heard_via({"last_rf": now - 9000}, now), "rf")  # quiet: as it was last heard


if __name__ == "__main__":
    unittest.main()
