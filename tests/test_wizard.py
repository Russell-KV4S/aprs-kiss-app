"""The first start's assistant: what it reads from the fields and the config it makes."""

import pathlib
import sys
import types
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

try:
    from aprs_kiss_app import i18n, wizard  # noqa: E402
except ImportError:
    raise unittest.SkipTest("flet is not installed")
from aprs_kiss_core.config import Config  # noqa: E402


class HelpersTest(unittest.TestCase):
    def test_callsign(self):
        self.assertEqual(wizard.parse_callsign(" n0call-7 "), "N0CALL-7")
        self.assertEqual(wizard.parse_callsign("N0CALL"), "N0CALL")
        for bad in ("", "HELLO", "N0CALL-99", "TOOLONGCALL1"):
            self.assertIsNone(wizard.parse_callsign(bad), bad)

    def test_position(self):
        self.assertEqual(wizard.parse_position("49.7475, 13.3776"), (49.7475, 13.3776))
        lat, lon = wizard.parse_position("jo60uf")
        self.assertAlmostEqual(lat, 50.23, places=1)
        self.assertAlmostEqual(lon, 13.71, places=1)
        self.assertIsNone(wizard.parse_position("somewhere"))
        self.assertIsNone(wizard.parse_position(""))

    def test_server_by_country(self):
        self.assertEqual(wizard.suggested_server("BR"), "soam.aprs2.net")
        self.assertEqual(wizard.suggested_server("us"), "noam.aprs2.net")
        self.assertEqual(wizard.suggested_server("CZ"), "euro.aprs2.net")
        self.assertEqual(wizard.suggested_server(None), "euro.aprs2.net")


def fake_app(mobile=False):
    t = i18n.Translator("en") if hasattr(i18n, "Translator") else None
    return types.SimpleNamespace(t=t or (lambda key, **kw: key), mobile=mobile,
                                 engine=types.SimpleNamespace(config=Config().validate()))


class ConfigTest(unittest.TestCase):
    def test_internet_only(self):
        w = wizard.Wizard(fake_app())
        w.call.value, w.pos.value, w.server.value = "n0call-9", "JO60UF", "euro.aprs2.net"
        conf = w.new_config()
        self.assertEqual(conf.callsign, "N0CALL-9")
        self.assertTrue(conf.has_position)
        self.assertTrue(conf.aprsis_enabled and conf.licence_confirmed and conf.beacon_is)
        self.assertFalse(conf.tnc_enabled)
        self.assertEqual(conf.gps_source, "manual")

    def test_radio_only_with_phone_gps(self):
        w = wizard.Wizard(fake_app(mobile=True))
        w.call.value, w.use_is.value, w.use_tnc.value = "N0CALL-7", False, True
        self.assertEqual(w.source.value, "phone")  # a phone: its GPS offered first
        conf = w.new_config()
        self.assertTrue(conf.tnc_enabled)
        self.assertFalse(conf.aprsis_enabled)
        self.assertFalse(conf.has_position)
        self.assertEqual(conf.gps_source, "phone")


class UsbGpsTest(unittest.TestCase):
    def test_usb_gps_on_a_computer(self):
        w = wizard.Wizard(fake_app())
        self.assertEqual(w.source.value, "manual")
        w.call.value, w.use_is.value = "N0CALL", False
        w.source.value, w.gps_port.value = "usb", "/dev/ttyACM0"
        conf = w.new_config()
        self.assertEqual((conf.gps_source, conf.gps_device), ("usb", "/dev/ttyACM0"))


if __name__ == "__main__":
    unittest.main()
