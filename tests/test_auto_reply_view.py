"""Messages: another station's query and our automatic reply to it, the reply marked as such and nobody told."""

import unittest
from types import SimpleNamespace
from unittest import mock

try:
    import flet as ft
except ImportError:
    raise unittest.SkipTest("flet is not installed")

from aprs_kiss_app.i18n import Translator  # noqa: E402
from aprs_kiss_app.views.messages import MessagesView  # noqa: E402
from aprs_kiss_core.engine import Engine  # noqa: E402

QUERY = {"direction": "in", "from": "N0CALL-5", "to": "OK1SIM-7", "text": "?APRSO", "time": 1.0, "via": "radio",
         "query": "objects"}
REPLY = {"direction": "out", "from": "OK1SIM-7", "to": "N0CALL-5", "text": "ONE, TWO", "time": 2.0, "via": "radio",
         "auto": "objects", "count": 2}
OWN = {"direction": "out", "from": "OK1SIM-7", "to": "N0CALL-5", "text": "hello", "time": 3.0, "via": "radio"}


def walk(control):
    """All controls inside one."""
    yield control
    for name in ("controls", "content", "title", "subtitle"):
        inner = getattr(control, name, None)
        for c in inner if isinstance(inner, list) else [inner]:
            if isinstance(c, ft.Control):
                yield from walk(c)


def texts(control):
    return [c.value for c in walk(control) if isinstance(c, ft.Text) and c.value]


class AutoReplyTest(unittest.TestCase):
    def setUp(self):
        self.view = v = MessagesView.__new__(MessagesView)
        engine = mock.MagicMock()
        engine.messages, engine.tactical_names, engine.party = [QUERY, REPLY], {}, Engine.party
        engine.message_failed.return_value = engine.message_info.return_value = engine.message_state.return_value = None
        engine.config.callsign = "OK1SIM-7"
        engine.config.is_blocked.return_value = False
        engine.station.heard = {}
        engine.my_position.return_value = None
        t = Translator("en")
        v.app = SimpleNamespace(t=t, engine=engine, current_key="map", page=mock.MagicMock())
        for name, value in (("t", t), ("engine", engine)):
            if not isinstance(getattr(MessagesView, name, None), property):
                setattr(v, name, value)
        v.unread, v.selected, v._group_names = {}, None, set()

    def icons(self, m):
        return [c.icon for c in walk(self.view._bubble(m)) if isinstance(c, ft.Icon)]

    def test_only_the_reply_is_marked(self):
        self.assertIn("Automatic reply", texts(self.view._bubble(REPLY)))
        self.assertIn(ft.Icons.SMART_TOY_OUTLINED, self.icons(REPLY))
        for m in (QUERY, OWN):
            self.assertNotIn("Automatic reply", texts(self.view._bubble(m)))
        self.assertIn("?APRSO", texts(self.view._bubble(QUERY)))

    def test_nothing_to_resend(self):
        menus = [[c for c in walk(self.view._bubble(m)) if isinstance(c, ft.PopupMenuButton)] for m in (REPLY, OWN)]
        self.assertEqual([len(m) for m in menus], [0, 1])

    def test_what_it_says(self):
        said = self.view._said
        self.assertEqual(said(REPLY), "Objects sent: ONE, TWO")
        self.assertEqual(said({**REPLY, "auto": "messages", "text": "", "count": 3}), "Messages sent again: 3")
        self.assertEqual(said({**REPLY, "auto": "position", "text": ""}), "Your position was sent")
        self.assertEqual(said({**REPLY, "auto": "heard", "text": "N1CALL HEARD: 1"}), "N1CALL HEARD: 1")

    def test_the_line_in_the_list(self):
        self.assertIn("Automatic reply: Objects sent: ONE, TWO",
                      texts(self.view._conversation_tile("N0CALL-5", [QUERY, REPLY])))


if __name__ == "__main__":
    unittest.main()
