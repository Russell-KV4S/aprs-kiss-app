"""Packet chat: deleted for good after a question, and saved as plain text."""

import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from aprs_kiss_core.config import Config  # noqa: E402
from aprs_kiss_core.engine import Engine  # noqa: E402


class ChatTest(unittest.TestCase):
    def test_text_and_clear(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = Engine(Config(callsign="OK1SIM"), pathlib.Path(tmp))
            events = []
            engine.add_listener(lambda k, d: events.append(k))
            engine._chat_add({"time": 0, "from": "N0CALL", "text": "hello\nsecond line", "out": False})
            engine._chat_add({"time": 60, "from": "OK1SIM", "text": "73", "out": True})
            text = engine.chat_text()
            self.assertEqual(len(text.splitlines()), 3)
            self.assertIn("N0CALL: hello", text)
            self.assertTrue(text.splitlines()[1].endswith("second line"))
            self.assertIn("OK1SIM: 73", text)
            self.assertEqual(engine.clear_chat(), 2)
            self.assertEqual(list(engine.chat), [])
            self.assertEqual(engine.chat_text(), "")
            self.assertIn("chat_cleared", events)


if __name__ == "__main__":
    unittest.main()
