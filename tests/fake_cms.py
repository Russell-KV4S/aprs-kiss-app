"""A pretend Winlink CMS for the tests: telnet login, then B2F as the master side (the way Pat runs it as master).

Written from the protocol, separately from session.py, so that the tests compare two readings of it.
"""

from __future__ import annotations

import asyncio

from aprs_kiss_core.wl2k import lzhuf
from aprs_kiss_core.wl2k.message import Message

CHALLENGE = "23753528"
PASSWORD = "FOOBAR"
RESPONSE = "72768415"  # Pat's test vector for CHALLENGE + PASSWORD


def checksum(lines):
    return (-sum(sum(line.encode()) + 13 for line in lines)) & 0xFF


class FakeCMS:
    def __init__(self, waiting: list[Message] | None = None, password: str | None = PASSWORD):
        self.waiting = list(waiting or [])  # messages for the client
        self.password = password
        self.received: list[Message] = []
        self.lines: list[str] = []
        self.client_sid = ""
        self.login_call = ""
        self.server: asyncio.base_events.Server | None = None
        self.port = 0

    async def start(self):
        self.server = await asyncio.start_server(self._client, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    async def stop(self):
        self.server.close()
        await self.server.wait_closed()

    async def _line(self, r):
        while True:
            line = (await r.readuntil(b"\r")).strip().decode("latin-1")
            if line:
                self.lines.append(line)
                return line

    async def _client(self, r, w):
        try:
            await self._run(r, w)
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            w.close()

    async def _run(self, r, w):
        w.write(b"Callsign :\r")
        self.login_call = await self._line(r)
        w.write(b"Password :\r")
        assert await self._line(r) == "CMSTelnet"
        w.write(b"[WL2K-5.0-B2FWIHJM$]\r")
        if self.password:
            w.write(f";PQ: {CHALLENGE}\r".encode())
        w.write(b"CMS via FAKE >\r")
        # the client's handshake
        while True:
            line = await self._line(r)
            if line.startswith("["):
                self.client_sid = line
            if line.startswith(";PR:") and line[5:].strip() != RESPONSE:
                w.write(b"*** Secure login failed - account password does not match. - Disconnecting\r")
                await w.drain()
                return
            if line.startswith("; WL2K DE"):
                break
        client_done = False
        while True:
            # the client's turn
            props = []
            plines = []
            while True:
                line = await self._line(r)
                if line.startswith("FC"):
                    plines.append(line)
                    props.append(line.split())
                elif line == "FF":
                    client_done = True
                    break
                elif line == "FQ":
                    return
                elif line.startswith("F>"):
                    assert int(line[3:], 16) == checksum(plines), "checksum"
                    w.write(("FS " + "+" * len(props) + "\r").encode())
                    await w.drain()
                    for p in props:
                        self.received.append(Message.from_bytes(lzhuf.decompress(await self._block(r, int(p[4])))))
                    break
            # our turn
            batch, self.waiting = self.waiting[:5], self.waiting[5:]
            if not batch:
                w.write(b"FQ\r" if client_done else b"FF\r")
                await w.drain()
                if client_done:
                    return
                continue
            out = []
            for m in batch:
                raw = m.to_bytes()
                out.append((m, raw, lzhuf.compress(raw)))
            lines = [f"FC EM {m.mid} {len(raw)} {len(z)} 0" for m, raw, z in out]
            w.write("".join(x + "\r" for x in lines).encode() + f"F> {checksum(lines):02X}\r".encode())
            await w.drain()
            answer = await self._line(r)
            assert answer.startswith("FS ")
            for (m, raw, z), a in zip(out, answer[3:]):
                if a != "+":
                    continue
                title = m.subject.encode()
                head = title + b"\x000\x00"
                data = bytearray([1, len(head)]) + head
                for k in range(0, len(z), 250):
                    chunk = z[k:k + 250]
                    data += bytes([2, len(chunk) % 256]) + chunk
                data += bytes([4, (-sum(z)) & 0xFF])
                w.write(bytes(data))
            await w.drain()
            client_done = False

    async def _block(self, r, csize):
        assert (await r.readexactly(1))[0] == 1
        n = (await r.readexactly(1))[0]
        await r.readexactly(n)
        data = bytearray()
        total = 0
        while True:
            c = (await r.readexactly(1))[0]
            if c == 2:
                n = (await r.readexactly(1))[0] or 256
                chunk = await r.readexactly(n)
                data += chunk
                total += sum(chunk)
            else:
                assert c == 4
                total += (await r.readexactly(1))[0]
                assert total & 0xFF == 0, "block checksum"
                assert len(data) == csize
                return bytes(data)
