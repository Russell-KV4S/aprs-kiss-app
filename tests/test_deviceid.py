"""The device a station sends with, from the APRS device database (aprs_kiss_core.deviceid)."""

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from aprs_kiss_core import deviceid
from aprs_kiss_core import station as st
from aprs_kiss_core.parser import parse


class IdentifyTest(unittest.TestCase):
    def test_tocall_exact_and_wildcards(self):
        self.assertEqual(deviceid.from_raw("OK1ABC>APDR16,WIDE1-1:=5000.00N/01400.00E$"), "APRSdroid")
        self.assertEqual(deviceid.from_raw("OK1ABC>APDW17:!5000.00N/01400.00E#"), "DireWolf")
        self.assertEqual(deviceid.from_raw("OK1ABC>API510:!.."), "Icom IC-5100")
        self.assertEqual(deviceid.from_raw("OK1ABC>APDR16-3:!.."), "APRSdroid")  # an SSID is ignored

    def test_unknown_and_experimental_say_nothing(self):
        for raw in ("OK1ABC>APRS:>status", "OK1ABC>APZHAK:!..", "OK1ABC>XYZ123:!..", "garbage"):
            self.assertEqual(deviceid.from_raw(raw), "", raw)

    def test_mic_e_new_style_and_kenwood(self):
        self.assertEqual(deviceid.from_raw('OK1ABC-9>T2SP0W:`*5Pl!Uv/`"4)}_%'), "Yaesu FTM-400DR")
        self.assertEqual(deviceid.from_raw('OK1ABC-7>T2SP0W:`*5Pl!U[/]"4)}='), "Kenwood TM-D710")
        self.assertEqual(deviceid.from_raw("OK1ABC-7>T2SP0W:`*5Pl!U[/>hello^"), "Kenwood TH-D74")
        self.assertEqual(deviceid.from_raw("OK1ABC-7>T2SP0W:`*5Pl!U[/>hello"), "Kenwood TH-D7")

    def test_text_drops_people_and_placeholders(self):
        self.assertEqual(deviceid.text({"vendor": "Kenwood", "model": "TH-D75"}), "Kenwood TH-D75")
        self.assertEqual(deviceid.text({"vendor": "Mike, NA7Q", "model": "Some App"}), "Some App")
        self.assertEqual(deviceid.text({"vendor": "Open Source", "model": "APRSdroid"}), "APRSdroid")
        self.assertEqual(deviceid.text({"vendor": "Icom", "model": "unknown"}), "Icom")
        self.assertEqual(deviceid.text(None), "")


class DatabaseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)

    def tearDown(self):
        deviceid.load()  # the bundled one again
        self.tmp.cleanup()

    def test_fetched_copy_is_used_and_refreshed_after_a_week(self):
        data = {"tocalls": {"APXYZ1": {"vendor": "Acme", "model": "Box"}}, "mice": {}, "micelegacy": {}}
        cache = self.folder / deviceid.CACHE_NAME
        cache.write_text(json.dumps(data), encoding="utf-8")
        deviceid.load(self.folder)
        self.assertEqual(deviceid.from_raw("OK1ABC>APXYZ1:!.."), "Acme Box")
        with mock.patch.object(deviceid.urllib.request, "urlopen", side_effect=OSError) as fetch:
            self.assertFalse(deviceid.refresh(self.folder))  # fresh: not fetched
            fetch.assert_not_called()
            old = time.time() - deviceid.REFRESH_EVERY - 10
            os.utime(cache, (old, old))
            with self.assertRaises(OSError):
                deviceid.refresh(self.folder)
            fetch.assert_called_once()

    def test_broken_cache_falls_back_to_bundled(self):
        (self.folder / deviceid.CACHE_NAME).write_text("{not json", encoding="utf-8")
        deviceid.load(self.folder)
        self.assertEqual(deviceid.from_raw("OK1ABC>APDR16:!.."), "APRSdroid")

    def test_invalid_use_keeps_existing_tables_and_refresh_creates_folder(self):
        deviceid.load()
        with self.assertRaises(ValueError):
            deviceid.use([])  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            deviceid.use({"tocalls": {"APXYZ1": {"vendor": "Acme", "model": "Box"}}, "mice": []})
        self.assertEqual(deviceid.from_raw("OK1ABC>APDR16:!.."), "APRSdroid")

        missing_dir = self.folder / "sub" / "cache"
        payload = json.dumps({"tocalls": {"APNEW1": {"vendor": "Acme", "model": "New"}}}).encode("utf-8")

        class FakeResp:
            def read(self):
                return payload

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

        with mock.patch.object(deviceid.urllib.request, "urlopen", return_value=FakeResp()):
            self.assertTrue(deviceid.refresh(missing_dir))
        self.assertTrue((missing_dir / deviceid.CACHE_NAME).exists())


class StationTest(unittest.TestCase):
    def test_station_remembers_its_device_not_for_its_objects(self):
        s = st.Station(st.StationConfig("OK1SIM-7", [], "/-", ""), lambda *_: None, parse,
                       lambda *_: None, lambda *_: None, lambda: None, lambda: 1)
        for raw in ("OK1ABC>APDR16,TCPIP*:;HAMFEST  *111111z5012.34N/01234.56E/Meeting",
                    "OK1ABC>APDR16,TCPIP*:!4930.00N/01300.00E$phone",
                    "OK1ABC>APRS,TCPIP*:>just a status"):  # the generic APRS says nothing: what we knew stays
            s.handle_is_packet({**parse(raw), "raw": raw})
        self.assertEqual(s.heard["OK1ABC"]["device"], "APRSdroid")
        self.assertNotIn("device", s.heard["HAMFEST"])
