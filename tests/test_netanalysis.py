"""How the stations reach us: radio directly, through digipeaters, through an iGate, the internet only."""

import unittest

from aprs_kiss_core import netanalysis as na

NOW = 1_800_000_000.0


def entry(call, path, rf=None, is_=None, **more):
    e = {"call": call, "path": path, "count": 1, "last_heard": max(rf or 0, is_ or 0)}
    if rf:
        e["last_rf"] = rf
    if is_:
        e["last_is"] = is_
    e.update(more)
    return e


HEARD = {e["call"]: e for e in (
    entry("N1CALL", ["WIDE1-1", "WIDE2-1"], rf=NOW - 60),
    entry("N2CALL-9", ["DIGI1*", "WIDE1*", "WIDE2-1"], rf=NOW - 120, is_=NOW - 110),
    entry("N3CALL", ["DIGI2*", "DIGI1*"], rf=NOW - 300, latitude=49.7, longitude=13.4),
    entry("N4CALL", ["WIDE1*", "WIDE2-1"], rf=NOW - 30),
    entry("N5CALL", ["TCPIP*"], rf=NOW - 50, gated_by="IGATE1"),
    entry("N6CALL", ["DIGI1*", "WIDE2*", "qAR", "IGATE2"], is_=NOW - 40),
    entry("N7CALL", ["TCPIP*", "qAC", "T2TEST"], is_=NOW - 20),
    entry("N8CALL", ["WIDE1-1"], rf=NOW - 7200),  # too long ago for an hour
    entry("N9CALL", ["DIGI1*"], rf=NOW - 7200, is_=NOW - 100),  # by radio long ago, now only the internet
    entry("OK1SIM-7", [], rf=NOW - 10),  # ourselves
    entry("PLACE", [], rf=NOW - 10, object_of="N1CALL"),  # an object
)}


class NetAnalysisTest(unittest.TestCase):
    def setUp(self):
        self.a = na.analyze(HEARD, "OK1SIM-9", now=NOW, seconds=3600)
        self.rows = {r["call"]: r for r in self.a["rows"]}

    def test_categories(self):
        got = {c: r["category"] for c, r in self.rows.items()}
        self.assertEqual(got, {"N1CALL": "direct", "N2CALL-9": "digi", "N3CALL": "digi", "N4CALL": "digi",
                               "N5CALL": "rf_igate", "N6CALL": "gated", "N7CALL": "internet", "N9CALL": "gated"})
        self.assertEqual(self.a["counts"], {"direct": 1, "digi": 3, "rf_igate": 1, "gated": 2, "internet": 1})
        self.assertEqual((self.a["total"], self.a["rf_only"]), (8, 4))

    def test_paths_back(self):
        self.assertEqual(self.rows["N3CALL"]["reply_path"], "DIGI1,DIGI2")
        self.assertEqual(self.rows["N3CALL"]["hops"], 2)
        self.assertEqual(self.rows["N2CALL-9"]["reply_path"], "DIGI1")
        self.assertEqual(self.rows["N4CALL"]["reply_path"], "WIDE1-1")  # a digipeater known by its alias only
        self.assertEqual(self.rows["N1CALL"]["reply_path"], "")
        self.assertEqual(self.rows["N5CALL"]["igate"], "IGATE1")
        self.assertEqual((self.rows["N6CALL"]["igate"], self.rows["N6CALL"]["digis"]), ("IGATE2", ["DIGI1"]))
        self.assertTrue(self.rows["N2CALL-9"]["also_internet"])
        self.assertFalse(self.rows["N1CALL"]["also_internet"])

    def test_digipeaters_and_order(self):
        self.assertEqual(self.a["digis"][0], ("DIGI1", 2))
        self.assertEqual([r["category"] for r in self.a["rows"]][:2], ["direct", "digi"])
        everything = na.analyze(HEARD, "OK1SIM", now=NOW, seconds=None)
        self.assertEqual(everything["counts"]["direct"], 2)  # N8CALL too

    def test_reply_path_of_aliases(self):
        self.assertEqual(na.reply_path(["(WIDE1)", "(WIDE2)", "(WIDE2)"]), "WIDE1-1,WIDE2-2")
        self.assertEqual(na.reply_path([]), "")

    def test_csv(self):
        text = na.to_csv(self.a["rows"])
        lines = text.strip().splitlines()
        self.assertTrue(lines[0].startswith("call,category,hops"))
        self.assertEqual(len(lines), 9)
        self.assertIn("N3CALL,digi,2,DIGI2 DIGI1,,\"DIGI1,DIGI2\"", text)


if __name__ == "__main__":
    unittest.main()
