"""Packet chat: plain text in UI frames to CQ."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

import flet as ft

from aprs_kiss_core.engine import CHAT_MAX_BYTES, chat_parts
from aprs_kiss_core.geotext import find_positions

from .mesnet_ui import MesnetPanel
from .base import View, composer, send_button, capped_append, day_divider, day_of, message_text, stamp, position_menu, template_menu

LIMIT = 500


class ChatView(View):
    key = "chat"
    icon = ft.Icons.FORUM_OUTLINED
    selected_icon = ft.Icons.FORUM

    def build(self) -> ft.Control:
        self.lines = ft.ListView(expand=True, spacing=6, auto_scroll=True, auto_scroll_animation=0, padding=ft.Padding.all(8))
        self._day = None  # the day of the last line, for the day dividers
        for entry in self.engine.chat:
            self._add(entry)
        # at least two lines, the text wraps; Enter sends, Shift+Enter a new line
        self.input = ft.TextField(hint_text=self.t("type_here"), expand=True, on_submit=self._send, dense=True,
                                  multiline=True, min_lines=2, max_lines=5, shift_enter=True, on_change=self._count)
        self.count = ft.Text(f"0/{CHAT_MAX_BYTES}", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        menu = ft.PopupMenuButton(icon=ft.Icons.MORE_VERT, tooltip=self.t("more"), items=[
            ft.PopupMenuItem(self.t("chat_export"), icon=ft.Icons.SAVE_ALT, on_click=self._export),
            ft.PopupMenuItem(self.t("chat_clear"), icon=ft.Icons.DELETE_FOREVER_OUTLINED, on_click=self._clear),
        ])
        self.packet_box = ft.Column(
            [
                ft.Row([ft.Text(self.t("chat_hint"), color=ft.Colors.ON_SURFACE_VARIANT, expand=True), menu],
                       vertical_alignment=ft.CrossAxisAlignment.CENTER),
                ft.Container(ft.SelectionArea(self.lines), expand=True, border_radius=8,
                             bgcolor=ft.Colors.SURFACE_CONTAINER_LOWEST),
                composer(self.input, [position_menu(self.app, self.insert_text), template_menu(self.app, self.insert_text)],
                         send_button(self.t("send"), self._send), self.count),
            ],
            expand=True,
        )
        # MesNet (HAM Radio Control's chat mode) in a tab of its own
        self.mesnet = MesnetPanel(self)
        self.mesnet_box = ft.Container(self.mesnet.build(), expand=True, visible=False)
        self.mesnet_label = ft.Text("MesNet")
        self.tab = ft.SegmentedButton(
            selected=["packet"], show_selected_icon=False, on_change=self._tab_changed,
            segments=[ft.Segment(value="packet", label=ft.Text(self.t("chat_tab_packet")),
                                 icon=ft.Icon(ft.Icons.FORUM_OUTLINED)),
                      ft.Segment(value="mesnet", label=self.mesnet_label, icon=ft.Icon(ft.Icons.CHAT_OUTLINED))])
        self._mesnet_badge()
        return ft.Column([ft.Row([self.tab]), self.packet_box, self.mesnet_box], expand=True)

    def _tab_changed(self, e) -> None:
        on = "mesnet" in e.control.selected
        self.packet_box.visible, self.mesnet_box.visible = not on, on
        self.mesnet.show(on)
        self._mesnet_badge()
        self.app.update_shown()

    def show_mesnet(self, chat: str | None = None) -> None:
        """The MesNet tab (a notification tapped): with that chat open."""
        self.tab.selected = ["mesnet"]
        self.packet_box.visible, self.mesnet_box.visible = False, True
        if chat:
            self.mesnet.chat = chat
            self.mesnet._fill()
        self.mesnet.show(True)
        self._mesnet_badge()

    def _mesnet_badge(self) -> None:
        n = sum(self.engine.mesnet.unread.values())
        self.mesnet_label.value = f"MesNet ({n})" if n else "MesNet"

    def _entry(self, e: dict) -> ft.Control:
        return ft.Row(
            [
                ft.Text(stamp(e["time"]), size=11, color=ft.Colors.ON_SURFACE_VARIANT, width=64),
                ft.Text(e["from"], weight=ft.FontWeight.BOLD, width=96,
                        color=ft.Colors.ORANGE if e.get("out") else ft.Colors.PRIMARY),
                message_text(self.app, e["text"], expand=True),
                *[ft.IconButton(ft.Icons.MAP_OUTLINED, icon_size=18, tooltip=self.t("pos_on_map"),
                                on_click=lambda _e, p=p, who=e["from"]: self.app.page.run_task(self.app.show_point, *p, who))
                  for p in find_positions(e["text"])[:1]],
            ],
            vertical_alignment=ft.CrossAxisAlignment.START,
        )

    def on_event(self, kind, data) -> None:
        if not self.built:
            return
        if kind == "mesnet":
            self.mesnet.on_event(data)
            self._mesnet_badge()
        elif kind == "chat":
            self._add(data["entry"], LIMIT)
        elif kind == "chat_cleared":
            self.lines.controls = []
            self._day = None

    def _add(self, entry: dict, limit: int | None = None) -> None:
        """A line, after a day divider when it is the first of a new day."""
        day = day_of(entry.get("time"))
        if day and day != self._day:
            self._day = day
            self.lines.controls.append(day_divider(self.t, entry["time"]))
        if limit:
            capped_append(self.lines, self._entry(entry), limit)
        else:
            self.lines.controls.append(self._entry(entry))

    def _count(self, _e=None) -> None:
        """Characters written; past one frame (256 bytes) it says into how many frames the text goes."""
        text = (self.input.value or "").strip()
        n = len(chat_parts(text)) if text else 0
        if n <= 1:
            self.count.value = f"{len(text)}/{CHAT_MAX_BYTES}"
            self.count.color = ft.Colors.ON_SURFACE_VARIANT
        else:
            self.count.value = self.t("chat_parts", n=n, chars=len(text))
            self.count.color = ft.Colors.PRIMARY
        if _e is not None:
            self.count.update()

    def _clear(self, _e=None) -> None:
        app = self.app

        def go(_e) -> None:
            app.page.pop_dialog()
            self.engine.clear_chat()
            app.toast(self.t("chat_cleared"))
            app.page.update()

        app.show_dialog(ft.AlertDialog(
            modal=True,
            title=ft.Text(self.t("chat_clear_title")),
            content=ft.Text(self.t("chat_clear_ask", n=len(self.engine.chat)), width=420),
            actions=[ft.TextButton(self.t("cancel"), on_click=lambda _e: app.page.pop_dialog()),
                     ft.FilledButton(self.t("chat_clear_go"), icon=ft.Icons.DELETE_FOREVER, on_click=go,
                                     style=ft.ButtonStyle(bgcolor=ft.Colors.ERROR, color=ft.Colors.ON_ERROR))],
        ))

    async def _export(self, _e=None) -> None:
        """The conversation as a .txt file: a computer writes it where the user says, a phone hands it over."""
        if not self.engine.chat:
            self.app.toast(self.t("chat_empty"), error=True)
            return
        data = self.engine.chat_text().encode("utf-8")
        try:
            path = await ft.FilePicker().save_file(dialog_title=self.t("chat_export"),
                                                   file_name=f"packet-chat-{time.strftime('%Y-%m-%d-%H%M')}.txt",
                                                   allowed_extensions=["txt"], src_bytes=data)
            if path and not self.app.mobile:  # a computer: the picker only gives the place
                await asyncio.to_thread(Path(path).write_bytes, data)
            if path or self.app.mobile:
                self.app.toast(self.t("routes_saved", path=path) if not self.app.mobile else self.t("chat_saved"))
        except Exception as err:  # noqa: BLE001
            self.app.toast(str(err), error=True)

    def insert_text(self, text: str) -> None:
        """A position put into the line being written – nothing is sent until Enter (or the send button)."""
        old = (self.input.value or "").rstrip()
        self.input.value = f"{old} {text}".strip()
        self._count()
        self.app.update_shown()

    async def _send(self, _e) -> None:
        text = (self.input.value or "").strip()
        if not text:
            return
        if await self.app.guard(self.engine.send_chat(text)):
            self.input.value = ""
            self._count()
            self.app.update_shown()
        await self.input.focus()
