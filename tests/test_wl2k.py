import asyncio
import datetime as dt
import tempfile
import unittest

from aprs_kiss_core.wl2k import lzhuf
from aprs_kiss_core.wl2k.mailbox import INBOX, OUTBOX, SENT, Mailbox
from aprs_kiss_core.wl2k.message import Attachment, Message, address, decode_word, encode_word, parse_date
from aprs_kiss_core.wl2k.session import B2FError, LoginFailed, Session, secure_login_response
from aprs_kiss_core.wl2k.telnet import connect_cms, login

from .fake_cms import PASSWORD, FakeCMS

GETTYSBURG = (b"Four score and seven years ago our fathers brought forth on this continent, a new nation, "
              b"conceived in Liberty, and dedicated to the proposition that all men are created equal.\r\n") * 3


class LzhufTest(unittest.TestCase):
    def test_vectors(self):
        # from Pat's (wl2k-go) lzhuf tests: our output has to match bit for bit
        for plain, packed in [(b"\n", "0e8f01000000cb00"), (b"foo", "b64703000000f97ef100"),
                              (b"bar", "c7ef03000000f77b7fc0")]:
            self.assertEqual(lzhuf.compress(plain).hex(), packed)
            self.assertEqual(lzhuf.decompress(bytes.fromhex(packed)), plain)

    def test_round_trip(self):
        for data in [b"", b"a", GETTYSBURG, bytes(range(256)) * 30, b" " * 5000, "Žluťoučký kůň".encode() * 100]:
            packed = lzhuf.compress(data)
            self.assertEqual(lzhuf.decompress(packed), data)
        self.assertLess(len(lzhuf.compress(GETTYSBURG)), len(GETTYSBURG) // 2)

    def test_damage_is_noticed(self):
        packed = bytearray(lzhuf.compress(GETTYSBURG))
        packed[20] ^= 0x10
        with self.assertRaises(lzhuf.ChecksumError):
            lzhuf.decompress(bytes(packed))


class MessageTest(unittest.TestCase):
    def test_secure_login(self):
        # Pat's test vectors
        self.assertEqual(secure_login_response("23753528", "FOOBAR"), "72768415")
        self.assertEqual(secure_login_response("23753528", "FooBar"), "95074758")

    def test_addresses(self):
        self.assertEqual(address("ok1abc"), "OK1ABC")
        self.assertEqual(address("ok1abc@winlink.org"), "OK1ABC")
        self.assertEqual(address("jan@example.com"), "SMTP:jan@example.com")

    def test_round_trip(self):
        m = Message.new("ok1sim", ["ok1abc", "jan@example.com"], "Pozdrav z Plzně", "Ahoj,\nžluťoučký kůň.",
                        files=[Attachment("mapa.png", bytes(range(200)))])
        self.assertIsNone(m.validate())
        raw = m.to_bytes()
        self.assertTrue(raw.startswith(b"Mid: " + m.mid.encode() + b"\r\n"))
        self.assertIn(b"From: OK1SIM\r\n", raw)
        self.assertIn(b"Content-Type: text/plain; charset=UTF-8", raw)  # Czech does not fit Latin-1
        back = Message.from_bytes(raw)
        self.assertEqual((back.mid, back.sender, back.to), (m.mid, "OK1SIM", ["OK1ABC", "SMTP:jan@example.com"]))
        self.assertEqual(back.subject, "Pozdrav z Plzně")
        self.assertEqual(back.body, "Ahoj,\nžluťoučký kůň.\n")
        self.assertEqual([(f.name, f.data) for f in back.files], [("mapa.png", bytes(range(200)))])

    def test_latin1_and_words(self):
        m = Message.new("ok1sim", ["la5nta"], "Hei", "Prøver")
        self.assertIn(b"charset=ISO-8859-1", m.to_bytes())
        self.assertEqual(Message.from_bytes(m.to_bytes()).body, "Prøver\n")
        self.assertEqual(decode_word(encode_word("Café – ok")), "Café – ok")
        self.assertEqual(decode_word("=?utf-8?B?xb5sdcWlb3XEjWvDvQ==?="), "žluťoučký")

    def test_validate(self):
        self.assertEqual(Message.new("ok1sim", [], "x", "y").validate(), "no recipient")
        self.assertEqual(Message.new("ok1sim", ["ok1abc"], " ", "y").validate(), "empty subject")

    def test_parse_date_always_aware_utc(self):
        with tempfile.TemporaryDirectory() as tmp:
            box = Mailbox(tmp, "ok1sim")
            m1 = _msg("Standard")
            m2 = Message.from_bytes(
                b"Mid: RFC5322MID01\r\nDate: Sat, 28 Nov 2026 10:15:00 -0000\r\n"
                b"From: OK1ABC\r\nTo: OK1SIM\r\nSubject: RFC5322\r\nBody: 2\r\n\r\nhi\r\n"
            )
            m3 = Message.from_bytes(
                b"Mid: NAIVEDATE001\r\nDate: Sat, 28 Nov 2026 10:15:00\r\n"
                b"From: OK1ABC\r\nTo: OK1SIM\r\nSubject: Naive\r\nBody: 2\r\n\r\nhi\r\n"
            )
            self.assertIsNotNone(m2.date.tzinfo)
            self.assertIsNotNone(m3.date.tzinfo)
            self.assertIsNone(parse_date("not a date"))
            for m in (m1, m2, m3):
                box.add(INBOX, m)
            self.assertEqual(len(box.messages(INBOX)), 3)

    def test_from_bytes_negative_body_and_lf_attachments(self):
        with self.assertRaises(ValueError):
            Message.from_bytes(b"Mid: BADBODY1\r\nFrom: OK1ABC\r\nTo: OK1SIM\r\nSubject: Bad\r\nBody: -5\r\n\r\nhi\r\n")
        lf_msg = (
            b"Mid: LFATTACH01\nDate: 2026/11/28 10:00\nFrom: OK1ABC\nTo: OK1SIM\n"
            b"Subject: LF\nBody: 7\nFile: 3 a.bin\nFile: 3 b.bin\n\n"
            b"a\r\n\r\nb\nABC\nXYZ\n"
        )
        parsed = Message.from_bytes(lf_msg)
        self.assertEqual(parsed.body, "a\n\nb\n")
        self.assertEqual([(f.name, f.data) for f in parsed.files], [("a.bin", b"ABC"), ("b.bin", b"XYZ")])

        crlf_msg = Message.new("ok1abc", ["ok1sim"], "CRLF", "hi", files=[Attachment("lead.bin", b"\nABC")])
        crlf_parsed = Message.from_bytes(crlf_msg.to_bytes())
        self.assertEqual(crlf_parsed.files[0].data, b"\nABC")


def _msg(subject, to="OK1SIM", sender="OK1ABC", body="Hello"):
    m = Message.new(sender, [to], subject, body)
    m.date = dt.datetime(2026, 11, 28, 10, 0, tzinfo=dt.timezone.utc)
    return m


class SessionTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    async def _run(self, cms, outbox, password=PASSWORD):
        await cms.start()
        try:
            got, sent, status = [], [], []
            session = Session("ok1sim", password, locator="JO60LJ", version="1.11.0")
            stats = await connect_cms(session, outbox, host="127.0.0.1", port=cms.port,
                                      on_received=got.append, on_sent=lambda mid, rej: sent.append((mid, rej)),
                                      on_status=status.append)
            return session, stats, got, sent, status
        finally:
            await cms.stop()

    async def test_send_and_receive(self):
        waiting = [_msg(f"Message {i}", body=f"Text {i}\n" * (i + 1)) for i in range(7)]  # more than 5 per turn
        cms = FakeCMS(waiting)
        out = [_msg("Ahoj", to="OK1ABC", sender="OK1SIM", body="Žluťoučký kůň"), _msg("Second", to="jan@example.com", sender="OK1SIM")]
        session, stats, got, sent, status = await self._run(cms, out)
        self.assertEqual(cms.login_call, "OK1SIM")
        self.assertEqual(cms.client_sid, "[APRSPacket-1.11.0-B2FHM$]")
        self.assertIn(";PR: 72768415", cms.lines)
        self.assertIn("; WL2K DE OK1SIM (JO60LJ)", cms.lines)
        self.assertEqual(sorted(m.subject for m in cms.received), ["Ahoj", "Second"])
        self.assertEqual(next(m for m in cms.received if m.subject == "Ahoj").body, "Žluťoučký kůň\n")
        self.assertEqual(sorted((m.subject, m.body) for m in got),
                         sorted((m.subject, m.body.replace("\r\n", "\n")) for m in waiting))
        self.assertEqual(sorted(mid for mid, _ in sent), sorted(m.mid for m in out))
        self.assertEqual(len(stats.received), 7)
        self.assertEqual(stats.remote_sid, "B2FWIHJM$")
        self.assertEqual(status[-1], "done")

    async def test_nothing_to_do(self):
        session, stats, got, sent, _ = await self._run(FakeCMS(), [])
        self.assertEqual((got, sent), ([], []))
        self.assertEqual([l for l in session.log if l[2:4] in ("FF", "FQ")], ["> FF", "< FQ"])

    async def test_wrong_password(self):
        with self.assertRaises(LoginFailed):
            await self._run(FakeCMS([_msg("x")]), [], password="nope")

    async def test_no_password(self):
        with self.assertRaises(LoginFailed):
            await self._run(FakeCMS(), [], password="")
        # a callsign without a password is not asked
        _, _, got, _, _ = await self._run(FakeCMS([_msg("x")], password=None), [], password="")
        self.assertEqual(len(got), 1)

    async def test_mailbox(self):
        box = Mailbox(self.tmp.name, "ok1sim")
        m = _msg("Out", to="OK1ABC", sender="OK1SIM")
        box.add(OUTBOX, m)
        cms = FakeCMS([_msg("In")])
        await cms.start()
        try:
            session = Session("ok1sim", PASSWORD)
            await connect_cms(session, box.messages(OUTBOX), host="127.0.0.1", port=cms.port,
                              on_received=lambda msg: box.add(INBOX, msg),
                              on_sent=lambda mid, rej: box.move(mid, OUTBOX, SENT), have=box.has)
        finally:
            await cms.stop()
        self.assertEqual(box.messages(OUTBOX), [])
        self.assertEqual([x.subject for x in box.messages(SENT)], ["Out"])
        inbox = box.messages(INBOX)
        self.assertEqual([x.subject for x in inbox], ["In"])
        self.assertEqual(box.unread(), 1)
        box.mark_read(inbox[0].mid)
        self.assertEqual(Mailbox(self.tmp.name, "OK1SIM").unread(), 0)  # remembered
        self.assertTrue(box.has(inbox[0].mid))

    async def test_defer_fs_equals_does_not_loop(self):
        seen_proposals = 0

        async def handle(r, w):
            nonlocal seen_proposals
            try:
                w.write(b"Callsign :\r")
                await r.readuntil(b"\r")
                w.write(b"Password :\r")
                await r.readuntil(b"\r")
                w.write(b"[WL2K-5.0-B2FWIHJM$]\rCMS via FAKE >\r")
                while True:
                    line = (await r.readuntil(b"\r")).strip().decode("latin-1")
                    if line.startswith("; WL2K DE"):
                        break
                while True:
                    line = (await r.readuntil(b"\r")).strip().decode("latin-1")
                    if line.startswith("FC"):
                        seen_proposals += 1
                    elif line.startswith("F>"):
                        w.write(b"FS =\rFF\r")
                        await w.drain()
                    elif line == "FF":
                        w.write(b"FQ\r")
                        await w.drain()
                        return
                    elif line == "FQ":
                        return
            finally:
                w.close()

        srv = await asyncio.start_server(handle, "127.0.0.1", 0)
        self.addAsyncCleanup(srv.close)
        port = srv.sockets[0].getsockname()[1]
        sent = []
        session = Session("ok1sim", PASSWORD)
        stats = await asyncio.wait_for(
            connect_cms(session, [_msg("Deferred")], host="127.0.0.1", port=port,
                        on_sent=lambda mid, rej: sent.append((mid, rej))),
            timeout=5.0,
        )
        self.assertEqual(seen_proposals, 1)
        self.assertEqual(stats.sent, [])
        self.assertEqual(sent, [])

    async def test_pq_without_space_and_telnet_prompts_without_cr(self):
        async def handle(r, w):
            try:
                w.write(b"Welcome 12:00\r\nCallsign : ")
                await r.readuntil(b"\r")
                w.write(b"Password : ")
                await r.readuntil(b"\r")
                w.write(b"[WL2K-5.0-B2FWIHJM$]\r;PQ:23753528\rCMS via FAKE >\r")
                lines = []
                while True:
                    line = (await r.readuntil(b"\r")).strip().decode("latin-1")
                    lines.append(line)
                    if line.startswith("; WL2K DE"):
                        break
                assert ";PR: 72768415" in lines, lines
                await r.readuntil(b"\r")  # FF
                w.write(b"FQ\r")
                await w.drain()
            finally:
                w.close()

        srv = await asyncio.start_server(handle, "127.0.0.1", 0)
        self.addAsyncCleanup(srv.close)
        port = srv.sockets[0].getsockname()[1]
        session = Session("ok1sim", PASSWORD)
        stats = await asyncio.wait_for(connect_cms(session, [], host="127.0.0.1", port=port), timeout=5.0)
        self.assertEqual(stats.remote_sid, "B2FWIHJM$")

        # Direct telnet login() check without CR
        async def no_cr_hang(r, w):
            w.write(b"Callsign : ")
            await w.drain()

        srv2 = await asyncio.start_server(no_cr_hang, "127.0.0.1", 0)
        self.addAsyncCleanup(srv2.close)
        with self.assertRaises(B2FError):
            await login("127.0.0.1", srv2.sockets[0].getsockname()[1], "ok1sim", timeout=0.2)

    async def test_bad_inbound_proposal_numbers_raise_b2ferror(self):
        for bad_lines in (
            b"FC EM ABC123456789 nope 10 0\rF> 00\r",
            b"FC EM ABC123456789 -1 10 0\rF> 00\r",
            b"FC EM ABC123456789 10 10 0\rF> ZZ\r",
        ):
            async def handle(r, w, payload=bad_lines):
                try:
                    w.write(b"Callsign :\r")
                    await r.readuntil(b"\r")
                    w.write(b"Password :\r")
                    await r.readuntil(b"\r")
                    w.write(b"[WL2K-5.0-B2FWIHJM$]\rCMS via FAKE >\r")
                    while not (await r.readuntil(b"\r")).strip().startswith(b"; WL2K DE"):
                        pass
                    await r.readuntil(b"\r")  # FF
                    w.write(payload)
                    await w.drain()
                finally:
                    w.close()

            srv = await asyncio.start_server(handle, "127.0.0.1", 0)
            try:
                port = srv.sockets[0].getsockname()[1]
                with self.assertRaises(B2FError):
                    await connect_cms(Session("ok1sim", PASSWORD), [], host="127.0.0.1", port=port)
            finally:
                srv.close()
                await srv.wait_closed()

    def test_mailbox_read_normalization_delete_and_corrupt_json(self):
        box = Mailbox(self.tmp.name, "ok1sim")
        msg = _msg("Special MID")
        msg.mid = "12345_OK1ABC"
        box.add(INBOX, msg)
        self.assertEqual(box.unread(), 1)
        box.mark_read(msg.mid)
        self.assertTrue(box.is_read(msg.mid))
        self.assertEqual(box.unread(), 0)
        self.assertEqual(Mailbox(self.tmp.name, "ok1sim").unread(), 0)

        box.delete(INBOX, msg.mid)
        reloaded = Mailbox(self.tmp.name, "ok1sim")
        self.assertFalse(reloaded.is_read(msg.mid))

        (reloaded.dir / "read.json").write_text("123", encoding="utf-8")
        self.assertEqual(Mailbox(self.tmp.name, "ok1sim").unread(), 0)


class EngineTest(unittest.IsolatedAsyncioTestCase):
    async def test_engine_exchange(self):
        from aprs_kiss_core.config import Config
        from aprs_kiss_core.engine import Engine

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        conf = Config(callsign="OK1SIM-7", winlink_password=PASSWORD, latitude=49.7475, longitude=13.3776).validate()
        engine = Engine(conf, __import__("pathlib").Path(tmp.name))
        events = []
        engine.add_listener(lambda kind, data: events.append(data) if kind == "winlink" else None)
        cms = await FakeCMS([_msg("Welcome")]).start()
        self.addAsyncCleanup(cms.stop)
        engine.winlink_server = ("127.0.0.1", cms.port)
        self.assertEqual(engine.winlink_call(), "OK1SIM")  # the account has no SSID
        with self.assertRaises(ValueError):
            engine.winlink_compose([], "x", "y")
        engine.winlink_compose(["ok1abc"], "Hi", "Text")
        stats = await engine.winlink_exchange()
        self.assertEqual((len(stats.received), len(stats.sent)), (1, 1))
        box = engine.winlink_mailbox()
        self.assertEqual([m.subject for m in box.messages(INBOX)], ["Welcome"])
        self.assertEqual([m.subject for m in box.messages(SENT)], ["Hi"])
        self.assertEqual(box.messages(OUTBOX), [])
        self.assertIn("; WL2K DE OK1SIM (JN69QR)", cms.lines)
        self.assertEqual([e["state"] for e in events if e["state"] in ("connecting", "done")], ["connecting", "done"])
        self.assertFalse(engine.winlink_busy)


if __name__ == "__main__":
    unittest.main()
