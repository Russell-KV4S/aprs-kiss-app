"""Blocked stations: nothing they write is shown; the report's e-mail."""

import pathlib
import sys
import tempfile
import time
import types
import unittest
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from aprs_kiss_core import mesnet  # noqa: E402
from aprs_kiss_core.ax25 import Address, Frame  # noqa: E402
from aprs_kiss_core.config import Config  # noqa: E402
from aprs_kiss_core.engine import Engine  # noqa: E402

try:
    from aprs_kiss_app import block_ui, distribution  # noqa: E402
except ImportError:
    block_ui = None


class ConfigTest(unittest.TestCase):
    def test_kept_without_ssid_and_never_our_own(self):
        conf = Config(callsign="OK1SIM-7", blocked_calls="n0call-9; N1CALL N0CALL,ok1sim-2").validate()
        self.assertEqual(conf.blocked_calls, "N0CALL, N1CALL")
        self.assertTrue(conf.is_blocked("n0call"))
        self.assertTrue(conf.is_blocked("N0CALL-13"))
        self.assertFalse(conf.is_blocked("N0CALLX"))
        self.assertFalse(conf.is_blocked("OK1SIM-7"))
        self.assertFalse(Config().is_blocked("N0CALL"))

    def test_on_and_off(self):
        conf = Config(callsign="OK1SIM")
        conf.set_blocked("N0CALL-7", True)
        conf.set_blocked("N0CALL", True)
        conf.set_blocked("OK1SIM-1", True)
        self.assertEqual(conf.blocked_calls, "N0CALL")
        self.assertEqual(Config.from_dict(conf.to_dict()).blocked_calls, "N0CALL")
        conf.set_blocked("N0CALL-3", False)
        self.assertEqual(conf.blocked_calls, "")


class EngineTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.engine = Engine(Config(callsign="OK1SIM-7", blocked_calls="N0CALL"), pathlib.Path(self.dir.name))

    def message(self, sender, **more):
        return {"from": sender, "text": "hi", "received_at": time.time(), "via": "radio", **more}

    async def test_messages(self):
        self.engine._on_message(self.message("N0CALL-5"))
        self.engine._on_message(self.message("N0CALL", group="CQ"))
        self.assertEqual(len(self.engine.messages), 0)
        self.engine._on_message(self.message("N1CALL"))
        self.assertEqual([m["from"] for m in self.engine.messages], ["N1CALL"])

    async def test_a_group_relayed_by_a_server(self):
        self.engine._on_message(self.message("N0CALL", text="N:HOTG hello"))
        self.assertEqual(len(self.engine.thursday), 0)

    async def test_packet_chat(self):
        for call in ("N0CALL-1", "N1CALL"):
            self.engine._chat_frame(Frame(Address.parse("CQ"), Address.parse(call), [], b"hello"))
        self.assertEqual([e["from"] for e in self.engine.chat], ["N1CALL"])

    async def test_bulletins(self):
        for call in ("N0CALL", "N1CALL"):
            self.engine._bulletin_in({"format": "bulletin", "from": call, "bid": "1", "message_text": "net tonight",
                                      "identifier": "", "raw": f"{call}>APRS::BLN1     :net tonight"}, "radio")
        self.assertEqual([e["from"] for e in self.engine.board.heard], ["N1CALL"])

    async def test_from_aprs_fi(self):
        def m(sender):
            return {"direction": "in", "from": sender, "to": "OK1SIM-7", "text": "hi", "time": time.time(), "via": "aprs.fi"}
        self.engine._aprsfi_merge([m("N0CALL-2"), m("N1CALL")], False)
        self.assertEqual([x["from"] for x in self.engine.messages], ["N1CALL"])

    async def test_mesnet(self):
        changes = []
        net = mesnet.MesNet(lambda: Address.parse("OK1SIM-7"), None, lambda: None, lambda *a: changes.append(a),
                            blocked=self.engine.config.is_blocked)
        body = mesnet.message_body(1, "hi", False)
        for call in ("N0CALL-7", "N1CALL"):
            self.assertTrue(net.handle(Frame(Address.parse("CQ"), Address.parse(call), [], bytes([mesnet.MARK]) + body,
                                             pid=mesnet.PID)))
        self.assertEqual([m["from"] for m in net.messages], ["N1CALL"])


@unittest.skipIf(block_ui is None, "flet is not installed")
class MenuTest(unittest.TestCase):
    def setUp(self):
        self.app = types.SimpleNamespace(engine=types.SimpleNamespace(config=Config(callsign="OK1SIM-7")),
                                         t=lambda key, **kw: key)
        self.contact = distribution.CONTACT
        self.addCleanup(lambda: setattr(distribution, "CONTACT", self.contact))

    def test_items(self):
        distribution.CONTACT = ""
        self.assertEqual(block_ui.menu_items(self.app, "OK1SIM-9"), [])
        self.assertEqual([i.content for i in block_ui.menu_items(self.app, "N0CALL-1")], ["blk_block"])
        distribution.CONTACT = "app@example.com"
        self.app.engine.config.set_blocked("N0CALL", True)
        self.assertEqual([i.content for i in block_ui.menu_items(self.app, "N0CALL-1")], ["blk_unblock", "rep_report"])

    def test_mail(self):
        distribution.CONTACT = "app@example.com"
        url = urlsplit(block_ui.mail_url(self.app, "N0CALL-1", "a & b?\nc", 0.0))
        self.assertEqual((url.scheme, url.path), ("mailto", "app@example.com"))
        self.assertIn("Message: a & b?\nc", parse_qs(url.query)["body"][0])
        self.assertEqual(parse_qs(url.query)["subject"], ["APRS & Packet: report of N0CALL-1"])


if __name__ == "__main__":
    unittest.main()
