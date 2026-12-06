"""MesNet: the chat mode of HAM Radio Control by IA5KRO, a screen of its own under Packet Radio (the panel in
mesnet_ui.py, the protocol in aprs_kiss_core.mesnet)."""

from __future__ import annotations

import flet as ft

from .base import View
from .mesnet_ui import MesnetPanel


class MesnetView(View):
    key = "mesnet"
    icon = ft.Icons.CHAT_OUTLINED
    selected_icon = ft.Icons.CHAT

    def build(self) -> ft.Control:
        self.panel = MesnetPanel(self)
        return self.panel.build()

    def on_event(self, kind, data) -> None:
        if kind == "mesnet" and self.built:
            self.panel.on_event(data)

    def shown(self) -> None:
        self.panel.show()

    def open_chat(self, chat: str) -> None:
        self.panel.open_chat(chat)

    @property
    def unread_total(self) -> int:
        return sum(self.engine.mesnet.unread.values())
