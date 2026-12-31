"""Our answers to ?APRSO (our objects), ?APRSM (messages not acknowledged) and ?APRSH (how often we heard a station)."""

import asyncio
import pathlib
import tempfile
import time
import unittest
from unittest import mock

from aprs_kiss_core import engine as engine_mod
from aprs_kiss_core import queries
from aprs_kiss_core.config import Config
from aprs_kiss_core.engine import Engine
from aprs_kiss_core.parser import parse
from aprs_kiss_core.station import OutgoingMessage


class TextTest(unittest.TestCase):
    def test_asked_call(self):
        for text in ("?APRSHN0CALL", "?APRSHN0CALL   ", "?APRSH N0CALL", "?aprsh n0call   "):  # the spec's, and ours
            self.assertEqual(queries.asked_call(text), "N0CALL", text)
            self.assertEqual(queries.directed(text), "heard", text)
            self.assertTrue(queries.is_query(text), text)  # never acknowledged
        self.assertEqual(queries.asked_call("?APRSH N0CALL-15"), "N0CALL-15")
        for text in ("?APRSH", "?APRSH?", "?APRSHELLO", "?APRSH N0CALL please", "did you hear N0CALL", ""):
            self.assertIsNone(queries.asked_call(text), text)
        self.assertEqual((queries.directed("?APRSO"), queries.directed("?aprsm")), ("objects", "messages"))

    def test_hours(self):
        hour = 500000 * 3600.0
        entry = {}
        self.assertIsNone(queries.heard_answer("N0CALL", entry, hour))
        for at in (0, 60, 3 * 3600 + 5, 3 * 3600 + 9, 3 * 3600 + 10, 4 * 3600):
            queries.note_heard(entry, hour + at)
        self.assertEqual(queries.heard_answer("N0CALL", entry, hour + 4 * 3600 + 30), "N0CALL HEARD: 1 3 . . 2 . . .")
        self.assertEqual(queries.heard_answer("N0CALL", entry, hour + 11 * 3600), "N0CALL HEARD: . . . . . . . 1")
        self.assertIsNone(queries.heard_answer("N0CALL", entry, hour + 12 * 3600))
        self.assertIsNone(queries.heard_answer("N0CALL", None, hour))
        queries.note_heard(entry, hour + 100 * 3600)
        self.assertEqual(len(entry["rf_hours"]), 1)  # no longer than it is asked for

    def test_longest_answer_fits_a_message(self):
        entry = {"rf_hours": [[1000 - i, 1200] for i in range(8)]}
        self.assertLessEqual(len(queries.heard_answer("OK1ABC-15", entry, 1000 * 3600.0)), 67)


class AnswerTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.engine = Engine(Config(callsign="OK1SIM-7", latitude=49.7, longitude=13.1).validate(), pathlib.Path(tmp.name))
        self.out, self.events = [], []

        async def send_info(info, rf=True, to_is=True, dest=None, path=None):
            self.out.append((info, "radio" if rf and not to_is else "internet" if to_is and not rf else "both"))

        self.engine.station.send_info = send_info
        self.engine.station.tx_enabled = True
        self.engine.add_listener(lambda kind, data: self.events.append((kind, data)))
        gap = mock.patch.object(queries, "PACKET_GAP_SECONDS", 0)
        gap.start()
        self.addCleanup(gap.stop)

    async def ask(self, text, via="radio", sender="N0CALL-5"):
        self.out.clear()
        self.engine._on_message({"from": sender, "text": text, "received_at": time.time(), "via": via, "path": [],
                                 "raw": f"{sender}>APRS::OK1SIM-7 :{text}"})
        for _ in range(40):
            await asyncio.sleep(0)
        return self.out

    def object(self, name, via="both", on_air=True, **kwargs):
        entry = self.engine.objects.put(name, 49.7, 13.1, "/r", "test", via=via, **kwargs)
        entry["on_air"] = on_air
        return entry

    def message(self, no, to="N0CALL-5", state="pending", age=0.0, via="both"):
        msg = OutgoingMessage(no, to, f"text {no}", time.time() - age, state=state, via=via, tries=1)
        self.engine.station.outgoing[no] = msg
        return msg

    def hear(self, line, via="rf", **more):
        self.engine.station._remember_station({**parse(line), "raw": line, "path": [], **more}, time.time(), via)

    async def test_objects(self):
        self.object("ONE")
        self.object("RADIO", via="radio")
        self.object("NET", via="internet")
        self.object("LATER", on_air=False)
        self.object("OFF", off=True)
        out = await self.ask("?APRSO")
        self.assertEqual([(i[1:10].strip(), i[10], how) for i, how in out], [("ONE", "*", "radio"), ("RADIO", "*", "radio")])
        self.assertIn(("query", {"from": "N0CALL-5", "query": "objects"}), self.events)
        query, reply = self.engine.messages
        self.assertEqual((query["query"], query["text"], query["via"]), ("objects", "?APRSO", "radio"))
        self.assertEqual((reply["auto"], reply["text"], reply["count"]), ("objects", "ONE, RADIO", 2))
        self.assertEqual((reply["direction"], reply["to"], reply["via"]), ("out", "N0CALL-5", "radio"))
        out = await self.ask("?APRSO", via="internet", sender="N1CALL")
        self.assertEqual([(i[1:10].strip(), how) for i, how in out], [("ONE", "internet"), ("NET", "internet")])

    async def test_an_answer_leaves_the_objects_own_times_alone(self):
        entry = self.object("ONE")
        before = dict(entry)
        await self.ask("?APRSO")
        self.assertEqual(entry, before)

    async def test_not_too_many(self):
        for i in range(9):
            self.object(f"OBJ{i}")["last_sent"] = 100 - i
        out = await self.ask("?APRSO")
        self.assertEqual([i[1:5] for i, _how in out], ["OBJ8", "OBJ7", "OBJ6", "OBJ5"])  # the longest not sent first
        self.assertEqual(await self.ask("?APRSO"), [])  # asked again at once
        self.assertEqual([m.get("auto") for m in self.engine.messages], [None, "objects", None])  # and no reply shown
        self.assertEqual(len(await self.ask("?APRSO", sender="N1CALL")), queries.MAX_ANSWERS - queries.MAX_PACKETS)
        self.assertEqual(await self.ask("?APRSO", sender="N2CALL"), [])  # enough for these ten minutes

    async def test_object_switched_off_meanwhile(self):
        first, second = self.object("ONE"), self.object("TWO")
        first["last_sent"], second["last_sent"] = 1, 2
        real = self.engine.station.send_info

        async def send_info(info, **kwargs):
            await real(info, **kwargs)
            self.engine.objects.take_over("TWO", "N1CALL")

        self.engine.station.send_info = send_info
        second["next"] = 1.0
        self.assertEqual([i[1:4] for i, _how in await self.ask("?APRSO")], ["ONE"])

    async def test_weather_object_only_with_fresh_weather(self):
        self.object("MYWX", wx_file="/nowhere/wxnow.txt")
        self.assertEqual(await self.ask("?APRSO", sender="N1CALL"), [])
        self.assertFalse(any(m.get("auto") for m in self.engine.messages))  # nothing went out: no reply claimed
        self.object("ONE")
        self.assertEqual([i[1:4] for i, _how in await self.ask("?APRSO")], ["ONE"])

    async def test_messages(self):
        waiting, failed = self.message("01"), self.message("02", state="failed", age=3600)
        self.message("03", state="acked")
        self.message("04", state="cancelled")
        self.message("05", to="N1CALL")
        self.message("06", state="failed", age=2 * 86400)
        self.message("07", via="internet")
        out = await self.ask("?APRSM")
        self.assertEqual([(i[:9].strip(":"), i[11:18], how) for i, how in out],
                         [("N0CALL-5", "text 01", "radio"), ("N0CALL-5", "text 02", "radio")])
        self.assertTrue(all("{0" in i for i, _how in out), out)  # with their numbers: the ack counts
        self.assertEqual((waiting.state, failed.state, failed.tries), ("pending", "failed", 2))
        self.engine.station._acked(failed, "N0CALL-5", time.time(), "ack")
        self.assertEqual(failed.state, "acked")

    async def test_when_a_message_last_went_out_is_kept(self):
        self.message("01")
        sent = {"direction": "out", "from": "OK1SIM-7", "to": "N0CALL-5", "text": "text 01", "time": 1.0, "msg_no": "01"}
        self.engine.messages.append(sent)
        await self.ask("?APRSM")
        self.assertGreater(sent["last_tx"], 1.0)  # aprs.fi's copy is from then: not another message

    async def test_heard(self):
        for i in range(2):
            self.hear(f"N1CALL>APRS:>status {i}")
        self.hear("N1CALL>APRS:>over the internet", via="is")
        self.hear("N2CALL>APRS:>relayed", gated_by="N9CALL")
        self.hear("N1CALL>APRS:;N3CALL   *111111z5000.00N/01400.00Erobject")
        out = await self.ask("?APRSHN1CALL")
        self.assertEqual(len(out), 1)
        info, how = out[0]
        self.assertTrue(info.startswith(":N0CALL-5 :N1CALL HEARD: "), info)
        self.assertEqual(sum(int(n) for n in info.split("HEARD: ")[1].split() if n != "."), 2)
        self.assertNotIn("{", info)  # an answer has no message number
        self.assertEqual(how, "radio")
        for call in ("N2CALL", "N3CALL", "N4CALL"):  # only relayed, only an object, never: no answer
            self.assertEqual(await self.ask(f"?APRSH {call}", sender=call), [])

    async def test_nothing_to_say(self):
        for text in ("?APRSO", "?APRSM", "?APRSH N1CALL"):
            self.assertEqual(await self.ask(text), [], text)
        self.assertEqual(self.engine.query_limiter.sent, [])  # and it does not count
        self.assertEqual([m["query"] for m in self.engine.messages], ["objects", "messages", "heard"])  # the questions only
        self.assertEqual([e for e in self.events if e[0] == "query"], [])
        self.assertNotIn("message", [e[0] for e in self.events])  # nobody is told

    async def test_the_reply_is_kept_as_it_went(self):
        self.hear("N1CALL>APRS:>status")
        for text, kind in (("?APRSHN1CALL", "heard"), ("?APRSS", "status"), ("?APRSP", "position"), ("?APRSV", "version")):
            out = await self.ask(text)
            reply = self.engine.messages[-1]
            self.assertEqual(reply["auto"], kind)
            if kind != "position":
                self.assertTrue(out[0][0].endswith(reply["text"]) and reply["text"], (out, reply))

    async def test_some_went_out_before_it_failed(self):
        self.object("ONE")
        self.object("TWO")
        real = self.engine.station.send_info

        async def send_info(info, **kwargs):
            if self.out:
                raise ConnectionError("gone")
            await real(info, **kwargs)

        self.engine.station.send_info = send_info
        await self.ask("?APRSO")
        self.assertEqual(self.engine.messages[-1]["text"], "ONE")

    async def test_queries_never_push_real_messages_out(self):
        self.engine._on_message({"from": "N1CALL", "text": "hello", "received_at": 1.0, "via": "radio", "path": []})
        for i in range(engine_mod.QUERY_HISTORY + 20):
            self.engine._keep_query({"direction": "in", "from": "N0CALL", "to": "OK1SIM-7", "text": "?APRSO", "time": i,
                                     "query": "objects"})
        self.assertEqual(len(self.engine.messages), engine_mod.QUERY_HISTORY + 1)
        self.assertEqual(self.engine.messages[0]["text"], "hello")

    async def test_not_while_it_must_be_silent(self):
        self.object("ONE")
        self.engine.station.tx_enabled = False
        self.assertEqual(await self.ask("?APRSO"), [])
        self.engine.config.answer_queries = False
        self.assertEqual(await self.ask("?APRSO"), [])
        self.assertNotIn("query", self.engine.messages[-1])  # answering off: an ordinary message


if __name__ == "__main__":
    unittest.main()
