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


class TextCodecTest(unittest.IsolatedAsyncioTestCase):
    def test_utf8_split_between_frames(self):
        from aprs_kiss_core.textcodec import TextCodec
        c = TextCodec()
        raw = "Zpráva č. 5".encode()
        cut = raw.index("č".encode()) + 1
        self.assertEqual(c.decode(raw[:cut]) + c.decode(raw[cut:]), "Zpráva č. 5")
        self.assertEqual(c.charset, "auto")
        self.assertEqual(c.encode("čau"), "čau".encode())

    def test_code_page_found_and_kept_for_sending(self):
        from aprs_kiss_core.textcodec import TextCodec
        text = "Vítejte na BBS, máte 3 nové zprávy. Příliš žluťoučký kůň úpěl ďábelské ódy."
        for cp in ("cp852", "iso8859_2", "cp1250"):
            c = TextCodec()
            self.assertEqual(c.decode(text.encode(cp)), text, cp)
            self.assertTrue(c.legacy)
            self.assertEqual(c.encode("Děkuji"), "Děkuji".encode(c.charset))

    async def test_session_reads_an_old_bbs(self):
        from aprs_kiss_core import session
        got = []

        async def send(raw):
            pass

        s = session.Session(ax25.Address.parse("N0CALL"), ax25.Address.parse("N0BBS"), [], send, got.append,
                            lambda st, why: None)
        s._deliver("Máte 2 nové zprávy, příliš žluťoučký kůň\r".encode("cp852"))
        self.assertEqual(got, ["Máte 2 nové zprávy, příliš žluťoučký kůň\n"])


class HiddenAcksTest(unittest.TestCase):
    def test_hide_s(self):
        f = MonitorFilter(hide_s=True)
        self.assertFalse(f.wanted("12:00:00 << N0BBS>N0CALL <RR R R3>"))
        self.assertFalse(f.wanted("12:00:00 >> N0CALL>N0BBS <REJ R R1 F>"))
        self.assertTrue(f.wanted("12:00:00 << N0BBS>N0CALL <I C S1 R2>: text"))
        self.assertTrue(f.wanted("12:00:00 << N0BBS>N0CALL <UA R F>"))


class PacketHeardAndLogTest(unittest.IsolatedAsyncioTestCase):
    async def test_heard_and_log(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        e = Engine(Config(callsign="N0CALL", terminal_log=True).validate(), pathlib.Path(tmp.name))
        node = ax25.Address.parse("N0NODE-7")
        digi = ax25.Address("N0DIG", 1, True)
        nodes = b"\xff" + alias("PILSEN") + addr("N0CALL-7") + alias("BRNO") + addr("N0CALL-5") + bytes([192])
        e._on_frame(ax25.Frame(ax25.Address.parse("NODES"), node, [digi], nodes, ax25.U_UI, netrom.PID_NETROM).encode())
        e._on_frame(ax25.Frame(ax25.Address.parse("APRS"), ax25.Address.parse("N0APRS"), [], b">hi").encode())
        self.assertEqual(list(e.packet_heard), ["N0NODE-7"])
        self.assertEqual(e.packet_heard["N0NODE-7"]["kinds"], ["node"])
        self.assertEqual(e.packet_heard["N0NODE-7"]["path"], "N0DIG-1")
        e._terminal("N0BBS", "state", "connected to N0BBS")
        e._terminal("N0BBS", "rx", "Welcome\r")
        e._terminal("N0BBS", "tx", "L\n")
        files = list((pathlib.Path(tmp.name) / "logs").glob("*_N0BBS.txt"))
        self.assertEqual(len(files), 1)
        text = files[0].read_text(encoding="utf-8")
        self.assertIn("connected to N0BBS", text)
        self.assertIn("Welcome\n>>> L\n", text)


if __name__ == "__main__":
    unittest.main()
