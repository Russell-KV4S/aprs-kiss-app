"""The map's zoom by speed: the steps, traffic lights and GPS noise, and a zoom by hand."""

import asyncio
import math
import time
import types
import unittest
from unittest import mock

from aprs_kiss_core import speedzoom
from aprs_kiss_core.config import Config
from aprs_kiss_core.gps import GpsFix
from aprs_kiss_core.speedzoom import SpeedZoom, level, speed_now

try:
    from aprs_kiss_app import offline_map
    from aprs_kiss_app.views import map as map_view
except ImportError:  # the CI's core-only install has no Flet
    map_view = None

HERE = (50.0, 14.0)


class Drive:
    """A SpeedZoom asked every second; the place moves with the speed."""

    def __init__(self):
        self.zoom, self.now, self.lat, self.seen = SpeedZoom(), 1000.0, HERE[0], []

    def go(self, speed, seconds):
        for _ in range(seconds):
            self.now += 1
            self.lat += (speed or 0) / 3.6 / 111_000
            z = self.zoom.update(self.now, speed, self.lat, HERE[1])
            if not self.seen or self.seen[-1] != z:
                self.seen.append(z)
        return self.seen[-1]


class LevelTest(unittest.TestCase):
    def test_walking_to_motorway(self):
        zooms = [speedzoom.ZOOMS[level(v)] for v in (0, 5, 20, 50, 90, 130, 400)]
        self.assertEqual(zooms, [17, 17, 17, 16, 15, 14, 14])

    def test_only_clearly_past_an_edge(self):
        town = level(50)
        self.assertEqual(level(64, town), town)
        self.assertEqual(level(68, town), town + 1)
        self.assertEqual(level(56, town + 1), town + 1)
        self.assertEqual(level(52, town + 1), town)

    def test_an_old_fix_says_no_speed(self):
        self.assertEqual(speed_now(GpsFix(speed_kmh=90.0, time=100.0), 105.0), 90.0)
        self.assertIsNone(speed_now(GpsFix(speed_kmh=90.0, time=100.0), 130.0))


class SpeedZoomTest(unittest.TestCase):
    def test_the_first_speed_counts_at_once(self):
        self.assertEqual(Drive().go(120, 1), 14)

    def test_no_speed_yet_is_the_usual_zoom(self):
        self.assertEqual(Drive().go(None, 60), speedzoom.START_ZOOM)

    def test_traffic_lights_change_nothing(self):
        d = Drive()
        for _ in range(4):
            d.go(50, 30)
            d.go(20, 5)
            d.go(0, 90)
            d.go(20, 5)
        self.assertEqual(d.seen, [16])

    def test_noise_around_an_edge_changes_nothing(self):
        d = Drive()
        for _ in range(60):
            d.go(56, 2)
            d.go(70, 2)
        self.assertEqual(d.seen, [16])

    def test_out_soon_in_later(self):
        d = Drive()
        d.go(50, 30)
        self.assertEqual(d.go(120, 5), 16)
        self.assertEqual(d.go(120, 5), 14)
        self.assertEqual(d.go(50, 15), 14)
        self.assertEqual(d.go(50, 10), 16)
        self.assertEqual(d.seen, [16, 14, 16])

    def test_parked_goes_closest(self):
        d = Drive()
        d.go(50, 30)
        self.assertEqual(d.go(None, 130), 17)

    def test_moving_with_no_speed_known_keeps_the_zoom(self):
        d = Drive()
        d.go(120, 10)
        for _ in range(600):  # Wi-Fi fixes: the place moves, no speed
            d.lat += 30 / 111_000
            d.go(None, 1)
        self.assertEqual(d.seen, [14])

    def test_back_on_screen_takes_the_speed_at_once(self):
        d = Drive()
        d.go(5, 10)
        d.now += 600
        self.assertEqual(d.go(120, 1), 14)


