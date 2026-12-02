"""Tests for PhoneGps lifecycle, error recovery during _first_fix, and shutdown."""

import asyncio
import pathlib
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from aprs_kiss_core.gps import PushedGps  # noqa: E402
from aprs_kiss_app import phone_gps  # noqa: E402


class FakePage:
    def run_task(self, coro_fn, *args):
        return asyncio.create_task(coro_fn(*args))


class FakeApp:
    def __init__(self, gps_source="phone"):
        self._closing = False
        self.mobile = True
        self.android = False
        self.page = FakePage()
        self.gps = PushedGps(lambda _f: None)
        self.engine = types.SimpleNamespace(
            bbs_mode=False,
            gps=self.gps,
            config=types.SimpleNamespace(gps_source=gps_source, run_background=False),
        )

    def t(self, key):
        return key


def _fake_flet_modules(geolocator_cls):
    fake_ft = types.SimpleNamespace(Duration=lambda seconds=0: seconds)
    fake_fg = types.SimpleNamespace(
        Geolocator=geolocator_cls,
        GeolocatorConfiguration=lambda **kw: types.SimpleNamespace(**kw),
        GeolocatorPositionAccuracy=types.SimpleNamespace(HIGH="high"),
        GeolocatorPermissionStatus=types.SimpleNamespace(DENIED="denied", DENIED_FOREVER="denied_forever", GRANTED="granted"),
    )
    return {"flet": fake_ft, "flet_geolocator": fake_fg}


class PhoneGpsTest(unittest.IsolatedAsyncioTestCase):
    async def test_error_during_first_fix_retries_and_skips_stale_fix(self):
        attempts = 0
        pushed = []

        class FakeGeolocator:
            def __init__(self, configuration=None):
                self.configuration = configuration
                self.on_position_change = None
                self.on_error = None
                self.updates = 0

            async def request_permission(self):
                return "granted"

            async def is_location_service_enabled(self):
                return True

            def update(self):
                self.updates += 1

            async def get_last_known_position(self):
                nonlocal attempts
                attempts += 1
                if attempts == 1:
                    # Simulate _error() firing while waiting for the first fix
                    self.on_error(types.SimpleNamespace(data="location off"))
                    return types.SimpleNamespace(
                        latitude=49.0, longitude=13.0, altitude=100.0, speed=0.0, heading=0.0, accuracy=10.0
                    )
                return types.SimpleNamespace(
                    latitude=50.0, longitude=14.0, altitude=200.0, speed=0.0, heading=0.0, accuracy=5.0
                )

            async def get_current_position(self, _cfg):
                return None

        app = FakeApp()
        app.gps = PushedGps(lambda f: pushed.append((f.latitude, f.longitude)))
        app.engine.gps = app.gps
        pg = phone_gps.PhoneGps(app)

        old_retry = phone_gps.RETRY_SECONDS
        phone_gps.RETRY_SECONDS = 0.01
        try:
            with mock.patch.dict(sys.modules, _fake_flet_modules(FakeGeolocator)):
                pg.sync()
                for _ in range(100):
                    if pushed:
                        break
                    await asyncio.sleep(0.01)
                self.assertEqual(attempts, 2)
                self.assertEqual(pushed, [(50.0, 14.0)])
                self.assertTrue(pg.running)
        finally:
            phone_gps.RETRY_SECONDS = old_retry
            pg.stop()

    async def test_stop_cancels_task_detaches_handlers_and_closing_disables_wanted(self):
        class FakeGeolocator:
            def __init__(self, configuration=None):
                self.on_position_change = None
                self.on_error = None

            def update(self):
                raise RuntimeError("page already closed")

        app = FakeApp()
        pg = phone_gps.PhoneGps(app)
        self.assertTrue(pg.wanted)
        app._closing = True
        self.assertFalse(pg.wanted)

        pg.geo = FakeGeolocator()
        pg.geo.on_position_change = pg._position
        pg.geo.on_error = pg._error
        pg.running = True
        pg._task = asyncio.create_task(asyncio.sleep(10))
        pg.stop()
        await asyncio.sleep(0)
        self.assertTrue(pg._task is None)
        self.assertFalse(pg.running)
        self.assertIsNone(pg.geo.on_position_change)
        self.assertIsNone(pg.geo.on_error)


if __name__ == "__main__":
    unittest.main()
