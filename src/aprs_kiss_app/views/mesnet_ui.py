"""MesNet in the Chat screen: chats (CQ, groups, stations), the messages of one with their delivery, the stations
heard, and a field to write (aprs_kiss_core.mesnet)."""

from __future__ import annotations

import time

import flet as ft

from aprs_kiss_core import mesnet, units

from .via import Via
from .base import capped_append, composer, day_divider, day_of, message_text, send_button, stamp, template_menu

LIMIT = 300
STATE_ICONS = {"sent": (ft.Icons.SCHEDULE, ft.Colors.ON_SURFACE_VARIANT), "acked": (ft.Icons.DONE_ALL, ft.Colors.GREEN),
               "failed": (ft.Icons.ERROR_OUTLINE, ft.Colors.ERROR), "group": (ft.Icons.CAMPAIGN_OUTLINED,
                                                                           ft.Colors.ON_SURFACE_VARIANT)}


class MesnetPanel:
    def __init__(self, view) -> None:
        self.view, self.app, self.engine, self.t = view, view.app, view.engine, view.t
        self.net: mesnet.MesNet = self.engine.mesnet
        self.chat = "CQ"

    @property
    def shown(self) -> bool:
        """The MesNet screen is the one on screen."""
        return self.app.current_key == "mesnet"

    def build(self) -> ft.Control:
        t = self.t
        self.via = Via(self, mesnet=True)
        self.picker = ft.Dropdown(dense=True, expand=True, on_select=self._picked, label=t("mn_chat"))
        self.lines = ft.ListView(expand=True, spacing=6, auto_scroll=True, auto_scroll_animation=0,
                                 padding=ft.Padding.all(8))
        self.input = ft.TextField(hint_text=t("type_here"), expand=True, on_submit=self._send, dense=True,
                                  multiline=True, min_lines=1, max_lines=4, shift_enter=True)
        self.menu = ft.PopupMenuButton(icon=ft.Icons.MORE_VERT, tooltip=t("more"), items=[])
        self.hint = ft.Text(size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        self._fill()
        return ft.Column([
            ft.Row([self.picker,
                    ft.IconButton(ft.Icons.PERSON_ADD_ALT, tooltip=t("mn_new"), on_click=self._new_chat),
                    ft.IconButton(ft.Icons.PEOPLE_OUTLINE, tooltip=t("mn_heard"), on_click=self._heard),
                    self.menu], spacing=4, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            self.hint,
            self.via.button,
            ft.Container(ft.SelectionArea(self.lines), expand=True, border_radius=8,
                         bgcolor=ft.Colors.SURFACE_CONTAINER_LOWEST),
            composer(self.input, [template_menu(self.app, self.insert_text)], send_button(t("send"), self._send)),
        ], expand=True)

    # ─── filling ────────────────────────────────────────────────────────

    def _label(self, c: dict) -> str:
        name = self.t("mn_cq") if c["chat"] == "CQ" else c["chat"]
        if c["chat"] in self.net.groups:
            name = f"# {name}"
        return f"{name} ({c['unread']})" if c["unread"] else name

    def _fill(self) -> None:
        chats = self.net.chats()
        if self.chat not in [c["chat"] for c in chats]:
            chats.append({"chat": self.chat, "last": None, "time": 0, "unread": 0})
        self.picker.options = [ft.dropdown.Option(key=c["chat"], text=self._label(c)) for c in chats]
        self.picker.value = self.chat
        self._menu()
        self._hint()
        self.lines.controls = []
        self._day = None
        for m in [m for m in self.net.messages if self.net.chat_of(m) == self.chat][-LIMIT:]:
            self._add(m)
        if self.shown:
            self.net.read(self.chat)

    def _hint(self) -> None:
        t, c = self.t, self.chat
        if c == "CQ":
            text = t("mn_hint_cq")
        elif c in self.net.groups:
            text = t("mn_hint_group", group=c)
        else:
            h = self.net.heard.get(c)
            text = t("mn_hint_station", call=c) + (
                " · " + t("mn_last_heard", when=units.current.time_text(h["last"])) if h else "")
        if not self.engine.tx_enabled:
            text += " · " + t("mn_tx_off")
        self.hint.value = text

    def _menu(self) -> None:
        t, items = self.t, []
        items.append(ft.PopupMenuItem(t("mn_announce"), icon=ft.Icons.WIFI_TETHERING, on_click=self._announce))
        items.append(ft.PopupMenuItem(t("mn_join"), icon=ft.Icons.GROUP_ADD_OUTLINED, on_click=self._join))
        if self.chat in self.net.groups:
            items.append(ft.PopupMenuItem(t("mn_leave", group=self.chat), icon=ft.Icons.GROUP_REMOVE_OUTLINED,
                                          on_click=self._leave))
        items.append(ft.PopupMenuItem(t("mn_delete_chat"), icon=ft.Icons.DELETE_OUTLINE, on_click=self._delete))
        speed = int(self.engine.config.mesnet_baud or 1200)
        items.append(ft.PopupMenuItem())
        for baud, key in ((1200, "mn_speed_fm"), (300, "mn_speed_hf")):
            items.append(ft.PopupMenuItem(t(key), icon=ft.Icons.RADIO_BUTTON_CHECKED if speed == baud
                                          else ft.Icons.RADIO_BUTTON_UNCHECKED,
                                          on_click=lambda _e, b=baud: self._speed(b)))
        items.append(ft.PopupMenuItem(t("mn_about_item"), icon=ft.Icons.INFO_OUTLINE, on_click=self._about))
        self.menu.items = items

    def _bubble(self, m: dict) -> ft.Control:
        out = m["dir"] == "out"
        if m.get("file"):
            body = ft.Text(self.t("mn_file_declined", name=m["file"], size=m.get("size") or 0), italic=True,
                           size=13, color=ft.Colors.ON_SURFACE_VARIANT, expand=True)
        else:
            body = message_text(self.app, m["text"], expand=True)
        state = []
        if out and m.get("state") in STATE_ICONS:
            icon, color = STATE_ICONS[m["state"]]
            tip = self.t(f"mn_state_{m['state']}", n=m.get("tries", 1))
            if m["state"] == "failed":
                state.append(ft.IconButton(icon, icon_color=color, icon_size=18, tooltip=tip,
                                           on_click=lambda _e, mm=m: self.app.page.run_task(self._resend, mm)))
            else:
                state.append(ft.Icon(icon, color=color, size=16, tooltip=tip))
        who = m["from"] if not out else self.t("mn_me")
        if self.chat in ("CQ", *self.net.groups) or not out:
            who_ctl = ft.Text(who, weight=ft.FontWeight.BOLD, width=96,
                              color=ft.Colors.ORANGE if out else ft.Colors.PRIMARY)
        else:
            who_ctl = ft.Text(who, weight=ft.FontWeight.BOLD, width=96, color=ft.Colors.ORANGE)
        return ft.Row([ft.Text(stamp(m["time"]), size=11, color=ft.Colors.ON_SURFACE_VARIANT, width=64), who_ctl,
                       body, *state], vertical_alignment=ft.CrossAxisAlignment.START)

    def _add(self, m: dict) -> None:
        day = day_of(m.get("time"))
        if day and day != self._day:
            self._day = day
            self.lines.controls.append(day_divider(self.t, m["time"]))
        m["_ui"] = self._bubble(m)
        capped_append(self.lines, m["_ui"], LIMIT)

    # ─── events ─────────────────────────────────────────────────────────

    def on_event(self, data: dict) -> None:
        kind = data.get("kind")
        if kind == "message":
            m = data["message"]
            if data.get("chat") == self.chat:
                self._add(m)
                if self.shown:
                    self.net.read(self.chat)
            self._refresh_picker()
        elif kind in ("acked", "failed", "retry"):
            m = data["message"]
            old = m.get("_ui")
            if old is not None and old in self.lines.controls:
                i = self.lines.controls.index(old)
                m["_ui"] = self.lines.controls[i] = self._bubble(m)
        elif kind in ("groups", "deleted", "read", "heard"):
            if kind == "heard":
                self._hint()
            else:
                self._refresh_picker()

    def _refresh_picker(self) -> None:
        chats = self.net.chats()
        if self.chat not in [c["chat"] for c in chats]:
            chats.append({"chat": self.chat, "last": None, "time": 0, "unread": 0})
        self.picker.options = [ft.dropdown.Option(key=c["chat"], text=self._label(c)) for c in chats]
        self.picker.value = self.chat
        self._menu()

    def show(self) -> None:
        self.via.refresh()
        self.net.read(self.chat)
        self._hint()
        self._refresh_picker()

    def open_chat(self, chat: str) -> None:
        self.chat = chat.upper()
        self._fill()
        self.app.notice_seen()
        self.app.update_shown()

    def _picked(self, e) -> None:
        if e.control.value:
            self.open_chat(e.control.value)

    # ─── actions ────────────────────────────────────────────────────────

    def insert_text(self, text: str) -> None:
        old = (self.input.value or "").rstrip()
        self.input.value = f"{old} {text}".strip()
        self.app.update_shown()

    async def _send(self, _e) -> None:
        text = (self.input.value or "").strip()
        if not text:
            return
        if await self.app.guard(self.net.send_text(self.chat, text)):
            self.input.value = ""
            self.app.update_shown()
        await self.input.focus()

    async def _resend(self, m: dict) -> None:
        if await self.app.guard(self.net.resend(m)):
            self.app.update_shown()

    async def _announce_go(self) -> None:
        if await self.app.guard(self.net.announce()):
            self.app.toast(self.t("mn_announced"))

    def _announce(self, _e) -> None:
        self.app.page.run_task(self._announce_go)

    def _speed(self, baud: int) -> None:
        self.engine.config.mesnet_baud = baud
        self.app.save_config_soon()
        self._menu()
        self.app.update_shown()

    def _ask(self, title: str, label: str, on_ok, value: str = "") -> None:
        field = ft.TextField(label=label, value=value, autofocus=True, capitalization=ft.TextCapitalization.CHARACTERS,
                             on_submit=lambda _e: go(None))

        def go(_e) -> None:
            text = (field.value or "").strip().upper()
            if not text:
                return
            try:
                on_ok(text)
            except ValueError as err:
                field.error = str(err)
                self.app.update_shown()
                return
            self.app.pop_dialog()

        self.app.show_dialog(ft.AlertDialog(
            title=ft.Text(title), content=ft.Container(field, width=360),
            actions=[ft.TextButton(self.t("cancel"), on_click=lambda _e: self.app.pop_dialog()),
                     ft.FilledButton(self.t("mn_open"), on_click=go)]))

    def _new_chat(self, _e) -> None:
        def ok(call: str) -> None:
            from aprs_kiss_core.ax25 import Address  # noqa: PLC0415

            Address.parse(call)
            self.open_chat(mesnet.base(call) if "-" not in call else call)
        self._ask(self.t("mn_new"), self.t("mn_call"), ok)

    def _join(self, _e) -> None:
        self._ask(self.t("mn_join"), self.t("mn_group"), lambda g: self.open_chat(self.net.join(g)))

    def _leave(self, _e) -> None:
        self.net.leave(self.chat)
        self.open_chat("CQ")

    def _delete(self, _e) -> None:
        chat = self.chat

        def go(_e) -> None:
            self.app.pop_dialog()
            self.net.delete_chat(chat)
            self.open_chat("CQ" if chat not in self.net.groups else chat)

        self.app.show_dialog(ft.AlertDialog(
            modal=True, title=ft.Text(self.t("mn_delete_chat")),
            content=ft.Text(self.t("mn_delete_ask", chat=chat), width=400),
            actions=[ft.TextButton(self.t("cancel"), on_click=lambda _e: self.app.pop_dialog()),
                     ft.FilledButton(self.t("mn_delete_go"), icon=ft.Icons.DELETE_FOREVER, on_click=go,
                                     style=ft.ButtonStyle(bgcolor=ft.Colors.ERROR, color=ft.Colors.ON_ERROR))]))

    def _heard(self, _e) -> None:
        t, now = self.t, time.time()
        rows = []
        for h in sorted(self.net.heard.values(), key=lambda h: -h.get("last", 0)):
            bits = [units.current.time_text(h["last"])]
            if h.get("locator"):
                bits.append(h["locator"])
            if h.get("via"):
                bits.append(t("net_via", digis=h["via"]))
            rows.append(ft.ListTile(
                dense=True, leading=ft.Icon(ft.Icons.PERSON_OUTLINE,
                                            color=ft.Colors.GREEN if now - h["last"] < 600 else None),
                title=ft.Text(h["call"], weight=ft.FontWeight.BOLD), subtitle=ft.Text(" · ".join(bits), size=12),
                on_click=lambda _e, c=h["call"]: (self.app.pop_dialog(), self.open_chat(mesnet.base(c)))))
        self.app.show_dialog(ft.AlertDialog(
            title=ft.Text(t("mn_heard")),
            content=ft.Column(rows or [ft.Text(t("mn_heard_none"), italic=True, size=12)], tight=True,
                              scroll=ft.ScrollMode.AUTO, width=420),
            actions=[ft.TextButton(t("close"), on_click=lambda _e: self.app.pop_dialog())]))

    def _about(self, _e) -> None:
        self.app.show_dialog(ft.AlertDialog(
            title=ft.Text("MesNet"),
            content=ft.Container(ft.Column([
                ft.Text(self.t("mn_about"), size=13), ft.Text(self.t("mn_hf_tip"), size=13),
                ft.Text(self.t("mn_disclaimer"), size=12, italic=True, color=ft.Colors.ON_SURFACE_VARIANT),
            ], tight=True, spacing=10, scroll=ft.ScrollMode.AUTO), width=480),
            actions=[ft.TextButton(self.t("about_mesnet"), icon=ft.Icons.OPEN_IN_NEW,
                                   url="https://github.com/ia5krohrc/mesnet-protocol"),
                     ft.TextButton(self.t("close"), on_click=lambda _e: self.app.pop_dialog())]))
