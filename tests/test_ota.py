"""APRS On The Air: reading the OTA bot's answers, its rate limits, and the engine's host and chase flow."""

import asyncio
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from aprs_kiss_core import ota  # noqa: E402
from aprs_kiss_core.config import Config  # noqa: E402
from aprs_kiss_core.engine import Engine  # noqa: E402


class ParseTest(unittest.TestCase):
    def test_commands(self):
        self.assertEqual(ota.command_of("host hill op"), "HOST")
        self.assertEqual(ota.command_of("QRV"), "HOST")
        self.assertEqual(ota.command_of("@OK1ABC-7 hello"), "CHASE")
        self.assertEqual(ota.command_of("@N0CALL-7 qsl 73"), "QSL")
        self.assertEqual(ota.command_of("CQ!"), "CQ")
        self.assertEqual(ota.command_of("QRT? "), "TIME")
        self.assertTrue(ota.is_bot("ota"))
        self.assertFalse(ota.is_bot("OTA-1"))

    def test_cq(self):
        page = ota.parse_cq("CQ! 1/2 5 OK1ABC-7 JO70fc 12 OK2XYZ-9 _ 45", 100.0)
        self.assertEqual((page.number, page.pages, page.total), (1, 2, 5))
        self.assertEqual([(o.station, o.grid, o.minutes) for o in page.items],
                         [("OK1ABC-7", "JO70fc", 12), ("OK2XYZ-9", None, 45)])
        self.assertEqual(ota.parse_cq("CQ! 1/1 0", 0).items, [])
        self.assertIsNone(ota.parse_cq("OK1ABC-7 OK2XYZ-9", 0))
        self.assertEqual(page.items[0].minutes_left(100.0 + 5 * 60), 7)

    def test_info_and_chasers(self):
        self.assertEqual(ota.parse_info("INFO! OK1ABC-7 DESC hill op, HT", 0), ("OK1ABC-7", "desc", "hill op, HT"))
        _s, kind, op = ota.parse_info("INFO! OK1ABC-7 JO70fc 22 5 3 5 50.0542 14.5250", 0)
        self.assertEqual((kind, op.minutes, op.qsos, op.chasing, op.points, op.lat), ("op", 22, 5, 3, 5, 50.0542))
        self.assertEqual(ota.parse_info("INFO! OK1DEF NIL", 0), ("OK1DEF", "nil", None))
        self.assertEqual(ota.parse_chasers("CHASERS! 1/1 2 OK2XYZ-9 N0CALL-7").items, ["OK2XYZ-9", "N0CALL-7"])
        self.assertEqual(ota.parse_de("DE OK2XYZ-9 JN89ab hello from Brno"), ("OK2XYZ-9", "JN89ab", "hello from Brno", False))
        self.assertEqual(ota.parse_de("DE  OK2XYZ-9  JN89ab  hello"), ("OK2XYZ-9", "JN89ab", "hello", False))
        self.assertEqual(ota.parse_de("DE OK1ABC-7 QSL thx 73"), ("OK1ABC-7", None, "thx 73", True))

    def test_grid(self):
        lat, lon = ota.grid_to_latlon("JO70")
        self.assertAlmostEqual(lat, 50.5)
        self.assertAlmostEqual(lon, 15.0)
        self.assertIsNone(ota.grid_to_latlon("_"))

    def test_limiter(self):
        lim = ota.Limiter()
        self.assertEqual(lim.wait("CQ", 0), 0)
        lim.note("CQ", 0)
        self.assertAlmostEqual(lim.wait("CQ", 60), 120)  # one per 3 minutes
        lim.note("CQ", 180)
        lim.note("CQ", 360)
        self.assertAlmostEqual(lim.wait("CQ", 540), 360)  # three per 15 minutes
        self.assertEqual(lim.wait("QSL", 0), 0)  # no limit


class EngineOtaTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.engine = Engine(Config(callsign="OK1SIM-7", latitude=49.7, longitude=13.1).validate(),
                             pathlib.Path(self.tmp.name))
        self.sent, self.positions = [], []

        async def send_message(to, text, want_ack=True, via="both"):
            self.sent.append((to, text, via))
            return type("Msg", (), {"text": text, "msg_id": str(len(self.sent)), "as_dict": lambda self: {}})()

        async def own_position(lat, lon, comment=None, to_is=None, rf=True):
            self.positions.append((rf, to_is))

        self.engine.station.send_message = send_message
        self.engine._send_own_position = own_position
        self.engine.station.tx_enabled = True

    async def asyncTearDown(self):
        self.tmp.cleanup()

    def bot(self, text, via="radio"):
        self.engine._on_message({"from": "OTA", "text": text, "received_at": 1000.0, "via": via})

    async def test_host_flow(self):
        await self.engine.send_ota("HOST hill op", via="internet")
        self.assertEqual(self.sent[-1], ("OTA", "HOST hill op", "radio"))  # a host is on RF
        self.bot("Send a position report within 5 mins to go on the air")
        await asyncio.sleep(0)
        self.assertEqual(self.positions, [(True, False)])  # our beacon, by radio only
        self.bot("OK1SIM-7 is on the air from JN79fq. aprsota.org/OK1SIM")
        self.assertTrue(self.engine.ota_state.hosting)
        self.bot("DE OK2XYZ-9 JN89ab hello from Brno")
        self.assertEqual(self.engine.ota_state.chasers, ["OK2XYZ-9"])
        await self.engine.send_ota("QSL OK2XYZ 73")
        self.assertEqual(self.sent[-1][2], "radio")
        self.assertEqual(self.engine.ota_state.chasers, [])
        self.bot("Op complete: 1 QSO, 2 pts. aprsota.org/OK1SIM")
        self.assertFalse(self.engine.ota_state.hosting)
        self.assertEqual(list(self.engine.messages), [])  # the inbox stays for real conversations

    async def test_host_needs_transmit(self):
        self.engine.station.tx_enabled = False
        with self.assertRaises(Exception):
            await self.engine.send_ota("HOST")
        self.assertEqual(self.sent, [])

    async def test_chase_and_ops(self):
        await self.engine.send_ota("CQ!", via="internet")
        with self.assertRaises(ValueError):  # the bot would not answer another CQ for 3 minutes
            await self.engine.send_ota("CQ")
        self.bot("CQ! 1/1 2 OK1ABC-7 JO70fc 12 OK2XYZ-9 JN89ab 45")
        self.bot("CQ! 1/1 2 OK1ABC-7 JO70fc 12 OK2XYZ-9 JN89ab 45", via="internet")  # twice: kept once
        self.assertEqual(sorted(self.engine.ota_ops), ["OK1ABC-7", "OK2XYZ-9"])
        self.assertEqual(len(self.engine.ota), 2)
        await self.engine.send_ota("CHASE OK1ABC-7 hello", via="internet")
        self.bot("Send a position report within 5 mins to chase OK1ABC-7")
        await asyncio.sleep(0)
        self.assertEqual(self.positions, [(False, True)])  # the way the CHASE went
        self.bot("Now chasing OK1ABC-7 JO70fc. aprsota.org/OK1ABC/ops/3")
        self.assertEqual(self.engine.ota_state.chasing, "OK1ABC-7")
        self.bot("DE OK1ABC-7 QSL thx 73")
        self.assertEqual(self.engine.ota_state.chasing, "")
        now = 1000.0  # the message's time
        self.assertTrue(self.engine.ota_state.has_worked("OK1ABC-9", now + 60))  # any SSID of that host
        self.assertFalse(self.engine.ota_state.has_worked("OK2XYZ-9", now))
        self.assertFalse(self.engine.ota_state.has_worked("OK1ABC-7", now + 3 * 3600))  # its op is long over
        self.assertTrue(ota.State.from_dict(self.engine.ota_state.as_dict(), now + 600).has_worked("OK1ABC-7", now + 600))
        self.assertEqual(ota.State.from_dict(self.engine.ota_state.as_dict(), now + 3 * 3600).worked, {})
        self.bot("INFO! OK2XYZ NIL")
        self.assertEqual(list(self.engine.ota_ops), ["OK1ABC-7"])

    async def test_chase_beacon_without_a_tnc(self):
        """The CHASE went both ways, the TNC is not connected: the position still goes by the internet."""
        async def own_position(lat, lon, comment=None, to_is=None, rf=True):
            self.positions.append((rf, to_is))
            if rf:
                raise ConnectionError("KISS TNC is not connected")

        self.engine._send_own_position = own_position
        await self.engine.send_ota("CHASE OK1ABC-7", via="both")
        self.bot("Send a position report within 5 mins to chase OK1ABC-7")
        for _ in range(3):
            await asyncio.sleep(0)
        self.assertEqual(self.positions, [(False, True), (True, False)])
        self.assertEqual(self.engine.ota[-1]["note"], "ota_beacon_sent")

    async def test_log(self):
        self.engine.config.latitude, self.engine.config.longitude = 49.7, 13.1
        self.bot("CQ! 1/1 1 OK1ABC-7 JO70fc 12")
        self.bot("DE OK1ABC-7 QSL thx 73")
        self.bot("You earned First APRS-IS QSO! aprsota.org/OK1SIM")
        await self.engine.send_ota("HOST hill")
        self.bot("OK1SIM-7 is on the air from JN79fq. aprsota.org/OK1SIM")
        self.bot("DE OK2XYZ-9 JN89ab hello from Brno")
        await self.engine.send_ota("QSL OK2XYZ-9 73")
        log = self.engine.ota_log
        self.assertEqual([(q["role"], q["station"], q["grid"], q["text"]) for q in log],
                         [("chase", "OK1ABC-7", "JO70fc", "thx 73"), ("host", "OK2XYZ-9", "JN89ab", "73")])
        self.assertTrue(all(q["km"] and q["km"] > 50 for q in log))
        self.assertEqual([a["name"] for a in self.engine.ota_awards], ["First APRS-IS QSO"])
        st = ota.stats(log, 2000.0, 0.0)
        self.assertEqual((st["total"], st["chased"], st["hosted"], st["stations"], st["today"]), (2, 1, 1, 2, 2))
        self.assertEqual(st["far"]["station"], "OK2XYZ-9")
        # kept: saved and loaded again
        again = Engine(Config(callsign="OK1SIM-7").validate(), pathlib.Path(self.tmp.name))
        state = self.engine._state()
        self.assertEqual(len(state["ota_log"]), 2)
        # an old feed without a log: its QSOs come in
        log2, awards2 = ota.log_from_feed(list(self.engine.ota))
        self.assertEqual([(q["role"], q["station"], q["grid"]) for q in log2],
                         [("chase", "OK1ABC-7", "JO70fc"), ("host", "OK2XYZ-9", "JN89ab")])
        self.assertEqual(len(awards2), 1)
        del again

    async def test_at_qsl_logs_chaser_and_clears_waiting(self):
        self.engine.config.latitude, self.engine.config.longitude = 49.7, 13.1
        await self.engine.send_ota("HOST hill")
        self.bot("OK1SIM-7 is on the air from JN79fq. aprsota.org/OK1SIM")
        self.bot("DE OK2XYZ-9 JN89ab hello from Brno")
        self.assertEqual(self.engine.ota_state.chasers, ["OK2XYZ-9"])
        await self.engine.send_ota("@OK2XYZ-9 QSL 73")
        self.assertEqual(self.engine.ota_state.chasers, [])
        self.assertEqual(self.engine.ota_log[-1]["station"], "OK2XYZ-9")
        self.assertEqual(self.engine.ota_log[-1]["text"], "73")
        log2, _ = ota.log_from_feed(list(self.engine.ota))
        self.assertEqual(log2[-1]["station"], "OK2XYZ-9")
        self.assertEqual(log2[-1]["text"], "73")

    async def test_unread(self):
        """The bot's answers that came while away count as unread until APRS OTA is open; its lists do not."""
        self.bot("OK1SIM-7 is on the air from JN79fq. aprsota.org/OK1SIM")
        self.bot("CQ! 1/1 1 OK1ABC-7 JO70fc 12")  # a list of ops: the screen shows it anyway
        self.bot("DE OK2XYZ-9 JN89ab hello from Brno")
        await self.engine.send_ota("QSL OK2XYZ-9 73")  # our own message is not unread
        self.assertEqual(self.engine.ota_unread(), 2)
        self.engine.ota_read()
        self.assertEqual(self.engine.ota_unread(), 0)
        self.engine._on_message({"from": "OTA", "text": "DE OK1DEF-7 JO60aa hi", "received_at": 2000.0})
        self.assertEqual(self.engine.ota_unread(), 1)
        state = self.engine._state()  # kept over a restart
        self.assertEqual(state["ota_seen"], 1000.0)

    async def test_saved(self):
        await self.engine.send_ota("PING hi", via="internet")
        self.bot("OK1SIM-7 is on the air from JN79fq. aprsota.org/OK1SIM")
        state = self.engine._state()
        again = Engine(Config(callsign="OK1SIM-7").validate(), pathlib.Path(self.tmp.name))
        again.ota.extend(state["ota"])
        again.ota_state = ota.State.from_dict(state["ota_state"], 1000.0 + 60)
        self.assertTrue(again.ota_state.hosting)
        self.assertEqual(len(again.ota), 2)


