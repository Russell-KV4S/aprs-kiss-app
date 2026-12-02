"""BBS SERVER's tabs: its files checked before they are written, users managed, a running BBS taking the changes."""

import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from aprs_kiss_core.bbs import BbsConfigError, BbsServer  # noqa: E402
from aprs_kiss_core.bbs import storage  # noqa: E402


class FilesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = pathlib.Path(tmp.name)
        storage.prepare_folder(self.folder, "cs")

    def test_broken_settings_are_never_written(self):
        before = (self.folder / "bbs.toml").read_text(encoding="utf-8")
        with self.assertRaises(BbsConfigError) as err:
            storage.save_file(self.folder, "bbs.toml", '[bbs]\nname = "x\n')
        self.assertIn("line", str(err.exception))
        with self.assertRaises(BbsConfigError):
            storage.save_file(self.folder, "bbs.toml", '[access]\nmode = "some"\n')
        with self.assertRaises(BbsConfigError):
            storage.save_file(self.folder, "users.toml", "[users\n")
        self.assertEqual((self.folder / "bbs.toml").read_text(encoding="utf-8"), before)

    def test_texts_and_settings_saved(self):
        storage.save_file(self.folder, "welcome.txt", "Ahoj {name}!\r\n")
        self.assertEqual((self.folder / "welcome.txt").read_text(encoding="utf-8"), "Ahoj {name}!\n")
        storage.save_file(self.folder, "bbs.toml", '[bbs]\nname = "Test BBS"\n')
        self.assertEqual(storage.load_settings(self.folder).name, "Test BBS")
        with self.assertRaises(BbsConfigError):
            storage.save_file(self.folder, "../evil.txt", "x")

    def test_defaults(self):
        self.assertIn("[access]", storage.default_text("bbs.toml", "en"))
        self.assertIn("Nápověda", storage.default_text("welcome.txt", "cs"))
        self.assertNotIn("[users.", storage.default_text("users.toml"))

    def test_fill(self):
        self.assertEqual(storage.fill("Hi {name} on {bbs}", {"name": "N0CALL", "bbs": "N0CALL-1"}), "Hi N0CALL on N0CALL-1")
        self.assertEqual(storage.fill("Hi {nme}", {"name": "N0CALL"}), "Hi {nme}")  # a typo: left as it is

    def test_users_added_and_removed(self):
        users = storage.Users(self.folder)
        users.add("n0call-7").sysop = True
        users.add("N1CALL")
        users.save()
        again = storage.Users(self.folder)
        self.assertEqual(sorted(again.users), ["N0CALL", "N1CALL"])
        self.assertTrue(again.get("N0CALL").sysop)
        self.assertTrue(again.remove("N1CALL-3"))
        self.assertFalse(again.remove("N1CALL"))


class RunningBbsTest(unittest.TestCase):
    def test_reload_takes_settings_and_users(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = pathlib.Path(tmp.name)
        bbs = BbsServer(folder, "N0CALL-1", "1.0", lambda *_a: None, lambda *_a: None)
        self.assertTrue(bbs.allowed("N1CALL-5"))
        storage.update_settings(folder, {("access", "mode"): "list", ("access", "deny"): ["N2CALL"]})
        users = storage.Users(folder)
        users.add("N1CALL")
        users.save()
        bbs.reload()
        self.assertTrue(bbs.allowed("N1CALL-5"))
        self.assertFalse(bbs.allowed("N3CALL"))
        self.assertFalse(bbs.allowed("N2CALL"))
        self.assertTrue(bbs.allowed("N0CALL"))  # the sysop always
        values = bbs.values(storage.User("N1CALL", name="Jan"))
        self.assertEqual((values["name"], values["bbs"], values["total"]), ("Jan", "N0CALL-1", 0))


class DenyListTest(unittest.TestCase):
    def test_typed_callsigns(self):
        try:
            from aprs_kiss_app.views.bbs_config import deny_list
        except ImportError:
            self.skipTest("flet is not installed")
        self.assertEqual(deny_list("n0call-7, N1CALL;n0call\nN2CALL"), ["N0CALL", "N1CALL", "N2CALL"])
        self.assertEqual(deny_list(" , "), [])


if __name__ == "__main__":
    unittest.main()
