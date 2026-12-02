"""Message delivery states, the packet log and captures, aprsnets.com, LoRa text over BLE, the viscous fill-in,
radio paths on the map, GPX/KML, ISS passes and no EMERGENCY without a callsign."""

import asyncio
import pathlib
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from aprs_kiss_core import ax25, digipeater, iss, nets, packetlog, rfpaths, station, trackexport  # noqa: E402
from aprs_kiss_core.ble import TextBridge  # noqa: E402
from aprs_kiss_core.config import Config  # noqa: E402
from aprs_kiss_core.parser import parse  # noqa: E402

HERE = pathlib.Path(__file__).parent


class DeliveryTest(unittest.IsolatedAsyncioTestCase):
    async def test_digipeated_then_acked(self):
        sent = []

        async def send(raw):
            sent.append(raw)

        st = station.Station(station.StationConfig("N0CALL-7"), send, parse, lambda p: None,
                             lambda m: None, lambda: None, lambda: 1)
        st.tx_enabled = True
        st.retry_delays = (10, 20)
        msg = await st.send_message("N0CALL-9", "Hello")
        self.assertEqual(msg.shown_state, "sent")
        back = ax25.Frame.decode(sent[0])
        back.path = [ax25.Address("N0DIG", 1, True)]
        st.handle_frame(back.encode())
        self.assertEqual((msg.shown_state, msg.digipeated_by), ("digipeated", "N0DIG-1"))
        ack = f":N0CALL-7 :ack{msg.msg_id}".encode()
        st.handle_frame(ax25.Frame(ax25.Address.parse("APRS"), ax25.Address.parse("N0CALL-9"), [], ack).encode())
        await asyncio.sleep(0.02)
        self.assertEqual(msg.shown_state, "acked")
        await st.close()

    def test_retry_schedule(self):
        self.assertEqual(Config(msg_retries="15, 45").retry_delays(), (15, 45))
        self.assertEqual(Config(msg_retries="5, 9999").retry_delays(), (30, 60, 120, 240))
        self.assertEqual(Config(msg_retries="abc").retry_delays(), (30, 60, 120, 240))


class PacketLogTest(unittest.TestCase):
    def test_pcap_round_trip_and_fields(self):
        log = packetlog.PacketLog()
        f = ax25.Frame(ax25.Address.parse("APRS"), ax25.Address.parse("N0CALL"), [ax25.Address("N0DIG", 1, True)],
                       b"!5000.00N/01400.00E-hi")
        log.add(f.encode(), when=1_800_000_000.25)
        log.add(f.encode(), out=True, when=1_800_000_001.0)
        back = packetlog.from_pcap(packetlog.to_pcap(log.entries))
        self.assertEqual([e.raw for e in back], [e.raw for e in log.entries])
        self.assertAlmostEqual(back[0].time, 1_800_000_000.25, places=3)
        fields = dict(packetlog.fields(f.encode()))
        self.assertEqual((fields["source"], fields["path"]), ("N0CALL", "N0DIG-1*"))
        self.assertIn("21 35 30 30", packetlog.hexdump(f.encode()))  # "!500"
        with self.assertRaises(ValueError):
            packetlog.from_pcap(b"nonsense" * 4)


class NetsTest(unittest.TestCase):
    def test_parse(self):
        found = nets.parse((HERE / "data_aprsnets.html").read_text(encoding="utf-8"))
        self.assertGreater(len(found), 5)
        on = [n for n in found if n.on]
        self.assertTrue(on and all(n.to for n in on))
        self.assertTrue(any(not n.on and n.when for n in found))
        net = nets.Net("x", "X", True, 1, "N0NET", "CQ hello from [your town]", "", "")
        self.assertEqual(nets.checkin_text(net, "JO60UF"), "CQ hello from JO60UF")
        page = (HERE / "data_aprsnets_checkin.html").read_text(encoding="utf-8")
        to, text = nets.checkin_of(page)
        self.assertTrue(to and "[your town]" in text)


class LoraTextTest(unittest.TestCase):
    def test_text_lines_both_ways(self):
        b = TextBridge()
        kiss = b.incoming(b"N0CALL-7>APLRT1,WIDE1-1:!5000.00N/01400.00E>LoRa\r\n")
        self.assertTrue(b.text)
        frames = ax25.KissDecoder().feed(kiss)
        self.assertEqual(ax25.Frame.decode(frames[0]).tnc2(), "N0CALL-7>APLRT1,WIDE1-1:!5000.00N/01400.00E>LoRa")
        out = ax25.Frame(ax25.Address.parse("APRS"), ax25.Address.parse("N0CALL"), [], b">hi").encode()
        self.assertEqual(b.outgoing(ax25.kiss_frame(out)), b"N0CALL>APRS:>hi\n")

    def test_kiss_passes_through(self):
        b = TextBridge()
        data = ax25.kiss_frame(ax25.Frame(ax25.Address.parse("APRS"), ax25.Address.parse("N0CALL"), [], b">x").encode())
        self.assertEqual(b.incoming(data), data)
        self.assertFalse(b.text)
        self.assertEqual(b.outgoing(data), data)


