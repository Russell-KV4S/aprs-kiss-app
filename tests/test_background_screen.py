"""A phone app not on screen, or a Mac's hidden window, draws nothing, but what must go on unseen does."""

import asyncio
import pathlib
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

try:
    import flet as ft

    from aprs_kiss_app import app as app_module, mac_awake
    from aprs_kiss_app.app import App  # noqa: E402
    from aprs_kiss_app.views.map import MapView  # noqa: E402
except ImportError:
    App = MapView = None


@unittest.skipIf(App is None, "flet is not installed")
class HiddenScreenTest(unittest.TestCase):
    def app(self, mobile: bool, platform: str = "LINUX", web: bool = False):
        done = []

        class FakeApp(App):
            _closing = False
            current = 0

        app = FakeApp.__new__(FakeApp)
        FakeApp.mobile, FakeApp.android = mobile, False
        app.page = types.SimpleNamespace(update=lambda: done.append("page"), web=web, platform=ft.PagePlatform[platform])
        app._update_status = lambda: done.append("status")
        app.views = [types.SimpleNamespace(key="map", built=True, refresh=lambda: done.append("refresh"),
                                           refresh_hidden=lambda: done.append("hidden"),
                                           resumed=lambda: done.append("resumed"))]
        app.engine = types.SimpleNamespace(connection=types.SimpleNamespace(retry_now=lambda: None))
        return app, done

    def test_phone_in_the_background_draws_nothing_until_resumed(self):
        app, done = self.app(mobile=True)
        app._foreground = False
        app.refresh_now()
        self.assertEqual(done, ["hidden"])
        done.clear()
        app._lifecycle(types.SimpleNamespace(state="resume"))
        self.assertEqual(done, ["status", "refresh", "page", "resumed"])

    def test_a_computer_goes_on_drawing(self):
        for platform, web in (("LINUX", False), ("WINDOWS", False), ("MACOS", True)):  # a browser on a Mac too
            with self.subTest(platform=platform, web=web):
                app, done = self.app(mobile=False, platform=platform, web=web)
                app._foreground = False
                app.refresh_now()
                self.assertEqual(done, ["status", "refresh", "page"])

    def test_a_station_servers_session_goes_on_drawing(self):
        app, done = self.app(mobile=False, platform="MACOS")
        app._foreground = False
        with mock.patch.dict(app_module.shared.STATE, engine=object()):
            app.refresh_now()
        self.assertEqual(done, ["status", "refresh", "page"])

    def test_a_macs_hidden_window_draws_nothing_until_seen(self):
        app, done = self.app(mobile=False, platform="MACOS")
        app._lifecycle(types.SimpleNamespace(state="inactive"))  # another app in front, ours still seen
        app.refresh_now()
        self.assertEqual(done, ["status", "refresh", "page"])
        done.clear()
        app._lifecycle(types.SimpleNamespace(state="hide"))
        app.refresh_now()
        self.assertEqual(done, ["hidden"])
        done.clear()
        app._lifecycle(types.SimpleNamespace(state="show"))
        self.assertEqual(done, ["status", "refresh", "page", "resumed"])

    def test_the_watch_for_a_stuck_app_rests_on_phones_only(self):
        for mobile, platform in ((True, "IOS"), (False, "MACOS")):
            with self.subTest(platform=platform):
                page = types.SimpleNamespace(web=False, platform=ft.PagePlatform[platform])
                with mock.patch.object(app_module, "_WATCH_PAUSED", []) as paused:
                    app = App(page)
                    app._foreground = False
                    self.assertTrue(app.screen_hidden())
                    self.assertEqual(paused[0](), mobile)

    @unittest.skipUnless(sys.platform == "darwin", "macOS only")
    def test_macos_is_told_not_to_nap_the_app_once(self):
        self.assertTrue(mac_awake.stay_awake())
        told = mac_awake._activity
        self.assertTrue(mac_awake.stay_awake())
        self.assertEqual(mac_awake._activity, told)

    def test_nap_is_left_alone_elsewhere(self):
        with mock.patch.object(mac_awake.sys, "platform", "linux"), mock.patch.object(mac_awake, "_begin") as begin:
            self.assertFalse(mac_awake.stay_awake())
        begin.assert_not_called()

    def test_navigation_hears_of_a_moved_goal_only(self):
        goal, told = [("place", (50.0, 14.0))], []
        view = MapView.__new__(MapView)
        view.app = types.SimpleNamespace(nav=types.SimpleNamespace(target={"kind": "station"}, goal=lambda: goal[0]))
        view.update_nav = lambda: told.append(goal[0])
        view.refresh_hidden()
        view.refresh_hidden()
        goal[0] = ("place", (50.1, 14.0))
        view.refresh_hidden()
        self.assertEqual(len(told), 2)
        view.app.nav.target = None
        view.refresh_hidden()
        self.assertEqual(len(told), 2)

    def test_schedule_flush_skips_when_hidden_without_navigation(self):
        app, _ = self.app(mobile=True)
        tasks = []
        app.page = types.SimpleNamespace(run_task=lambda fn: tasks.append(fn), update=lambda: None)
        app._flush_pending = False
        app._foreground = False
        app.nav = types.SimpleNamespace(target=None)
        app._schedule_flush()
        self.assertEqual(tasks, [])
        app.nav.target = {"kind": "place"}
        app._schedule_flush()
        self.assertEqual(len(tasks), 1)

    def test_mobile_tick_skips_desktop_theme_check(self):
        app, _ = self.app(mobile=True)
        app.android = False
        app.engine = types.SimpleNamespace(
            config=types.SimpleNamespace(theme="auto"),
            connection=types.SimpleNamespace(retry_now=lambda: None),
        )
        app._disk_told = 0.0
        app._notify_asked = True
        app._road_check = app._drive_check = app._stand_check = app._ota_watch = lambda: None
        called = []

        async def run():
            sleeps = 0

            async def fake_sleep(_s):
                nonlocal sleeps
                sleeps += 1
                if sleeps > 6:
                    app._closing = True

            app.apply_theme = lambda: called.append("theme")
            with mock.patch("aprs_kiss_app.app.asyncio.sleep", side_effect=fake_sleep):
                await app._tick()

        asyncio.run(run())
        self.assertEqual(called, [])

    def test_map_watch_camera_waits_for_wake_when_hidden(self):
        async def run():
            view = MapView.__new__(MapView)
            view.key = "map"
            view._control = object()
            view._watch_wake = None
            asked = []
            hidden = [True]
            view.app = types.SimpleNamespace(
                _closing=False,
                views=[view],
                current_key="map",
                screen_hidden=lambda: hidden[0],
                page=types.SimpleNamespace(run_task=lambda *_a: None),
            )
            view._ask_camera = lambda: asyncio.sleep(0, result=asked.append("ask"))
            view._follow = lambda: asyncio.sleep(0)
            view._update_radar = lambda: asyncio.sleep(0)
            task = asyncio.create_task(view._watch_camera())
            await asyncio.sleep(0.05)
            self.assertEqual(asked, [])
            self.assertIsNotNone(view._watch_wake)
            hidden[0] = False
            view.resumed()
            await asyncio.sleep(0.05)
            view.app._closing = True
            view._wake_watchers()
            await asyncio.wait_for(task, timeout=2.0)

        with mock.patch("aprs_kiss_app.views.map.CAMERA_WATCH_SECONDS", 0.01):
            asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