def view(after="speed", speed=50.0, on=True, **conf):
    """A MapView without its screen: following a fix, the camera seen where the fix is."""
    v = map_view.MapView.__new__(map_view.MapView)
    config = Config(tracker_on=True, map_speed_zoom=on, map_zoom_after=after, **conf)
    fix = GpsFix(latitude=HERE[0], longitude=HERE[1], speed_kmh=speed, valid=True, time=time.time())
    engine = types.SimpleNamespace(config=config, gps_fix=lambda: fix, my_position=lambda: HERE)
    v.app = types.SimpleNamespace(engine=engine, mobile=False, update_shown=lambda: None, t=lambda key, **_k: key,
                                  offline_map=lambda: False, imported_shown=lambda: False,
                                  _closing=False, views=[v],
                                  current_key="other", nav=types.SimpleNamespace(target=None))
    v._map_size, v.nav_box = (390, 700), types.SimpleNamespace(visible=False)
    v.last_box = types.SimpleNamespace(on=False, right=304, top=252)
    v._speed_zoom, v._hand_zoom, v._heading = SpeedZoom(), None, None
    v._touched = v._followed = v._zooming_until = 0.0
    v._follow_paused = v._camera_busy = v._camera_again = False
    v._camera_seen, v._view_at = (*HERE, 13.0, 0.0), (*HERE, 13.0)
    box = lambda **k: mock.MagicMock(**k)  # noqa: E731
    v.me_btn, v.back_btn, v.back_text, v.back_ring = box(), box(), box(), box()
    v.back_pause, v.pause_btn, v.search_box, v.controls = box(), box(), box(visible=False), box()
    v.controls.rotated.return_value = False
    v.moves = []

    def look(lat, lon, zoom):
        v._view_at = (lat, lon, zoom)

    async def center_on(point, zoom):
        v.moves.append(zoom)

    async def get_camera():
        return types.SimpleNamespace(center=types.SimpleNamespace(latitude=HERE[0], longitude=HERE[1]),
                                     zoom=v.camera, rotation=0.0)

    v._look = look
    v.map = types.SimpleNamespace(center_on=center_on, get_camera=get_camera)
    return v


@unittest.skipIf(map_view is None, "flet is not installed")
class FollowTest(unittest.IsolatedAsyncioTestCase):
    async def by_hand(self, v, zoom):
        """The map followed us, then the user zoomed; the 15 s passed."""
        await v._follow()
        v._zooming_until = 0.0
        v.camera = zoom
        await v._ask_camera()
        v.moves.clear()
        await v._follow()
        self.assertEqual(v.moves, [])  # the user's zoom stays for now, even right after the map moved itself
        v._touched = v._followed = 0.0
        await v._follow()

    async def test_off_is_the_usual_zoom(self):
        v = view(on=False, speed=130.0)
        v._camera_seen = (*HERE, 10.0, 0.0)
        await v._follow()
        self.assertEqual(v.moves, [map_view.FOLLOW_ZOOM])

    async def test_by_speed(self):
        v = view(speed=130.0)
        await v._follow()
        self.assertEqual(v.moves, [14])

    async def test_by_hand_then_by_speed_again(self):
        v = view("speed")
        await self.by_hand(v, 18.0)
        self.assertEqual(v.moves, [16])

    async def test_by_hand_then_that_much_closer(self):
        v = view("offset")
        await self.by_hand(v, 17.0)
        self.assertEqual(v._follow_zoom(*HERE), 17)
        v._speed_zoom._level = 3  # a motorway
        self.assertEqual(v._follow_zoom(*HERE), 15)

    async def test_by_hand_then_kept_until_back_to_me(self):
        v = view("keep")
        await self.by_hand(v, 16.5)
        v._speed_zoom._level = 3
        self.assertEqual(v._follow_zoom(*HERE), 16.5)
        await v._centre_me(None)
        self.assertEqual(v.moves[-1], 14)

    async def test_the_tracker_off_forgets_the_zoom_by_hand(self):
        v = view("keep")
        await self.by_hand(v, 16.5)
        v.engine.config.tracker_on = False
        await v._follow()
        self.assertIsNone(v._hand_zoom)

    async def test_our_own_zoom_is_not_by_hand(self):
        v = view("keep", speed=130.0)
        await v._follow()
        v.camera = 13.4  # on the way from 13 to 14
        await v._ask_camera()
        self.assertIsNone(v._hand_zoom)
        self.assertEqual(v._touched, 0.0)

    async def test_a_new_fix_during_the_move_is_not_a_move_by_hand(self):
        v = view(speed=130.0)
        centre = v.map.center_on

        async def center_on(point, zoom):
            await centre(point, zoom)
            v.engine.gps_fix().latitude += 0.001  # the next fix, in the same object

        v.map.center_on = center_on
        await v._follow()
        v.camera, v._followed, v._zooming_until = 14.0, -100.0, 0.0  # looked at only later
        await v._ask_camera()
        self.assertEqual(v._touched, 0.0)

    async def test_a_move_that_did_not_get_through_is_not_by_hand(self):
        v = view("keep", speed=130.0)

        async def center_on(point, zoom):
            raise TimeoutError

        v.map.center_on = center_on
        await v._follow()
        v.camera, v._followed, v._zooming_until = 13.0, -100.0, 0.0
        await v._ask_camera()
        self.assertEqual((v._touched, v._hand_zoom), (0.0, None))

    async def test_navigation_with_both_in_view_decides(self):
        v = view(speed=130.0, nav_fit=True)
        v.app.nav.target = {"kind": "place"}
        await v._follow()
        self.assertEqual(v.moves, [])


