"""The GPX routes, the moving objects and the settings: no GUI, no network (python -m unittest discover -s tests)."""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))

from gpx_mover import api, geo, sim, store  # noqa: E402

SAMPLE = (HERE.parent / "samples" / "sample.gpx").read_bytes()


class GpxTest(unittest.TestCase):
    def setUp(self) -> None:
        self.routes = {r.name: r for r in geo.parse_gpx(SAMPLE, "sample.gpx")}

    def test_tracks_and_routes(self) -> None:
        self.assertEqual(list(self.routes), ["Out and back 10K", "North loop", "Bike route"])
        out = self.routes["Out and back 10K"]
        self.assertEqual(out.key, "sample.gpx#1")
        self.assertAlmostEqual(out.length_m, 2 * 3608 + 111, delta=60)

    def test_waypoints_along_the_way(self) -> None:
        out = self.routes["Out and back 10K"]
        names = [w.name for w in out.waypoints]
        self.assertEqual(names, ["Start", "Aid 1", "Turn"])
        self.assertEqual([w.label for w in out.waypoints], ["1. Start", "2. Aid 1", "3. Turn"])
        aid = out.waypoints[1]
        self.assertEqual(len(aid.at_m), 2)  # passed on the way out and on the way back
        self.assertAlmostEqual(aid.at_m[0], 1804, delta=30)
        self.assertGreater(aid.at_m[1], out.length_m / 2)
        self.assertEqual(aid.nearest_ahead(0), aid.at_m[0])
        self.assertEqual(aid.nearest_ahead(3000), aid.at_m[1])
        self.assertEqual(aid.nearest_ahead(out.length_m), aid.at_m[1])

    def test_route_points_are_waypoints(self) -> None:
        bike = self.routes["Bike route"]
        self.assertEqual([w.name for w in bike.waypoints][:3], ["Depot", "Start", "Bridge"])
        self.assertIn("Finish", [w.name for w in bike.waypoints])
        loop = self.routes["North loop"]
        self.assertIn("North CP", [w.name for w in loop.waypoints])
        self.assertNotIn("North CP", [w.name for w in self.routes["Out and back 10K"].waypoints])

    def test_point_at(self) -> None:
        out = self.routes["Out and back 10K"]
        lat, lon, course = out.point_at(0)
        self.assertEqual((lat, lon), (35.9606, -83.9207))
        self.assertAlmostEqual(course, 90, delta=1)
        lat, lon, _ = out.point_at(out.length_m + 100)
        self.assertEqual((lat, lon), (35.9616, -83.9207))
        lat, lon, _ = out.point_at(out.waypoints[1].at_m[0])
        self.assertAlmostEqual(lon, -83.9007, places=3)
        self.assertEqual(out.line_until(0), [])
        self.assertEqual(len(out.line_until(1000)), 3)

    def test_bad_files(self) -> None:
        for data in (b"not xml", b"<kml/>", b'<gpx xmlns="http://www.topografix.com/GPX/1/1"/>',
                     b'<!DOCTYPE gpx [<!ENTITY a "b">]><gpx/>'):
            with self.assertRaises(geo.GpxError):
                geo.parse_gpx(data)

    def test_gpx_1_0_without_namespace_prefix_issues(self) -> None:
        data = b"""<gpx version="1.0" xmlns="http://www.topografix.com/GPX/1/0"><trk><trkseg>
            <trkpt lat="1" lon="2"/><trkpt lat="1" lon="2.01"/></trkseg><trkseg><trkpt lat="1" lon="2.02"/>
            </trkseg></trk></gpx>"""
        (route,) = geo.parse_gpx(data)
        self.assertEqual(len(route.points), 3)
        self.assertEqual(route.name, "Track 1")

    def test_fit_zoom(self) -> None:
        lat, lon, zoom = geo.fit_zoom(self.routes["Out and back 10K"].points)
        self.assertAlmostEqual(lon, -83.9007, places=3)
        self.assertTrue(10 < zoom < 16)


