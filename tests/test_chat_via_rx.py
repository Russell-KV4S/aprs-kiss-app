"""Packet chat: which frames it shows (RX), and the digipeaters it goes over (VIA), shared with MesNet."""

import pathlib
import tempfile
import types
import unittest

from aprs_kiss_app.sounds import Sounds
from aprs_kiss_core.ax25 import Address, Frame
from aprs_kiss_core.config import Config
from aprs_kiss_core.engine import Engine


def ui(dst, info, pid=0xF0, src="N1CALL"):
    return Frame(Address.parse(dst), Address.parse(src), [], info, pid=pid)


HEARD = [ui("CQ", b"hello all"), ui("NET", b"net call"), ui("NET-1", b"other ssid"), ui("BEACON", b"node on hill"),
         ui("N0CALL-5", b"to you"), ui("N0CALL", b"other ssid of ours"), ui("NET", b">an APRS status"),
         ui("APRS", b"x"), ui("NET", b"\x01\x02"), ui("NET", b"layer 3", pid=0xCF), ui("NET", b"   ")]


class ChatCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.engine = Engine(Config(callsign="N0CALL-5"), pathlib.Path(folder.name))
        self.config = self.engine.config


class ReceiveTest(ChatCase):
    def shown(self, mode, calls=""):
        self.config.chat_rx, self.config.chat_rx_calls = mode, calls
        for frame in HEARD:
            self.engine._chat_frame(frame)
        return [e["text"] for e in self.engine.chat]

    def test_standard(self):
        self.assertEqual(self.shown("standard"), ["hello all", "to you"])

    def test_all_plain_text(self):
        self.assertEqual(self.shown("all"), ["hello all", "net call", "other ssid", "node on hill", "to you",
                                             "other ssid of ours"])

    def test_to_us(self):
        self.assertEqual(self.shown("direct"), ["to you"])

    def test_chosen_destinations(self):
        self.assertEqual(self.shown("custom", "NET"), ["net call"])
        self.assertNotIn("quiet", self.engine.chat[0])  # asked for: announced

    def test_in_all_only_what_is_for_people_makes_a_sound(self):
        self.shown("all")
        self.assertEqual([e["text"] for e in self.engine.chat if not e.get("quiet")], ["hello all", "to you"])
        played = []
        sounds = types.SimpleNamespace(play=played.append)
        for entry in self.engine.chat:
            Sounds.on_event(sounds, "chat", {"entry": entry})
        self.assertEqual(played, ["chat", "chat"])

    def test_the_same_text_to_another_destination_is_another_line(self):
        self.config.chat_rx = "all"
        for dst in ("NET", "CLUB", "NET"):  # the last one: the first, digipeated
            self.engine._chat_frame(ui(dst, b"hello"))
        self.assertEqual([e["to"] for e in self.engine.chat], ["NET", "CLUB"])

    def test_saved_settings(self):
        conf = Config.from_dict({"chat_rx": "custom", "chat_rx_calls": "net, NET,club-1"})
        self.assertEqual((conf.chat_rx, conf.chat_rx_calls), ("custom", "NET,CLUB-1"))
        for data in ({"chat_rx": "nonsense"}, {"chat_rx": "custom"}, {"chat_rx": "custom", "chat_rx_calls": "APRS"}):
            self.assertEqual(Config.from_dict(data).chat_rx, "standard")


class ViaTest(ChatCase):
    async def sent(self, text="hello"):
        out = []

        async def send_frame(raw):
            out.append(Frame.decode(raw))
        self.engine.send_frame = send_frame
        await self.engine.send_chat(text)
        return out

    async def test_direct_unless_chosen(self):
        self.assertEqual((await self.sent())[0].path, [])

    async def test_every_part_goes_over_the_path(self):
        self.config.chat_via = "kjohn, KBANN-2"
        frames = await self.sent("word " * 100)
        self.assertGreater(len(frames), 1)
        for frame in frames:
            self.assertEqual([str(a) for a in frame.path], ["KJOHN", "KBANN-2"])

    def test_paths(self):
        self.assertEqual(Config.via_path("  "), [])
        self.assertEqual(len(Config.via_path(",".join(["N0CALL"] * 8))), 8)
        for bad in (",".join(["N0CALL"] * 9), "N0CALL-16", "A,,B", "A B", "N0CALL*", "TOOLONGCALL"):
            with self.assertRaises(ValueError, msg=bad):
                Config.via_path(bad)

    def test_mesnet_takes_it_only_when_asked(self):
        mesnet = self.engine.mesnet
        self.config.chat_via = "KJOHN,KBANN"
        self.assertEqual(mesnet._path("N1CALL"), [])
        self.config.mesnet_override = True
        self.assertEqual([str(a) for a in mesnet._path("N1CALL")], ["KJOHN", "KBANN"])

    def test_a_damaged_path_does_not_stop_mesnet(self):
        self.assertFalse(Config.from_dict({"mesnet_override": True, "chat_via": "not a path"}).mesnet_override)
        self.assertFalse(Config.from_dict({"mesnet_override": True}).mesnet_override)
        self.assertTrue(Config.from_dict({"mesnet_override": True, "chat_via": "KJOHN"}).mesnet_override)


if __name__ == "__main__":
    unittest.main()
