"""TAK: TAK Protocol v1 encoding (checked against takproto by hand), GeoChat, and the engine's TAK mode."""

import asyncio
import gzip
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from aprs_kiss_core import tak, uvcore  # noqa: E402
from aprs_kiss_core.ax25 import Address, Frame  # noqa: E402
from aprs_kiss_core.config import Config  # noqa: E402
from aprs_kiss_core.engine import Engine, TransmitRefused  # noqa: E402

# A PLI as takproto.xml2proto() writes it for an ATAK event (callsign PEPA, team Red, battery 77).
ATAK_PLI = bytes.fromhex(
    "bf01bf129e010a09612d662d472d552d432a0b414e44524f49442d61626330808d97a6a03438808d97a6a03440c0dcbb"
    "a6a0344a036d2d67518fc2f5285ccf48405952b81e85eb512a4061000000000000794069000000000000244071000000"
    "00000024407a3d12110a092a3a2d313a737463701204504550411a100a0352656412095465616d204c6561642a02084d"
    "3a12090000000000000040110000000000805640"
)


class CodecTest(unittest.TestCase):
    def test_pli_round_trip(self):
        ev = tak.pli("OK1SIM-14", "OK1SIM", 49.6203, 13.1627, team="Cyan", hae=412.0, speed=1.5, course=87.0,
                     now=1795400000)
        raw = ev.encode()
        self.assertTrue(raw.startswith(tak.MESH_HEADER))
        self.assertLessEqual(len(raw), tak.MAX_PAYLOAD)
        back = tak.decode(raw)
        self.assertEqual((back.type, back.uid, back.callsign, back.team, back.role),
                         ("a-f-G-U-C", "OK1SIM-14", "OK1SIM", "Cyan", "Team Member"))
        self.assertAlmostEqual(back.lat, 49.6203)
        self.assertEqual((back.hae, back.speed, back.course), (412.0, 1.5, 87.0))
        self.assertEqual(back.stale_ms - back.time_ms, 600000)

    def test_reads_what_atak_sends(self):
        ev = tak.decode(ATAK_PLI)
        self.assertEqual((ev.uid, ev.callsign, ev.team, ev.role), ("ANDROID-abc", "PEPA", "Red", "Team Lead"))
        self.assertEqual((ev.lat, ev.lon, ev.hae, ev.speed, ev.course, ev.battery), (49.62, 13.16, 400.0, 2.0, 90.0, 77))

    def test_geochat(self):
        evs = tak.geochat_events("OK1SIM-14", "OK1SIM", "Sraz u kóty 412 v 10:00 & díky")
        self.assertEqual(len(evs), 1)
        back = tak.decode(evs[0].encode())
        self.assertEqual(back.type, "b-t-f")
        self.assertEqual(back.extra, {"chatroom": "All", "sender": "OK1SIM", "to": "All",
                                      "text": "Sraz u kóty 412 v 10:00 & díky"})
        long = tak.geochat_events("OK1SIM-14", "OK1SIM", "slyšíš mě dobře? " * 30)
        self.assertGreater(len(long), 1)
        self.assertTrue(all(len(e.encode()) <= tak.MAX_PAYLOAD for e in long))
        text = " ".join(tak.decode(e.encode()).extra["text"] for e in long)
        self.assertEqual(text.split(), ("slyšíš mě dobře? " * 30).split())

    def test_full_atak_geochat_is_read(self):
        detail = ('<__chat parent="RootContactGroup" chatroom="All Chat Rooms" id="All Chat Rooms" '
                  'senderCallsign="PEPA"><chatgrp uid0="ANDROID-abc" uid1="All Chat Rooms"/></__chat>'
                  '<remarks source="BAO.F.ATAK.ANDROID-abc" to="All Chat Rooms" time="x">Ahoj &amp; čau</remarks>')
        self.assertEqual(tak.read_chat(detail)["text"], "Ahoj & čau")
        self.assertEqual(tak.read_chat(detail)["sender"], "PEPA")

    def test_garbage(self):
        for bad in (b"", b"\xbf\x01\xbf\xff\xff", b"hello", b"\xbf\x02\xbf"):
            with self.assertRaises(ValueError):
                tak.decode(bad)

    def test_decode_safety_and_quoted_chat(self):
        with self.assertRaises(ValueError):
            tak._varint(-1)
        # Wire-type 5 (32-bit float) truncated
        with self.assertRaises(ValueError):
            list(tak._fields(b"\x0d\x00\x00"))

        # geochat quotes '"' with single quotes via quoteattr, and hae/ce/le omitted 0.0 round-trips as 0.0
        ev = tak.geochat("OK1SIM-14", 'Call "Quoted"', "hi", to_uid="r1", to_callsign='Room "A"', now=1795400000)
        back = tak.decode(ev.encode())
        self.assertEqual((back.hae, back.ce, back.le), (0.0, 0.0, 0.0))
        self.assertEqual(back.extra["sender"], 'Call "Quoted"')
        self.assertEqual(back.extra["chatroom"], 'Room "A"')

        # Non-finite lat raises ValueError instead of storing NaN
        nan_lat = tak.pli("OK1SIM-14", "OK1SIM", float("nan"), 13.0, now=1795400000).encode()
        with self.assertRaises(ValueError):
            tak.decode(nan_lat)

    def test_uvcore_reassembler_and_cot_safety(self):
        r = uvcore.Reassembler()
        self.assertIsNone(r.add(b"\x00\x01\x00\x02hello"))
        # Mismatched total=3 for same fragment ID resets cleanly instead of KeyError on index 2
        self.assertIsNone(r.add(b"\x00\x01\x01\x03world"))

        # NaN point coordinates are not emitted into event
        nan_xml = b'<event version="2.0" uid="U1" type="a-f-G-U-C"><point lat="nan" lon="inf" hae="nan"/></event>'
        parsed = uvcore.read_cot(gzip.compress(nan_xml))
        self.assertIsNotNone(parsed)
        self.assertNotIn("lat", parsed)
        self.assertIsNone(parsed["hae"])

        # Oversized gzipped CoT payload is rejected cleanly
        big_xml = b'<event version="2.0" uid="U1" type="a-f-G-U-C"><detail>' + (b"x" * 1024) + b"</detail></event>"
        orig_max = uvcore.MAX_COT_BYTES
        uvcore.MAX_COT_BYTES = 128
        try:
            self.assertIsNone(uvcore.read_cot(gzip.compress(big_xml)))
        finally:
            uvcore.MAX_COT_BYTES = orig_max


