"""Our messages waiting for an ack: which try they are at, starting over, and what new settings or closing the app do."""

import asyncio
import pathlib
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

from aprs_kiss_core import aprsfi
from aprs_kiss_core import station as station_mod
from aprs_kiss_core.ax25 import Address, Frame
from aprs_kiss_core.config import Config
from aprs_kiss_core.engine import Engine
from aprs_kiss_core.parser import parse
from aprs_kiss_core.station import TransmitRefused


class ProgressTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = pathlib.Path(tmp.name)
        for name in ("HOLD_CHECK_SECONDS", "HOLD_AGAIN_SECONDS"):
            patch = mock.patch.object(station_mod, name, 0.01)
            patch.start()
            self.addCleanup(patch.stop)
        self.conf = {"callsign": "OK1SIM-7", "tnc_enabled": False}
        self.infos, self.ways, self.refuse = [], [], False
        self.engine = self.make()

    async def asyncTearDown(self):
        await self.engine.stop()

    def fake(self, engine):
        async def send_info(info, rf=True, to_is=True, dest=None, path=None):
            if self.refuse is True or (self.refuse == "radio" and not to_is):
                raise TransmitRefused("off")
            self.infos.append(info)
            self.ways.append((rf, to_is))

        engine.station.send_info = send_info

    def make(self):
        engine = Engine(Config(**self.conf).validate(), self.folder)
        self.fake(engine)
        return engine

    def info(self, msg):
        return self.engine.message_info(msg["id"])

    def ack(self, msg, word="ack"):
        self.engine.station.handle_is_packet(parse(f"N1CALL-9>APRS,TCPIP*::OK1SIM-7 :{word}{msg['id']}"))

    def texts(self):
        return [i.split(":")[2].split("{")[0] for i in self.infos]

    async def test_one_at_a_time(self):
        self.engine.station.retry_delays = (60,)
        a, b, c = [await self.engine.send_aprs_message("N1CALL-9", t) for t in ("one", "two", "three")]
        await self.engine.send_aprs_message("N2CALL", "other")  # another station does not wait
        await self.engine.send_aprs_message("N1CALL-9", "?APRSP")  # neither does what nobody acknowledges
        self.assertEqual(self.texts(), ["one", "other", "?APRSP"])
        self.assertEqual([(i["queued"], i["shown"], i["tries"], i["next_in"]) for i in map(self.info, (b, c))],
                         [(True, "pending", 0, None)] * 2)
        self.assertEqual(self.engine.pending_count("N1CALL-9"), 3)
        self.ack(a)
        await asyncio.sleep(0.02)
        self.assertEqual(self.texts()[3:], ["two"])
        info = self.info(b)
        self.assertEqual((info["queued"], info["shown"], info["tries"], info["attempt"]), (False, "sent", 1, 1))
        self.assertTrue(59 < info["next_in"] <= 60)
        self.ack(b, "rej")  # rejected is settled too
        await asyncio.sleep(0.02)
        self.assertEqual(self.texts()[4:], ["three"])
        self.ack(c)
        await self.engine.send_aprs_message("N1CALL-9", "four")  # nothing before it: at once
        self.assertEqual(self.texts()[5:], ["four"])

    async def test_the_next_one_after_cancel_or_giving_up(self):
        self.engine.station.retry_delays = (60,)
        a = await self.engine.send_aprs_message("N1CALL-9", "one")
        b = await self.engine.send_aprs_message("N1CALL-9", "two")
        self.engine.station.retry_delays = (0.02,)
        c = await self.engine.send_aprs_message("N1CALL-9", "three")
        await self.engine.send_aprs_message("N1CALL-9", "four")
        self.engine.cancel_message(b["id"])  # a queued one: never sent, and the first still waits
        await asyncio.sleep(0.02)
        self.assertEqual(self.texts(), ["one"])
        self.engine.cancel_message(a["id"])
        await asyncio.sleep(0.15)  # three: two tries, given up; then four
        self.assertEqual(self.info(c)["state"], "failed")
        self.assertEqual(self.texts(), ["one", "three", "three", "four", "four"])

    async def test_cancel_all_sends_none(self):
        self.engine.station.retry_delays = (60,)
        for t in ("one", "two", "three"):
            await self.engine.send_aprs_message("N1CALL-9", t)
        self.assertEqual(self.engine.cancel_pending("N1CALL-9"), 3)
        await asyncio.sleep(0.02)
        self.assertEqual(self.texts(), ["one"])

    async def test_sent_while_the_first_is_going_out(self):
        self.engine.station.retry_delays = (60,)
        real, gate = self.engine.station.send_info, asyncio.Event()

        async def slow(info, **ways):
            await gate.wait()
            await real(info, **ways)

        self.engine.station.send_info = slow
        first = asyncio.create_task(self.engine.send_aprs_message("N1CALL-9", "one"))
        await asyncio.sleep(0)
        b = await self.engine.send_aprs_message("N1CALL-9", "two")
        self.assertTrue(self.info(b)["queued"])
        self.refuse = True  # the first cannot go: said at once as before; the second then holds
        gate.set()
        with self.assertRaises(TransmitRefused):
            await first
        await asyncio.sleep(0.02)
        self.assertEqual((self.info(b)["queued"], self.info(b)["blocked"], self.info(b)["attempt"]), (False, "tx_off", 0))
        self.refuse, self.engine.station.tx_enabled, self.engine.connection.connected = False, True, True
        await asyncio.sleep(0.05)
        self.assertEqual((self.texts(), self.info(b)["attempt"]), (["two"], 1))

    async def test_retx_waits_its_turn(self):
        self.engine.station.retry_delays = (60,)
        a = await self.engine.send_aprs_message("N1CALL-9", "one")
        item = self.engine.messages[-1]
        self.engine.cancel_message(a["id"])
        b = await self.engine.send_aprs_message("N1CALL-9", "two")
        await self.engine.resend_message(item)
        self.assertTrue(self.engine.message_queued(a["id"]))
        self.assertEqual(self.texts(), ["one", "two"])
        self.ack(b)
        await asyncio.sleep(0.02)
        self.assertEqual(self.texts(), ["one", "two", "one"])

    async def test_the_queue_after_new_settings(self):
        self.engine.station.retry_delays = (60,)
        a = await self.engine.send_aprs_message("N1CALL-9", "one")
        await self.engine.send_aprs_message("N1CALL-9", "two")
        await self.engine.reconfigure(Config(**self.conf, comment="new").validate())
        self.fake(self.engine)
        await asyncio.sleep(0.02)
        self.assertEqual(self.texts(), ["one"])
        self.ack(a)
        await asyncio.sleep(0.02)
        self.assertEqual(self.texts(), ["one", "two"])

    def hear(self, call="N1CALL-9", via="is"):
        raw = f"{call}>APRS,TCPIP*:>on the air"
        packet = parse(raw) | {"raw": raw}
        if via == "is":
            self.engine.station.handle_is_packet(packet)
        else:
            self.engine.station.handle_frame(Frame(Address.parse("APRS"), Address.parse(call), [], b">on the air").encode())

    async def test_retry_on_heard(self):
        station = self.engine.station
        station.retry_delays, station.retry_heard_seconds = (0.04,), 60
        a = await self.engine.send_aprs_message("N1CALL-9", "one", via="internet")
        await self.engine.send_aprs_message("N1CALL-9", "two")
        self.hear()  # while its own tries still run: nothing extra
        await asyncio.sleep(0.12)
        info = self.info(a)
        self.assertEqual((info["state"], info["listening"], info["next_in"], self.texts()), ("pending", True, None, ["one"] * 2))
        self.hear("N2CALL")  # another station
        self.hear(via="rf")  # it, but by radio: this message goes over the internet
        await asyncio.sleep(0.03)
        self.assertEqual(len(self.infos), 2)
        self.hear()
        await asyncio.sleep(0.03)
        self.assertEqual((self.texts(), self.info(a)["tries"]), (["one"] * 3, 3))
        self.hear()  # heard again right away: not before the gap is over
        await asyncio.sleep(0.03)
        self.assertEqual(len(self.infos), 3)
        await asyncio.sleep(0.03)
        self.hear()
        await asyncio.sleep(0.03)
        self.assertEqual(len(self.infos), 4)
        self.assertGreater(self.engine.station.outgoing[a["id"]].listen_from - time.monotonic(), 0.04)  # a longer gap now
        self.ack(a)
        await asyncio.sleep(0.03)
        self.assertEqual((self.info(a)["state"], self.info(a)["listening"], self.texts()[-1]), ("acked", False, "two"))

    async def test_retry_on_heard_gives_up_in_the_end(self):
        station = self.engine.station
        station.retry_delays, station.retry_heard_seconds = (0.02,), 0.1
        a = await self.engine.send_aprs_message("N1CALL-9", "one")
        b = await self.engine.send_aprs_message("N1CALL-9", "two")
        await asyncio.sleep(0.08)
        self.assertTrue(self.info(a)["listening"] and self.info(b)["queued"])
        await asyncio.sleep(0.12)
        self.assertEqual((self.info(a)["state"], self.info(b)["queued"]), ("failed", False))

    async def test_heard_but_it_cannot_go_out(self):
        station = self.engine.station
        station.retry_delays, station.retry_heard_seconds = (0.02,), 60
        a = await self.engine.send_aprs_message("N1CALL-9", "one", via="radio")
        await asyncio.sleep(0.08)
        self.refuse, station.tx_enabled = True, False
        self.hear(via="rf")
        await asyncio.sleep(0.04)
        self.assertEqual((self.info(a)["blocked"], len(self.infos)), ("tx_off", 2))
        self.refuse, station.tx_enabled, self.engine.connection.connected = False, True, True
        await asyncio.sleep(0.04)  # it was heard: no need to hear it again
        self.assertEqual((self.info(a)["blocked"], self.info(a)["listening"], len(self.infos)), ("", True, 3))

    async def restart(self, **conf):
        """The app closed and opened again."""
        await self.engine.save()
        saved = (self.folder / "state.json").read_text()
        self.engine.cancel_pending("N1CALL-9")
        await self.engine.stop()
        (self.folder / "state.json").write_text(saved)  # as it was when it closed
        self.conf |= conf
        self.infos.clear()
        self.engine = Engine(Config(**self.conf).validate(), self.folder)
        self.engine.station.retry_delays = (0.02,)
        self.fake(self.engine)
        await self.engine.start()

    def waits(self):
        return [(m["text"], i["listening"], i["queued"]) for m in self.engine.messages
                if (i := self.engine.message_info(m["msg_no"])) and i["state"] == "pending"]

    async def test_all_not_acknowledged_after_a_restart(self):
        self.engine.station.retry_delays = (60,)
        for text in ("old", "cancelled", "one", "two"):
            a = await self.engine.send_aprs_message("N1CALL-9", text)
            if text == "old":
                self.engine.station._fail(self.engine.station.outgoing[a["id"]])
                self.engine.messages[-1]["time"] -= 3 * 3600  # too long ago
            elif text == "cancelled":
                self.engine.cancel_message(a["id"])
        await self.restart(msg_retry_heard=True)
        self.assertEqual(self.waits(), [("one", True, False), ("two", True, True)])
        self.assertEqual([self.engine.message_failed(m) for m in self.engine.messages], [True, False, False, False])
        self.assertEqual([self.engine.message_info(m["msg_no"])["tries"] for m in list(self.engine.messages)[2:]], [1, 0])
        await asyncio.sleep(0.03)
        self.assertEqual(self.texts(), [])  # nothing goes until it is heard
        self.hear()
        await asyncio.sleep(0.015)
        self.assertEqual(self.texts(), ["one"])
        self.ack({"id": self.engine.messages[2]["msg_no"]})  # it is there: the next one at once, with its regular tries
        await asyncio.sleep(0.015)
        self.assertEqual(self.texts(), ["one", "two"])
        info = self.engine.message_info(self.engine.messages[3]["msg_no"])
        self.assertEqual((info["attempt"], info["tries"], info["listening"]), (1, 1, False))

    async def test_switched_on_later(self):
        self.engine._loaded = True
        self.engine.station.retry_delays = (0.01,)
        await self.engine.send_aprs_message("N1CALL-9", "one")
        await asyncio.sleep(0.06)
        self.assertTrue(self.engine.message_failed(self.engine.messages[-1]))
        await self.engine.reconfigure(Config(**self.conf, msg_retry_heard=True).validate())
        self.assertEqual(self.waits(), [("one", True, False)])
        await self.engine.reconfigure(Config(**self.conf).validate())  # and off again
        await asyncio.sleep(0.03)
        self.assertEqual((self.waits(), self.engine.message_failed(self.engine.messages[-1])), ([], True))

    async def test_given_up_for_good(self):
        station = self.engine.station
        station.retry_delays, station.retry_heard_seconds = (0.01,), 0.03
        await self.engine.send_aprs_message("N1CALL-9", "one")
        await asyncio.sleep(0.12)
        self.assertTrue(self.engine.messages[-1]["gave_up"])
        await self.restart(msg_retry_heard=True)
        self.assertEqual(self.waits(), [])
        self.assertTrue(self.engine.message_failed(self.engine.messages[-1]))

    async def test_heard_but_on_hold_past_the_limit(self):
        station = self.engine.station
        station.retry_delays, station.retry_heard_seconds = (0.01,), 0.08
        a = await self.engine.send_aprs_message("N1CALL-9", "one", via="radio")
        await asyncio.sleep(0.05)
        self.refuse, station.tx_enabled = True, False
        self.hear(via="rf")
        await asyncio.sleep(0.15)
        self.assertEqual((self.info(a)["state"], len(self.infos)), ("failed", 2))

    async def test_a_deleted_conversation_is_not_sent(self):
        self.engine.station.retry_delays = (0.02, 60)
        await self.engine.send_aprs_message("N1CALL-9", "one")
        await self.engine.send_aprs_message("N1CALL-9", "two")
        self.engine.delete_conversation("N1CALL-9")
        await asyncio.sleep(0.05)
        self.assertEqual(self.texts(), ["one"])

    async def test_start_over_while_listening(self):
        station = self.engine.station
        station.retry_delays, station.retry_heard_seconds = (0.02,), 60
        a = await self.engine.send_aprs_message("N1CALL-9", "one")
        await asyncio.sleep(0.08)
        station.retry_delays = (60,)
        await self.engine.resend_message(self.engine.messages[-1])
        self.assertEqual((self.info(a)["listening"], self.info(a)["attempt"]), (False, 1))

    async def test_the_setting(self):
        self.assertEqual(self.engine.station.retry_heard_seconds, 0)  # off by default
        for minutes, seconds in ((90, 5400), (0, float("inf")), ("x", 7200)):
            await self.engine.reconfigure(Config(**self.conf, msg_retry_heard=True, msg_retry_heard_minutes=minutes).validate())
            self.assertEqual(self.engine.station.retry_heard_seconds, seconds)

    async def test_its_copy_at_aprs_fi_hours_later(self):
        self.engine.station.retry_delays = (60,)
        a = await self.engine.send_aprs_message("N1CALL-9", "one")
        await self.engine.send_aprs_message("N1CALL-9", "two")
        item = self.engine.messages[-1]
        item["time"] -= 7200  # written two hours ago, sent only now
        self.ack(a)
        await asyncio.sleep(0.02)
        copy = {k: v for k, v in item.items() if k != "last_tx"} | {"time": time.time()}
        self.assertEqual(aprsfi.new_messages([item], [copy]), [])
        self.assertEqual(aprsfi.new_messages([item], [copy | {"time": time.time() + 3600}]), [copy | {"time": mock.ANY}])

    async def test_which_try(self):
        self.engine.station.retry_delays = (0.05, 0.05, 60)
        a = await self.engine.send_aprs_message("N1CALL-9", "one")
        info = self.info(a)
        self.assertEqual((info["attempt"], info["attempts"]), (1, 4))
        self.assertTrue(0 < info["next_in"] <= 0.05)
        await asyncio.sleep(0.25)
        info = self.info(a)
        self.assertEqual((info["attempt"], info["tries"], len(self.infos)), (3, 3, 3))
        self.assertTrue(59 < info["next_in"] <= 60)
        self.ack(a)
        self.assertIsNone(self.info(a)["next_in"])  # nothing more is coming

    async def test_after_the_last_try_the_time_to_giving_up(self):
        self.engine.station.retry_delays = (0.05,)
        a = await self.engine.send_aprs_message("N1CALL-9", "one")
        await asyncio.sleep(0.075)
        self.assertEqual((self.info(a)["attempt"], self.info(a)["attempts"], self.info(a)["state"]), (2, 2, "pending"))
        await asyncio.sleep(0.1)
        self.assertEqual((self.info(a)["state"], self.info(a)["next_in"], len(self.infos)), ("failed", None, 2))

    async def test_on_hold_while_it_cannot_go_out(self):
        self.engine.station.retry_delays = (0.05, 60)
        a = await self.engine.send_aprs_message("N1CALL-9", "one", via="radio")
        self.refuse = True  # transmitting is off, as the station says too
        await asyncio.sleep(0.2)
        info = self.info(a)
        self.assertEqual((info["attempt"], info["tries"], info["blocked"], info["next_in"]), (1, 1, "tx_off", None))
        self.assertEqual((info["state"], self.engine.message_blocked(a["id"])), ("pending", "tx_off"))
        self.refuse, self.engine.station.tx_enabled = False, True  # on again, but no TNC: still in the way, another reason
        await asyncio.sleep(0.05)
        self.assertEqual((self.info(a)["blocked"], len(self.infos)), ("no_tnc", 1))
        self.engine.connection.connected = True
        await asyncio.sleep(0.05)
        info = self.info(a)
        self.assertEqual((info["attempt"], info["tries"], info["blocked"], len(self.infos)), (2, 2, "", 2))
        self.assertTrue(59 < info["next_in"] <= 60)  # and the schedule goes on from there

    async def test_cancelled_acked_or_started_over_on_hold(self):
        self.engine.station.retry_delays = (0.02, 60)
        for end in ("cancelled", "acked", "again"):
            self.refuse = False
            a = await self.engine.send_aprs_message("N1CALL-9", end, via="radio")
            self.refuse = True
            await asyncio.sleep(0.06)
            self.assertEqual(self.info(a)["blocked"], "tx_off")
            self.refuse = False
            if end == "cancelled":
                self.engine.cancel_message(a["id"])
            elif end == "acked":
                self.ack(a)
            else:
                self.engine.station.retry_delays = (60, 60)
                await self.engine.resend_message(self.engine.messages[-1])
                self.assertEqual((self.info(a)["blocked"], self.info(a)["attempt"]), ("", 1))
            sent = len(self.infos)
            self.engine.station.tx_enabled = self.engine.connection.connected = True
            await asyncio.sleep(0.06)
            self.assertEqual(len(self.infos), sent)  # the held copy goes no more
            self.engine.station.tx_enabled = self.engine.connection.connected = False

    async def test_both_ways_and_only_the_internet_works(self):
        self.engine.station.retry_delays = (0.02, 60)
        self.engine.station.is_ready = lambda: True
        a = await self.engine.send_aprs_message("N1CALL-9", "one")
        self.refuse = True  # the radio's limit: said after the internet has it
        await asyncio.sleep(0.06)
        self.assertEqual((self.info(a)["attempt"], self.info(a)["blocked"]), (2, ""))

    async def test_why_blocked(self):
        station = Engine(Config(**self.conf).validate(), self.folder).station  # its real send_info
        station.retry_delays = (0.02, 60)
        cases = {"no_is": {"via": "internet"}, "tx_off": {"via": "radio"}, "limit": {"via": "radio"}, "no_tnc": {"via": "radio"}}
        for code, how in cases.items():
            async def fine(info, **kwargs):
                pass

            async def gone(raw):
                raise ConnectionError("KISS TNC is not connected")

            real, station.send_info = station.send_info, fine
            msg = await station.send_message("N1CALL-9", code, **how)
            station.send_info, station._send_frame = real, gone
            station.tx_enabled = code != "tx_off"
            station._tx_times.clear()
            if code == "limit":
                station._tx_times.extend([time.monotonic()] * 30)
            await asyncio.sleep(0.06)
            self.assertEqual((msg.blocked, msg.attempt), (code, 1))
            station.cancel(msg.msg_id)
        await station.close()

    async def test_another_way(self):
        self.engine.station.retry_delays = (0.1, 60)
        a = await self.engine.send_aprs_message("N1CALL-9", "one", via="radio")
        item = self.engine.messages[-1]
        self.engine.set_message_via(item, "internet")
        self.assertEqual((item["via"], len(self.infos)), ("internet", 1))  # it goes by it with its next try
        await asyncio.sleep(0.2)
        self.assertEqual(self.ways, [(True, False), (False, True)])
        self.assertEqual(self.info(a)["attempt"], 2)
        with self.assertRaises(ValueError):
            self.engine.set_message_via(item, "pigeon")
        with self.assertRaises(ValueError):
            self.engine.set_message_via({"direction": "in", "from": "N1CALL-9", "to": "OK1SIM-7"}, "radio")

    async def test_another_way_for_a_blocked_one_at_once(self):
        self.engine.station.retry_delays = (0.05, 60)
        a = await self.engine.send_aprs_message("N1CALL-9", "one", via="radio")
        self.refuse = "radio"
        await asyncio.sleep(0.1)
        self.assertEqual((self.info(a)["attempt"], self.info(a)["blocked"]), (1, "tx_off"))
        self.engine.set_message_via(self.engine.messages[-1], "internet")
        await asyncio.sleep(0.02)
        info = self.info(a)
        self.assertEqual((info["attempt"], info["tries"], info["blocked"]), (2, 2, ""))
        self.assertEqual(self.ways[-1], (False, True))

    async def test_another_way_for_one_that_failed(self):
        item = {"direction": "out", "from": "OK1SIM-7", "to": "N1CALL-9", "text": "hi", "msg_no": "0C", "via": "radio",
                "failed": True, "time": 0}
        self.engine.messages.append(item)
        self.engine.set_message_via(item, "both")
        self.assertEqual(self.infos, [])  # only when asked to send it again
        await self.engine.resend_message(item)
        self.assertEqual(self.ways, [(True, True)])

    async def test_start_over(self):
        self.engine.station.retry_delays = (0.05, 0.2)
        a = await self.engine.send_aprs_message("N1CALL-9", "one")
        await asyncio.sleep(0.1)
        self.assertEqual(self.info(a)["attempt"], 2)
        self.engine.station.retry_delays = (60, 60)
        await self.engine.resend_message(self.engine.messages[-1])
        info = self.info(a)
        self.assertEqual((info["attempt"], info["tries"], info["attempts"], len(self.infos)), (1, 1, 3, 3))
        self.assertTrue(59 < info["next_in"] <= 60)
        self.assertEqual(len(set(self.infos)), 1)  # the same message, the same number
        await asyncio.sleep(0.3)
        self.assertEqual((self.info(a)["attempt"], len(self.infos)), (1, 3))  # the first schedule goes on no more

    async def test_start_over_refused(self):
        self.engine.station.retry_delays = (60,)
        a = await self.engine.send_aprs_message("N1CALL-9", "one")
        self.refuse = True
        with self.assertRaises(TransmitRefused):
            await self.engine.resend_message(self.engine.messages[-1])
        self.assertEqual((self.info(a)["state"], self.info(a)["attempt"]), ("pending", 1))  # as it was
        self.assertIsNotNone(self.info(a)["next_in"])

    async def test_acked_or_cancelled_while_the_copy_waits_for_its_turn(self):
        self.engine.station.retry_delays = (60,)
        for do, state in ((lambda a: self.ack(a), "acked"), (lambda a: self.engine.cancel_message(a["id"]), "cancelled")):
            a = await self.engine.send_aprs_message("N1CALL-9", "one")
            real = self.engine.station.send_info

            async def send_info(info, a=a, do=do, **kwargs):
                do(a)

            self.engine.station.send_info = send_info
            await self.engine.resend_message(self.engine.messages[-1])
            self.engine.station.send_info = real
            self.assertEqual(self.info(a)["state"], state)

    async def test_one_cancelled_the_other_goes_on(self):
        self.engine.station.retry_delays = (60,)
        a = await self.engine.send_aprs_message("N1CALL-9", "one")
        b = await self.engine.send_aprs_message("N1CALL-9", "two")
        self.engine.cancel_message(a["id"])
        self.assertEqual((self.info(a)["next_in"], self.info(b)["state"]), (None, "pending"))
        self.assertEqual(self.engine.pending_count("N1CALL-9"), 1)

    async def test_new_settings_do_not_stop_it(self):
        self.engine._loaded = True
        self.engine.station.retry_delays = (0.3, 60)
        a = await self.engine.send_aprs_message("N1CALL-9", "one")
        await self.engine.reconfigure(Config(**self.conf, comment="new").validate())
        self.fake(self.engine)
        self.assertEqual((self.info(a)["state"], self.info(a)["attempt"]), ("pending", 1))
        await asyncio.sleep(0.4)
        self.assertEqual((self.info(a)["attempt"], len(self.infos)), (2, 2))  # once, not by the old station too
        self.ack(a)
        self.assertEqual(self.engine.message_state(a["id"]), "acked")

    async def test_another_callsign_gives_it_up(self):
        self.engine._loaded = True
        self.engine.station.retry_delays = (0.1,)
        await self.engine.send_aprs_message("N1CALL-9", "one")
        await self.engine.reconfigure(Config(**{**self.conf, "callsign": "OK1SIM-9"}).validate())
        self.fake(self.engine)
        await asyncio.sleep(0.2)
        self.assertEqual(len(self.infos), 1)  # never under the other callsign
        self.assertTrue(self.engine.message_failed(self.engine.messages[-1]))

    async def reopen(self):
        await self.engine.stop()
        self.engine = self.make()
        await self.engine.start()
        return list(self.engine.messages)

    async def test_closed_while_waiting(self):
        self.engine.station.retry_delays = (60,)
        done = await self.engine.send_aprs_message("N1CALL-9", "arrived")
        self.ack(done)
        stopped = await self.engine.send_aprs_message("N1CALL-9", "cancelled")
        self.engine.cancel_message(stopped["id"])
        rejected = await self.engine.send_aprs_message("N1CALL-9", "rejected")
        self.ack(rejected, "rej")
        waiting = await self.engine.send_aprs_message("N1CALL-9", "waiting")
        await self.engine.send_aprs_message("N1CALL-9", "?APRSP")
        messages = await self.reopen()
        self.assertEqual({m["text"]: self.engine.message_failed(m) for m in messages},
                         {"arrived": False, "cancelled": False, "rejected": False, "waiting": True, "?APRSP": False})
        self.assertFalse(any("pending" in m for m in messages))
        self.assertEqual([m.get("state") for m in messages], ["acked", "cancelled", "rejected", None, None])
        await self.engine.resend_message(messages[1])  # on its way again: no longer cancelled
        self.assertNotIn("state", messages[1])
        self.ack(waiting)  # it had arrived: the ack comes late
        self.assertEqual(self.engine.message_state(waiting["id"]), "acked")
        self.assertFalse(any(self.engine.message_failed(m) for m in self.engine.messages))

    async def test_an_ack_is_saved_at_once(self):
        """A phone may end the app without a word: a message that got there must not come back as not acknowledged."""
        a = await self.engine.send_aprs_message("N1CALL-9", "one")
        await self.engine.save()
        self.assertTrue(self.engine._state()["messages"][-1]["pending"])
        self.assertNotIn("pending", self.engine.messages[-1])  # only in the file
        self.ack(a)
        self.assertIsNotNone(self.engine._save_handle)
        self.assertNotIn("pending", self.engine._state()["messages"][-1])


