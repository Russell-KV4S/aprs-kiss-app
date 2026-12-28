"""Packet chat: plain text in UI frames to CQ."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

import flet as ft

from aprs_kiss_core.engine import CHAT_MAX_BYTES, chat_parts
from aprs_kiss_core.geotext import find_positions

from .. import block_ui
from .via import Via
from .base import View, composer, send_button, capped_append, day_divider, day_of, message_text, stamp, position_menu, template_menu

LIMIT = 500


class ChatView(View):
    key = "chat"
    icon = ft.Icons.FORUM_OUTLINED
    selected_icon = ft.Icons.FORUM

    def build(self) -> ft.Control:
        self.via = Via(self)
        self.lines = ft.ListView(expand=True, spacing=6, auto_scroll=True, auto_scroll_animation=0, padding=ft.Padding.all(8))
        self._day = None  # the day of the last line, for the day dividers
        for entry in self.engine.chat:
            self._add(entry)
        # at least two lines, the text wraps; Enter sends, Shift+Enter a new line
        self.input = ft.TextField(hint_text=self.t("type_here"), expand=True, on_submit=self._send, dense=True,
                                  multiline=True, min_lines=2, max_lines=5, shift_enter=True, on_change=self._count)
        self.count = ft.Text(f"0/{CHAT_MAX_BYTES}", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        self.rx = ft.TextButton(self._rx_label(), on_click=self._filter)
        menu = ft.PopupMenuButton(icon=ft.Icons.MORE_VERT, tooltip=self.t("more"), items=[
            ft.PopupMenuItem(self.t("chat_export"), icon=ft.Icons.SAVE_ALT, on_click=self._export),
            ft.PopupMenuItem(self.t("chat_clear"), icon=ft.Icons.DELETE_FOREVER_OUTLINED, on_click=self._clear),
        ])
        return ft.Column(
            [
                ft.Row([ft.Text(self.t("chat_hint"), color=ft.Colors.ON_SURFACE_VARIANT, expand=True), self.rx, menu],
                       vertical_alignment=ft.CrossAxisAlignment.CENTER),
                self.via.button,
                ft.Container(ft.SelectionArea(self.lines), expand=True, border_radius=8,
                             bgcolor=ft.Colors.SURFACE_CONTAINER_LOWEST),
                composer(self.input, [position_menu(self.app, self.insert_text), template_menu(self.app, self.insert_text)],
                         send_button(self.t("send"), self._send), self.count),
            ],
            expand=True,
        )

    def refresh(self) -> None:
        self.via.refresh()

    def _entry(self, e: dict) -> ft.Control:
        return ft.Row(
            [
                ft.Text(stamp(e["time"]), size=11, color=ft.Colors.ON_SURFACE_VARIANT, width=64),
                ft.Text(e["from"] + ("\n→ " + e["to"] if e.get("to") and e["to"] != "CQ" else ""), weight=ft.FontWeight.BOLD, width=96,
                        color=ft.Colors.ORANGE if e.get("out") else ft.Colors.PRIMARY),
                message_text(self.app, e["text"], expand=True),
                *[ft.IconButton(ft.Icons.MAP_OUTLINED, icon_size=18, tooltip=self.t("pos_on_map"),
                                on_click=lambda _e, p=p, who=e["from"]: self.app.page.run_task(self.app.show_point, *p, who))
                  for p in find_positions(e["text"])[:1]],
                *([] if e.get("out") else [ft.PopupMenuButton(
                    content=ft.Icon(ft.Icons.MORE_HORIZ, size=16, color=ft.Colors.ON_SURFACE_VARIANT),
                    tooltip=self.t("more"), padding=0, width=24, height=24,
                    items=block_ui.menu_items(self.app, e["from"], e["text"], e["time"]))]),
            ],
            vertical_alignment=ft.CrossAxisAlignment.START,
        )

    def _rx_label(self) -> str:
        return "RX: " + self.t("chat_rx_" + self.engine.config.chat_rx)

    def _filter(self, _e) -> None:
        cfg, t = self.engine.config, self.t
        calls = ft.TextField(label=t("chat_rx_calls"), hint_text="NET, CLUB, N0CALL-1",
                             capitalization=ft.TextCapitalization.CHARACTERS, autocorrect=False,
                             value=cfg.chat_rx_calls)
        calls_box = ft.Column([calls], tight=True, visible=cfg.chat_rx == "custom")

        def change(_e):
            calls.error = None
            calls_box.visible = mode.value == "custom"
            dialog.update()

        mode = ft.Dropdown(width=320, value=cfg.chat_rx, on_select=change, options=[
            ft.dropdown.Option(key=k, text=t("chat_rx_" + k)) for k in ("standard", "all", "direct", "custom")
        ])

        def save(_e):
            if mode.value == "custom":
                try:
                    destinations = cfg.chat_destinations(calls.value or "")
                    if not destinations:
                        raise ValueError
                    cfg.chat_rx_calls = destinations
                except ValueError:
                    calls.error = t("invalid")
                    dialog.update()
                    return
            cfg.chat_rx = mode.value or "standard"
            self.rx.content = self._rx_label()
            self.app.save_config_soon()
            self.app.pop_dialog()
            self.rx.update()

        calls.on_submit = save
        calls.on_change = lambda e: setattr(calls, "error", None)
        dialog = ft.AlertDialog(title=ft.Text(t("chat_rx_title")), scrollable=True,
                                content=ft.Column([mode, calls_box], tight=True, width=320),
                                actions=[ft.TextButton(t("cancel"), on_click=lambda e: self.app.pop_dialog()),
                                         ft.FilledButton(t("save"), on_click=save)])
        self.app.show_dialog(dialog)

    def on_event(self, kind, data) -> None:
        if not self.built:
            return
        if kind == "chat":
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
            app.pop_dialog()
            self.engine.clear_chat()
            app.toast(self.t("chat_cleared"))
            app.page.update()

        app.show_dialog(ft.AlertDialog(
            modal=True,
            title=ft.Text(self.t("chat_clear_title")),
            content=ft.Text(self.t("chat_clear_ask", n=len(self.engine.chat)), width=420),
            actions=[ft.TextButton(self.t("cancel"), on_click=lambda _e: app.pop_dialog()),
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
