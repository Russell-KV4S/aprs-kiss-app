"""Who hears us: digipeaters from the path of our packet heard back, iGates from APRS-IS."""

import unittest

from aprs_kiss_core.hearing import Hearing, digipeaters, igate


class HearingTest(unittest.TestCase):
    def test_paths(self):
        self.assertEqual(digipeaters(["OK0BR-1*", "WIDE2-1"]), ["OK0BR-1"])
        self.assertEqual(digipeaters(["OK0BAD-2*", "OK0BR-1*", "WIDE2*"]), ["OK0BAD-2", "OK0BR-1"])
        self.assertEqual(digipeaters(["OK0BAD-2", "WIDE1*", "WIDE2-1"]), ["OK0BAD-2"])  # TNC2: only the last marked
        self.assertEqual(digipeaters(["WIDE1*", "WIDE2-1"]), ["(WIDE1)"])  # a digipeater that hides its call
        self.assertEqual(digipeaters(["WIDE1-1", "WIDE2-1"]), [])  # not repeated yet
        self.assertEqual(igate(["WIDE1-1", "qAR", "OK1KPL-10"]), "OK1KPL-10")
        self.assertIsNone(igate(["TCPIP*", "qAC", "T2CZECH"]))  # sent over the internet: no iGate

    def test_summary(self):
        h = Hearing()
        h.sent_packet("=4945.00N/01322.00E-", now=100)
        h.sent_packet(">status", now=200)
        self.assertEqual(h.heard_by_radio("=4945.00N/01322.00E-", ["OK0BR-1*", "WIDE2-1"], now=103), ["OK0BR-1"])
        h.heard_by_radio("=4945.00N/01322.00E-", ["OK0BR-1*", "OK0BAD-2*"], now=105)
        self.assertEqual(h.heard_on_internet("=4945.00N/01322.00E-", ["WIDE1-1", "qAR", "OK1KPL-10"], now=106),
                         "OK1KPL-10")
        self.assertEqual(h.heard_by_radio("something else", ["OK0BR-1*"], now=107), [])  # not ours
        s = h.summary(now=300)
        self.assertEqual((s["sent"], s["heard"]), (2, 1))
        self.assertEqual(s["digis"]["OK0BR-1"]["count"], 1)  # one packet of ours (heard twice)
        self.assertEqual(sorted(s["digis"]), ["OK0BAD-2", "OK0BR-1"])
        self.assertEqual(list(s["igates"]), ["OK1KPL-10"])
        self.assertEqual(h.summary(seconds=50, now=300)["sent"], 0)


if __name__ == "__main__":
    unittest.main()
