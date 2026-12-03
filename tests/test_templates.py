"""Message templates shared by every message field."""

import time
import unittest

from aprs_kiss_core import templates


class TemplatesTest(unittest.TestCase):
    def test_list(self):
        self.assertEqual(templates.templates("", "73 de {me}\nQRX {remote}"),
                         ["73 de {me}", "QRX {remote}", *templates.DEFAULTS[1:]])  # old quick texts kept first
        self.assertEqual(templates.templates("A\n\n B "), ["A", "B"])
        self.assertEqual(templates.templates("\n"), [])  # emptied on purpose: no defaults

    def test_fill(self):
        now = time.mktime((2026, 12, 3, 9, 5, 0, 0, 0, -1))
        ctx = templates.context("OK1SIM-7", "N0CALL-9", "JO70fc", "12 km", now)
        self.assertEqual(templates.fill("{greeting} {call}, {dist} from {grid}, 73 de {me} {time}", ctx),
                         "GM N0CALL-9, 12 km from JO70fc, 73 de OK1SIM-7 09:05")
        self.assertEqual(templates.fill("QRX {remote} {unknown}", ctx), "QRX N0CALL-9 {unknown}")
        self.assertEqual(templates.fill("{call} {dist}", templates.context("OK1SIM")), "… …")
        self.assertRegex(templates.fill("{utc}", ctx), r"^\d{4}z$")

    def test_greeting(self):
        self.assertEqual([templates.greeting(h) for h in (3, 4, 11, 12, 17, 18, 23)],
                         ["GE", "GM", "GM", "GA", "GA", "GE", "GE"])


if __name__ == "__main__":
    unittest.main()
