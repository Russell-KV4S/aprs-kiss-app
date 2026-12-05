"""The OTA log to QRZ and eQSL: the answers read, QSOs marked once taken, the secrets kept out of errors."""

import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from aprs_kiss_core import logupload, ota  # noqa: E402
from aprs_kiss_core.config import Config  # noqa: E402
from aprs_kiss_core.engine import Engine  # noqa: E402


class AnswerTest(unittest.TestCase):
    def test_qrz(self):
        self.assertEqual(logupload.parse_qrz("RESULT=OK&LOGID=12&COUNT=1"), "added")
        self.assertEqual(logupload.parse_qrz(
            "STATUS=FAIL&REASON=Unable to add QSO to database: duplicate&EXTENDED="), "duplicate")
        with self.assertRaisesRegex(logupload.Rejected, "wrong station"):
            logupload.parse_qrz("RESULT=FAIL&REASON=wrong station_callsign")
        for body in ("RESULT=AUTH&REASON=invalid api key", "<html>"):
            with self.assertRaises(logupload.UploadError) as caught:
                logupload.parse_qrz(body)
            self.assertNotIsInstance(caught.exception, logupload.Rejected)

    def test_eqsl(self):
        self.assertEqual(logupload.parse_eqsl("Result: 1 out of 1 records added<BR>"), "added")
        self.assertEqual(logupload.parse_eqsl(
            "Warning: Y=2026 M=12 D=04 Bad record: Duplicate<BR>\nResult: 0 out of 1 records added"), "duplicate")
        with self.assertRaisesRegex(logupload.Rejected, "Bad Band"):
            logupload.parse_eqsl("Warning: Y=2026 M=12 D=04 Bad Band/Freq: x<BR>Result: 0 out of 1 records added")
        with self.assertRaisesRegex(logupload.UploadError, "No match") as caught:
            logupload.parse_eqsl("Error: No match on eQSL_User/eQSL_Pswd<BR>")
        self.assertNotIsInstance(caught.exception, logupload.Rejected)

    def test_secret_not_in_error(self):
        with mock.patch.object(logupload.urllib.request, "urlopen", side_effect=OSError("bad SECRET1")):
            for send in (lambda: logupload.send_qrz("<EOR>", "SECRET1", "t/1"),
                         lambda: logupload.send_eqsl("<EOR>", "N0CALL", "SECRET1", "t/1")):
                with self.assertRaises(logupload.UploadError) as caught:
                    send()
                self.assertNotIn("SECRET1", str(caught.exception))


class UploadTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.config = Config(callsign="N0CALL-7", qrz_key="k", eqsl_password="p").validate()
        self.eng = Engine(self.config, pathlib.Path(self.dir.name))
        self.eng.ota_log = [ota.qso(1000.0 + i, "chase", f"N{i}CALL") for i in range(5)]

    async def test_marked_and_not_sent_again(self):
        with mock.patch.object(logupload, "send_qrz", side_effect=["added", "duplicate", "added", "added", "added"]) as send:
            got = await self.eng.ota_upload("qrz", "2m")
            self.assertEqual((got["sent"], got["dup"], got["failed"], got["error"]), (4, 1, 0, ""))
            self.assertEqual((await self.eng.ota_upload("qrz", "2m"))["sent"], 0)
        self.assertEqual(send.call_count, 5)
        self.assertIn("<BAND:2>2m ", send.call_args[0][0])
        self.assertEqual(len(self.eng.ota_pending("eqsl")), 5)  # each service on its own

    async def test_eqsl_user_is_the_callsign(self):
        with mock.patch.object(logupload, "send_eqsl", return_value="added") as send:
            await self.eng.ota_upload("eqsl", "70cm")
        self.assertEqual(send.call_args[0][1:3], ("N0CALL", "p"))

    async def test_stops(self):
        with mock.patch.object(logupload, "send_qrz", side_effect=logupload.UploadError("no net")) as send:
            self.assertEqual((await self.eng.ota_upload("qrz", "2m"))["error"], "no net")
        self.assertEqual(send.call_count, 1)
        with mock.patch.object(logupload, "send_qrz", side_effect=logupload.Rejected("no")) as send:
            self.assertEqual((await self.eng.ota_upload("qrz", "2m"))["failed"], 3)
        self.assertEqual(len(self.eng.ota_pending("qrz")), 5)

    async def test_without_login(self):
        self.config.qrz_key = ""
        with mock.patch.object(logupload, "send_qrz") as send:
            await self.eng.ota_upload("qrz", "2m")
        send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