class EngineTakTest(unittest.IsolatedAsyncioTestCase):
    async def test_tak_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng = Engine(Config(callsign="OK1SIM-14", latitude=49.62, longitude=13.16, tak_enabled=True,
                                tak_team="Red", aprsis_enabled=True, licence_confirmed=True).validate(),
                         pathlib.Path(tmp))
            sent = []

            async def send_frame(raw):
                sent.append(Frame.decode(raw))

            eng.send_frame = send_frame
            self.assertEqual(eng.exclusive_mode, "tak")
            self.assertIsNone(eng.aprsis)
            with self.assertRaises(TransmitRefused):
                await eng.send_aprs_message("OK1ABC", "hi")
            # a station and a message heard on the radio
            pepa = tak.pli("OK1PEP-9", "PEPA", 49.7, 13.4, team="Blue")
            eng._on_frame(Frame(Address.parse("TAK"), Address.parse("OK1PEP-9"), [], pepa.encode()).encode())
            msg = tak.geochat_events("OK1PEP-9", "PEPA", "jsem na místě")[0]
            eng._on_frame(Frame(Address.parse("TAK"), Address.parse("OK1PEP-9"), [], msg.encode()).encode())
            self.assertEqual(eng.tak_stations["OK1PEP-9"]["callsign"], "PEPA")
            self.assertEqual(eng.tak_stations["OK1PEP-9"]["team"], "Blue")
            self.assertEqual([c["text"] for c in eng.tak_chat], ["jsem na místě"])
            # APRS is ignored in TAK mode
            eng._on_frame(Frame(Address.parse("APRS"), Address.parse("OK1XYZ"), [], b"!4942.00N/01318.00E-").encode())
            self.assertEqual(eng.station.heard, {})
            # sending
            await eng.send_tak_position()
            await eng.send_tak_chat("rozumím", "OK1PEP-9", "PEPA")
            # our position also as UV-CORE's packet; a message to a TAK station only as TAK
            self.assertEqual([str(f.destination) for f in sent], ["TAK", "OPENRL", "TAK"])
            me = tak.decode(sent[0].info)
            self.assertEqual((me.uid, me.team, me.callsign), ("OK1SIM-14", "Red", "OK1SIM-14"))
            self.assertEqual(tak.decode(sent[2].info).extra["to"], "OK1PEP-9")
            self.assertTrue(eng.tak_chat[-1]["out"])
            self.assertTrue(any("TAK PLI PEPA (Blue, Team Member) 49.70000 13.40000" in line for line in eng.monitor))
            self.assertTrue(any("TAK GeoChat PEPA → All: jsem na místě" in line for line in eng.monitor))


    async def test_uvcore(self):
        """ATAK with the UV-CORE plugin (BTECH UV-PRO): its own packets to OPENRL, heard and answered."""
        import asyncio
        import gzip
        from aprs_kiss_core import uvcore

        self.assertEqual(uvcore.wire_callsign("Alpha Lead"), "ALPHLD")
        self.assertEqual(uvcore.wire_callsign("OK1SIM-14"), "OK1SM1")
        packet = uvcore.decode(uvcore.gps_packet("ALPHLD", "Alpha Lead", 49.7, 13.4, 350, 2.5, 90.0, 80, "Blue"))
        g = uvcore.read_gps(packet.value)
        self.assertEqual((g["wire"], g["callsign"], g["team"], g["alt"], g["battery"]),
                         ("ALPHLD", "Alpha Lead", "Blue", 350, 80))
        self.assertAlmostEqual(g["lat"], 49.7, places=6)
        self.assertEqual(len(packet.value) >= 22, True)
        with tempfile.TemporaryDirectory() as tmp:
            eng = Engine(Config(callsign="OK1SIM-14", latitude=49.62, longitude=13.16, tak_enabled=True).validate(),
                         pathlib.Path(tmp))
            eng.station.tx_enabled = True
            sent = []

            async def send_frame(raw):
                sent.append(Frame.decode(raw))

            eng.send_frame = send_frame

            def hear(info: bytes) -> None:
                eng._on_frame(Frame(Address.parse("OPENRL"), Address.parse("OK1ABC-7"), [], info).encode())

            hear(uvcore.gps_packet("ALPHLD", "Alpha Lead", 49.7, 13.4, team="Blue"))
            st = eng.tak_stations["uvcore:ALPHLD"]
            self.assertEqual((st["callsign"], st["team"], st["uvcore"]), ("Alpha Lead", "Blue", "ALPHLD"))
            # a message to us: in GeoChat, and its delivery acknowledged
            hear(uvcore.chat_packet("ALPHLD", eng.uvcore_wire, 4242, "jsem na místě"))
            await asyncio.sleep(0)
            self.assertEqual((eng.tak_chat[-1]["from"], eng.tak_chat[-1]["text"]), ("Alpha Lead", "jsem na místě"))
            self.assertEqual(uvcore.read_ack(uvcore.decode(sent[-1].info).value), (4242, uvcore.DELIVERED))
            hear(uvcore.chat_packet("ALPHLD", "BRAVO", 5, "not for us"))
            self.assertEqual(eng.tak_chat[-1]["text"], "jsem na místě")
            # a ping: our position is the answer (TAK and UV-CORE)
            sent.clear()
            hear(uvcore.ping_packet("ALPHLD"))
            for _ in range(3):
                await asyncio.sleep(0)
            self.assertEqual([str(f.destination) for f in sent], ["TAK", "OPENRL"])
            # writing to a UV-CORE station: only its own packet, to its room; the ack marks it delivered
            sent.clear()
            await eng.send_tak_chat("rozumím", "uvcore:ALPHLD", "Alpha Lead")
            self.assertEqual([str(f.destination) for f in sent], ["OPENRL"])
            c = uvcore.read_chat(uvcore.decode(sent[0].info).value)
            self.assertEqual((c["room"], c["text"]), ("ALPHLD", "rozumím"))
            hear(uvcore.ack_packet(c["id"]))
            self.assertTrue(eng.tak_chat[-1]["delivered"])
            # to everybody: both formats
            sent.clear()
            await eng.send_tak_chat("všem")
            self.assertEqual([str(f.destination) for f in sent], ["TAK", "OPENRL"])
            # a CoT event in two fragments (gzipped XML)
            xml = ('<event version="2.0" uid="ANDROID-1234" type="a-f-G-U-C" how="h-e"><point lat="49.8" lon="13.5" '
                   'hae="9999999.0" ce="9999999.0" le="9999999.0"/><detail><contact callsign="Charlie"/>'
                   '<__group name="Red" role="Medic"/></detail></event>')
            data = gzip.compress(xml.encode())
            half = len(data) // 2
            hear(uvcore._tlv(uvcore.COT_FRAGMENT, b"\x00\x07\x00\x02" + data[:half]))
            self.assertNotIn("ANDROID-1234", eng.tak_stations)
            hear(uvcore._tlv(uvcore.COT_FRAGMENT, b"\x00\x07\x01\x02" + data[half:]))
            self.assertEqual((eng.tak_stations["ANDROID-1234"]["callsign"], eng.tak_stations["ANDROID-1234"]["team"]),
                             ("Charlie", "Red"))
            self.assertTrue(any("UV-CORE position Alpha Lead" in line for line in eng.monitor))

    async def test_tak_frames_are_not_aprs_outside_tak_mode(self):
        # A TAK PLI whose protobuf bytes happen to look like an APRS position must not become a station.
        with tempfile.TemporaryDirectory() as tmp:
            eng = Engine(Config(callsign="OK1SIM-7", latitude=49.62, longitude=13.16).validate(), pathlib.Path(tmp))
            for i in range(20):
                ev = tak.pli(f"ANDROID-{i:06x}", f"T{i}", 49.6 + i / 100, 13.1, team="Cyan")
                eng._on_frame(Frame(Address.parse("TAK"), Address.parse("OK1ABC-9"), [], ev.encode()).encode())
            self.assertEqual(eng.station.heard, {})
            self.assertEqual(list(eng.chat), [])
            self.assertTrue(any("TAK PLI T0" in line for line in eng.monitor))


if __name__ == "__main__":
    unittest.main()
