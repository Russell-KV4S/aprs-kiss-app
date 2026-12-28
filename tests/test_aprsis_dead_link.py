"""APRS-IS over a connection that died without a word (a phone moving from Wi-Fi to mobile data): it is noticed soon,
and the position that went into it goes out again once connected anew."""

import asyncio
import contextlib
import time
import types
import unittest
from unittest import mock

from aprs_kiss_core import aprsis
from aprs_kiss_core.engine import Engine

POSITION = "N0CALL-9>APRS,TCPIP*:!4945.00N/01322.00E>"
STATUS = "N0CALL-9>APRS,TCPIP*:>hello"


class Server:
    """Accepts logins and keeps what each connection sent; says nothing more unless told to."""

    async def start(self) -> int:
        self.lines: list[list[str]] = []
        self.writers: list[asyncio.StreamWriter] = []
        self.server = await asyncio.start_server(self._client, "127.0.0.1", 0)
        return self.server.sockets[0].getsockname()[1]

    async def _client(self, reader, writer) -> None:
        got: list[str] = []
        self.lines.append(got)
        self.writers.append(writer)
        writer.write(b"# test server\r\n")
        await reader.readline()
        writer.write(b"# logresp N0CALL-9 verified, server TEST\r\n")
        with contextlib.suppress(OSError):
            while raw := await reader.readline():
                got.append(raw.decode().strip())

    def close(self) -> None:
        for w in self.writers:
            w.close()
        self.server.close()


class DeadLinkTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        for name, value in (("SILENCE", 0.3), ("PROVEN", 0.05), ("RECONNECT_MIN", 0.01)):
            patch = mock.patch.object(aprsis, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.server = Server()
        port = await self.server.start()
        self.client = aprsis.AprsIsClient("127.0.0.1", port, "N0CALL-9", 1, "", "test 1",
                                          lambda *_: None, lambda *_: None)
        await self.client.start()
        await self.until(lambda: self.client.verified)

    async def asyncTearDown(self):
        await self.client.stop()
        self.server.close()

    async def until(self, true) -> None:
        end = time.monotonic() + 5
        while not true():
            self.assertLess(time.monotonic(), end, "it did not happen")
            await asyncio.sleep(0.005)

    async def reconnected(self) -> None:
        n = len(self.server.lines)
        await self.until(lambda: len(self.server.lines) > n and self.client.verified)
        await asyncio.sleep(0.05)

    async def test_only_the_last_position_goes_out_again(self):
        await self.client.send(POSITION + "1", again=True)
        await self.client.send(POSITION + "2", again=True)
        await self.client.send(STATUS)
        await self.reconnected()  # the server was silent for too long
        self.assertEqual(self.server.lines[1], [POSITION + "2"])

    async def test_again_until_the_server_is_heard(self):
        await self.client.send(POSITION, again=True)
        await self.reconnected()
        await self.reconnected()  # the second connection was dead as well
        self.assertEqual(self.server.lines[2], [POSITION])

    async def test_not_again_when_the_server_was_heard_after_it(self):
        await self.client.send(POSITION, again=True)
        await asyncio.sleep(0.1)
        self.server.writers[0].write(b"# keepalive\r\n")
        await self.reconnected()
        self.assertEqual(self.server.lines[1], [])

    async def test_a_newer_position_made_meanwhile_goes_instead(self):
        await self.client.send(POSITION + "older", again=True)
        await self.until(lambda: not self.client.verified)
        eng = types.SimpleNamespace(aprsis=self.client, me="N0CALL-9", _is_sent=0, _monitor=lambda *_a, **_k: None)
        self.assertFalse(await Engine._send_own_to_is(eng, "!4946.00N/01323.00E>"))
        self.assertFalse(await Engine._send_own_to_is(eng, ">a status does not take its place"))
        await self.until(lambda: self.client.verified)
        await asyncio.sleep(0.05)
        self.assertEqual([x.split(":", 1)[1] for x in self.server.lines[1]], ["!4946.00N/01323.00E>"])

    async def test_a_newer_position_whose_writing_failed_goes_instead(self):
        await self.client.send(POSITION + "older", again=True)
        broken = mock.Mock(drain=mock.AsyncMock(side_effect=ConnectionResetError))
        with mock.patch.object(self.client, "_writer", broken), self.assertRaises(ConnectionResetError):
            await self.client.send(POSITION + "newer", again=True)
        await self.reconnected()
        self.assertEqual(self.server.lines[1], [POSITION + "newer"])

    async def test_nothing_waiting_nothing_kept(self):
        self.client.newer(POSITION)  # not sent, and said so: it does not go out later by itself
        await self.reconnected()
        self.assertEqual(self.server.lines[1], [])

    async def test_an_old_position_is_not_sent_again(self):
        await self.client.send(POSITION, again=True)
        with mock.patch.object(aprsis, "AGAIN_WITHIN", 0.0):
            await self.reconnected()
        self.assertEqual(self.server.lines[1], [])


class WhatGoesAgainTest(unittest.IsolatedAsyncioTestCase):
    async def test_positions_only(self):
        net = types.SimpleNamespace(verified=True, send=mock.AsyncMock(return_value=True))
        eng = types.SimpleNamespace(aprsis=net, me="N0CALL-9", _is_sent=0, _monitor=lambda *_a, **_k: None)
        for info, again in (("!4945.00N/01322.00E>", True), ("=4945.00N/01322.00E>", True), ("`abc>/", True),
                            (">status", False), (":N1CALL   :hi{1", False), (";OBJECT   *", False), ("", False)):
            await Engine._send_own_to_is(eng, info)
            self.assertIs(net.send.await_args.kwargs["again"], again, info)


if __name__ == "__main__":
    unittest.main()