class WorkedPerOpTest(unittest.TestCase):
    """A chaser scores once per op: the QSL counts for the host's op on the air now, not for its next one."""

    T = 1_800_000_000.0

    def op(self, minutes_left: int, heard: float) -> ota.Op:
        return ota.Op("N0CALL-9", minutes=minutes_left, heard=heard)

    def test_qsl_in_this_op(self):
        st = ota.State(worked={"N0CALL": self.T})
        self.assertTrue(st.has_worked("N0CALL-9", self.T + 600, self.op(40, self.T + 600)))

    def test_qsl_hours_ago_is_an_earlier_op(self):
        st = ota.State(worked={"N0CALL": self.T})
        later = self.T + 14 * 3600
        self.assertFalse(st.has_worked("N0CALL-9", later, self.op(7, later)))

    def test_new_op_soon_after_the_last_one(self):
        st = ota.State()
        st.op_heard(self.op(30, self.T))  # ends at T + 30 min
        st.worked["N0CALL"] = self.T + 600  # QSL in that op
        new = self.op(60, self.T + 45 * 60)  # heard after it ended: a fresh op, ends T + 105 min
        st.op_heard(new)
        self.assertFalse(st.has_worked("N0CALL-9", self.T + 46 * 60, new))

    def test_stay_is_the_same_op(self):
        st = ota.State()
        st.op_heard(self.op(30, self.T))
        st.worked["N0CALL"] = self.T + 600
        longer = self.op(50, self.T + 20 * 60)  # STAY: +30 min, still on the air
        st.op_heard(longer)
        self.assertTrue(st.has_worked("N0CALL-9", self.T + 21 * 60, longer))

    def test_kept_over_a_restart(self):
        st = ota.State(worked={"N0CALL": self.T})
        st.op_heard(self.op(30, self.T))
        again = ota.State.from_dict(st.as_dict(), self.T + 60)
        self.assertEqual(again.op_end, st.op_end)


