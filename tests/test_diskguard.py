"""Nothing the app writes by itself may fill the disk: rotation, pruning, and a pause when the disk is nearly full."""

import os
import pathlib
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from aprs_kiss_core import diskguard, routes, yapp  # noqa: E402


class GuardTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = pathlib.Path(tmp.name)
        diskguard._cache.clear()
        self.addCleanup(diskguard._cache.clear)

    def test_rotate(self):
        log = self.dir / "log.txt"
        for round_ in range(4):
            log.write_text("x" * 2000)
            diskguard.rotate(log, 1000, keep=2)
        self.assertFalse(log.exists())
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["log.txt.1", "log.txt.2"])

    def test_trim_by_age_and_size(self):
        now = time.time()
        for i in range(6):
            p = self.dir / f"{i}.txt"
            p.write_text("y" * 1000)
            os.utime(p, (now - (10 - i) * 86400,) * 2)
        gone = diskguard.trim(self.dir, keep_days=7, max_bytes=2500, now=now)
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["4.txt", "5.txt"])
        self.assertEqual(len(gone), 4)

    def test_low_pauses_writing(self):
        with mock.patch.object(diskguard, "free_mb", return_value=10):
            told = []
            diskguard.on_low, diskguard._last_told = told.append, None
            self.addCleanup(setattr, diskguard, "on_low", None)
            self.addCleanup(setattr, diskguard, "_last_told", None)
            self.assertTrue(diskguard.low(self.dir))
            self.assertEqual(len(told), 1)
            rec = routes.WayRecorder(self.dir / "way.txt")
            self.assertFalse(rec.add(time.time(), 50.0, 13.0))
            self.assertFalse((self.dir / "way.txt").exists())

    def test_low_notifies_early_after_boot(self):
        with mock.patch.object(diskguard, "free_mb", return_value=10):
            told = []
            diskguard.on_low, diskguard._last_told = told.append, None
            self.addCleanup(setattr, diskguard, "on_low", None)
            self.addCleanup(setattr, diskguard, "_last_told", None)
            self.assertTrue(diskguard.low(self.dir, now=10.0))
            self.assertEqual(len(told), 1)
            self.assertTrue(diskguard.low(self.dir, now=100.0))
            self.assertEqual(len(told), 1)
            self.assertTrue(diskguard.low(self.dir, now=3620.0))
            self.assertEqual(len(told), 2)

    def test_yapp_refuses_a_file_that_would_fill_the_disk(self):
        sent, states = [], []
        r = yapp.Receiver(self.dir, sent.append, lambda name, size, answer: answer(True),
                          lambda st, d: states.append(st), lambda got, size: None)
        with mock.patch.object(diskguard, "free_mb", return_value=diskguard.MIN_FREE_MB + 1):
            r.feed(yapp.SI if hasattr(yapp, "SI") else b"")
            r.feed(yapp.header("big.bin", 50 * 1_048_576))
        self.assertIn("refused", states)


if __name__ == "__main__":
    unittest.main()
