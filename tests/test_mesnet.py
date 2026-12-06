"""MesNet chat: frames as the manual lays them out, acks, repeats, groups, duplicates, files declined, emoji."""

import asyncio
import unittest
import zlib
from unittest import mock

from aprs_kiss_core import mesnet
from aprs_kiss_core.ax25 import Address, Frame


def frame(src, dest, info, path=()):
    return Frame(Address.parse(dest), Address.parse(src), [Address.parse(p) for p in path], info)


def m_info(msg_id, text, ack=True, zipped=False):
    data = text.encode()
    if zipped:
        data = zlib.compress(data, 9, -15)
    return bytes([0x1E, ord("M"), msg_id, (1 if zipped else 0) | (2 if ack else 0)]) + data


class MesNetTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.sent, self.events = [], []

        async def send(raw):
            self.sent.append(Frame.decode(raw))
        self.net = mesnet.MesNet(lambda: Address.parse("OK1SIM-7"), send, lambda: "JN69QQ",
                                 lambda kind, data: self.events.append((kind, data)))
        self.addCleanup(self.net.close)

    def infos(self):
        return [(str(f.destination), f.info) for f in self.sent]

    async def test_message_to_me_is_acked_and_shown_once(self):
        f = frame("N0CALL-2", "OK1SIM", m_info(7, "Ciao :) 73"))
        self.assertTrue(self.net.handle(f, now=1000))
        await asyncio.sleep(0)
        self.assertEqual(self.infos()[0], ("N0CALL-2", b"\x1eA\x07"))  # the ack, to the sender
        self.assertEqual(self.infos()[1], ("CQ", b"\x1ePJN69QQ"))  # our locator with the first transmission
        self.assertEqual(self.net.messages[-1]["text"], "Ciao 🙂 73")
        self.assertEqual(self.net.unread, {"N0CALL": 1})
        self.net.handle(f, now=1005)  # repeated: acked again, not shown twice
        await asyncio.sleep(0)
        self.assertEqual(len(self.net.messages), 1)
        self.assertEqual(self.infos()[-1], ("N0CALL-2", b"\x1eA\x07"))

    async def test_compressed_message_and_presence(self):
        text = "QTH Elba island, rig IC-7300, antenna dipole, 73 and good DX " * 2
        self.net.handle(frame("N0CALL", "OK1SIM-7", m_info(9, text, ack=False, zipped=True)), now=1)
        self.assertEqual(self.net.messages[-1]["text"], text.strip() if False else text)
        self.net.handle(frame("N0CALL", "CQ", b"\x1ePJN52ct QRV MesNet"), now=2)
        self.assertEqual(self.net.heard["N0CALL"]["locator"], "JN52CT")
        self.assertEqual(self.net.heard["N0CALL"]["count"], 2)

    async def test_groups_and_others(self):
        self.net.handle(frame("N0CALL", "CQ", m_info(1, "CQ all", ack=False)), now=1)
        self.net.handle(frame("N0CALL", "HAM", m_info(2, "to the group", ack=False)), now=2)
        self.net.handle(frame("N0CALL", "N1CALL", m_info(3, "not for us")), now=3)
        self.assertEqual([m["text"] for m in self.net.messages], ["CQ all"])
        self.net.join("ham")
        self.net.handle(frame("N0CALL", "HAM", m_info(4, "to the group", ack=False)), now=4)
        self.assertEqual(self.net.chat_of(self.net.messages[-1]), "HAM")
        self.assertEqual(self.sent, [])  # no acks for CQ or groups
        with self.assertRaises(ValueError):
            self.net.join("TOOLONGG")

    async def test_not_mesnet_and_own(self):
        self.assertFalse(self.net.handle(frame("N0CALL", "APRS", b"!4940.00N/01320.00E-")))
        self.assertTrue(self.net.handle(frame("OK1SIM-9", "CQ", m_info(1, "me", ack=False))))
        self.assertEqual(self.net.messages, [])

    async def test_send_repeat_ack(self):
        with mock.patch.object(self.net, "_wait", return_value=0.01):
            m = await self.net.send_text("n0call-2", "Hi <3")
            self.assertEqual(m["state"], "sent")
            info = self.sent[0].info
            self.assertEqual(info[:2], b"\x1eM")
            self.assertEqual((info[2], info[3], info[4:]), (m["id"], 2, b"Hi <3"))
            self.assertEqual(str(self.sent[0].destination), "N0CALL-2")
            await asyncio.sleep(0.05)
            self.assertEqual(m["state"], "failed")
            self.assertEqual(m["tries"], 3)
            tries = [f for f in self.sent if f.info[:2] == b"\x1eM"]
            self.assertEqual(len(tries), 3)
            await self.net.resend(m)
            self.assertEqual(m["state"], "sent")
            self.net.handle(frame("N0CALL-2", "OK1SIM-7", bytes([0x1E, ord("A"), m["id"], 0xFA])), now=5)
            self.assertEqual((m["state"], m["report"]), ("acked", -6))

    async def test_group_message_and_long_text(self):
        m = await self.net.send_text("CQ", "QRV 145.650")
        self.assertEqual(m["state"], "group")
        self.assertEqual(self.sent[0].info[3], 0)  # no ack asked
        with self.assertRaises(ValueError):
            await self.net.send_text("N0CALL", "".join(chr(0x4E00 + i) for i in range(200)))

    async def test_route_through_digipeater(self):
        f = frame("N0CALL", "OK1SIM", m_info(5, "via digi", ack=False), path=["DIGI1*"])
        self.net.handle(f)
        await self.net.send_text("N0CALL", "back")
        self.assertEqual([str(d) for d in self.sent[0].path], ["DIGI1"])

    async def test_file_offer_declined(self):
        q = bytes([0x1E, ord("Q"), 4, 0, 3]) + (600).to_bytes(4, "big") + b"\x01photo.jpg\x00image/jpeg"
        self.net.handle(frame("N0CALL", "OK1SIM-7", q), now=1)
        await asyncio.sleep(0)
        self.assertEqual(self.infos()[0], ("N0CALL", b"\x1eR\x04\x00"))
        self.assertEqual(self.net.messages[-1]["file"], "photo.jpg")

    def test_emoji(self):
        self.assertEqual(mesnet.emoji_encode("👍 ❤️ ✌"), ":+1: <3 :v:")
        self.assertEqual(mesnet.emoji_decode(":+1: <3 :) :-)"), "👍 ❤️ 🙂 :-)")

    def test_state_round_trip(self):
        self.net.join("HAM")
        self.net.messages.append({"dir": "out", "from": "OK1SIM-7", "to": "N0CALL", "text": "x", "time": 1, "id": 3,
                                  "state": "sent", "tries": 1})
        other = mesnet.MesNet(lambda: Address.parse("OK1SIM-7"), None, lambda: None, lambda *a: None)
        other.load(self.net.state())
        self.assertEqual(other.groups, ["HAM"])
        self.assertEqual(other.messages[0]["state"], "failed")  # cut short by a stop


