import asyncio
import unittest
from unittest import mock

from aprs_kiss_core import connection
from aprs_kiss_core.connection import KissConnection, TncSettings


class ReconnectTest(unittest.IsolatedAsyncioTestCase):
    async def test_a_local_tnc_is_looked_for_often_and_at_once_on_request(self):
        tries = []

        async def missing(_settings):
            tries.append(asyncio.get_running_loop().time())
            raise OSError("No USB TNC plugged in")

        connection.register_transport("usb", missing)
        conn = KissConnection(TncSettings(kind="usb", host="", port=0, device="", baudrate=9600), lambda f: None)
        with mock.patch.object(connection, "RECONNECT_MIN", 0.05), mock.patch.object(connection, "RECONNECT_LOCAL", 0.1):
            await conn.start()
            await asyncio.sleep(0.6)
            self.assertGreaterEqual(len(tries), 4)  # not doubling to a minute
            before = len(tries)
        with mock.patch.object(connection, "RECONNECT_LOCAL", 30):
            await asyncio.sleep(0.15)  # now waiting 30 s…
            conn.retry_now()  # …but the app came back to the screen
            await asyncio.sleep(0.1)
            self.assertGreater(len(tries), before)
        await conn.stop()

    async def test_bluetooth_tnc_backs_off_and_retries_on_request(self):
        for kind in ("bt", "ble"):
            tries = []

            async def missing(_settings):
                tries.append(asyncio.get_running_loop().time())
                raise OSError("Bluetooth TNC unreachable")

            connection.register_transport(kind, missing)
            conn = KissConnection(TncSettings(kind=kind, device="TNC3"), lambda f: None)
            with mock.patch.object(connection, "RECONNECT_MIN", 0.05), \
                    mock.patch.object(connection, "RECONNECT_MAX", 0.4), \
                    mock.patch.object(connection, "RECONNECT_LOCAL", 0.05):
                await conn.start()
                await asyncio.sleep(0.32)
                # Exponential backoff: 0.05 -> 0.1 -> 0.2 means <= 4 tries in 0.32 s (vs ~7 at fixed 0.05 s)
                self.assertLessEqual(len(tries), 4)
                before = len(tries)
            with mock.patch.object(connection, "RECONNECT_MIN", 30), \
                    mock.patch.object(connection, "RECONNECT_MAX", 60):
                conn.retry_now()
                await asyncio.sleep(0.08)
                self.assertGreater(len(tries), before)
            await conn.stop()

    async def test_parameter_write_error_cleans_up_and_reconnects(self):
        attempts = 0
        closed = []

        class FakeReader:
            async def read(self, _n):
                await asyncio.sleep(0.02)
                return b""

        class FakeWriter:
            def __init__(self, fail_drain):
                self.fail_drain = fail_drain

            def write(self, _data):
                pass

            async def drain(self):
                if self.fail_drain:
                    raise TimeoutError("BLE write timed out")

            def close(self):
                closed.append(self.fail_drain)

        async def opener(_settings):
            nonlocal attempts
            attempts += 1
            return FakeReader(), FakeWriter(fail_drain=attempts == 1)

        connection.register_transport("fake_param", opener)
        conn = KissConnection(
            TncSettings(kind="fake_param", txdelay_ms=200),
            lambda _f: None,
        )
        try:
            with mock.patch.object(connection, "RECONNECT_MIN", 0.02):
                await conn.start()
                await asyncio.sleep(0.15)
                await conn.stop()
        finally:
            connection.TRANSPORTS.pop("fake_param", None)
        self.assertGreaterEqual(attempts, 2)
        self.assertIn(True, closed)
        self.assertFalse(conn.connected)

    async def test_concurrent_writes_are_serialized(self):
        in_flight = 0
        max_in_flight = 0
        written = []

        class FakeReader:
            async def read(self, _n):
                await asyncio.sleep(0.5)
                return b""

        class FakeWriter:
            def __init__(self):
                self._buf = bytearray()

            def write(self, data):
                self._buf += data

            async def drain(self):
                nonlocal in_flight, max_in_flight
                in_flight += 1
                max_in_flight = max(max_in_flight, in_flight)
                await asyncio.sleep(0.02)
                written.append(bytes(self._buf))
                self._buf.clear()
                in_flight -= 1

            def close(self):
                pass

        async def opener(_settings):
            return FakeReader(), FakeWriter()

        connection.register_transport("fake_serial", opener)
        conn = KissConnection(TncSettings(kind="fake_serial"), lambda _f: None)
        await conn.start()
        try:
            for _ in range(20):
                if conn.connected:
                    break
                await asyncio.sleep(0.01)
            await asyncio.gather(conn.send(b"A" * 10), conn.send(b"B" * 10))
        finally:
            await conn.stop()
            connection.TRANSPORTS.pop("fake_serial", None)
        self.assertEqual(max_in_flight, 1)
        self.assertEqual(len(written), 2)


if __name__ == "__main__":
    unittest.main()
