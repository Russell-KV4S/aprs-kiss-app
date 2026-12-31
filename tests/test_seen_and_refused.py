"""A tap proves that the app is on screen; a refused transmission says the real reason."""

import time
import unittest
from collections import deque
from types import SimpleNamespace

try:
    import flet  # noqa: F401
except ImportError:
    raise unittest.SkipTest("needs flet") from None

from aprs_kiss_app.app import App
from aprs_kiss_app.i18n import Translator
from aprs_kiss_core.station import MAX_TX_PER_10_MIN, Station, TransmitRefused


class TapTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.app = App.__new__(App)
        self.done, self.states = [], []

        async def dispatch(control_id, name, data):
            self.done.append((control_id, name, data))

        self.app.page = SimpleNamespace(session=SimpleNamespace(dispatch_event=dispatch))
        self.app._closing = False
        self.hidden = True
        self.app.screen_hidden = lambda: self.hidden

        def lifecycle(e):
            self.states.append(e.state)
            self.hidden = False

        self.app._lifecycle = lifecycle
        self.app._watch_taps()

    async def test_a_tap_brings_the_screen_back_once(self):
        send = self.app.page.session.dispatch_event
        await send(1, "position_change", None)  # not a person: the map moves by itself
        self.assertEqual(self.states, [])
        await send(2, "click", "x")
        await send(3, "click", None)
        self.assertEqual(self.states, ["resume"])
        self.assertEqual([d[:2] for d in self.done], [(1, "position_change"), (2, "click"), (3, "click")])

    async def test_a_failure_does_not_lose_the_tap(self):
        def broken(_e):
            raise RuntimeError

        self.app._lifecycle = broken
        await self.app.page.session.dispatch_event(2, "click", None)
        self.assertEqual(len(self.done), 1)


class RefusedTest(unittest.TestCase):
    def test_the_real_reason(self):
        station = Station.__new__(Station)
        station._tx_times = deque()
        self.assertEqual(station.limit_wait(), 0)
        station._tx_times = deque([time.monotonic() - 480] * MAX_TX_PER_10_MIN)
        self.assertTrue(118 <= station.limit_wait() <= 120)
        app = App.__new__(App)
        app.t = Translator("en")
        app.engine = SimpleNamespace(station=station)
        self.assertEqual(app.refused_text(TransmitRefused("off")), "Not sent: transmitting is switched off")
        text = app.refused_text(TransmitRefused("limit", "limit"))
        self.assertIn("10 minutes", text)
        self.assertIn("again in 1", text)
        self.assertIn("APRS-IS", app.refused_text(TransmitRefused("no", "no_is")))
