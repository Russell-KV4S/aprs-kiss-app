import asyncio
import unittest
from unittest import mock

from aprs_kiss_core import connection
from aprs_kiss_core.config import Config
from aprs_kiss_core.connection import KissConnection, TncSettings


class TncInitTest(unittest.IsolatedAsyncioTestCase):
    """An older TNC (MFJ, AEA, Kantronics) woken in its command mode is typed into KISS first."""

    async def _run(self, settings: TncSettings) -> list[bytes]:
        written: list[bytes] = []
        done = asyncio.Event()

        class FakeReader:
            async def read(self, _n):
                await asyncio.sleep(10)
                return b""

        class FakeWriter:
            def write(self, data):
                written.append(bytes(data))

            async def drain(self):
                pass

            def close(self):
                pass

        async def opener(_settings):
            done.set()
            return FakeReader(), FakeWriter()

        connection.register_transport("fake_old_tnc", opener)
        conn = KissConnection(settings, lambda _f: None)
        with mock.patch.object(connection, "INIT_PAUSE", 0), mock.patch.object(connection, "INIT_SETTLE", 0):
            await conn.start()
            try:
                await asyncio.wait_for(done.wait(), 1)
                await asyncio.sleep(0.05)
            finally:
                await conn.stop()
                connection.TRANSPORTS.pop("fake_old_tnc", None)
        return written

    async def test_commands_go_first_then_the_kiss_parameters(self):
        written = await self._run(TncSettings(kind="fake_old_tnc", init_commands=("KISS ON", "RESTART"), txdelay_ms=300))
        self.assertEqual(written[:3], [b"\r\x03\r", b"KISS ON\r", b"RESTART\r"])
        self.assertEqual(written[3], bytes((0xC0, 0x01, 30, 0xC0)))  # TXDELAY in KISS after them

    async def test_nothing_typed_without_commands(self):
        written = await self._run(TncSettings(kind="fake_old_tnc"))
        self.assertEqual(written, [])

    async def test_leaving_kiss_on_disconnect(self):
        written = await self._run(TncSettings(kind="fake_old_tnc", exit_kiss=True))
        self.assertEqual(written, [bytes((0xC0, 0xFF, 0xC0))])

    def test_commands_as_typed(self):
        self.assertEqual(Config(tnc_init=" KISS ON \n\nRESTART ").tnc_init_commands(), ("KISS ON", "RESTART"))
        self.assertEqual(Config(tnc_init="INTFACE KISS; RESET").tnc_init_commands(), ("INTFACE KISS", "RESET"))
        self.assertEqual(Config().tnc_init_commands(), ())


if __name__ == "__main__":
    unittest.main()


class FindSerialTest(unittest.TestCase):
    def setUp(self):
        from aprs_kiss_core import connection
        self.c = connection
        p = mock.patch.object(connection.sys, "platform", "linux")
        p.start(); self.addCleanup(p.stop)

    def test_kept_when_there_or_not_usb(self):
        with mock.patch.object(self.c.os.path, "exists", return_value=True):
            self.assertEqual(self.c.find_serial("/dev/ttyACM0"), "/dev/ttyACM0")
        with mock.patch.object(self.c.os.path, "exists", return_value=False), \
                mock.patch.object(self.c.glob, "glob", return_value=["/dev/serial/by-id/usb-X-if00"]):
            self.assertEqual(self.c.find_serial("/dev/ttyAMA0"), "/dev/ttyAMA0")  # not a USB port: no guessing

    def test_the_only_usb_port_when_gone(self):
        with mock.patch.object(self.c.os.path, "exists", return_value=False), \
                mock.patch.object(self.c.glob, "glob", return_value=["/dev/serial/by-id/usb-X-if00"]):
            self.assertEqual(self.c.find_serial("/dev/ttyACM0"), "/dev/serial/by-id/usb-X-if00")
            self.assertEqual(self.c.find_serial("/dev/serial/by-id/usb-Y-if00"), "/dev/serial/by-id/usb-X-if00")

    def test_no_guess_with_two(self):
        with mock.patch.object(self.c.os.path, "exists", return_value=False), \
                mock.patch.object(self.c.glob, "glob", return_value=["/dev/serial/by-id/a", "/dev/serial/by-id/b"]):
            self.assertEqual(self.c.find_serial("/dev/ttyUSB0"), "/dev/ttyUSB0")
