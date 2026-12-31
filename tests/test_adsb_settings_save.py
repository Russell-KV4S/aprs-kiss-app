"""Settings › ADS-B aircraft: a Save that switches it on or off builds the screens again (More › Aircraft comes or
goes) – the section is opened and scrolled to again, not left folded."""

import importlib.util
import types
import unittest
from unittest import mock

from aprs_kiss_core.config import Config


@unittest.skipIf(importlib.util.find_spec("flet") is None, "flet is not installed")
class AdsbSaveTest(unittest.IsolatedAsyncioTestCase):
    async def save(self, before, after, screen="settings", **how):
        """A Save with the source changed; how many times the new Settings screen opened its ADS-B section."""
        from aprs_kiss_app.views.settings import SettingsView  # noqa: PLC0415

        conf = Config(callsign="N0CALL", adsb_source=before).validate()
        view = mock.Mock(prof_rows=[])
        view.engine.config = conf
        view._form.return_value = ("N0CALL", {**conf.to_dict(), "adsb_source": after})
        view.travel.problem.return_value = ""
        view.app.apply_config = mock.AsyncMock()
        view.app.current_key = screen
        new = types.SimpleNamespace(open_adsb=mock.AsyncMock())
        view.app.view.return_value = new
        self.assertTrue(await SettingsView._save(view, None, **how))
        view.app.apply_config.assert_awaited_once()
        return new.open_adsb.await_count

    async def test_switched_on_or_off(self):
        self.assertEqual(await self.save("off", "local"), 1)
        self.assertEqual(await self.save("local", "off"), 1)

    async def test_nothing_moves_when_the_screens_stay(self):
        self.assertEqual(await self.save("off", "off"), 0)
        self.assertEqual(await self.save("local", "airplanes_live"), 0)

    async def test_not_when_leaving_settings(self):
        self.assertEqual(await self.save("off", "local", stay=False), 0)
        self.assertEqual(await self.save("off", "local", screen="tak"), 0)

    async def test_opened_and_scrolled_to(self):
        from aprs_kiss_app.views import settings  # noqa: PLC0415

        view = mock.Mock(adsb_tile=types.SimpleNamespace(expanded=False))
        view.form.scroll_to = mock.AsyncMock()
        with mock.patch.object(settings.asyncio, "sleep", new=mock.AsyncMock()):
            await settings.SettingsView.open_adsb(view)
        self.assertTrue(view.adsb_tile.expanded)
        view.app.update_shown.assert_called_once()
        self.assertEqual(view.form.scroll_to.await_args.kwargs["scroll_key"], settings.ADSB_KEY)

    def test_the_distance_left_as_shown_is_not_a_change(self):
        from aprs_kiss_app.views import settings  # noqa: PLC0415

        view = mock.Mock()
        view.engine.config = Config(adsb_radius_km=100.0)
        with mock.patch.object(settings.units, "current", settings.units.Units("mi")):
            view.adsb_radius.value = "96.56"  # shown as 60 mi
            self.assertEqual(settings.SettingsView._adsb_radius_km(view), "100.0")
            view.adsb_radius.value = "8.05"  # 5 mi chosen
            self.assertEqual(settings.SettingsView._adsb_radius_km(view), "8.05")


if __name__ == "__main__":
    unittest.main()
