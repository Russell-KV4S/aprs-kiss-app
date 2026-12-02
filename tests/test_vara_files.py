"""Files over a VARA session (VARA FM / HF, Data2G's VARA port): YAPP through the modem's data port."""

import asyncio
import pathlib
import sys
import tempfile
import unittest

from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from aprs_kiss_core.config import Config  # noqa: E402
from aprs_kiss_core.engine import Engine  # noqa: E402
from aprs_kiss_core import vara as vara_mod  # noqa: E402


class Modem:
    """One pretend VARA: its command and data ports; `air` links it to the other one."""

    def __init__(self, air: "Air") -> None:
        self.air, self.cmd, self.data, self.listen, self.mycall = air, None, None, False, ""

    def say(self, line: str) -> None:
        if self.cmd:
            self.cmd.write(line.encode() + b"\r")

    async def command_client(self, reader, writer) -> None:
        self.cmd = writer
        buf = b""
        while chunk := await reader.read(1024):
            buf += chunk
            while b"\r" in buf:
                raw, buf = buf.split(b"\r", 1)
                word, _, rest = raw.decode().strip().partition(" ")
                word = word.upper()
                self.say("OK")
                if word == "MYCALL":
                    self.mycall = rest.strip()
                elif word == "LISTEN":
                    self.listen = rest.strip().upper() == "ON"
                elif word == "CONNECT":
                    src, dst = rest.split()[:2]
                    other = self.air.other(self)
                    self.say("PENDING")
                    if other.listen:
                        self.say(f"CONNECTED {src} {dst} 2300")
                        other.say(f"CONNECTED {src} {dst} 2300")
                    else:
                        self.say("CANCELPENDING")
                elif word in ("DISCONNECT", "ABORT"):
                    self.say("DISCONNECTED")
                    self.air.other(self).say("DISCONNECTED")
            await writer.drain()

    async def data_client(self, reader, writer) -> None:
        self.data = writer
        while chunk := await reader.read(4096):
            self.air.sent += len(chunk)
            other = self.air.other(self)
            if other.data:
                other.data.write(chunk)
                await other.data.drain()
            self.say("BUFFER 0")


class Air:
    def __init__(self) -> None:
        self.a, self.b, self.sent = Modem(self), Modem(self), 0

    def other(self, m: Modem) -> Modem:
        return self.b if m is self.a else self.a


async def serve(modem: Modem) -> tuple[int, list]:
    cmd = await asyncio.start_server(modem.command_client, "127.0.0.1", 0)
    port = cmd.sockets[0].getsockname()[1]
    data = await asyncio.start_server(modem.data_client, "127.0.0.1", port + 1)
    return port, [cmd, data]


class VaraFilesTest(unittest.IsolatedAsyncioTestCase):
    async def test_file_goes_over_vara(self):
        air = Air()
        servers = []
        for _ in range(20):  # a free port with a free one after it
            try:
                pa, sa = await serve(air.a)
                pb, sb = await serve(air.b)
                servers = sa + sb
                break
            except OSError:
                continue
        self.addAsyncCleanup(self._close, servers)
        tmp_a, tmp_b = tempfile.TemporaryDirectory(), tempfile.TemporaryDirectory()
        self.addCleanup(tmp_a.cleanup)
        self.addCleanup(tmp_b.cleanup)
        a = Engine(Config(callsign="OK1SIM-1", vara_host="127.0.0.1", vara_port=pa).validate(), pathlib.Path(tmp_a.name))
        b = Engine(Config(callsign="OK1SIM-2", vara_host="127.0.0.1", vara_port=pb, files_accept=True).validate(), pathlib.Path(tmp_b.name))
        b.add_listener(lambda kind, d: kind == "file_offer" and b.answer_file(d["remote"], True))
        for e in (a, b):
            e.station.tx_enabled = True
            await e.vara.start()
            self.addAsyncCleanup(e.vara.stop)
        for _ in range(50):
            if a.vara.link_up and b.vara.link_up and air.b.listen:
                break
            await asyncio.sleep(0.05)
        self.assertTrue(air.b.listen, "B listens: it accepts files")
        payload = bytes(range(256)) * 40  # 10 kB, every byte value
        a.send_file("OK1SIM-2", "test.bin", payload, over="vara")
        for _ in range(200):
            if a.transfers[-1]["state"] in ("done", "failed") and b.transfers and b.transfers[-1]["state"] in ("done", "failed"):
                break
            await asyncio.sleep(0.05)
        self.assertEqual(a.transfers[-1]["state"], "done", a.transfers[-1])
        self.assertEqual(b.transfers[-1]["state"], "done", b.transfers[-1])
        got = pathlib.Path(b.transfers[-1]["path"]).read_bytes()
        self.assertEqual(got, payload)

    async def test_cancel_while_connecting_aborts_vara(self):
        air = Air()
        pa, servers = None, []
        for _ in range(20):
            try:
                pa, servers = await serve(air.a)
                break
            except OSError:
                continue
        self.addAsyncCleanup(self._close, servers)
        tmp_a = tempfile.TemporaryDirectory()
        self.addCleanup(tmp_a.cleanup)
        a = Engine(Config(callsign="OK1SIM-1", vara_host="127.0.0.1", vara_port=pa).validate(), pathlib.Path(tmp_a.name))
        a.station.tx_enabled = True
        await a.vara.start()
        self.addAsyncCleanup(a.vara.stop)
        for _ in range(50):
            if a.vara.link_up:
                break
            await asyncio.sleep(0.05)
        a.vara.state = vara_mod.CONNECTING
        a.vara.remote = "OK1SIM-2"
        # Start a file transfer while simulating an in-progress connecting state
        a.vara.state = vara_mod.IDLE
        with mock.patch.object(a.vara, "connect", side_effect=lambda *args: setattr(a.vara, "state", vara_mod.CONNECTING)):
            a.send_file("OK1SIM-2", "test.bin", b"hello", over="vara")
            await asyncio.sleep(0)
        self.assertEqual(a.vara.state, vara_mod.CONNECTING)
        a.cancel_transfer("OK1SIM-2")
        await asyncio.sleep(0.05)
        self.assertEqual(a.transfers[-1]["state"], "cancelled")
        self.assertEqual(a._yapp, {})
        self.assertEqual(a.vara.state, vara_mod.IDLE)

    async def test_connect_error_marks_transfer_failed(self):
        tmp_a = tempfile.TemporaryDirectory()
        self.addCleanup(tmp_a.cleanup)
        a = Engine(Config(callsign="OK1SIM-1", vara_host="127.0.0.1", vara_port=8300).validate(), pathlib.Path(tmp_a.name))
        a.station.tx_enabled = True
        a.vara.link_up = True
        with mock.patch.object(a.vara, "connect", side_effect=ConnectionError("not reachable")):
            a.send_file("OK1SIM-2", "test.bin", b"hello", over="vara")
            await asyncio.sleep(0.05)
        self.assertEqual(a.transfers[-1]["state"], "failed")
        self.assertEqual(a._yapp, {})

    def test_connected_strips_zero_ssid(self):
        states = []
        client = vara_mod.VaraClient("127.0.0.1", 8300, "OK1SIM", lambda s, r: states.append((s, r)), lambda t: None)
        client._line("CONNECTED OK2ABC-0 OK1SIM-0 2300")
        self.assertEqual(client.remote, "OK2ABC")

    @staticmethod
    async def _close(servers) -> None:
        for s in servers:
            s.close()


if __name__ == "__main__":
    unittest.main()