if __name__ == "__main__":
    unittest.main()


class EngineMesNetTest(unittest.IsolatedAsyncioTestCase):
    async def test_through_the_engine(self):
        import pathlib
        import tempfile

        from aprs_kiss_core.config import Config
        from aprs_kiss_core.engine import Engine

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        engine = Engine(Config(callsign="OK1SIM-7", latitude=49.7, longitude=13.4).validate(), pathlib.Path(tmp.name))
        self.addCleanup(engine.mesnet.close)
        sent = []

        async def send(raw):
            sent.append(Frame.decode(raw))
        engine.connection.send = send
        events = []
        engine.add_listener(lambda kind, data: events.append(kind))
        engine._on_frame(frame("N0CALL", "CQ", m_info(1, "CQ MesNet", ack=False)).encode())
        self.assertEqual(engine.mesnet.messages[-1]["text"], "CQ MesNet")
        self.assertNotIn("N0CALL", engine.station.heard)  # not an APRS station
        self.assertEqual(list(engine.chat), [])  # nor the packet chat
        self.assertIn("mesnet", events)
        with self.assertRaises(Exception):  # TX off
            await engine.mesnet.send_text("N0CALL", "hi")
        engine.set_tx(True)
        await engine.mesnet.send_text("CQ", "hello")
        self.assertEqual(sent[0].info, b"\x1eM\x02\x00hello")
        self.assertIn("mesnet", engine._state())


