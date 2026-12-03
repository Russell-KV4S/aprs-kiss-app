"""A phone app not on screen draws nothing, but what must go on unseen does."""

import pathlib
import sys
import types
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

try:
    from aprs_kiss_app.app import App  # noqa: E402
    from aprs_kiss_app.views.map import MapView  # noqa: E402
except ImportError:
    App = MapView = None


@unittest.skipIf(App is None, "flet is not installed")
class HiddenScreenTest(unittest.TestCase):
    def app(self, mobile: bool):
        done = []

        class FakeApp(App):
            _closing = False
            current = 0

        app = FakeApp.__new__(FakeApp)
        FakeApp.mobile, FakeApp.android = mobile, False
        app.page = types.SimpleNamespace(update=lambda: done.append("page"))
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
        app, done = self.app(mobile=False)
        app._foreground = False
        app.refresh_now()
        self.assertEqual(done, ["status", "refresh", "page"])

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


if __name__ == "__main__":
    unittest.main()
