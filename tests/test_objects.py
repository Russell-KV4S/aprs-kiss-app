"""Our APRS objects: the packet, the repeats, a kill (through the engine: test_engine)."""

import time
import unittest

import aprslib

from aprs_kiss_core import objects
from aprs_kiss_core.objects import Objects

NOON = 1795867200  # 2026-11-28 12:00 UTC


class PacketTest(unittest.TestCase):
    def test_info_reads_back(self):
        line = "OK1SIM>APZHAK:" + objects.info("OK0XYZ", 49.7686, 13.4123, "/r", "145.600MHz T088 -060 Plzen",
                                               now=NOON)
        self.assertTrue(line.endswith(";OK0XYZ   *281200z4946.12N/01324.74Er145.600MHz T088 -060 Plzen"))
        p = aprslib.parse(line)
        self.assertEqual((p["format"], p["object_name"].strip(), p["alive"]), ("object", "OK0XYZ", True))
        self.assertAlmostEqual(p["latitude"], 49.7686, places=3)
        self.assertEqual(p["symbol"], "r")
        killed = aprslib.parse("OK1SIM>APZHAK:" + objects.info("OK0XYZ", 49.7686, 13.4123, alive=False, now=NOON))
        self.assertFalse(killed["alive"])

    def test_names(self):
        self.assertEqual(objects.clean_name("  Field Day "), "Field Day")
        self.assertEqual(objects.clean_name("Plzeň"), "Plzen")
        self.assertEqual(objects.comment_text({"comment": "Krkavec – Plzeň"}), "Krkavec - Plzen")
        for bad in ("", "TOOLONGNAME", "A|B", "日本"):
            with self.assertRaises(ValueError):
                objects.clean_name(bad)

    def test_frequency(self):
        self.assertEqual(objects.frequency_text(145.6, 88.5, -600), "145.600MHz T088 -060")
        self.assertEqual(objects.frequency_text(438.725, None, -7600), "438.725MHz Toff -760")
        self.assertEqual(objects.frequency_text(144.8), "144.800MHz")
        self.assertEqual(objects.frequency_text(None), "")
        self.assertEqual(objects.comment_text({"mhz": 145.6, "tone": 88.5, "offset_khz": -600, "comment": "x" * 60}),
                         "145.600MHz T088 -060 " + "x" * 22)
        with self.assertRaises(ValueError):
            objects.frequency_text(145.6, 20)

    def test_schedule(self):
        o = Objects()
        e = o.put("ZAVOD", 49.7, 13.4, "/E", "Field day", minutes=10, now=0)
        self.assertEqual(o.due(0), [e])
        o.sent(e, 0)
        self.assertEqual(e["next"], 60)  # soon again, for those who missed it
        o.sent(e, 60)
        o.sent(e, 360)
        self.assertEqual(e["next"], 960)  # then steady
        o.kill("ZAVOD", 400)
        self.assertEqual(o.live(), [])
        for t in (400, 460, 760):
            self.assertEqual(o.due(t), [e])
            o.sent(e, t)
        self.assertEqual(o.items, [])  # the last kill copy: forgotten
        with self.assertRaises(ValueError):
            o.put("X", 49.7, 13.4, minutes=7)

    def test_switch_off_and_on(self):
        o = Objects()
        e = o.put("PARK", 49.7, 13.4, "/E", minutes=30, now=0)
        o.sent(e, 0)
        o.switch("PARK", False, 100)
        self.assertIn(";PARK     _", objects.entry_info(e))  # goes out as killed
        for t in (100, 160, 460):
            self.assertEqual(o.due(t), [e])
            o.sent(e, t)
        self.assertEqual(o.due(10 ** 9), [])  # then quiet
        self.assertEqual([x["name"] for x in o.live()], ["PARK"])  # but kept
        self.assertEqual(o.on(), [])
        o.switch("PARK", True, 1000)
        self.assertEqual(o.due(1000), [e])
        self.assertIn(";PARK     *", objects.entry_info(e))
        o.switch("PARK", False, 2000)
        o.sent(e, 2000), o.sent(e, 2060), o.sent(e, 2360)
        o.kill("PARK", 3000)  # switched off and quiet: deleting it sends nothing more
        self.assertEqual(o.items, [])

    def test_dates(self):
        o = Objects()
        e = o.put("HAMFEST", 49.7, 13.4, "/E", minutes=60, now=0, start=1000, until=5000)
        self.assertTrue(o.waiting(e, 0))
        self.assertEqual(o.due(999), [])  # nothing before its start
        self.assertEqual(o.due(1000), [e])
        self.assertIn(";HAMFEST  *", objects.entry_info(e))
        o.sent(e, 1000)
        self.assertEqual(o.expire(4999), [])
        self.assertEqual(o.expire(5000), [e])  # its end: switched off by itself, out as killed
        self.assertTrue(e["off"] and e["ended"])
        self.assertIn(";HAMFEST  _", objects.entry_info(e))
        self.assertEqual(o.due(5000), [e])
        with self.assertRaises(ValueError):
            o.switch("HAMFEST", True, 6000)  # past its end: change the dates first
        with self.assertRaises(ValueError):
            o.put("X", 49.7, 13.4, now=100, until=50)
        with self.assertRaises(ValueError):
            o.put("X", 49.7, 13.4, now=0, start=500, until=400)

    def test_ended_before_start_never_on_air(self):
        o = Objects()
        e = o.put("LATER", 49.7, 13.4, now=0, start=100, until=200)
        o.switch("LATER", False, 10)
        self.assertIsNone(e["next"])  # never went out: nothing to send
        o.switch("LATER", True, 20)
        self.assertEqual(e["next"], 100)

    def test_moved_to_later_start_leaves_the_maps(self):
        o = Objects()
        e = o.put("NET", 49.7, 13.4, now=0)
        o.sent(e, 0)
        e = o.put("NET", 49.7, 13.4, now=10, start=10000)
        self.assertEqual(o.due(10), [e])
        self.assertIn(";NET      _", objects.entry_info(e))
        for t in (10, 70, 370):
            o.sent(e, t)
        self.assertEqual(e["next"], 10000)
        self.assertIn(";NET      *", objects.entry_info(e))

    def test_days(self):
        import datetime as dt

        start = objects.parse_day("10.5.2027")
        self.assertEqual(dt.datetime.fromtimestamp(start), dt.datetime(2027, 5, 10))
        self.assertEqual(objects.parse_day("2027-05-10"), start)
        self.assertEqual(objects.parse_day("10. 5. 27"), start)
        end = objects.parse_day("12.10.2027", end=True)
        self.assertEqual(dt.datetime.fromtimestamp(end), dt.datetime(2027, 10, 13))  # the whole 12th
        self.assertEqual(objects.day_text(end, end=True), "12.10.2027")
        self.assertEqual(objects.day_text(start, iso=True), "2027-05-10")
        noon = dt.datetime(2027, 3, 1, 12).timestamp()
        self.assertEqual(objects.parse_day("10.5.", today=noon), start)
        self.assertIsNone(objects.parse_day(" "))
        for bad in ("31.2.2027", "zitra", "5/10/2027"):
            with self.assertRaises(ValueError):
                objects.parse_day(bad)

    def test_five_minutes_only_internet(self):
        o = Objects()
        with self.assertRaises(ValueError):
            o.put("WX", 49.7, 13.4, minutes=5, via="both")
        self.assertEqual(o.put("WX", 49.7, 13.4, minutes=5, via="internet")["minutes"], 5)
        self.assertEqual(o.put("FAR", 49.7, 13.4, minutes=120, via="radio")["minutes"], 120)

    def test_rename_kills_old(self):
        o = Objects()
        o.put("OLD", 49.7, 13.4, now=0)
        o.put("NEW", 49.7, 13.4, now=10, replaces="OLD")
        self.assertEqual([e["name"] for e in o.live()], ["NEW"])
        self.assertTrue(next(e for e in o.items if e["name"] == "OLD")["killed"])

    def test_rename_at_max_objects_retract_clear_and_date_bounds(self):
        o = objects.Objects()
        for i in range(objects.MAX_OBJECTS):
            o.put(f"OBJ{i}", 49.7, 13.4, now=10)
        renamed = o.put("RENAMED", 49.7, 13.4, now=20, replaces="OBJ0")
        self.assertEqual(renamed["name"], "RENAMED")
        self.assertEqual(len(o.live()), objects.MAX_OBJECTS)

        # Switching off clears any pending retract flag
        o2 = objects.Objects()
        o2.put("EV", 49.7, 13.4, now=10)
        o2.sent(o2.get("EV"), 10)
        e = o2.put("EV", 49.7, 13.4, now=20, start=100)
        self.assertTrue(e.get("retract"))
        o2.switch("EV", False, now=25)
        self.assertNotIn("retract", o2.get("EV"))

        with self.assertRaises(ValueError):
            objects.parse_day("9999-12-31", end=True)


if __name__ == "__main__":
    unittest.main()