try:
    import flet as ft
except ImportError:
    ft = None


@unittest.skipUnless(ft, "flet is not installed")
class RowTest(unittest.TestCase):
    def setUp(self):
        from aprs_kiss_app.i18n import Translator
        from aprs_kiss_app.views.messages import MessagesView

        self.view = v = MessagesView.__new__(MessagesView)
        self.now = {"to": "N1CALL-9", "state": "pending", "shown": "sent", "tries": 2, "attempt": 2, "attempts": 5,
                    "next_in": 45.2, "digipeated_by": "", "blocked": "", "queued": False, "listening": False}
        engine = mock.MagicMock()
        engine.message_failed.return_value = False
        engine.message_info.side_effect = lambda _no: dict(self.now)
        engine.config.callsign = "OK1SIM-7"
        engine.station.heard = {}
        engine.my_position.return_value = None
        t = Translator("en")
        v.app = SimpleNamespace(t=t, engine=engine, page=mock.MagicMock())
        for name, value in (("t", t), ("engine", engine)):
            if not isinstance(getattr(MessagesView, name, None), property):
                setattr(v, name, value)
        v._countdowns = []
        self.m = {"direction": "out", "from": "OK1SIM-7", "to": "N1CALL-9", "text": "hi", "time": 1.0, "msg_no": "0C",
                  "via": "radio"}

    def walk(self, control):
        yield control
        for name in ("controls", "content"):
            inner = getattr(control, name, None)
            for c in inner if isinstance(inner, list) else [inner]:
                if isinstance(c, ft.Control):
                    yield from self.walk(c)

    def buttons(self):
        return [c.content for c in self.walk(self.view._bubble(self.m)) if isinstance(c, ft.TextButton)]

    def test_progress(self):
        self.assertEqual(self.buttons(), ["Cancel sending", "Start over"])
        text = self.view._countdowns[0][0]
        self.assertEqual(text.value, "Try 2 of 5 · next in 0:45")
        self.assertEqual(self.view._count_down(), [])  # nothing changed: nothing sent to the screen
        self.now["next_in"] = 44.1
        self.assertEqual(self.view._count_down(), [text])
        self.assertEqual(text.value, "Try 2 of 5 · next in 0:44")
        self.now.update(attempt=5, next_in=200)
        self.view._count_down()
        self.assertEqual(text.value, "Try 5 of 5 · gives up in 3:20")

    def test_only_while_it_waits(self):
        self.now.update(state="acked", shown="acked", next_in=None)
        self.assertEqual(self.buttons(), [])
        self.assertEqual(self.view._countdowns, [])

    def texts(self):
        return [c.value for c in self.walk(self.view._bubble(self.m)) if isinstance(c, ft.Text)]

    def ways(self):
        menus = [c for c in self.walk(self.view._bubble(self.m)) if isinstance(c, ft.PopupMenuButton)]
        return [[i.content for i in b.items] for b in menus if b.tooltip == "Change how it goes"]

    def test_listening(self):
        self.now.update(listening=True, next_in=None, tries=5, attempt=5)
        self.assertIn("No answer (5×) · again when the station is heard", self.texts())
        self.now.update(tries=0)
        self.assertIn("Not sent yet · goes when the station is heard", self.texts())

    def test_colors(self):
        color = self.view._bubble_color
        looks = [color("sent", True), color("cancelled", False), color("failed", False), color("acked", False)]
        self.assertEqual(len(set(looks)), 4)
        self.assertEqual(color("rejected", False), color("failed", False))
        self.assertEqual(color(None, False), color("acked", False))  # sent without a number: nothing to wait for
        self.assertEqual(self.view._bubble(self.m).controls[1].bgcolor, looks[0])
        self.now.update(state="cancelled", shown="cancelled", next_in=None)
        self.assertEqual(self.view._bubble(self.m).controls[1].bgcolor, looks[1])

    def test_queued(self):
        self.now.update(queued=True, next_in=None, tries=0, attempt=0, shown="pending")
        self.assertIn("Waits for the message before it", self.texts())
        self.assertEqual(self.buttons(), ["Cancel sending"])

    def test_blocked(self):
        self.assertFalse(any("Blocked" in t for t in self.texts()))
        for code, why in (("tx_off", "Transmitting is off (receive only)"), ("no_tnc", "The TNC is not connected"),
                          ("no_is", "Not connected to APRS-IS"), ("limit", "Too much sent in the last 10 minutes")):
            self.now.update(blocked=code, next_in=None)
            self.assertIn("Try 2 of 5 · on hold", self.texts())
            self.assertEqual(self.buttons(), ["Cancel sending", "Start over"])
            self.assertIn(f"Blocked: {why}", self.texts())

    def test_change_the_way(self):
        self.assertEqual(self.ways(), [["Radio", "Internet", "Radio + internet"]])
        self.view.app.engine.aprsis = None
        self.assertEqual(self.ways(), [])  # no internet: nothing to choose from
        self.m["via"] = "internet"
        self.assertEqual(self.ways(), [["Radio"]])

    def test_the_way_of_a_settled_one_stays(self):
        self.now.update(state="acked", shown="acked", next_in=None)
        self.assertEqual(self.ways(), [])
        self.view.app.engine.message_failed.return_value = True
        self.assertEqual(len(self.ways()), 1)  # not acknowledged: before a Re-TX

    def test_delivered_after_a_restart(self):
        self.view.app.engine.message_info.side_effect = lambda _no: None
        icons = [c.icon for c in self.walk(self.view._bubble({**self.m, "state": "acked"})) if isinstance(c, ft.Icon)]
        self.assertIn(ft.Icons.DONE_ALL, icons)

    def test_an_old_message_with_the_same_number(self):
        self.now["to"] = "N2CALL"
        self.assertEqual(self.buttons(), [])

    def test_countdown(self):
        from aprs_kiss_app.views.messages import countdown

        self.assertEqual([countdown(s) for s in (0, 5, 65.4, 3725, -3)], ["0:00", "0:05", "1:05", "1:02:05", "0:00"])


if __name__ == "__main__":
    unittest.main()
