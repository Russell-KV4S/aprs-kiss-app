"""The title bar's dark variant: only on Linux with X11, never in the app's way."""

import os
import pathlib
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
try:
    from aprs_kiss_app import titlebar  # noqa: E402
except ImportError as err:  # the package needs Flet; CI's Tests run without it
    raise unittest.SkipTest(str(err)) from None


class TitleBarTest(unittest.TestCase):
    def test_not_on_wayland_or_without_a_display(self):
        with mock.patch.dict(os.environ, {"DISPLAY": ":0", "XDG_SESSION_TYPE": "wayland"}):
            self.assertFalse(titlebar.usable())
            self.assertFalse(titlebar.set_dark(True))
        with mock.patch.dict(os.environ, {"XDG_SESSION_TYPE": "x11"}, clear=True):
            self.assertFalse(titlebar.usable())

    def test_no_libx11(self):
        with mock.patch.dict(os.environ, {"DISPLAY": ":0", "XDG_SESSION_TYPE": "x11"}), \
                mock.patch.object(titlebar.sys, "platform", "linux"), \
                mock.patch.object(titlebar, "_x11", side_effect=OSError("no libX11")):
            self.assertFalse(titlebar.set_dark(True))


if __name__ == "__main__":
    unittest.main()
