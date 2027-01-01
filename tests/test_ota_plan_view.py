"""The APRS OTA screen: Plan an op (what goes to the bot, and what it would refuse), the planned ops with Cancel,
and the buttons for our own op (Time left, Blast) and before it (Plan, Ping)."""

import asyncio
import datetime as dt
import pathlib
import sys
import tempfile
import time
import types
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

try:
    import flet as ft  # noqa: E402

    from aprs_kiss_app import i18n  # noqa: E402
    from aprs_kiss_app.views import ota as ota_view  # noqa: E402
except ImportError:
    raise unittest.SkipTest("flet is not installed")
from aprs_kiss_core import ota  # noqa: E402
from aprs_kiss_core.config import Config  # noqa: E402
from aprs_kiss_core.engine import Engine  # noqa: E402


class FakeApp:
    def __init__(self, engine):
        self.engine, self.t = engine, i18n.Translator("en")
        self.compact = self.mobile = False
        self.fit_width = None
        self.current_key = ""
        self.dialogs: list = []
        self.toasts: list = []
        self.tasks: list = []
        self.page = types.SimpleNamespace(run_task=lambda f, *a: self.tasks.append((f, a)),
                                          show_dialog=self.dialogs.append, update=lambda *_a: None)

    def show_dialog(self, d):
        self.dialogs.append(d)

    def pop_dialog(self):
        self.dialogs.pop()

    def toast(self, text, error=False, **_kw):
        self.toasts.append(text)

    async def guard(self, coro):
        await coro
        return True

    def update_shown(self):
        pass

    def save_config_soon(self):
        pass

    def ota_read(self):
        pass


def walk(control):
    yield control
    for name in ("content", "controls", "actions", "title"):
        child = getattr(control, name, None)
        for c in child if isinstance(child, list) else [child]:
            if isinstance(c, ft.Control):
                yield from walk(c)


class PlanViewTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.engine = Engine(Config(callsign="OK1SIM-7").validate(), pathlib.Path(self.tmp.name))
        self.sent: list[str] = []

        async def send_ota(text, via="both"):
            self.sent.append(text)
            return {}

        self.engine.send_ota = send_ota
        self.app = FakeApp(self.engine)
        self.view = ota_view.OtaView(self.app)
        self.view.control  # built

    def plan_dialog(self):
        self.view._plan()
        dialog = self.app.dialogs[-1]
        parts = list(walk(dialog))
        day = next(c for c in parts if isinstance(c, ft.Dropdown))
        clock, what = [c for c in parts if isinstance(c, ft.TextField)]
        texts = [c for c in parts if isinstance(c, ft.Text)]
        go = dialog.actions[-1]
        return dialog, day, clock, what, texts, go

    def test_plan_sends_utc_time_and_description(self):
        dialog, day, clock, what, texts, go = self.plan_dialog()
        tomorrow = dt.date.today() + dt.timedelta(days=1)
        day.value, clock.value, what.value = tomorrow.isoformat(), "18:30", "lake op"
        start = ota.plan_start(tomorrow.timetuple()[:3], "18:30")
        expected = f"PLAN {ota.plan_time(start)} lake op"
        asyncio.run(go.on_click(None))
        self.assertEqual(self.sent, [expected])
        self.assertNotIn(dialog, self.app.dialogs)  # closed once sent

    def test_plan_not_sent_when_the_bot_would_refuse(self):
        _dialog, day, clock, _what, texts, go = self.plan_dialog()
        day.value, clock.value = dt.date.today().isoformat(), "00:00"  # gone by (unless it is midnight now)
        if time.localtime().tm_hour == 0 and time.localtime().tm_min == 0:
            self.skipTest("midnight")
        asyncio.run(go.on_click(None))
        self.assertEqual(self.sent, [])
        self.assertTrue(go.disabled)
        self.assertIn(self.app.t("ota_plan_past"), [t.value for t in texts])
        clock.value = "noon"
        asyncio.run(go.on_click(None))
        self.assertIn(self.app.t("ota_plan_bad_time"), [t.value for t in texts])
        self.assertEqual(self.sent, [])

    def test_planned_ops_listed_and_cancelled(self):
        start = time.time() + 86400
        self.engine.ota_state.plans = [start]
        self.view.refresh()
        self.assertEqual(len(self.view.plans.controls), 1)
        self.assertTrue(self.view.plan_btn.visible and self.view.ping_btn.visible)
        self.assertFalse(self.view.blast_btn.visible or self.view.time_btn.visible)
        self.view._unplan(start)
        confirm = self.app.dialogs[-1]
        confirm.actions[-1].on_click(None)
        f, args = self.app.tasks[-1]
        asyncio.run(f(*args))
        self.assertEqual(self.sent, [f"UNPLAN {ota.plan_time(start)}"])

    def test_hosting_shows_time_and_blast(self):
        st = self.engine.ota_state
        st.hosting, st.host_until, st.plans = True, time.time() + 1800, [time.time() + 86400]
        self.view.refresh()
        self.assertTrue(self.view.time_btn.visible and self.view.blast_btn.visible)
        self.assertFalse(self.view.plan_btn.visible or self.view.ping_btn.visible)
        self.assertEqual(self.view.plans.controls, [])

    def test_blast_needs_a_message(self):
        self.view._blast()
        dialog = self.app.dialogs[-1]
        field = next(c for c in walk(dialog) if isinstance(c, ft.TextField))
        send = dialog.actions[-1]
        asyncio.run(send.on_click(None))
        self.assertEqual(self.sent, [])
        field.value = "QSY 145.550"
        asyncio.run(send.on_click(None))
        self.assertEqual(self.sent, ["BLAST QSY 145.550"])

    def dialog(self):
        dialog = self.app.dialogs[-1]
        parts = list(walk(dialog))
        field = next(c for c in parts if isinstance(c, ft.TextField))
        menu = next(c for c in parts if isinstance(c, ft.PopupMenuButton))
        return field, menu, dialog.actions[-1]

    def pick(self, menu, text):
        next(i for i in menu.items if i.content and i.content.value == text).on_click(None)

    def test_dialog_starts_with_the_last_sent_template(self):
        self.engine.config.msg_templates = "QSL tnx {call}\nQRV now"
        self.view._chase("OK1ABC")
        field, menu, send = self.dialog()
        self.assertEqual(field.value, "")
        self.pick(menu, "QSL tnx {call}")
        asyncio.run(send.on_click(None))
        self.view._chase("OK2XYZ")
        field, menu, send = self.dialog()
        self.assertEqual(field.value, "QSL tnx OK2XYZ")  # filled in for this station
        self.pick(menu, "QRV now")
        self.assertEqual(field.value, "QRV now")  # replaces the default
        self.pick(menu, "QSL tnx {call}")
        self.assertEqual(field.value, "QRV now QSL tnx OK2XYZ")  # then added to, as everywhere
        self.app.pop_dialog()  # cancelled: nothing remembered
        self.view._chase("OK3DEF")
        self.assertEqual(self.dialog()[0].value, "QSL tnx OK3DEF")
        self.app.pop_dialog()
        self.view._qsl("OK1ABC")
        self.assertEqual(self.dialog()[0].value, "73")  # each dialog has its own

    def test_removed_template_is_not_offered(self):
        self.engine.config.ota_replies = '{"chase": "gone"}'
        self.view._chase("OK1ABC")
        self.assertEqual(self.dialog()[0].value, "")


if __name__ == "__main__":
    unittest.main()