@unittest.skipIf(map_view is None, "flet is not installed")
class WhereWeGoUpTest(unittest.IsolatedAsyncioTestCase):
    async def on_screen(self, course, size=(390, 700), nav=False, box=False, **conf):
        """Where we are on the map after it followed us: px right of and below its middle."""
        v = view(map_heading_up=True, **conf)
        v._map_size, v.nav_box.visible, v.last_box.on = size, nav, box
        v.engine.gps_fix().course = course
        v.camera_at = (*HERE, 13.0, 0.0)

        async def move_to(point, zoom, rotation):
            v.camera_at = (point.latitude, point.longitude, zoom, rotation)

        async def center_on(point, zoom):
            v.camera_at = (point.latitude, point.longitude, zoom, v.camera_at[3])

        v.map.move_to, v.map.center_on = move_to, center_on
        await v._follow()
        lat, lon, zoom, rotation = v.camera_at
        (cx, cy), (mx, my) = map_view.to_px(lat, lon, zoom), map_view.to_px(*HERE, zoom)
        x, y, turn = mx - cx, my - cy, math.radians(rotation)  # the map turned clockwise round its middle
        self.v = v
        return (round(x * math.cos(turn) - y * math.sin(turn)), round(x * math.sin(turn) + y * math.cos(turn)))

    async def test_we_are_above_the_last_heard_box(self):
        for nav in (False, True):
            x, y = await self.on_screen(90.0, size=(390, 760), nav=nav, box=True)
            self.assertEqual(x, 0)
            self.assertGreater(760 / 2 - y, 252 + 40)  # our callsign too
            self.assertGreater(y, 0)  # still more of what is ahead
        self.assertEqual(await self.on_screen(90.0, size=(1200, 760), box=True),  # a wide screen: it is beside us
                         await self.on_screen(90.0, size=(1200, 760)))

    async def test_we_are_low_on_the_screen_whichever_way_we_go(self):
        for course in (0.0, 4.0, 45.0, 90.0, 200.0, 315.0):
            with self.subTest(course=course):
                self.assertEqual(await self.on_screen(course), (0, 154))  # 28 % of 700 px from the bottom

    async def test_above_the_buttons_and_the_navigation_bar(self):
        self.assertEqual(await self.on_screen(90.0, nav=True), (0, 80))
        self.assertEqual(await self.on_screen(90.0, size=(700, 320)), (0, 10))
        self.assertEqual(await self.on_screen(90.0, size=(700, 260)), (0, 0))

    async def test_in_the_middle_until_we_know_where_we_go(self):
        self.assertEqual(await self.on_screen(None), (0, 0))

    async def test_already_there_is_not_moved_again(self):
        await self.on_screen(90.0)
        self.v.camera_at, self.v._followed = None, 0.0
        await self.v._follow()
        self.assertIsNone(self.v.camera_at)


