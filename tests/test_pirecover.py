"""Raspberry Pi: a USB TNC lost – reset the USB controllers, then restart the Pi (at most once in 30 minutes)."""

import pathlib
import tempfile
import unittest
from unittest import mock

from aprs_kiss_core import pirecover


class FakeConn:
    connected = False


class FakeEngine:
    def __init__(self):
        self.connection = FakeConn()
        self.config = mock.Mock(tnc_usb_recover=True, tnc_enabled=True, connection="serial",
                                device="/dev/serial/by-id/usb-X-if00")


class RecoveryTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.engine = FakeEngine()
        self.rec = pirecover.UsbRecovery(self.engine, pathlib.Path(tmp.name))
        self.done = []

        async def reset():
            self.done.append("reset")
            return True, ""

        async def reboot():
            self.done.append("reboot")
            return True, ""
        for name, fn, value in (("reset_usb", reset, None), ("reboot", reboot, None),
                                ("is_raspberry", None, True)):
            p = mock.patch.object(pirecover, name, fn if fn else (lambda v=value: v))
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(pirecover.os.path, "exists", return_value=False)
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(pirecover, "find_serial", side_effect=lambda d: d)
        p.start()
        self.addCleanup(p.stop)

    async def test_nothing_before_the_tnc_worked(self):
        for t in range(0, 600, 10):
            await self.rec.check(100000 + t)
        self.assertEqual(self.done, [])

    async def test_reset_then_reboot_once_in_30_minutes(self):
        self.engine.connection.connected = True
        await self.rec.check(100000)
        self.engine.connection.connected = False
        for t in range(10, 200, 10):
            await self.rec.check(100000 + t)
        self.assertEqual(self.done, ["reset", "reboot"])
        # the reboot did not happen (or the TNC came back and went again): no second one within 30 minutes
        self.engine.connection.connected = True
        await self.rec.check(100300)
        self.engine.connection.connected = False
        for t in range(100310, 100500, 10):
            await self.rec.check(t)
        self.assertEqual(self.done, ["reset", "reboot", "reset"])

    async def test_off_or_back(self):
        self.engine.connection.connected = True
        await self.rec.check(100000)
        self.engine.connection.connected = False
        await self.rec.check(100010)
        self.engine.connection.connected = True  # back by itself
        await self.rec.check(100050)
        self.engine.connection.connected = False
        self.engine.config.tnc_usb_recover = False
        for t in range(100060, 100300, 10):
            await self.rec.check(t)
        self.assertEqual(self.done, [])