class MoverTest(unittest.TestCase):
    def setUp(self) -> None:
        self.route = geo.parse_gpx(SAMPLE, "sample.gpx")[0]
        self.m = sim.Mover("RUNNER1", self.route, speed_mps=2.0)

    def test_moves_at_its_pace(self) -> None:
        m = self.m
        self.assertEqual(m.at_m(100), 0)
        m.start(1000)
        self.assertEqual(m.at_m(1100), 200)
        m.pause(1100)
        self.assertEqual(m.at_m(5000), 200)
        self.assertEqual(m.moving_s(5000), 100)
        m.start(2000)  # resumes
        self.assertEqual(m.at_m(2050), 300)
        self.assertEqual(m.moving_s(2050), 150)

    def test_finishes(self) -> None:
        m = self.m
        m.start(0)
        end = self.route.length_m / 2
        self.assertFalse(m.tick(end - 1))
        self.assertTrue(m.tick(end + 30))
        self.assertEqual(m.state, sim.FINISHED)
        self.assertEqual(m.at_m(99999), self.route.length_m)
        self.assertAlmostEqual(m.moving_s(99999), end, places=3)
        self.assertEqual(m.remaining_s(99999), 0)

    def test_jump_sets_the_average_speed(self) -> None:
        m = self.m
        aid = self.route.waypoints[1]
        m.start(0)
        m.pause(300)  # 600 m in 5 minutes, then a 5 minute stop
        m.start(600)
        # it really got to Aid 1 (1804 m) after 15 minutes of moving (1800 m expected: the first pass is next)
        self.assertEqual(m.at_m(1200), 1800)
        j = m.jump(aid.nearest_ahead(m.at_m(1200)), 1200, aid.name)
        self.assertTrue(j.speed_changed)
        self.assertAlmostEqual(m.speed_mps, aid.at_m[0] / 900, places=6)
        self.assertEqual(m.at_m(1200), aid.at_m[0])
        self.assertAlmostEqual(m.at_m(1300), aid.at_m[0] + 100 * m.speed_mps, places=6)
        self.assertEqual(m.state, sim.RUNNING)
        # and on the way back past the same aid station: the second pass
        later = m.at_m(1200) + 3000
        self.assertEqual(aid.nearest_ahead(later), aid.at_m[1])

    def test_waypoint_choices_in_the_order_met(self) -> None:
        m = self.m  # 2 m/s: Start 0 & 7311, Aid 1 1800 & 5511, Turn 3600

        def order(now: float, only: int | None = None) -> list[tuple[str, int]]:
            return [(w.name, i) for _d, w, i in m.waypoint_choices(now, only)]

        self.assertEqual(order(0), [("Start", 0), ("Aid 1", 0), ("Turn", 0), ("Aid 1", 1), ("Start", 1)])
        m.start(0)
        # started: not its start again
        self.assertEqual(order(0)[0], ("Aid 1", 0))
        self.assertEqual(order(0)[-1], ("Start", 0))
        self.assertEqual(order(850), [("Aid 1", 0), ("Turn", 0), ("Aid 1", 1), ("Start", 1), ("Start", 0)])
        # 200 m past Aid 1 (under 2 minutes): Aid 1 is still the next
        self.assertEqual(order(1000)[0], ("Aid 1", 0))
        # 600 m past: the Turn, Aid 1 behind it at the end
        self.assertEqual(order(1200), [("Turn", 0), ("Aid 1", 1), ("Start", 1), ("Start", 0), ("Aid 1", 0)])
        self.assertEqual(order(1200, 2), [("Aid 1", 1), ("Aid 1", 0)])
        # finished: the last one first
        self.assertEqual(order(99999)[0], ("Start", 1))

    def test_jump_before_the_start_only_moves_it(self) -> None:
        m = self.m
        aid = self.route.waypoints[1]
        j = m.jump(aid.at_m[0], 0, aid.name)
        self.assertFalse(j.speed_changed)
        self.assertEqual(m.speed_mps, 2.0)
        m.start(10)
        self.assertEqual(m.start_m, aid.at_m[0])
        self.assertEqual(m.at_m(20), aid.at_m[0] + 20)
        # the average then counts from where it started
        m.jump(aid.at_m[0] + 1000, 260)
        self.assertAlmostEqual(m.speed_mps, 1000 / 250)

    def test_jump_while_paused_stays_paused(self) -> None:
        m = self.m
        m.start(0)
        m.pause(100)
        m.jump(400, 200)
        self.assertEqual(m.state, sim.PAUSED)
        self.assertEqual(m.at_m(1000), 400)
        self.assertAlmostEqual(m.speed_mps, 4.0)

    def test_jump_back_after_finishing_runs_again(self) -> None:
        m = self.m
        m.start(0)
        m.tick(10_000)
        m.jump(1000, 10_000)
        self.assertEqual(m.state, sim.RUNNING)

    def test_set_speed_keeps_its_place(self) -> None:
        m = self.m
        m.start(0)
        m.set_speed(5.0, 100)
        self.assertEqual(m.at_m(100), 200)
        self.assertEqual(m.at_m(110), 250)
        with self.assertRaises(ValueError):
            m.set_speed(0, 120)

    def test_reset(self) -> None:
        m = self.m
        m.start(0)
        m.reset()
        self.assertEqual((m.state, m.at_m(500)), (sim.READY, 0))

    def test_units(self) -> None:
        self.assertAlmostEqual(sim.to_mps(3.6, "km/h"), 1.0)
        self.assertAlmostEqual(sim.from_mps(sim.to_mps(6, "mph"), "mph"), 6)
        self.assertAlmostEqual(sim.to_mps(5, "min/km"), 1000 / 300)
        self.assertEqual(sim.show_speed(1000 / 330, "min/km"), "5:30 min/km")
        self.assertEqual(sim.show_speed(10 / 3.6, "km/h"), "10.0 km/h")
        self.assertEqual(sim.show_duration(3725), "1:02:05")
        self.assertEqual(sim.show_duration(65), "1:05")
        with self.assertRaises(ValueError):
            sim.to_mps(0, "min/mi")

    def test_presets(self) -> None:
        by = {p.key: p for p in sim.PRESETS}
        self.assertEqual(sim.show_speed(sim.to_mps(*by["tail_run"].metric), "min/km"), "9:20 min/km")
        for p in sim.PRESETS:
            self.assertEqual(api.clean_name(p.name), p.name)
            self.assertLessEqual(len(p.comment), 43)
            imp, met = sim.to_mps(*p.imperial), sim.to_mps(*p.metric)
            self.assertAlmostEqual(imp, met, delta=imp * 0.1)  # the two systems: about the same speed
        self.assertGreater(sim.to_mps(*by["lead_run"].imperial), sim.to_mps(*by["tail_run"].imperial))
        self.assertGreater(sim.to_mps(*by["lead_bike"].imperial), sim.to_mps(*by["tail_bike"].imperial))

    def test_comment(self) -> None:
        m = self.m
        m.comment = "x" * 50
        self.assertEqual(len(m.aprs_comment()), 43)
        m.start(0)
        self.assertTrue(m.aprs_comment().endswith(" 7.2 km/h"))
        self.assertEqual(len(m.aprs_comment()), 43)
        m.speed_in_comment = False
        self.assertEqual(m.aprs_comment(), "x" * 43)