class AdifTest(unittest.TestCase):
    def test_records(self):
        log = [ota.qso(1_800_000_000.0, "chase", "N0CALL-7", "Díky za QSO 73", "QF44oo", here=(49.75, 13.38)),
               ota.qso(1_800_003_600.0, "host", "N0CALL-9", "tnx", "JN69")]
        text = ota.to_adif(log, "OK1SIM-15", "APRS & Packet", "1.0")
        self.assertIn("<EOH>", text)
        self.assertEqual(text.count("<EOR>"), 2)
        self.assertIn("<CALL:6>N0CALL ", text)  # no APRS SSID
        self.assertIn("<STATION_CALLSIGN:6>OK1SIM ", text)
        self.assertIn("<QSO_DATE:8>20270115 ", text)
        self.assertIn("<TIME_ON:6>080000 ", text)  # UTC
        self.assertIn("<MODE:3>PKT ", text)
        self.assertIn("<GRIDSQUARE:6>QF44oo ", text)
        self.assertIn("<MY_GRIDSQUARE:6>JN69qs ", text)
        self.assertIn("<SIG:7>APRSOTA <SIG_INFO:8>N0CALL-7 ", text)
        self.assertIn("<MY_SIG:7>APRSOTA <MY_SIG_INFO:9>OK1SIM-15 ", text)
        self.assertIn("<COMMENT:14>Diky za QSO 73 ", text)  # ASCII only
        text.encode("ascii")
        self.assertNotIn("<BAND:", text)
        self.assertIn("<BAND:2>2m ", ota.to_adif(log, "OK1SIM-15", band="2m"))

    def test_single_record(self):
        q = ota.qso(1_800_000_000.0, "chase", "N0CALL-7", "", "QF44oo", here=(49.75, 13.38))
        record = ota.adif_record(q, "OK1SIM-15", "2m", my_grid=False, extra=(("APP_EQSL_QTH_NICKNAME", "Home"),))
        self.assertNotIn("MY_GRIDSQUARE", record)
        self.assertIn("<BAND:2>2m ", record)
        self.assertTrue(record.endswith("<APP_EQSL_QTH_NICKNAME:4>Home <EOR>\n"))
        self.assertEqual(ota.adif_record({"station": "", "time": 1}, "OK1SIM"), "")


