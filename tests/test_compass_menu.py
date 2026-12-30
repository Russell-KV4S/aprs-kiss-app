"""The map's compass held down: which way is up, the zoom by speed and the smooth movement, without going to Settings –
and Settings, open from before, does not switch them back when it is saved."""

import types
import unittest
from unittest import mock

try:
    import flet as ft

    from aprs_kiss_app.views import map as map_view
    from aprs_kiss_app.views.settings import SettingsView
except ImportError:
    map_view = None
from aprs_kiss_core.config import Config


def view(mobile=True, **conf):
    v = map_view.MapView.__new__(map_view.MapView)
    saved = []
    v.app = types.SimpleNamespace(engine=types.SimpleNamespace(config=Config(**conf)), mobile=mobile, t=lambda k, **_k: k,
                                  save_config_soon=lambda: saved.append(1))
    v.saved, v._hand_zoom, v._followed = saved, (15.0, 1.0), 99.0
    v.items = v._compass_menu()
    return v


@unittest.skipIf(map_view is None, "flet is not installed")
class CompassMenuTest(unittest.IsolatedAsyncioTestCase):
    def test_shows_what_is_set(self):
        v = view(map_heading_up=True, map_speed_zoom=True, map_smooth=False, tracker_on=True)
        self.assertEqual((v.north_item.checked, v.heading_item.checked), (False, True))
        self.assertEqual((v.speed_box.value, v.smooth_box.value), (True, False))
        self.assertFalse(v.idle_item.visible)

    def test_says_when_the_tracker_is_off(self):
        self.assertTrue(view(tracker_on=False).idle_item.visible)

    def test_smooth_movement_only_on_a_phone(self):
        phone, computer = view(mobile=True), view(mobile=False)
        self.assertTrue(any(i is phone.smooth_item for i in phone.items))
        self.assertFalse(any(i is computer.smooth_item for i in computer.items))

    def test_switches_are_kept(self):
        v = view()
        v._flip_follow("map_speed_zoom")
        v._flip_follow("map_smooth")
        self.assertTrue(v.engine.config.map_speed_zoom)
        self.assertFalse(v.engine.config.map_smooth)
        self.assertEqual(len(v.saved), 2)
        self.assertEqual((v._hand_zoom, v._followed), (None, 0.0))  # by it at once, not by an older zoom by hand

    async def test_which_way_is_up(self):
        v = view(map_heading_up=False)
        v._orient = mock.AsyncMock()
        await v.heading_item.on_click(None)
        await v.north_item.on_click(None)
        self.assertEqual([c.args for c in v._orient.await_args_list], [(True,), (False,)])

    async def test_a_tap_switches_as_before(self):
        for heading, turned, wanted in ((False, 0.0, True), (True, 0.0, False), (False, 40.0, False)):
            v = view(map_heading_up=heading)
            v._map_rotation, v._orient = lambda turned=turned: turned, mock.AsyncMock()
            await v._compass()
            v._orient.assert_awaited_once_with(wanted)


@unittest.skipIf(map_view is None, "flet is not installed")
class ControlsTest(unittest.IsolatedAsyncioTestCase):
    def controls(self, **kwargs):
        return map_view.MapControls(mock.MagicMock(), lambda k: k, lambda: None, **kwargs)

    async def test_long_press_opens_it_with_its_marks_as_they_are_now(self):
        said = []
        c = self.controls(menu=[ft.PopupMenuItem("x")], before_menu=lambda: said.append(1), tips=False)
        self.assertEqual(c.compass.on_long_press, c._open_menu)
        self.assertIsNone(c.compass.tooltip)  # it would take the long press on a touch screen
        c.mode(True)
        self.assertIsNone(c.compass.tooltip)
        c.menu = mock.MagicMock(open=mock.AsyncMock())
        await c._open_menu(None)
        self.assertEqual(said, [1])
        c.menu.open.assert_awaited_once()

    def test_other_maps_have_no_menu(self):
        c = self.controls()
        self.assertIsNone(c.compass.on_long_press)
        self.assertEqual(c.compass.tooltip, "map_north_tip")


@unittest.skipIf(map_view is None, "flet is not installed")
class SettingsInStepTest(unittest.TestCase):
    def settings(self):
        s = SettingsView.__new__(SettingsView)
        config = Config(map_smooth=True, map_speed_zoom=False)
        s.app = types.SimpleNamespace(engine=types.SimpleNamespace(config=config))
        s.map_smooth, s.speed_zoom = types.SimpleNamespace(value=True), types.SimpleNamespace(value=False)
        s.zoom_after, s._follow_synced = types.SimpleNamespace(visible=False), (True, False)
        return s, config

    def test_switched_on_the_map(self):
        s, config = self.settings()
        config.map_speed_zoom = True
        s._sync_follow()
        self.assertEqual((s.map_smooth.value, s.speed_zoom.value, s.zoom_after.visible), (True, True, True))

    def test_changed_here_and_not_saved_yet_stays(self):
        s, config = self.settings()
        s.map_smooth.value = False
        config.map_speed_zoom = True
        s._sync_follow()
        self.assertEqual((s.map_smooth.value, s.speed_zoom.value), (False, True))


if __name__ == "__main__":
    unittest.main()
