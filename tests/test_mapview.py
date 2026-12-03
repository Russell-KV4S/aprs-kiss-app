"""Where the map opens: the tracker's position, the view it was left in, our position, our country."""

import pathlib
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

try:
    from aprs_kiss_app.views import map as map_view  # noqa: E402
except ImportError:
    map_view = None
from aprs_kiss_core import countryview  # noqa: E402
from aprs_kiss_core.config import Config  # noqa: E402

HERE = (50.0, 14.0)


class OpeningViewTest(unittest.TestCase):
    @unittest.skipIf(map_view is None, "flet is not installed")
    def test_saved_view_wins_without_the_tracker(self):
        conf = Config(map_view="-23.55,-46.63,12.5")
        self.assertEqual(map_view.opening_view(conf, HERE), ((-23.55, -46.63), 12.5))

    @unittest.skipIf(map_view is None, "flet is not installed")
    def test_tracker_follows_us(self):
        conf = Config(map_view="-23.55,-46.63,12.5", tracker_on=True)
        self.assertEqual(map_view.opening_view(conf, HERE), (HERE, 10))

    @unittest.skipIf(map_view is None, "flet is not installed")
    def test_our_position_then_our_country(self):
        self.assertEqual(map_view.opening_view(Config(), HERE), (HERE, 10))
        with mock.patch("aprs_kiss_app.i18n.system_country", return_value="BR"):
            self.assertEqual(map_view.opening_view(Config(), None), ((-14.2, -51.9), 4))
        with mock.patch("aprs_kiss_app.i18n.system_country", return_value=None):
            self.assertEqual(map_view.opening_view(Config(), None), ((49.8, 15.5), 7))

    @unittest.skipIf(map_view is None, "flet is not installed")
    def test_broken_saved_view_is_ignored(self):
        for text in ("", "abc", "91,0,10", "50,14", "50,14,0"):
            self.assertIsNone(map_view.saved_view(text), text)

    def test_every_country_view_is_on_the_globe(self):
        self.assertGreater(len(countryview.VIEWS), 200)
        for cc, (lat, lon, zoom) in countryview.VIEWS.items():
            self.assertTrue(-90 <= lat <= 90 and -180 <= lon <= 180 and 3 <= zoom <= 8, cc)


if __name__ == "__main__":
    unittest.main()
