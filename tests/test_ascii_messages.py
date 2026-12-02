"""Messages without accents (for radios that show only ASCII) and the event when our message is acknowledged."""

import asyncio
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from aprs_kiss_core import aprs, ax25, station  # noqa: E402
from aprs_kiss_core.parser import parse  # noqa: E402


class PlainAsciiTest(unittest.TestCase):
    def test_latin_letters_lose_their_accents(self):
        self.assertEqual(aprs.plain_ascii("Příliš žluťoučký kůň úpěl ďábelské ódy"),
                         "Prilis zlutoucky kun upel dabelske ody")
        self.assertEqual(aprs.plain_ascii("Łódź Grüße Æblegrød"), "Lodz Grusse AEblegrod")

    def test_other_scripts_and_symbols_stay(self):
        self.assertEqual(aprs.plain_ascii("Йой, їжак ½ °C"), "Йой, їжак ½ °C")


class StationTest(unittest.IsolatedAsyncioTestCase):
    async def test_ascii_messages_and_acked(self):
        sent, acked = [], []

        async def send(raw):
            sent.append(ax25.Frame.decode(raw).info.decode("utf-8"))

        st = station.Station(station.StationConfig("N0CALL-7"), send, parse, lambda p: None,
                             lambda m: None, lambda: None, lambda: 1)
        st.tx_enabled = True
        st.on_acked = acked.append
        st.ascii_messages = True
        msg = await st.send_message("N0CALL-9", "Děkuji, čau")
        self.assertEqual(msg.text, "Dekuji, cau")
        self.assertTrue(sent[0].startswith(":N0CALL-9 :Dekuji, cau{"))
        await st.send_info(":BLN1     :Schůzka v úterý", to_is=False)
        self.assertEqual(sent[-1], ":BLN1     :Schuzka v utery")
        await st.send_info("!5000.00N/01400.00E-Plzeň", to_is=False)  # not a message: left as it is
        self.assertEqual(sent[-1], "!5000.00N/01400.00E-Plzeň")

        ack = f":N0CALL-7 :ack{msg.msg_id}".encode()
        st.handle_frame(ax25.Frame(ax25.Address.parse("APRS"), ax25.Address.parse("N0CALL-9"), [], ack).encode())
        await asyncio.sleep(0.05)
        self.assertEqual([m.msg_id for m in acked], [msg.msg_id])
        self.assertEqual(msg.state, "acked")
        st.handle_frame(ax25.Frame(ax25.Address.parse("APRS"), ax25.Address.parse("N0CALL-9"), [], ack).encode())
        await asyncio.sleep(0.05)
        self.assertEqual(len(acked), 1)  # a repeated ack: one sound
        await st.close()

    async def test_accents_stay_by_default(self):
        sent = []

        async def send(raw):
            sent.append(ax25.Frame.decode(raw).info.decode("utf-8"))

        st = station.Station(station.StationConfig("N0CALL-7"), send, parse, lambda p: None,
                             lambda m: None, lambda: None, lambda: 1)
        st.tx_enabled = True
        await st.send_message("N0CALL-9", "Děkuji", want_ack=False)
        self.assertEqual(sent[0], ":N0CALL-9 :Děkuji")
        await st.close()


if __name__ == "__main__":
    unittest.main()