class _FakeApp(BaseHTTPRequestHandler):
    objects: dict = {}

    def log_message(self, *_a) -> None:
        pass

    def _reply(self, status: int, body=None) -> None:
        data = json.dumps(body).encode() if body is not None else b""
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _auth(self) -> bool:
        if self.headers.get("Authorization") != "Bearer KEY":
            self._reply(401, {"error": "A valid key is needed"})
            return False
        return True

    def do_GET(self) -> None:  # noqa: N802
        if self._auth():
            self._reply(200, {"version": "1.18.0", "callsign": "N0CALL", "transmit": True})

    def do_PUT(self) -> None:  # noqa: N802
        if self._auth():
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            name = self.path.rsplit("/", 1)[-1]
            self.objects[name] = body
            self._reply(201, {"name": name, **body})

    def do_DELETE(self) -> None:  # noqa: N802
        if self._auth():
            name = self.path.rsplit("/", 1)[-1]
            self._reply(204 if self.objects.pop(name, None) else 404, None if name else {"error": "no"})


class ApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = HTTPServer(("127.0.0.1", 0), _FakeApp)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f"127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()

    def test_calls(self) -> None:
        c = api.Client(self.url, "KEY")
        self.assertEqual(c.base, f"http://{self.url}/api/v1")
        self.assertEqual(c.status()["callsign"], "N0CALL")
        c.put_object("RUN 1", 35.96, -83.92, symbol="/[", comment="hi", via="both", every_minutes=10)
        self.assertIn("RUN%201", _FakeApp.objects)
        c.delete_object("RUN 1")
        c.delete_object("RUN 1")  # gone already: fine
        with self.assertRaises(api.ApiError) as err:
            api.Client(self.url, "WRONG").status()
        self.assertEqual(err.exception.status, 401)
        self.assertIn("valid key", str(err.exception))

    def test_no_app(self) -> None:
        with self.assertRaises(api.ApiError) as err:
            api.Client("http://127.0.0.1:9", "KEY").status()
        self.assertEqual(err.exception.status, 0)

    def test_names(self) -> None:
        self.assertEqual(api.clean_name(" Běžec 1 "), "Bezec 1")
        for bad in ("", "1234567890"):
            with self.assertRaises(ValueError):
                api.clean_name(bad)


