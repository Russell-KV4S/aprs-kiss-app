"""An Icom's serial port gets 38400 baud suggested (what worked with some of them); other ports keep theirs."""

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

try:
    from aprs_kiss_app.views.settings import suggested_baud  # noqa: E402
except ImportError:
    raise unittest.SkipTest("flet is not installed")


class IcomBaudTest(unittest.TestCase):
    def test_icom_port(self):
        self.assertEqual(suggested_baud("/dev/cu.ICOMBTID-5200"), "38400")
        self.assertEqual(suggested_baud("COM7", "COM7 – Icom Inc. IC-705"), "38400")

    def test_other_ports(self):
        for device in ("/dev/ttyUSB0", "/dev/cu.usbserial-1420", "COM3", ""):
            self.assertIsNone(suggested_baud(device), device)


if __name__ == "__main__":
    unittest.main()
