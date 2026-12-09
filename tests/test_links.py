import unittest

from aprs_kiss_core.links import split_links


class LinksTest(unittest.TestCase):
    def test_links(self):
        self.assertEqual(split_links("viz https://aprs.fi/OK1SIM, pozdrav"),
                         [("viz ", None), ("https://aprs.fi/OK1SIM", "https://aprs.fi/OK1SIM"), (", pozdrav", None)])
        self.assertEqual(split_links("www.ok1sim.cz."), [("www.ok1sim.cz", "https://www.ok1sim.cz"), (".", None)])
        self.assertEqual(split_links("(http://x.org/a_(b))"),
                         [("(", None), ("http://x.org/a_(b)", "http://x.org/a_(b)"), (")", None)])

    def test_no_links(self):
        self.assertEqual(split_links("73 de OK1SIM, 145.500"), [("73 de OK1SIM, 145.500", None)])
        self.assertEqual(split_links(""), [])
        self.assertEqual(split_links("javascript:alert(1) ftp://x.cz"), [("javascript:alert(1) ftp://x.cz", None)])
        for plain in ("KV4S-9 EM63qi. 13.3776", "see app.py and README.md", "mail ok1sim@ok1sim.cz",
                      "v2.6.0 at 144.390", "ok.then"):
            self.assertEqual(split_links(plain), [(plain, None)], plain)

    def test_bare_addresses(self):
        """Bots leave out https:// (the APRS OTA bot: "aprsota.org/KV4S"); a known ending makes it a link."""
        self.assertEqual(split_links("KV4S is on the air from EM63qi. aprsota.org/KV4S"),
                         [("KV4S is on the air from EM63qi. ", None),
                          ("aprsota.org/KV4S", "https://aprsota.org/KV4S")])
        self.assertEqual(split_links("look on aprs.fi."),
                         [("look on ", None), ("aprs.fi", "https://aprs.fi"), (".", None)])
        self.assertEqual(split_links("You earned First plan kept! aprsota.org/KV4S"),
                         [("You earned First plan kept! ", None), ("aprsota.org/KV4S", "https://aprsota.org/KV4S")])


if __name__ == "__main__":
    unittest.main()
