import tempfile
import unittest
from pathlib import Path

from aprs_kiss_core.config import Config
from aprs_kiss_core.engine import Engine


class ConversationTest(unittest.IsolatedAsyncioTestCase):
    async def test_delete_and_distance(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng = Engine(Config(callsign="OK1SIM-7", latitude=50.0, longitude=14.0), Path(tmp))
            eng.station.heard["OK1ABC-9"] = {"call": "OK1ABC-9", "latitude": 50.0, "longitude": 14.14, "last_heard": 0}
            self.assertAlmostEqual(eng._distance_to("OK1ABC-9")["km"], 10.0, delta=0.2)
            self.assertEqual(eng._distance_to("OK1ABC-9")["bearing"], 90)
            self.assertEqual(eng._distance_to("OK1XYZ"), {})
            eng.messages.extend([
                {"direction": "in", "from": "OK1ABC-9", "to": "OK1SIM-7", "text": "a", "time": 1},
                {"direction": "out", "from": "OK1SIM-7", "to": "ok1abc-9", "text": "b", "time": 2},
                {"direction": "in", "from": "OK1XYZ", "to": "OK1SIM-7", "text": "c", "time": 3},
            ])
            self.assertEqual(eng.delete_conversation("OK1ABC-9"), 2)
            self.assertEqual([m["text"] for m in eng.messages], ["c"])
            if eng._save_handle:
                eng._save_handle.cancel()


class PartsTest(unittest.TestCase):
    def test_split_numbered_within_the_limit(self):
        from aprs_kiss_core.aprs import message_parts
        self.assertEqual(message_parts("short one"), ["short one"])
        self.assertEqual(message_parts("   "), [])
        text = " ".join(f"word{i}" for i in range(40))
        parts = message_parts(text)
        self.assertGreater(len(parts), 1)
        self.assertTrue(all(len(p) <= 67 for p in parts))
        self.assertTrue(parts[0].endswith(f" 1/{len(parts)}") and parts[-1].endswith(f" {len(parts)}/{len(parts)}"))
        self.assertEqual(" ".join(p.rsplit(" ", 1)[0] for p in parts), text)
        self.assertLessEqual(len(message_parts("x" * 1000)), 5)

    def test_what_does_not_fit(self):
        from aprs_kiss_core.aprs import message_overflow, message_parts
        for text in ("", "short", "x" * 67, "x" * 315, "word " * 50):
            self.assertEqual(message_overflow(text), 0, text)
        self.assertEqual(message_overflow("x" * 320), 5)
        text = ("considerable distance today " * 20)[:300].strip()  # under 315, but words do not fill the messages
        over = message_overflow(text)
        self.assertGreater(over, 0)
        self.assertEqual(" ".join(p[:-4] for p in message_parts(text)), text[:-over].strip())
        self.assertEqual(message_overflow(text[:-over]), 0)  # that many removed: it fits


class TooLongTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from types import SimpleNamespace

        try:
            import flet as ft
        except ImportError:
            self.skipTest("flet is not installed")

        from aprs_kiss_app.i18n import Translator
        from aprs_kiss_app.views.messages import MessagesView
        self.sent = []

        async def send(to, part, via, want_ack=True):
            self.sent.append(part)

        async def guard(coro):
            await coro
            return True

        async def focus():
            pass
        self.view = v = MessagesView.__new__(MessagesView)
        v.app = SimpleNamespace(update_shown=lambda: None, guard=guard, t=Translator("en"),
                                engine=SimpleNamespace(send_aprs_message=send))
        for name in ("t", "engine"):
            if not isinstance(getattr(MessagesView, name, None), property):
                setattr(v, name, getattr(v.app, name))
        v._sending, v.selected = False, "N1CALL"
        v.to, v.count, v.send_btn = ft.TextField(visible=False), ft.Text(), ft.IconButton(ft.Icons.SEND)
        v.text = SimpleNamespace(value="", error=None, focus=focus)
        v._via_value, v._is_group, v.open_conversation = lambda: "radio", lambda _c: False, lambda _c: None

    async def test_said_and_not_sent_until_it_fits(self):
        v = self.view
        v.text.value = "x" * 327
        v._count()
        self.assertEqual(v.text.error, "Too long · characters to remove: 12")
        self.assertTrue(v.send_btn.disabled)
        await v._send(None)  # Enter
        self.assertEqual((self.sent, len(v.text.value)), ([], 327))  # nothing sent, nothing cut off
        v.text.value = "x" * 315
        v._count()
        self.assertEqual((v.text.error, v.send_btn.disabled), (None, False))
        await v._send(None)
        self.assertEqual((len(self.sent), v.text.value, v.count.value), (5, "", "0/67"))

    async def test_an_email_has_lines_not_parts(self):
        from aprs_kiss_core import winlink
        v = self.view
        v.selected, v.text.value = winlink.GATEWAY, ("considerable distance today " * 20)[:300]
        v._count()
        self.assertIsNone(v.text.error)
        v.text.value = "x" * 320
        v._count()
        self.assertEqual(v.text.error, "Too long · characters to remove: 5")


if __name__ == "__main__":
    unittest.main()
