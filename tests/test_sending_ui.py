"""The window while our position goes out: first of all, until the packet is on the air, then how it went."""

import asyncio
import time
import types
import unittest
from unittest import mock

from aprs_kiss_core.station import TransmitRefused

try:
    from aprs_kiss_app import sending_ui
except ImportError:  # the CI's core-only install has no Flet
    sending_ui = None


class App:
    air_until = 0.0

    def __init__(self, tx=True, position=(49.7, 13.3), fail=None, missed="", air=0.0):
        self.did, self.shown = [], None

        async def send():
            self.did.append("send")
            await asyncio.sleep(0.05)  # a slow link
            if fail:
                raise fail
            self.engine.station.rf_missed = missed
            self.air_until = time.monotonic() + air

        class T:
            def __call__(self, key, **k):
                return key + "".join(f" {v}" for v in k.values())

            def error(self, text):
                return text and f"<{text}>"

        self.t = T()
        self.engine = types.SimpleNamespace(
            station=types.SimpleNamespace(tx_enabled=tx, rf_missed=""), send_position=send,
            my_position=lambda: (self.did.append("position"), position)[1])

    def show_dialog(self, dialog):
        self.did.append("window")
        dialog.open, self.shown = True, dialog

    def close_dialog(self, dialog):
        dialog.open = False

    def toast(self, text, error=False):
        self.did.append((text, error))

    def words(self):
        _sign, title, detail, close = self.shown.content.controls
        return title.value, detail.value, close.visible


@unittest.skipIf(sending_ui is None, "flet is not installed")
class SendingWindowTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        for name, value in (("DRAW_SECONDS", 0.01), ("LEAST_SECONDS", 0.02), ("DONE_SECONDS", 0.02)):
            patch = mock.patch.object(sending_ui, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    async def test_the_window_comes_before_anything_else(self):
        app = App()
        task = asyncio.ensure_future(sending_ui.send_position(app))
        await asyncio.sleep(0)
        self.assertEqual(app.did, ["window"])
        self.assertEqual(app.words(), ("position_sending", "", False))
        await task
        self.assertEqual(app.did, ["window", "position", "send"])

    async def test_stays_until_the_packet_is_on_the_air(self):
        app = App(air=0.3)
        task = asyncio.ensure_future(sending_ui.send_position(app))
        await asyncio.sleep(0.2)  # handed over long ago, still transmitting
        self.assertEqual((app.shown.open, app.words()[0]), (True, "position_sending"))
        with mock.patch.object(sending_ui.SendingWindow, "close", lambda _s: None):  # as it was before it closed
            await task
        self.assertEqual(app.words(), ("position_sent", "via_radio", False))

    async def test_closes_by_itself_when_all_is_well(self):
        app = App(tx=False)
        await sending_ui.send_position(app)
        self.assertFalse(app.shown.open)
        self.assertEqual(app.words(), ("position_sent", "via_internet", False))

    async def test_a_failure_stays_with_its_reason(self):
        off = TransmitRefused("Transmitting is switched off")
        for app, why in ((App(tx=False, fail=off), "tx_off"),
                         (App(fail=TransmitRefused("Transmit limit reached")), "<Transmit limit reached>"),
                         (App(fail=ConnectionError("KISS TNC is not connected")), "<KISS TNC is not connected>"),
                         (App(position=None), "position_hint"),
                         (App(fail=OSError()), "OSError")):
            await sending_ui.send_position(app)
            self.assertEqual((app.shown.open, app.words()), (True, ("not_sent", app.words()[1], True)))
            self.assertIn(why, app.words()[1])

    async def test_an_unexpected_error_ends_it_too(self):
        app = App(fail=RuntimeError("odd"))
        with self.assertLogs("aprs_kiss_app.sending_ui", "ERROR"):
            await sending_ui.send_position(app)
        self.assertEqual(app.words(), ("not_sent", "odd", True))

    async def test_internet_only_with_transmitting_on_says_so(self):
        app = App(missed="KISS TNC is not connected")
        await sending_ui.send_position(app)
        self.assertEqual((app.shown.open, app.words()),
                         (True, ("position_sent", "position_only_net <KISS TNC is not connected>", True)))

    async def test_closed_meanwhile_the_end_is_a_message_bar(self):
        app = App(fail=ConnectionError("gone"))
        task = asyncio.ensure_future(sending_ui.send_position(app))
        await asyncio.sleep(0.03)
        app.shown.open = False
        await task
        self.assertEqual(app.did[-1], ("not_sent: <gone>", True))

    async def test_a_second_tap_sends_nothing_more(self):
        app = App()
        await asyncio.gather(sending_ui.send_position(app), sending_ui.send_position(app))
        self.assertEqual(app.did.count("send"), 1)
        await sending_ui.send_position(app)  # and later it works again
        self.assertEqual(app.did.count("send"), 2)


if __name__ == "__main__":
    unittest.main()
