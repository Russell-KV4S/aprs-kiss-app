"""App.pop_dialog closes the newest dialog, not a message bar shown over it (a toast, the update notice)."""

import pathlib
import sys
import types
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

try:
    import flet as ft  # noqa: E402

    from aprs_kiss_app.app import App  # noqa: E402
except ImportError:
    raise unittest.SkipTest("flet is not installed")


class PopDialogTest(unittest.TestCase):
    def setUp(self):
        self.stack = []
        page = types.SimpleNamespace(_dialogs=types.SimpleNamespace(controls=self.stack))
        self.app = types.SimpleNamespace(page=page)
        self.app.close_dialog = lambda d: App.close_dialog(self.app, d)

    def show(self, dialog):
        dialog.open = True
        dialog.update = lambda: None  # not on a page here
        self.stack.append(dialog)
        return dialog

    def test_a_toast_over_the_dialog_is_left_alone(self):
        dialog = self.show(ft.AlertDialog(title=ft.Text("list")))
        toast = self.show(ft.SnackBar(ft.Text("saved")))
        self.assertIs(App.pop_dialog(self.app), dialog)
        self.assertFalse(dialog.open)
        self.assertTrue(toast.open)  # it goes by itself

    def test_the_newest_dialog_first_and_none_left(self):
        first, second = self.show(ft.AlertDialog()), self.show(ft.AlertDialog())
        self.assertIs(App.pop_dialog(self.app), second)
        self.assertIs(App.pop_dialog(self.app), first)
        self.assertIsNone(App.pop_dialog(self.app))


if __name__ == "__main__":
    unittest.main()