class ViscousTest(unittest.TestCase):
    def test_repeated_by_another(self):
        d = digipeater.Dedupe()
        f = ax25.Frame(ax25.Address.parse("APRS"), ax25.Address.parse("N0CALL"), [ax25.Address.parse("WIDE1-1")], b">x")
        since = time.monotonic()
        self.assertFalse(d.repeated_since(f, since))
        f2 = ax25.Frame(f.destination, f.source, [ax25.Address("N0DIG", 0, True)], f.info)
        d.note(f2)
        self.assertTrue(d.repeated_since(f, since))


class RfPathsTest(unittest.TestCase):
    def test_direct_coverage_route(self):
        now = time.time()
        heard = {
            "N0DIG": {"latitude": 50.0, "longitude": 13.0, "last_rf": now, "path": []},
            "N0CALL-1": {"latitude": 50.2, "longitude": 13.2, "last_rf": now, "path": ["N0DIG*", "WIDE2-1"]},
            "N0CALL-2": {"latitude": 49.9, "longitude": 13.4, "last_rf": now, "path": ["WIDE1*", "WIDE2-1"]},
            "N0CALL-3": {"latitude": 49.0, "longitude": 12.0, "last_rf": now - 9999, "path": []},
        }
        self.assertEqual({c for c, _p in rfpaths.direct(heard, now)}, {"N0DIG"})
        cover = rfpaths.coverage(heard, now)
        self.assertEqual(list(cover), ["N0DIG"])
        self.assertEqual(cover["N0DIG"][1], [(50.2, 13.2)])
        self.assertEqual(rfpaths.digis(["N0DIG*", "WIDE2*", "qAR", "N1DIG-3*"]), ["N0DIG", "N1DIG-3"])
        self.assertEqual(rfpaths.route((50.2, 13.2), ["N0DIG*"], heard, (49.5, 13.5)),
                         [(50.2, 13.2), (50.0, 13.0), (49.5, 13.5)])


class TrackTest(unittest.TestCase):
    def test_gpx_kml(self):
        track = [[1_800_000_100, 50.1, 13.1], [1_800_000_000, 50.0, 13.0], ["bad"]]
        gpx = trackexport.export("gpx", "N0CALL-9", track).decode()
        self.assertLess(gpx.index('lat="50.000000"'), gpx.index('lat="50.100000"'))  # time order
        self.assertIn("<name>N0CALL-9</name>", gpx)
        kml = trackexport.export("kml", "N0CALL-9", track).decode()
        self.assertIn("13.000000,50.000000 13.100000,50.100000", kml)
        self.assertTrue(trackexport.file_name("N0CALL/9", "gpx").startswith("N0CALL_9-"))


class IssTest(unittest.TestCase):
    L1 = "1 25544U 98067A   26336.03855818  .00005736  00000+0  10958-3 0  9994"
    L2 = "2 25544  51.6312 189.4115 0007380  86.5380 273.6453 15.49681516597778"

    def test_passes(self):
        el = iss.parse_tle(self.L1, self.L2)
        found = iss.passes(el, 50.2, 13.7, el.epoch, 24)
        self.assertTrue(4 <= len(found) <= 8)
        for p in found:
            self.assertTrue(10 <= p.max_elevation <= 90 and 2 < p.minutes < 13 and p.aos < p.peak < p.los)
        x, y, z = iss.position_eci(el, el.epoch)
        self.assertTrue(400 < (x * x + y * y + z * z) ** 0.5 - 6378 < 440)

    def test_tle_cached(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = pathlib.Path(tmp.name)
        (folder / "iss_tle.json").write_text(f'{{"at": {time.time()}, "line1": "{self.L1}", "line2": "{self.L2}"}}')
        self.assertEqual(iss.load_tle(folder, "test"), (self.L1, self.L2))  # no network asked

    def test_not_a_tle(self):
        with self.assertRaises(ValueError):
            iss.parse_tle("x", "y")


class EmergencyTest(unittest.TestCase):
    def test_no_emergency_from_a_placeholder(self):
        self.assertEqual(Config(callsign="N0CALL-7", mic_e_status="emergency").validate().mic_e_status, "en_route")
        self.assertEqual(Config(callsign="", mic_e_status="emergency").validate().mic_e_status, "en_route")
        self.assertEqual(Config(callsign="OK1SIM", mic_e_status="emergency").validate().mic_e_status, "emergency")


if __name__ == "__main__":
    unittest.main()
