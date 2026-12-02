"""#38: all heard stations forgotten at once; new ones fill in again."""

import asyncio
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from aprs_kiss_core.config import Config, load_heard  # noqa: E402
from aprs_kiss_core.engine import Engine  # noqa: E402


class ForgetHeardTest(unittest.IsolatedAsyncioTestCase):
    async def test_forget_heard(self):
        with tempfile.TemporaryDirectory() as tmp:
            events = []
            engine = Engine(Config(callsign="OK1SIM"), pathlib.Path(tmp))
            engine.add_listener(lambda k, d: events.append(k))
            for call in ("N0CALL", "N0CALL-9"):
                engine.station.heard[call] = {"call": call, "count": 1, "last_heard": 1.0}
            self.assertEqual(engine.forget_heard(), 2)
            await asyncio.sleep(0.2)
            self.assertEqual(len(engine.station.heard), 0)
            self.assertIn("stations_cleared", events)
            self.assertEqual(load_heard(pathlib.Path(tmp)), [])


if __name__ == "__main__":
    unittest.main()
