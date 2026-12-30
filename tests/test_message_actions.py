"""Messages: cancel pending messages to a station, cancel one, re-TX one."""

import asyncio
import pathlib
import tempfile
import unittest

from aprs_kiss_core.config import Config
from aprs_kiss_core.engine import Engine
from aprs_kiss_core.parser import parse


class MessageActionsTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.engine = Engine(Config(callsign="OK1SIM-7").validate(), pathlib.Path(self.tmp.name))
        self.infos = []

        async def send_info(info, rf=True, to_is=True, dest=None, path=None):
            self.infos.append(info)

        self.engine.station.send_info = send_info
        self.engine.station.retry_delays = (0.01, 0.01, 0.01)

    async def asyncTearDown(self):
        self.tmp.cleanup()

    def sent_to(self, call):
        return [i for i in self.infos if i.startswith(f":{call:<9}:")]

    async def test_cancel_pending(self):
        a = await self.engine.send_aprs_message("N1CALL-9", "one")
        b = await self.engine.send_aprs_message("N1CALL-9", "two")
        await self.engine.send_aprs_message("N2CALL", "other")
        self.assertEqual(self.engine.pending_count("n1call-9"), 2)
        self.assertEqual(self.engine.cancel_pending("N1CALL-9"), 2)
        self.assertEqual(self.engine.pending_count("N1CALL-9"), 0)
        self.assertEqual(self.engine.message_state(a["id"]), "cancelled")
        self.assertEqual(self.engine.message_state(b["id"]), "cancelled")
        before = len(self.sent_to("N1CALL-9"))
        await asyncio.sleep(0.1)  # the retries would have gone by now
        self.assertEqual(len(self.sent_to("N1CALL-9")), before)  # nothing repeated after the cancel
        self.assertGreater(len(self.sent_to("N2CALL")), 1)  # the other station's message still repeated
        self.assertEqual(self.engine.cancel_pending("N1CALL-9"), 0)

    async def test_late_ack(self):
        a = await self.engine.send_aprs_message("N1CALL-9", "one")
        self.assertTrue(self.engine.cancel_message(a["id"]))
        self.assertFalse(self.engine.cancel_message(a["id"]))  # only a pending one
        self.engine.station.handle_is_packet(parse(f"N1CALL-9>APRS,TCPIP*::OK1SIM-7 :ack{a['id']}"))
        self.assertEqual(self.engine.message_state(a["id"]), "acked")  # it did arrive after all

    async def test_resend_same_number(self):
        await self.engine.send_aprs_message("N1CALL-9", "hello", via="radio")
        item = self.engine.messages[-1]
        old = item["msg_no"]
        await asyncio.sleep(0.1)  # the retries used up, no ack: failed
        self.assertEqual(self.engine.message_state(old), "failed")
        self.assertTrue(item.get("failed"))  # kept on the saved message (highlighted after a restart too)
        self.assertTrue(self.engine.message_failed(item))
        sent = len(self.infos)
        again = await self.engine.resend_message(item)
        self.assertEqual(again["id"], old)  # re-TX: the same message number
        self.assertEqual(self.infos[sent], f":N1CALL-9 :hello{{{old}}}")
        self.assertEqual(self.engine.message_state(old), "sent")  # repeated again until acknowledged
        self.assertNotIn("failed", item)
        self.assertEqual(len(self.engine.messages), 1)  # not a new message
        self.engine.station.handle_is_packet(parse(f"N1CALL-9>APRS,TCPIP*::OK1SIM-7 :ack{old}"))
        self.assertEqual(self.engine.message_state(old), "acked")
        with self.assertRaises(ValueError):
            await self.engine.resend_message({"direction": "in", "to": "OK1SIM-7", "text": "x", "from": "N1CALL-9"})

    async def test_resend_after_restart(self):
        item = {"direction": "out", "from": "OK1SIM-7", "to": "N1CALL-9", "text": "hi", "msg_no": "0C",
                "via": "radio", "failed": True, "time": 0}
        self.engine.messages.append(item)
        self.assertTrue(self.engine.message_failed(item))  # not known to the station any more, saved as failed
        await self.engine.resend_message(item)
        self.assertEqual(self.infos[-1], ":N1CALL-9 :hi{0C}")
        self.assertEqual(self.engine.message_state("0C"), "sent")
        self.assertFalse(self.engine.message_failed(item))

    async def test_failed_then_acked(self):
        a = await self.engine.send_aprs_message("N1CALL-9", "one")
        await asyncio.sleep(0.1)
        self.assertTrue(self.engine.messages[-1].get("failed"))
        self.engine.station.handle_is_packet(parse(f"N1CALL-9>APRS,TCPIP*::OK1SIM-7 :ack{a['id']}"))
        self.assertEqual(self.engine.message_state(a["id"]), "acked")  # it got there after all
        self.assertNotIn("failed", self.engine.messages[-1])


class ReplyAckTest(unittest.IsolatedAsyncioTestCase):
    """The new message number format (APRS 1.2 ch. 14): "{MM}AA"."""

    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.engine = Engine(Config(callsign="OK1SIM-7").validate(), pathlib.Path(self.tmp.name))
        self.infos = []

        async def send_info(info, rf=True, to_is=True, dest=None, path=None):
            self.infos.append(info)

        self.engine.station.send_info = send_info
        self.engine.station.retry_delays = (60,)

    async def asyncTearDown(self):
        self.tmp.cleanup()

    async def settle(self):
        for _ in range(5):
            await asyncio.sleep(0)

    def receive(self, text):
        self.engine.station.handle_is_packet(parse(f"N1CALL-9>APRS,TCPIP*::OK1SIM-7 :{text}"))

    async def test_format(self):
        a = await self.engine.send_aprs_message("N1CALL-9", "hello")
        self.assertRegex(a["id"], r"^[0-9A-Z]{2}$")  # two characters, so that MM}AA fits five
        self.assertEqual(self.infos[-1], f":N1CALL-9 :hello{{{a['id']}}}")  # no AA yet: "{MM}"

        self.receive("hi there{3F}")  # it knows the format: its 3F is our next free ack
        await self.settle()
        self.assertEqual(self.infos[-1], ":N1CALL-9 :ack3F}")  # acknowledged as it came
        self.assertEqual(self.engine.messages[-1]["text"], "hi there")  # stored without the line number
        b = await self.engine.send_aprs_message("N1CALL-9", "second")
        self.assertEqual(self.infos[-1], ":N1CALL-9 :ack3F}")  # it waits for the ack of the first one

        self.receive(f"and more{{3G}}{a['id']}")  # its AA acknowledges our first message
        await self.settle()
        self.assertEqual(self.engine.message_state(a["id"]), "acked")
        self.assertCountEqual(self.infos[-2:], [
            f":N1CALL-9 :ack3G}}{a['id']}",  # the exact copy: "ackMM}AA"
            f":N1CALL-9 :second{{{b['id']}}}3G"])  # "{MM}AA", AA the latest as it goes
        self.receive(f"ack{b['id']}}}3G")  # "ackMM}AA": MM is ours
        self.assertEqual(self.engine.message_state(b["id"]), "acked")

    async def test_old_format(self):
        self.receive("old style{12")  # an old station: no AA for it, the ack as before
        await self.settle()
        self.assertEqual(self.infos[-1], ":N1CALL-9 :ack12")
        a = await self.engine.send_aprs_message("N1CALL-9", "hello")
        self.assertEqual(self.infos[-1], f":N1CALL-9 :hello{{{a['id']}}}")


if __name__ == "__main__":
    unittest.main()