@unittest.skipIf(map_view is None, "flet is not installed")
class GlideTest(unittest.IsolatedAsyncioTestCase):
    """A phone: our symbol stands still on the screen and the map slides under it."""

    async def asyncSetUp(self):
        self.v = v = view(speed=50.0)
        v.app.mobile = True
        v.app.page = types.SimpleNamespace(run_task=lambda f, *a: asyncio.ensure_future(f(*a)))
        v._fingers, v._ends, v._touches, v._me_look = {}, {}, 0, ("N0CALL", "icon", None, 1.0)
        v._marker = lambda lat, lon, *_a, **_k: types.SimpleNamespace(coordinates=map_view.fm.MapLatitudeLongitude(lat, lon))
        v.me_layer = types.SimpleNamespace(markers=[v._marker(0, 0)])
        v.me_box = types.SimpleNamespace(content="symbol", width=110, height=56, visible=False)
        self.at, self.slides = [*HERE, 13.0, 0.0], []

        async def center_on(point, zoom):
            self.at[:3] = point.latitude, point.longitude, zoom

        async def move_to(point, zoom, rotation, **how):
            if how:  # a slide: half way is as far as it gets here
                self.slides.append((point.latitude, zoom, rotation, how))
                self.at[0] = (self.at[0] + point.latitude) / 2
            else:
                self.at[:] = point.latitude, point.longitude, zoom, rotation

        async def zoom_to(zoom, **how):
            self.assertTrue(how["cancel_ongoing_animations"])
            self.at[2] = zoom

        async def get_camera():
            return types.SimpleNamespace(center=types.SimpleNamespace(latitude=self.at[0], longitude=self.at[1]),
                                         zoom=self.at[2], rotation=self.at[3])

        v.map = types.SimpleNamespace(center_on=center_on, move_to=move_to, zoom_to=zoom_to, get_camera=get_camera,
                                      zoom_in=lambda: asyncio.sleep(0))
        await v._follow()

    async def drive(self, metres=14.0):
        self.v.engine.gps_fix().latitude += metres / 111_320
        await self.v._follow()
        await asyncio.sleep(0)

    async def test_our_symbol_is_fixed_and_the_map_slides_past_the_next_fix(self):
        v = self.v
        self.assertEqual((v._pinned, v.me_box.visible, v.me_layer.markers), (0.0, True, []))
        self.assertEqual((v.me_box.left, v.me_box.top), (140, 322))
        await self.drive()
        v._slid = (v._slid[0], v._slid[1] - 1.0)  # a second ago
        await self.drive()
        lat, zoom, _rot, how = self.slides[-1]
        self.assertEqual((lat, zoom), (v.engine.gps_fix().latitude, 16))  # which way we go is not known
        self.assertGreater(how["animation_duration"].milliseconds, 2000)
        self.assertTrue(how["cancel_ongoing_animations"])
        self.assertEqual(len(self.slides), 2)
        await v._follow()  # the same fix again: nothing new to do
        self.assertEqual(len(self.slides), 2)

    async def test_switched_off_the_map_moves_in_steps(self):
        v = self.v
        v.engine.config.map_smooth = False
        await self.drive(200)
        self.assertEqual((v._pinned, v.me_box.visible, len(v.me_layer.markers)), (None, False, 1))
        v._followed = 0.0
        await self.drive(200)
        self.assertEqual((v._pinned, self.slides), (None, []))
        self.assertAlmostEqual(self.at[0], v.engine.gps_fix().latitude, 6)

    async def test_on_a_straight_road_the_speed_on_the_screen_is_ours(self):
        """Each fix replaces the slide after a third of its time: then the map is where the last fix was."""
        v, done = self.v, 0.0
        v.engine.gps_fix().course = 0.0
        step, at, shown = 50 / 3.6, 0.0, []

        async def move_to(point, _zoom, _rotation, **_how):
            nonlocal at
            at += 0.511 * ((point.latitude - HERE[0]) * 111_320 - at)  # EASE_OUT_SINE after a third of the time
            shown.append(at)

        v.map.move_to = move_to
        for _ in range(12):
            done += step
            v._slid = (v._slid[0], time.monotonic() - 1.0)
            await self.drive(step)
        self.assertAlmostEqual(shown[-1] - shown[-2], step, delta=0.2)
        self.assertAlmostEqual(shown[-1], done, delta=1.0)  # the next fix comes just then, one step further

    async def test_the_sliding_is_not_a_move_by_hand(self):
        await self.drive()
        self.v._followed = -100.0
        await self.v._ask_camera()
        self.assertEqual(self.v._touched, 0.0)

    async def test_a_turn_stopped_half_way_goes_on(self):
        v = self.v
        v.engine.config.map_heading_up, v.engine.gps_fix().course = True, 90.0
        await v._follow()  # another place on the screen: there in one go
        self.assertEqual((round(v._pinned), self.at[3]), (154, 270.0))
        v.engine.gps_fix().course = 93.0
        await self.drive()
        await self.drive()
        self.assertEqual([s[2] for s in self.slides], [267.0, 267.0])

    async def test_a_finger_stops_it_with_our_symbol_where_it_stood(self):
        v = self.v
        await self.drive()
        v._fingers = {1: (time.monotonic(), HERE)}
        await v._let_go()
        self.assertEqual((v._pinned, v.me_box.visible), (None, False))
        self.assertAlmostEqual(v.me_layer.markers[0].coordinates.latitude, self.at[0], 6)
        self.slides.clear()
        await self.drive()
        self.assertEqual((self.slides, v._pinned), ([], None))
        v._fingers, v._still_until = {}, time.monotonic() + 9  # just lifted: a double tap may follow
        await self.drive()
        self.assertIsNone(v._pinned)
        v._still_until = 0.0
        await self.drive()  # only a tap: it follows again
        self.assertEqual(v._pinned, 0.0)

    async def test_moved_by_hand_it_stays(self):
        v = self.v
        await v._let_go()
        self.at[0] += 0.01
        await v._ask_camera()
        await self.drive()
        self.assertEqual((v._pinned, self.slides), (None, []))
        self.assertGreater(v._touched, 0)

    async def test_a_quick_flick_is_a_move_by_hand_a_tap_is_not(self):
        v = self.v
        v._gesture_end = lambda: None

        def finger(x):
            return types.SimpleNamespace(device=1, local_position=types.SimpleNamespace(x=x, y=100.0),
                                         coordinates=types.SimpleNamespace(latitude=HERE[0], longitude=HERE[1]))

        for x, by_hand in ((105.0, False), (300.0, True)):
            await v._finger_down(finger(100.0))
            v._finger_up(finger(x))  # before the map has answered
            self.assertEqual(v._touched > 0, by_hand)
            await asyncio.sleep(0.01)
            self.assertIsNone(v._pinned)
            v._still_until = 0.0
            await self.drive()
            self.assertEqual(v._pinned is None, by_hand)

    async def test_the_zoom_buttons_and_another_place_shown_are_by_hand(self):
        for act in (self.v._before_zoom, lambda: self.v.centre(49.0, 15.0, 12)):
            self.v._touched = 0.0
            await self.v._follow()
            self.assertEqual(self.v._pinned, 0.0)
            await act()
            await self.drive()
            self.assertIsNone(self.v._pinned)

    async def test_the_tracker_off_puts_our_symbol_back_on_the_map(self):
        self.v.engine.config.tracker_on = False
        await self.v._follow()
        self.assertEqual((self.v._pinned, len(self.v.me_layer.markers)), (None, 1))

    async def test_a_long_way_in_one_go(self):
        await self.drive(5000)
        self.assertEqual(self.slides, [])
        self.assertAlmostEqual(self.at[0], self.v.engine.gps_fix().latitude, 6)

    async def test_no_answer_from_the_map_leaves_our_symbol_on_it(self):
        async def get_camera():
            raise TimeoutError

        self.v.map.get_camera = get_camera
        await self.v._let_go()
        self.assertEqual((self.v._me_busy, self.v._camera_seen, len(self.v.me_layer.markers)), (False, None, 1))


