"""NET/ROM in the monitor, the monitor's filters, :BELL and the BBS's "all lines busy"."""

import asyncio
import pathlib
import sys
import tempfile
import types
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from aprs_kiss_core import ax25, netrom  # noqa: E402
from aprs_kiss_core.config import Config  # noqa: E402
from aprs_kiss_core.engine import BBS_BUSY_TEXT, Engine, is_bell  # noqa: E402
from aprs_kiss_core.monitorfilter import MonitorFilter  # noqa: E402


def addr(text: str) -> bytes:
    return ax25.Address.parse(text).encode(last=False, command=False)


def alias(text: str) -> bytes:
    return text.ljust(6).encode("ascii")


class NetRomTest(unittest.TestCase):
    def test_nodes_broadcast(self):
        info = b"\xff" + alias("PILSEN") + addr("N0CALL-7") + alias("BRNO") + addr("N0CALL-5") + bytes([192])
        self.assertEqual(netrom.describe(info, "NODES"), "NODES PILSEN: N0CALL-7:BRNO via N0CALL-5 q192")

    def test_broken_broadcast_is_not_described(self):
        self.assertIsNone(netrom.describe(b"\xff" + alias("PILSEN") + b"\x01\x02", "NODES"))

    def test_info_packet(self):
        info = addr("N0CALL-1") + addr("N0CALL-2") + bytes([7, 1, 2, 3, 4, 5 | netrom.MORE]) + b"hello\r"
        self.assertEqual(netrom.describe(info, "N0CALL-2"),
                         "NET/ROM N0CALL-1>N0CALL-2 ttl7 c0102 INFO s3 r4 MORE: hello")

    def test_connect_request(self):
        info = addr("N0CALL-1") + addr("N0CALL-2") + bytes([7, 1, 2, 0, 0, 1, 4]) + addr("N0CALL") + addr("N0CALL-1")
        self.assertEqual(netrom.describe(info, "N0CALL-2"),
                         "NET/ROM N0CALL-1>N0CALL-2 ttl7 c0102 CONN REQ win4 user N0CALL at N0CALL-1")

    def test_monitor_line(self):
        info = b"\xff" + alias("PILSEN") + addr("N0CALL-7") + alias("BRNO") + addr("N0CALL-5") + bytes([192])
        frame = ax25.Frame(ax25.Address.parse("NODES"), ax25.Address.parse("N0CALL-5"), [], info, ax25.U_UI,
                           netrom.PID_NETROM)
        self.assertEqual(Engine._monitor_line(frame), "N0CALL-5>NODES <UI>: NODES PILSEN: N0CALL-7:BRNO via N0CALL-5 q192")


class MonitorFilterTest(unittest.TestCase):
    def test_copies_within_30_seconds_are_left_out(self):
        f = MonitorFilter(dedupe=True)
        self.assertTrue(f.wanted("12:00:00 << N0CALL>APRS,WIDE1-1 <UI>: !5000.00N/01400.00E-"))
        self.assertFalse(f.wanted("12:00:02 << N0CALL>APRS,N0DIG-1*,WIDE1* <UI>: !5000.00N/01400.00E-"))
        self.assertTrue(f.wanted("12:00:40 << N0CALL>APRS,WIDE1-1 <UI>: !5000.00N/01400.00E-"))
        self.assertTrue(f.wanted("12:00:41 << N0CALL>APRS-1 <UI>: !5000.00N/01400.00E-"))  # another destination

    def test_repeated_i_frames_and_sent_frames_stay(self):
        f = MonitorFilter(dedupe=True)
        line = "12:00:00 << N0CALL>N0BBS <I C S1 R2>: text"
        self.assertTrue(f.wanted(line))
        self.assertTrue(f.wanted(line))
        sent = "12:00:00 >> N0BBS>APRS <UI>: hello"
        self.assertTrue(f.wanted(sent))
        self.assertTrue(f.wanted(sent))

    def test_quiet_hides_node_broadcasts(self):
        f = MonitorFilter(quiet=True)
        self.assertFalse(f.wanted("12:00:00 << N0CALL-5>NODES <UI>: NODES PILSEN"))
        self.assertFalse(f.wanted("12:00:00 << N0CALL-5>ID <UI>: N0CALL-5/R"))
        self.assertTrue(f.wanted("12:00:00 << N0CALL-5>APRS <UI>: >status"))
        self.assertTrue(f.wanted("12:00:00 << [IS] N0CALL>APRS: anything"))

    def test_off_shows_everything(self):
        f = MonitorFilter()
        line = "12:00:00 << N0CALL-5>NODES <UI>: NODES PILSEN"
        self.assertTrue(f.wanted(line))
        self.assertTrue(f.wanted(line))


class BellTest(unittest.TestCase):
    def test_bell(self):
        for text in (":BELL", ":bell", "  :Ring ", ":RING"):
            self.assertTrue(is_bell(text), text)
        for text in ("BELL", ":BELLS", "ring the :BELL", ""):
            self.assertFalse(is_bell(text), text)


class BusyBbsTest(unittest.IsolatedAsyncioTestCase):
    async def test_all_lines_busy_says_so_and_parts(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        e = Engine(Config(callsign="N0CALL").validate(), pathlib.Path(tmp.name))
        e.station.tx_enabled = True
        e.bbs_call = ax25.Address.parse("N0BBS")
        e.bbs = types.SimpleNamespace(can_accept=lambda _k: False, allowed=lambda k: k != "N0BAD")
        sent = []

        async def send(raw):
            sent.append(ax25.Frame.decode(raw))

        e.send_frame = send
        e._send_quietly = send
        caller = ax25.Address.parse("N0CALL-9")
        e._bbs_frame(ax25.Frame(e.bbs_call, caller, [], b"", ax25.U_SABM | ax25.PF, None, True), [])
        await asyncio.sleep(0.05)
        self.assertEqual([f.kind for f in sent], ["UA", "I", "DISC"])
        self.assertIn(BBS_BUSY_TEXT, sent[1].info.decode())
        # its UA to our DISC ends that link
        e._bbs_frame(ax25.Frame(e.bbs_call, caller, [], b"", ax25.U_UA | ax25.PF, None, False), [])
        self.assertEqual(e._busy, {})
        # a denied station still gets a plain DM
        sent.clear()
        e._bbs_frame(ax25.Frame(e.bbs_call, ax25.Address.parse("N0BAD"), [], b"", ax25.U_SABM | ax25.PF, None,
                                True), [])
        await asyncio.sleep(0.05)
        self.assertEqual([f.kind for f in sent], ["DM"])


if __name__ == "__main__":
    unittest.main()
