import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aprs_kiss_core import aprsfi
from aprs_kiss_core.config import Config
from aprs_kiss_core.engine import Engine


def entry(src, dst, text, when):
    return {"messageid": "1", "time": str(when), "srccall": src, "dst": dst, "message": text}


def answer(*entries):
    return aprsfi.parse({"result": "ok", "entries": list(entries)})


class AprsFiTest(unittest.TestCase):
    def test_own_calls_only_our_base(self):
        self.assertEqual(aprsfi.own_calls("N0CALL-7", "n0call-10, N0CALL-0 N1CALL-1 junk!"),
                         ["N0CALL-7", "N0CALL", "N0CALL-10"])

    def test_failure_says_why(self):
        with self.assertRaisesRegex(aprsfi.AprsFiError, "wrong API key"):
            aprsfi.parse({"result": "fail", "description": "authentication failed: wrong API key"})

    def test_key_not_in_errors(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("bad url ?apikey=SECRET1")):
            with self.assertRaises(aprsfi.AprsFiError) as caught:
                aprsfi.fetch(["N0CALL"], "SECRET1", "test/1")
        self.assertNotIn("SECRET1", str(caught.exception))

    def test_direction_and_what_is_left_out(self):
        own = ["N0CALL-7", "N0CALL", "N0CALL-10"]

        def made(src, dst, text="hi"):
            return aprsfi.to_message(answer(entry(src, dst, text, 1))[0], "N0CALL-7", own)

        self.assertEqual(made("N1CALL", "N0CALL-10")["direction"], "in")
        self.assertEqual(made("N0CALL-10", "N1CALL")["direction"], "out")
        self.assertEqual(made("N0CALL-10", "N0CALL-7")["direction"], "in")
        self.assertEqual(made("N0CALL-7", "N0CALL-10")["direction"], "out")
        self.assertIsNone(made("N1CALL", "N2CALL"))
        for text in ("ack12", "rej3", "PARM.Volt", "?APRSP"):
            self.assertIsNone(made("N1CALL", "N0CALL", text))

    def test_retries_and_known_ones_once_deleted_stay_gone(self):
        def msg(text, when, call="N1CALL"):
            return {"direction": "in", "from": call, "to": "N0CALL", "text": text, "time": when}

        have = [msg("Příliš", 1000)]
        new = aprsfi.new_messages(have, [msg("Prilis", 1100), msg("two", 2000), msg("two", 2200),
                                         msg("two", 9000), msg("old", 500, "N2CALL")], {"N2CALL": 600})
        self.assertEqual([(m["text"], m["time"]) for m in new], [("two", 2000), ("two", 9000)])


class EngineSyncTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.config = Config(callsign="N0CALL-7", aprsfi_key="k", aprsfi_calls="N0CALL-10")
        self.eng = Engine(self.config, Path(self.tmp.name))
        self.asked = []
        self.events = []
        self.eng.add_listener(lambda kind, data: self.events.append((kind, data)))

    async def asyncTearDown(self):
        if self.eng._save_handle:
            self.eng._save_handle.cancel()
        self.tmp.cleanup()

    def fake(self, calls, key, agent):
        self.asked.append(list(calls))
        if "N0CALL" in calls:
            return answer(entry("N1CALL", "N0CALL-10", "question", 1000))
        return answer(entry("N0CALL-10", "N1CALL", "reply", 1100), entry("W9XYZ", "N1CALL", "not ours", 1200))

    async def test_both_sides_of_a_conversation_from_another_device(self):
        self.eng.messages.append({"direction": "in", "from": "W3NEW", "to": "N0CALL-7", "text": "later",
                                  "time": 5000})
        with mock.patch.object(aprsfi, "fetch", self.fake):
            self.assertEqual(await self.eng.sync_aprsfi(), 2)
            self.assertEqual(await self.eng.sync_aprsfi(), 0)
        self.assertEqual(self.asked[0], ["N0CALL-7", "N0CALL", "N0CALL-10"])
        self.assertIn("N1CALL", self.asked[1])  # a partner only the answer told us about
        self.assertEqual([m["text"] for m in self.eng.messages], ["question", "reply", "later"])
        synced = [d for k, d in self.events if k == "messages_synced"]
        self.assertEqual((len(synced), synced[0]["first"]), (1, True))

    async def test_deleted_conversation_does_not_come_back(self):
        with mock.patch.object(aprsfi, "fetch", self.fake):
            await self.eng.sync_aprsfi()
            self.assertEqual(self.eng.delete_conversation("N1CALL"), 2)
            self.assertEqual(await self.eng.sync_aprsfi("N1CALL"), 0)

    async def test_live_copy_replaces_fetched_one(self):
        with mock.patch.object(aprsfi, "fetch", self.fake):
            await self.eng.sync_aprsfi()
        self.eng._on_message({"from": "N1CALL", "text": "question", "received_at": 1010, "msg_no": "4",
                              "via": "radio"})
        copies = [m for m in self.eng.messages if m["text"] == "question"]
        self.assertEqual([m["via"] for m in copies], ["radio"])

    async def test_asked_by_itself_not_often_and_not_without_a_key(self):
        self.eng.running = True
        with mock.patch.object(aprsfi, "fetch", self.fake):
            self.eng.aprsfi_wanted()
            self.eng.aprsfi_wanted()
            await asyncio.gather(*self.eng._tasks)
        self.assertEqual(len(self.asked), 2)  # one fetch: our callsigns, then the partners
        self.config.aprsfi_key = ""
        self.assertEqual(await self.eng.sync_aprsfi(), 0)
        self.assertEqual(len(self.asked), 2)


    async def test_a_failure_is_kept_for_the_user_until_a_fetch_works(self):
        def broken(calls, key, agent):
            raise aprsfi.AprsFiError("timed out")
        with mock.patch.object(aprsfi, "fetch", broken):
            with self.assertRaises(aprsfi.AprsFiError):
                await self.eng.sync_aprsfi()
        self.assertEqual(self.eng.aprsfi_error, "timed out")
        self.assertIn(("aprsfi_state", {"error": "timed out"}), self.events)
        with mock.patch.object(aprsfi, "fetch", self.fake):
            await self.eng.sync_aprsfi()
        self.assertEqual(self.eng.aprsfi_error, "")
        self.assertEqual(aprsfi.TIMEOUT, 6)


if __name__ == "__main__":
    unittest.main()
