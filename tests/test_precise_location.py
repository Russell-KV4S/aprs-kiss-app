"""The phone gives only an approximate location: noticed, said once, and shown until it is precise again."""

import asyncio
import importlib.util
import pathlib
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from aprs_kiss_app import android_notify, phone_gps, precise_location  # noqa: E402
from test_phone_gps import FakeApp  # noqa: E402


class _Objc:
    """Enough of the Objective-C runtime for one question."""

    def __init__(self, answer, known=True):
        self.lib = types.SimpleNamespace(objc_autoreleasePoolPush=lambda: 1, objc_autoreleasePoolPop=lambda _pool: None)
        self.answer, self.known = answer, known
        self.cls = lambda _name: 10

    def send(self, _target, selector):
        return self.answer if selector == "accuracyAuthorization" else 11

    def knows(self, _target, _selector):
        return self.known


class AskTheSystemTest(unittest.TestCase):
    def ios(self, *args):
        with mock.patch.object(sys, "platform", "ios"), mock.patch.object(precise_location, "_objc", _Objc(*args)):
            return precise_location.allowed()

    def test_iphone(self):
        self.assertIs(self.ios(None), True)  # full accuracy is 0, which ctypes gives as None
        self.assertIs(self.ios(1), False)
        self.assertIsNone(self.ios(None, False))  # before iOS 14

    def android(self, sdk, *granted):
        jnius = types.SimpleNamespace(autoclass=lambda _name: types.SimpleNamespace(PERMISSION_GRANTED=0))
        activity = types.SimpleNamespace(checkSelfPermission=lambda name: 0 if name.split("_")[1] in granted else -1)
        with mock.patch.object(android_notify, "_activity", lambda: (jnius, activity)), \
                mock.patch.object(android_notify, "_sdk", lambda: sdk):
            return precise_location.allowed(android=True)

    def test_android(self):
        self.assertIs(self.android(34, "FINE", "COARSE"), True)
        self.assertIs(self.android(34, "COARSE"), False)
        self.assertIsNone(self.android(34))  # no location at all: said elsewhere
        self.assertIsNone(self.android(30, "COARSE"))

    def test_not_known_elsewhere_or_when_asking_fails(self):
        self.assertIsNone(precise_location.allowed())
        self.assertIsNone(precise_location.allowed(android=True))  # no Android here: the error is swallowed


def _control(*args, **kw):
    return types.SimpleNamespace(args=args, **kw)


class WarningTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.app = FakeApp()
        self.conf = self.app.engine.config
        self.conf.disclaimer_accepted = True
        self.app.t = lambda key, **_kw: key
        self.pg = phone_gps.PhoneGps(self.app)
        self.opened = []

        async def open_app_settings():
            self.opened.append(True)

        self.pg.geo = types.SimpleNamespace(open_app_settings=open_app_settings)
        self.precise = False
        flet = types.SimpleNamespace(Icons=mock.MagicMock(), Colors=mock.MagicMock(), TextAlign=mock.MagicMock(),
                                     **{n: _control for n in ("AlertDialog", "Icon", "Text", "TextButton", "FilledButton")})
        for patch in (mock.patch.dict(sys.modules, {"flet": flet}),
                      mock.patch.object(precise_location, "allowed", lambda _android=False: self.precise)):
            patch.start()
            self.addCleanup(patch.stop)

    async def look(self):
        self.pg.look_precise()
        await asyncio.sleep(0.01)

    async def test_said_once_and_again_after_it_was_precise(self):
        await self.look()
        self.assertTrue(self.pg.rough and self.conf.rough_told)
        self.assertEqual(len(self.app.dialogs), 1)
        self.app.dialogs[0].actions[1].on_click(None)
        await asyncio.sleep(0.01)
        self.assertEqual((self.app.dialogs, self.opened), ([], [True]))
        await self.look()
        self.assertEqual(self.app.dialogs, [])  # still shown by the lamp and the button, not said again
        self.assertTrue(self.pg.rough)
        self.precise = True
        await self.look()
        self.assertFalse(self.pg.rough or self.conf.rough_told)
        self.precise = False
        await self.look()
        self.assertEqual(len(self.app.dialogs), 1)

    async def test_no_settings_to_open_before_the_first_start(self):
        self.pg.geo = None
        await self.pg.open_settings()
        self.assertEqual(self.opened, [])

    async def test_nothing_when_precise_unknown_or_another_source(self):
        for precise, source in ((True, "phone"), (None, "phone"), (False, "manual")):
            self.precise, self.conf.gps_source = precise, source
            await self.look()
            self.assertFalse(self.pg.rough or self.app.dialogs or self.conf.rough_told)

    async def test_waits_for_the_first_start_and_not_said_when_switched_on_meanwhile(self):
        self.app.covered = True
        with mock.patch.object(phone_gps.asyncio, "sleep", _soon):
            self.pg.look_precise()
            self.pg.look_precise()  # one waiting is enough
            await _sleep(0.02)
            self.assertEqual(self.app.dialogs, [])
            self.precise = True
            self.pg.look_precise()
            self.app.covered = False
            await _sleep(0.02)
        self.assertEqual(self.app.dialogs, [])
        self.assertIsNone(self.pg._telling_rough)

    async def test_no_last_known_position_from_an_iphone_with_an_approximate_one(self):
        """iOS may not answer that question then, and the whole app stands still."""
        asked = []

        async def last():
            asked.append("last")

        async def current(_configuration):
            asked.append("current")

        self.pg.geo = types.SimpleNamespace(get_last_known_position=last, get_current_position=current)
        ft = types.SimpleNamespace(Duration=lambda **_kw: None)
        fg = types.SimpleNamespace(GeolocatorConfiguration=lambda **_kw: None, GeolocatorPositionAccuracy=mock.MagicMock())
        for ios, rough, expected in ((True, True, ["current"]), (True, False, ["last", "current"]),
                                     (False, True, ["last", "current"])):
            asked.clear()
            self.app.ios, self.pg._rough = ios, rough
            await self.pg._first_fix(ft, fg)
            self.assertEqual(asked, expected)

    async def test_looked_at_again_back_on_screen(self):
        self.pg.running = True
        with mock.patch.object(self.pg, "check", lambda: None):
            self.pg.screen_changed()
        self.assertTrue(self.pg.rough)


@unittest.skipIf(importlib.util.find_spec("flet") is None, "flet is not installed")
class SettingsTest(unittest.TestCase):
    def test_said_in_my_location_as_long_as_it_is_approximate(self):
        from aprs_kiss_app.views import settings  # noqa: PLC0415

        phone = types.SimpleNamespace(rough=True)
        view = types.SimpleNamespace(
            t=lambda key, **_kw: key, app=types.SimpleNamespace(phone_gps=phone),
            gps_now=types.SimpleNamespace(), gps_rough=types.SimpleNamespace(visible=False),
            engine=types.SimpleNamespace(config=types.SimpleNamespace(gps_source="phone"), gps_fix=lambda: None,
                                         status=lambda: {}))
        settings.SettingsView._show_gps_now(view)
        self.assertTrue(view.gps_rough.visible)
        phone.rough = False
        settings.SettingsView._show_gps_now(view)
        self.assertFalse(view.gps_rough.visible)


_sleep = asyncio.sleep


async def _soon(_seconds):
    await _sleep(0.001)


if __name__ == "__main__":
    unittest.main()
