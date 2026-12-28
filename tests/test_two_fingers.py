"""Two fingers held still on a phone's map: the distance between them; a pinch, a pan or a tap is not."""

import asyncio
import types
import unittest
from unittest import mock

try:
    from aprs_kiss_app.views import map as map_view
except ImportError:  # the CI's core-only install has no Flet
    map_view = None


def camera(lat=49.7, lon=13.3, zoom=10.0, rotation=0.0):
    return types.SimpleNamespace(center=types.SimpleNamespace(latitude=lat, longitude=lon), zoom=zoom,
                                 rotation=rotation)


def finger(device, lat, lon):
    return types.SimpleNamespace(device=device, coordinates=types.SimpleNamespace(latitude=lat, longitude=lon))


@unittest.skipIf(map_view is None, "flet is not installed")
class TwoFingersTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        patch = mock.patch.object(map_view, "TWO_FINGERS_SECONDS", 0.05)
        patch.start()
        self.addCleanup(patch.stop)
        self.view = v = map_view.MapView.__new__(map_view.MapView)
        v._fingers, v._touches, v._two_fingers_at, v._measure, v._ends, v._ends_zoom = {}, 0, -10.0, [], {}, 0.0
        self.tasks = []
        v.app = types.SimpleNamespace(page=types.SimpleNamespace(
            run_task=lambda f, *a: self.tasks.append(asyncio.ensure_future(f(*a)))))
        v._draw_measure = mock.Mock()
        v._gesture_end = mock.Mock()
        self.cameras = [camera()]
        v.map = types.SimpleNamespace(get_camera=self.get_camera)

    async def get_camera(self):
        return self.cameras.pop(0) if len(self.cameras) > 1 else self.cameras[0]

    async def both(self, during=None):
        await self.view._finger_down(finger(1, 49.7, 13.3))
        task = asyncio.ensure_future(self.view._finger_down(finger(2, 49.8, 13.5)))
        await asyncio.sleep(0.02)
        if during:
            during()
        await task

    async def test_held_still_measures(self):
        await self.both()
        self.assertEqual([(round(a, 6), round(b, 6)) for a, b in self.view._measure], [(49.7, 13.3), (49.8, 13.5)])
        self.view._draw_measure.assert_called_once()

    async def test_one_finger_does_not(self):
        await self.view._finger_down(finger(1, 49.7, 13.3))
        await asyncio.sleep(0.08)
        self.assertEqual(self.view._measure, [])
        self.assertFalse(self.view._two_fingers())

    async def test_lifted_too_soon(self):
        await self.both(lambda: self.view._finger_up(finger(2, 49.8, 13.5)))
        self.assertEqual(self.view._measure, [])

    async def test_a_third_finger(self):
        await self.both(lambda: asyncio.ensure_future(self.view._finger_down(finger(3, 49.6, 13.1))))
        self.assertEqual(self.view._measure, [])

    async def test_a_pinch_a_turn_and_a_pan_do_not(self):
        for after in (camera(zoom=10.6), camera(rotation=12), camera(lon=13.4), camera(lat=49.6)):
            self.view._fingers.clear()
            self.cameras = [camera(), after]
            await self.both()
            self.assertEqual(self.view._measure, [])

    async def test_a_little_tremble_is_still(self):
        self.cameras = [camera(), camera(lon=13.303, zoom=10.04, rotation=1.5)]
        await self.both()
        self.assertEqual(len(self.view._measure), 2)

    async def test_a_slow_pinch_takes_it_back(self):
        self.view._measure = [(1.0, 2.0)]
        self.cameras = [camera(), camera(), camera(zoom=10.6)]
        await self.both()
        self.assertEqual(len(self.view._measure), 2)
        await asyncio.wait_for(self.tasks[0], 2)
        self.assertEqual(self.view._measure, [(1.0, 2.0)])  # as it was before
        self.view._finger_up(finger(2, 40.0, 10.0))
        self.assertEqual(self.view._measure, [(1.0, 2.0)])

    async def test_a_finger_that_slid_on_ends_where_it_was_lifted(self):
        await self.both()
        self.view._finger_up(finger(1, 49.7001, 13.3001))  # the slip of a lifted finger
        self.view._finger_up(finger(2, 49.8, 13.6))
        self.assertEqual([(round(a, 6), round(b, 6)) for a, b in self.view._measure], [(49.7, 13.3), (49.8, 13.6)])
        await asyncio.wait_for(self.tasks[0], 2)
        self.assertEqual(len(self.view._measure), 2)

    async def test_no_menu_and_no_tap_of_these_fingers(self):
        await self.both()
        self.assertTrue(self.view._two_fingers())
        self.view.menu = None  # the long press' menu would fail on it
        await self.view._menu(finger(1, 49.7, 13.3))
        self.view._tap(finger(1, 40.0, 10.0))
        self.assertAlmostEqual(self.view._measure[1][1], 13.5)

    async def test_a_finger_lost_long_ago_does_not_count(self):
        self.view._fingers[7] = (map_view.time.monotonic() - 60, (1.0, 2.0))
        await self.view._finger_down(finger(1, 49.7, 13.3))
        self.assertEqual(list(self.view._fingers), [1])


if __name__ == "__main__":
    unittest.main()
