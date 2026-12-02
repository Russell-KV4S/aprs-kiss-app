"""macOS Bluetooth serial ports that stay silent get a hint (issue #6)."""

import unittest

from aprs_kiss_core.connection import KissConnection, TncSettings, mac_bluetooth_port


class MacBluetoothPortTest(unittest.TestCase):
    def test_which_ports(self):
        self.assertTrue(mac_bluetooth_port("serial", "/dev/cu.ICOMBTID-5200", "darwin"))
        self.assertTrue(mac_bluetooth_port("serial", "/dev/cu.TH-D75", "darwin"))
        for device in ("/dev/cu.usbserial-1420", "/dev/cu.usbmodem14201", "/dev/cu.SLAB_USBtoUART",
                       "/dev/cu.wchusbserial1410", "/dev/cu.Bluetooth-Incoming-Port", "/dev/tty.ICOMBTID-5200"):
            self.assertFalse(mac_bluetooth_port("serial", device, "darwin"), device)
        self.assertFalse(mac_bluetooth_port("serial", "/dev/cu.ICOMBTID-5200", "linux"))
        self.assertFalse(mac_bluetooth_port("tcp", "/dev/cu.ICOMBTID-5200", "darwin"))

    def test_bytes_counted(self):
        conn = KissConnection(TncSettings(kind="tcp"), lambda _f: None)
        self.assertEqual(conn.bytes_in, 0)


if __name__ == "__main__":
    unittest.main()