class AckFormsTest(unittest.TestCase):
    def test_two_three_four_byte_acks_and_extra_bytes(self):
        self.assertEqual(mesnet.parse(b"\x1eA\x05"), {"type": "A", "id": 5, "report": None})
        self.assertEqual(mesnet.parse(b"\x1eA\x05\xfb")["report"], -5)
        self.assertEqual(mesnet.parse(b"\x1eA\x05\x0c\x01")["report"], 12)  # with the flags byte
        m = mesnet.parse(b"\x1eM\x01\x82hi")  # an unknown flag (bit 7): ignored
        self.assertEqual((m["text"], m["ack"]), ("hi", True))


# The information fields of the author's test recordings (MesNet specification 1.0, recordings/frames.json, made by
# HAM Radio Control 2.1.20; CC BY 4.0, "MesNet by IA5KRO Alessandro"). The sender's callsign is ours to choose here.
REFERENCE = (
    ("private_message", "OK1SIM", "1e4d110248656c6c6f204d696368616c2c20746869732069732061204d65734e657420746573742066726f6d20456c62612e20373321"),
    ("private_message_deflate", "OK1SIM", "1e4d1203ad8ecb0dc2500c045bd90a52003724c28970a20193acf22cf97df46c14e81e25072ae0be33b313fdcec05c73eb74d75a10f43821923aac96951d99eeb212ea7096c0a691d065c365bcdece8f114fcef27222127f2a2e68f2b12acbc1653163472429c7ac99e8de7ac780e91f27862f"),
    ("ack_4_bytes", "OK1SIM", "1e412a0701"),
    ("ack_2_bytes", "OK1SIM", "1e412a"),
    ("presence", "CQ", "1e504a4e3532435420515256204d65734e6574"),
    ("burst_message", "OK1SIM", "1e4d140254776f206672616d657320696e206f6e65207472616e736d697373696f6e"),
    ("burst_presence", "CQ", "1e504a4e35324354"),
)


class ReferenceFramesTest(unittest.IsolatedAsyncioTestCase):
    async def test_the_authors_frames(self):
        sent = []

        async def send(raw):
            sent.append(Frame.decode(raw))
        net = mesnet.MesNet(lambda: Address.parse("OK1SIM-7"), send, lambda: None, lambda *a: None)
        self.addCleanup(net.close)
        parsed = {}
        for name, dest, info in REFERENCE:
            f = frame("N0CALL", dest, bytes.fromhex(info))
            parsed[name] = mesnet.parse(f.info)
            self.assertTrue(net.handle(f), name)
        await asyncio.sleep(0)
        self.assertEqual(parsed["private_message"], {"type": "M", "id": 17, "ack": True,
                                                     "text": "Hello Michal, this is a MesNet test from Elba. 73!"})
        self.assertTrue(parsed["private_message_deflate"]["text"].startswith("MesNet compression test: this longer"))
        self.assertEqual(parsed["ack_4_bytes"], {"type": "A", "id": 42, "report": 7})
        self.assertEqual(parsed["ack_2_bytes"], {"type": "A", "id": 42, "report": None})
        self.assertEqual(net.heard["N0CALL"]["locator"], "JN52CT")
        self.assertEqual([f.info for f in sent], [b"\x1eA\x11", b"\x1eA\x12", b"\x1eA\x14"])  # each message acked
        self.assertEqual(len(net.messages), 3)
