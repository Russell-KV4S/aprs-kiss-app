"""Tests for pausing the event-loop watchdog while the phone screen is hidden."""

import pathlib
import sys
import threading
import time
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

try:
    from aprs_kiss_app.app import _watch_loop  # noqa: E402
except ImportError:
    _watch_loop = None


@unittest.skipIf(_watch_loop is None, "flet is not installed")
class WatchdogTest(unittest.TestCase):
    def test_watch_loop_pauses_when_hidden_and_wakes_on_resume(self):
        paused = [True]
        wake = threading.Event()
        beats = []

        class FakeLoop:
            def __init__(self):
                self.closed = False

            def is_closed(self):
                return self.closed

            def call_soon_threadsafe(self, fn):
                beats.append(fn)
                fn()
                self.closed = True

        loop = FakeLoop()
        t = threading.Thread(
            target=_watch_loop,
            args=(loop,),
            kwargs={"every": 0.01, "stuck": 1, "paused": lambda: paused[0], "wake": wake, "idle_every": 5},
            daemon=True,
        )
        t.start()
        time.sleep(0.05)
        self.assertEqual(beats, [])
        paused[0] = False
        wake.set()
        t.join(timeout=2)
        self.assertFalse(t.is_alive())
        self.assertEqual(len(beats), 1)


if __name__ == "__main__":
    unittest.main()