class PlanTest(unittest.TestCase):
    """Planned ops: PLAN <time> [what], UNPLAN <time>, and the plans the bot took, kept until their time."""

    AUG12 = 1786559400.0  # 2026-08-12 18:30 UTC

    def test_plan_time_is_utc_iso(self):
        self.assertEqual(ota.plan_time(self.AUG12), "2026-08-12T18:30Z")
        self.assertEqual(ota.command_of("PLAN 2026-08-12T18:30Z lake op"), "PLAN")
        self.assertEqual(ota.command_of("QRX 2026-08-12T18:30Z"), "PLAN")
        self.assertEqual(ota.command_of("cancel 2026-08-12T18:30Z"), "UNPLAN")

    def test_plan_start_reads_the_clock(self):
        import time as _time

        for typed in ("18:30", "1830", "18.30", "18h30"):
            start = ota.plan_start((2026, 8, 12), typed)
            self.assertEqual(_time.localtime(start)[:5], (2026, 8, 12, 18, 30), typed)
        self.assertEqual(_time.localtime(ota.plan_start((2026, 8, 12), "7"))[3:5], (7, 0))
        for bad in ("", "24:00", "12:60", "noon", "1:2"):
            self.assertIsNone(ota.plan_start((2026, 8, 12), bad), bad)

    def test_plan_problem_keeps_the_bots_rules(self):
        now = self.AUG12 - 86400
        self.assertIsNone(ota.plan_problem(self.AUG12, now, []))
        self.assertEqual(ota.plan_problem(now - 60, now, []), "past")
        self.assertEqual(ota.plan_problem(now + 7 * 86400 + 60, now, []), "far")
        self.assertIsNone(ota.plan_problem(now + 7 * 86400, now, []))
        self.assertEqual(ota.plan_problem(self.AUG12, now, [self.AUG12 + 3600]), "close")
        self.assertIsNone(ota.plan_problem(self.AUG12, now, [self.AUG12 + 2 * 3600]))
        three = [self.AUG12 + h * 3600 for h in (3, 6, 9)]
        self.assertEqual(ota.plan_problem(self.AUG12, now, three), "many")
        # a plan whose time went by does not count
        self.assertIsNone(ota.plan_problem(self.AUG12, now, [now - 60, *three[:2]]))

    def test_bot_answers_add_and_take_back_plans(self):
        st = ota.State()
        now = self.AUG12 - 86400
        self.assertEqual(ota.follow(st, "Op planned for 12 Aug 2026 18:30Z. aprsota.org/plans", now, "OK1ABC-7"),
                         "plan")
        self.assertEqual(ota.follow(st, "Op planned for 13 Aug 2026 09:00Z. aprsota.org/plans", now, "OK1ABC-7"),
                         "plan")
        self.assertEqual(st.plans, [self.AUG12, self.AUG12 + 14.5 * 3600])
        ota.follow(st, "Op planned for 12 Aug 2026 18:30Z. aprsota.org/plans", now, "OK1ABC-7")  # again: once
        self.assertEqual(len(st.plans), 2)
        self.assertEqual(ota.follow(st, "Plan for 12 Aug 2026 18:30Z canceled.", now, "OK1ABC-7"), "plan")
        self.assertEqual(st.plans, [self.AUG12 + 14.5 * 3600])
        self.assertIsNone(ota.follow(st, "Plan for what?", now, "OK1ABC-7"))

    def test_plans_saved_and_dropped_when_past(self):
        st = ota.State(plans=[self.AUG12, self.AUG12 + 86400])
        again = ota.State.from_dict(st.as_dict(), self.AUG12 + 60)
        self.assertEqual(again.plans, [self.AUG12 + 86400])
        self.assertTrue(st.drop_past_plans(self.AUG12 + 60))
        self.assertEqual(st.plans, [self.AUG12 + 86400])
        self.assertFalse(st.drop_past_plans(self.AUG12 + 60))
        self.assertEqual(ota.State.from_dict({"plans": ["x", None, 5]}, 10).plans, [])


if __name__ == "__main__":
    unittest.main()


class WatchConfigTest(unittest.TestCase):
    def test_watch_until_stays_a_number(self):
        """1.16.4 crashed at start: a saved ota_watch_until came back as the text "0.0"."""
        from aprs_kiss_core.config import Config

        for saved in (0.0, "0.0", 1796000000.5, "1796000000.5", None, "", "x"):
            conf = Config.from_dict({"ota_watch_until": saved})
            self.assertIsInstance(conf.ota_watch_until, float, saved)
        conf = Config.from_dict(Config(ota_watch_until=12.5).to_dict())
        self.assertEqual(conf.ota_watch_until, 12.5)
