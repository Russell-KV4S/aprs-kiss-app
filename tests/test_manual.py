"""The in-app help (aprs_kiss_app.manual): both manuals have the same chapters, search and chapter lookup."""

import unittest

try:
    import flet  # noqa: F401
except ImportError:
    raise unittest.SkipTest("flet is not installed") from None

from aprs_kiss_app import manual
from aprs_kiss_app.i18n import TEXTS


class ManualTest(unittest.TestCase):
    def test_both_languages_have_the_same_chapters(self):
        cs, en = manual.chapters("cs"), manual.chapters("en")
        self.assertGreater(len(en), 25)
        self.assertEqual(len(cs), len(en))
        for (_t1, b1), (_t2, b2) in zip(cs, en):
            self.assertTrue(b1 and b2)

    def test_other_languages_read_english(self):
        self.assertEqual(manual.chapters("de"), manual.chapters("en"))

    def test_search_ignores_accents_and_case(self):
        found = manual.find("cs", "PRIJEM soubor")
        self.assertTrue(found)
        self.assertTrue(all("soubor" in manual.plain(manual.chapters("cs")[i][1]) for i in found))
        self.assertEqual(manual.find("cs", ""), list(range(len(manual.chapters("cs")))))
        self.assertEqual(manual.find("en", "xyzzy"), [])

    def test_settings_chapter(self):
        self.assertTrue(manual.chapters("cs")[manual.settings_chapter("cs")][0].startswith("Nastavení"))
        self.assertTrue(manual.chapters("en")[manual.settings_chapter("en")][0].startswith("Settings"))

    def test_each_settings_block_opens_its_own_chapter(self):
        for lang in ("cs", "en", "de", "uk"):  # German and Ukrainian read the English manual
            texts = TEXTS.get(lang, {})
            for key in manual.SECTION_KEYS:
                title = texts.get(key, TEXTS["en"][key])
                with self.subTest(lang=lang, key=key):
                    i = manual.section_chapter(lang, title)
                    self.assertIsNotNone(i)
                    self.assertIn(TEXTS["cs" if lang == "cs" else "en"][key].split(" (")[0],
                                  manual.chapters(lang)[i][0])
            for literal in ("GPS", "VARA · Data2G"):  # blocks named the same in every language
                self.assertIsNotNone(manual.section_chapter(lang, literal))
        self.assertIsNone(manual.section_chapter("cs", "Nic takového"))

    def test_every_settings_block_has_a_chapter(self):
        titles = [t for t, _b in manual.chapters("cs")]
        for key in ("tnc_section", "station", "priv_section", "trk_section", "digi", "aprsis", "tel_section",
                    "tak", "bbs", "maps_section", "bg_section", "messaging_section", "sounds", "app_section", "api_section"):
            name = TEXTS["cs"][key]
            self.assertTrue(any(name.split(" (")[0] in t for t in titles), name)


if __name__ == "__main__":
    unittest.main()