class SettingsTest(unittest.TestCase):
    def test_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "settings.json"
            self.assertEqual(store.load(path), store.Settings())
            s = store.Settings(api_key="abc", send_every_s=30)
            store.save(s, path)
            self.assertEqual(store.load(path), s)
            path.write_text('{"api_key": "x", "unknown": 1}')
            self.assertEqual(store.load(path).api_key, "x")

    def test_session(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            self.assertEqual(store.load_session(base), {})
            store.keep_gpx("abc", SAMPLE, base)
            store.keep_gpx("abc", b"not again", base)  # the same content: kept once
            self.assertEqual(store.read_gpx("abc", base), SAMPLE)
            store.save_session_text(store.session_text({"files": [{"id": "abc"}]}), base)
            self.assertEqual(store.load_session(base), {"version": 1, "files": [{"id": "abc"}]})
            store.drop_gpx("abc", base)
            store.drop_gpx("abc", base)  # gone already: fine
            with self.assertRaises(OSError):
                store.read_gpx("abc", base)
            (base / "session.json").write_text("[broken")
            self.assertEqual(store.load_session(base), {})

    def test_mover_round_trip(self) -> None:
        route = geo.parse_gpx(SAMPLE, "sample.gpx")[0]
        m = sim.Mover("LEADRUN", route, 3.0, unit="min/mi", comment="Lead runner")
        m.start(1000)
        m.jump(1800, 1600, "Aid 1")
        m.last_sent = 1600
        d = json.loads(json.dumps(m.to_dict()))
        self.assertEqual(d["route"], "sample.gpx#1")
        back = sim.Mover.from_dict(d, route)
        self.assertEqual(back.to_dict(), m.to_dict())
        # after a restart it is where it would be had it never stopped
        self.assertEqual(back.at_m(1700), m.at_m(1700))
        self.assertEqual(back.state, sim.RUNNING)
        self.assertEqual(sim.Mover.from_dict({**d, "state": "bogus"}, route).state, sim.READY)


if __name__ == "__main__":
    unittest.main()
