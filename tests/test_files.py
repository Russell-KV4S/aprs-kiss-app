import asyncio
import os
import tempfile
import unittest
from pathlib import Path

from aprs_kiss_core.config import Config
from aprs_kiss_core.engine import Engine


def station(call, folder, **conf):
    eng = Engine(Config(callsign=call, **conf), Path(folder))
    eng.station.tx_enabled = True
    eng.connection.connected = True
    return eng


class FilesOverTheAirTest(unittest.IsolatedAsyncioTestCase):
    async def test_send_a_file_between_two_stations(self):
        with tempfile.TemporaryDirectory() as a_dir, tempfile.TemporaryDirectory() as b_dir:
            a = station("OK1AAA", a_dir)
            b = station("OK1BBB", b_dir, files_accept=True)
            b._build(tx_enabled=True)  # accept incoming connections (files)
            b.connection.connected = True

            async def a_to_b(raw):
                b._on_frame(raw)

            async def b_to_a(raw):
                a._on_frame(raw)

            a.send_frame, b.send_frame = a_to_b, b_to_a
            offers = []
            b.add_listener(lambda kind, d: offers.append(d) if kind == "file_offer" else None)
            data = os.urandom(5000)
            a.send_file("OK1BBB", "picture.jpg", data)
            for _ in range(4000):
                await asyncio.sleep(0.01)
                if offers and "OK1AAA" in b._offers:
                    b.answer_file("OK1AAA", True)
                if a.transfers and a.transfers[-1]["state"] == "done":
                    break
            self.assertEqual(offers[0]["name"], "picture.jpg")
            self.assertEqual(a.transfers[-1]["state"], "done")
            self.assertEqual(b.transfers[-1]["state"], "done")
            self.assertEqual((Path(b_dir) / "files" / "picture.jpg").read_bytes(), data)
            for eng in (a, b):
                for s in eng.sessions.values():
                    s.close()

    async def test_invalid_path_stop_closes_receiver_and_stale_offer_timer(self):
        from unittest import mock
        from aprs_kiss_core import yapp

        with tempfile.TemporaryDirectory() as tmp:
            eng = station("OK1AAA", tmp, files_accept=True)
            with self.assertRaises(ValueError):
                eng.send_file("OK1BBB", "a.txt", b"hi", path="BAD CALL!")
            self.assertEqual(len(eng.transfers), 0)

            # Active receiver handle is closed on Engine.stop()
            eng._new_session(eng.me, []).send_bytes = lambda _b: None
            key = str(eng.me)
            eng._start_receiving(key)
            rec = eng._yapp[key]
            rec.feed(yapp.SI + yapp.header("a.txt", 5))
            eng.answer_file(key, True)
            self.assertIsNotNone(rec._file)
            await eng.stop()
            self.assertIsNone(rec._file)
            self.assertEqual(eng.transfers[-1]["state"], "failed")

            # Stale offer timeout does not refuse a newer offer
            eng2 = station("OK1CCC", tmp, files_accept=True)
            key2 = str(eng2.me)
            scheduled = []
            loop = asyncio.get_running_loop()
            with mock.patch.object(loop, "call_later", side_effect=lambda delay, cb: scheduled.append(cb)):
                eng2._new_session(eng2.me, []).send_bytes = lambda _b: None
                eng2._start_receiving(key2)
                rec1 = eng2._yapp[key2]
                rec1.feed(yapp.SI + yapp.header("a.txt", 5))
                eng2.answer_file(key2, False)
                eng2._yapp.pop(key2, None)
                eng2._start_receiving(key2)
                rec2 = eng2._yapp[key2]
                rec2.feed(yapp.SI + yapp.header("b.txt", 5))
                scheduled[0]()  # stale timeout for rec1
                self.assertEqual(rec2.state, "offered")
                self.assertIn(key2, eng2._offers)
            await eng2.stop()


if __name__ == "__main__":
    unittest.main()