@unittest.skipIf(map_view is None, "flet is not installed")
class ZoomLimitsTest(unittest.TestCase):
    def limits(self, maps=(), offline=True, imported=True, online="osm"):
        with mock.patch.object(offline_map, "custom_maps", lambda: [("url", m) for m in maps]), \
                mock.patch.object(offline_map, "dos_maps", lambda: []):
            return offline_map.zoom_limits(*HERE, offline, imported, online, 13.0)

    def test_limits(self):
        def source(low, high, bounds=None):
            return types.SimpleNamespace(min_zoom=low, max_zoom=high, bounds=bounds)

        self.assertEqual(self.limits(offline=False), (3, 19))
        self.assertEqual(self.limits(offline=False, online="otm"), (3, 17))
        self.assertEqual(self.limits(), (3, 13.0))  # the bundled map only
        self.assertEqual(self.limits([source(8, 15)]), (8, 15))
        self.assertEqual(self.limits([source(8, 15)], imported=False), (3, 13.0))
        self.assertEqual(self.limits([source(5, 10)]), (5, 13.0))
        self.assertEqual(self.limits([source(8, 15, (15.0, 49.0, 16.0, 51.0))]), (3, 13.0))  # elsewhere
        self.assertEqual(self.limits([source(14, 16, (13.0, 49.0, 15.0, 51.0))]), (14, 16))


class ConfigTest(unittest.TestCase):
    def test_off_until_ticked_and_a_known_choice(self):
        self.assertFalse(Config().map_speed_zoom)
        self.assertTrue(Config().map_smooth)
        self.assertEqual(Config(map_zoom_after="nonsense").validate().map_zoom_after, "speed")
        self.assertEqual(Config(map_zoom_after="keep").validate().map_zoom_after, "keep")


if __name__ == "__main__":
    unittest.main()
