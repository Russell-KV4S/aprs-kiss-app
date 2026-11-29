"""APRS On The Air: the OTA bot made easy. Who is on the air (CQ!), chasing one of them, hosting our own op
(HOST, +30 min, who waits on our QSL, QSL, the end), and the whole talk with the bot underneath."""

from __future__ import annotations

import time

import flet as ft

from aprs_kiss_core import ota

from .base import View, ViaPicker, clock, distance_km, distance_short, message_text
from .messages import STATE_ICONS
from .thursday import duration


class OtaView(View):
    key = "ota"
    icon = ft.Icons.TERRAIN_OUTLINED
    selected_icon = ft.Icons.TERRAIN

    def build(self) -> ft.Control:
        self._signature = None
        compact = self.app.compact
        self.status = ft.Text(size=15, weight=ft.FontWeight.BOLD, expand=True)
        header = ft.Container(
            ft.Row([ft.Icon(ft.Icons.TERRAIN, color=ft.Colors.PRIMARY), self.status,
                    ft.IconButton(ft.Icons.INFO_OUTLINE, tooltip="APRS On The Air", on_click=self._info)],
                   spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            padding=ft.Padding.only(left=12, right=4, top=4, bottom=4), border_radius=8,
            bgcolor=ft.Colors.SURFACE_CONTAINER,
        )
        # our own op: start it, or (on the air) more time, who waits on our QSL, the end
        self.host_btn = ft.FilledButton(self.t("ota_host"), icon=ft.Icons.CELL_TOWER, on_click=self._host)
        self.stay_btn = ft.OutlinedButton(self.t("ota_stay"), icon=ft.Icons.MORE_TIME, tooltip=self.t("ota_stay_tip"),
                                          on_click=lambda _e: self._send_now("STAY"))
        self.chasers_btn = ft.OutlinedButton(self.t("ota_chasers"), icon=ft.Icons.GROUP_OUTLINED,
                                             tooltip=self.t("ota_chasers_tip"),
                                             on_click=lambda _e: self._send_now("CHASERS!"))
        self.done_btn = ft.OutlinedButton(self.t("ota_done"), icon=ft.Icons.STOP_CIRCLE_OUTLINED, on_click=self._done)
        self.chasers = ft.Column(spacing=4, tight=True)
        self.host_box = ft.Column([ft.Row([self.host_btn, self.stay_btn, self.chasers_btn, self.done_btn],
                                          wrap=True, spacing=8, run_spacing=6),
                                   self.chasers], spacing=6, tight=True)
        # the ops on the air, as the bot last told them
        self.cq_btn = ft.TextButton(self.t("ota_refresh"), icon=ft.Icons.REFRESH, on_click=lambda _e: self._send_now("CQ!"))
        self.ops_title = ft.Text(weight=ft.FontWeight.BOLD, expand=True)
        self.ops = ft.Column(spacing=2, tight=True, scroll=ft.ScrollMode.AUTO)
        ops_box = ft.Container(
            ft.Column([ft.Row([self.ops_title, self.cq_btn], vertical_alignment=ft.CrossAxisAlignment.CENTER),
                       ft.Container(self.ops, height=None)], spacing=2, tight=True),
            padding=ft.Padding.only(left=12, right=4, top=2, bottom=6), border_radius=8,
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
        )
        self.ops_box = ops_box
        # the talk with the bot
        self.feed = ft.ListView(expand=True, spacing=6, auto_scroll=True, auto_scroll_animation=0,
                                padding=ft.Padding.all(10))
        self.text = ft.TextField(hint_text=self.t("ota_command"), expand=True, dense=True, max_length=67,
                                 on_submit=self._send, capitalization=ft.TextCapitalization.CHARACTERS)
        self.via_picker = ViaPicker(self.app, "ota_via", lambda: "both")
        send = (ft.IconButton(ft.Icons.SEND, tooltip=self.t("send"), on_click=self._send,
                              style=ft.ButtonStyle(bgcolor=ft.Colors.PRIMARY, color=ft.Colors.ON_PRIMARY))
                if compact else ft.FilledButton(self.t("send"), icon=ft.Icons.SEND, on_click=self._send))
        return ft.Column(
            [
                header,
                self.host_box,
                ops_box,
                ft.Container(ft.SelectionArea(self.feed), expand=True, border_radius=8,
                             bgcolor=ft.Colors.SURFACE_CONTAINER_LOWEST),
                ft.Row([self.text, self.via_picker.control, send], vertical_alignment=ft.CrossAxisAlignment.START),
            ],
            expand=True, spacing=8,
        )

    def on_event(self, kind, data) -> None:
        if kind == "ota":
            self._signature = None

    # ─── what is shown ────────────────────────────────────────────────

    def refresh(self) -> None:
        now = time.time()
        eng = self.engine
        st = eng.ota_state
        hosting = eng.ota_hosting(now)
        states = tuple(eng.message_state(e.get("msg_no")) for e in eng.ota if e.get("msg_no"))
        signature = (len(eng.ota), states, int(now // 20), hosting, st.chasing, tuple(st.chasers),
                     st.awaiting_beacon, eng.aprsis is not None, len(eng.ota_ops), eng.ota_ops_heard)
        if signature == self._signature:
            return
        self._signature = signature
        if st.awaiting_beacon:
            self.status.value = self.t("ota_beacon")
        elif hosting:
            self.status.value = self.t("ota_hosting", t=duration(st.host_until - now))
        elif st.chasing:
            self.status.value = self.t("ota_chasing", call=st.chasing)
        else:
            self.status.value = self.t("ota_idle")
        self.host_btn.visible = not hosting
        for b in (self.stay_btn, self.chasers_btn, self.done_btn):
            b.visible = hosting
        self.chasers.controls = [self._chaser_row(c) for c in st.chasers] if hosting else []
        self.ops_box.visible = not hosting
        self._fill_ops(now)
        self.via_picker.sync()
        self.feed.controls = [self._bubble(e) for e in eng.ota] or [
            ft.Text(self.t("ota_empty"), color=ft.Colors.ON_SURFACE_VARIANT)]

    def _fill_ops(self, now: float) -> None:
        eng = self.engine
        ops = sorted(eng.ota_ops.values(), key=lambda o: (o.minutes_left(now) is None, o.minutes_left(now) or 0))
        ops = [o for o in ops if o.minutes_left(now) != 0]
        heard = eng.ota_ops_heard
        self.ops_title.value = (self.t("ota_on_air", n=len(ops)) + (f" · {clock(heard)}" if heard else ""))
        here = eng.my_position()
        rows: list[ft.Control] = []
        for op in ops:
            where = (op.lat, op.lon) if op.lat is not None and op.lon is not None else ota.grid_to_latlon(op.grid)
            bits = [op.grid or ""]
            if here and where:
                bits.append(distance_short(distance_km(*here, *where)))
            left = op.minutes_left(now)
            if left is not None:
                bits.append(self.t("ota_left", m=left))
            chasing = self.engine.ota_state.chasing
            me = ota.base_call(op.station) == ota.base_call(chasing) if chasing else False
            rows.append(ft.Row([
                ft.Column([ft.Text(op.station, weight=ft.FontWeight.BOLD, color=ft.Colors.PRIMARY if me else None),
                           ft.Text(" · ".join(b for b in bits if b) + (f" · {op.description}" if op.description else ""),
                                   size=12, color=ft.Colors.ON_SURFACE_VARIANT, max_lines=2,
                                   overflow=ft.TextOverflow.ELLIPSIS)],
                          spacing=0, tight=True, expand=True),
                ft.IconButton(ft.Icons.INFO_OUTLINE, icon_size=20, tooltip=self.t("ota_info_tip"),
                              on_click=lambda _e, s=op.station: self._send_now(f"INFO! {s}")),
                ft.FilledTonalButton(self.t("ota_chase"), icon=ft.Icons.CALL_MADE,
                                     on_click=lambda _e, s=op.station: self._chase(s)),
            ], spacing=4, vertical_alignment=ft.CrossAxisAlignment.CENTER))
        if not rows:
            rows = [ft.Text(self.t("ota_none"), size=13, color=ft.Colors.ON_SURFACE_VARIANT)]
        self.ops.controls = rows
        self.ops.height = 190 if len(rows) > 3 else None

    def _chaser_row(self, call: str) -> ft.Control:
        return ft.Container(
            ft.Row([ft.Icon(ft.Icons.PERSON_OUTLINE, size=18), ft.Text(call, weight=ft.FontWeight.BOLD, expand=True),
                    ft.FilledButton(self.t("ota_qsl"), icon=ft.Icons.CHECK, on_click=lambda _e, c=call: self._qsl(c))],
                   vertical_alignment=ft.CrossAxisAlignment.CENTER),
            padding=ft.Padding.only(left=10, right=4, top=2, bottom=2), border_radius=8,
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
        )

    def _bubble(self, e: dict) -> ft.Control:
        kind = e.get("kind")
        meta: list[ft.Control] = [ft.Text(clock(e["time"]), size=11, color=ft.Colors.ON_SURFACE_VARIANT)]
        if kind == "note":  # what the app did on its own (our position report)
            return ft.Row([ft.Icon(ft.Icons.MY_LOCATION, size=14, color=ft.Colors.ON_SURFACE_VARIANT),
                           ft.Text(self.t(e.get("note", "")), size=12, italic=True,
                                   color=ft.Colors.ON_SURFACE_VARIANT), *meta], spacing=6, wrap=True)
        if kind == "data":  # the bot's machine answers: read into the lists above, shown small
            return ft.Row([ft.Text(e["text"], size=11, font_family="monospace",
                                   color=ft.Colors.ON_SURFACE_VARIANT, expand=True), *meta], spacing=6)
        out = kind == "out"
        if e.get("via") in ("radio", "internet", "both"):
            meta.append(ft.Text(self.t(f"via_{e['via']}"), size=11, color=ft.Colors.ON_SURFACE_VARIANT))
        if out:
            state = self.engine.message_state(e.get("msg_no"))
            if state in STATE_ICONS:
                icon, color = STATE_ICONS[state]
                meta.append(ft.Icon(icon, size=14, color=color, tooltip=self.t(f"state_{state}")))
        bubble = ft.Container(
            ft.Column([message_text(self.app, e["text"]), ft.Row(meta, spacing=6, tight=True)], spacing=2, tight=True),
            padding=ft.Padding.symmetric(horizontal=12, vertical=6), border_radius=12,
            bgcolor=ft.Colors.PRIMARY_CONTAINER if out else ft.Colors.SURFACE_CONTAINER_HIGH,
            # as wide as the text, at most the row: a long message wraps instead of running off the screen
            expand=True, expand_loose=True,
        )
        gap = ft.Container(width=40)  # the other side stays a little free, as in Messages
        return ft.Row([gap, bubble] if out else [bubble, gap],
                      alignment=ft.MainAxisAlignment.END if out else ft.MainAxisAlignment.START)

    # ─── sending ──────────────────────────────────────────────────────

    async def _go(self, text: str) -> bool:
        """A command to the bot; not sent (with why) when the bot would not answer it now."""
        wait = self.engine.ota_wait(text)
        if wait:
            self.app.toast(self.t("ota_wait", t=duration(wait)), error=True)
            return False
        ok = await self.app.guard(self.engine.send_ota(text, self.via_picker.value()))
        if ok:
            self._signature = None
            self.refresh()
            self.app.page.update()
        return ok

    def _send_now(self, text: str) -> None:
        self.app.page.run_task(self._go, text)

    async def _send(self, _e) -> None:
        text = (self.text.value or "").strip()
        if text and await self._go(text):
            self.text.value = ""
            self.app.page.update()

    def _ask(self, title: str, hint: str, command, note: str | None = None, value: str = "",
             action: str | None = None) -> None:
        """A small dialog: one line of text, then `command(text)` is sent."""
        field = ft.TextField(hint_text=hint, value=value, autofocus=True, dense=True, max_length=50)

        async def go(_e=None) -> None:
            self.app.page.pop_dialog()
            await self._go(command((field.value or "").strip()))

        field.on_submit = go
        content = [field] + ([ft.Text(note, size=12, color=ft.Colors.ON_SURFACE_VARIANT)] if note else [])
        self.app.show_dialog(ft.AlertDialog(
            title=ft.Text(title),
            content=ft.Column(content, tight=True, spacing=8, width=440),
            actions=[ft.TextButton(self.t("cancel"), on_click=lambda _e: self.app.page.pop_dialog()),
                     ft.FilledButton(action or self.t("send"), on_click=go)],
        ))

    def _chase(self, station: str) -> None:
        self._ask(self.t("ota_chase_title", call=station), self.t("ota_chase_hint"),
                  lambda text: f"CHASE {station} {text}".strip(), self.t("ota_chase_note"),
                  action=self.t("ota_chase"))

    def _host(self, _e=None) -> None:
        self._ask(self.t("ota_host"), self.t("ota_host_hint"), lambda text: f"HOST {text}".strip(),
                  self.t("ota_host_note"), action=self.t("ota_host_go"))

    def _qsl(self, call: str) -> None:
        self._ask(self.t("ota_qsl_title", call=call), self.t("ota_qsl_hint"),
                  lambda text: f"QSL {call} {text}".strip(), value="73", action=self.t("ota_qsl"))

    def _done(self, _e=None) -> None:
        self._ask(self.t("ota_done_title"), self.t("ota_done_hint"), lambda text: f"DONE {text}".strip(),
                  action=self.t("ota_done"))

    def _info(self, _e=None) -> None:
        self.app.show_dialog(ft.AlertDialog(
            title=ft.Text("APRS On The Air"),
            content=ft.Column([
                ft.Text(self.t("ota_about"), size=13),
                ft.Text(self.t("ota_rules"), size=12, color=ft.Colors.ON_SURFACE_VARIANT),
                ft.Row([ft.TextButton(self.t("ota_site"), icon=ft.Icons.PUBLIC, url=ota.NOW_URL),
                        ft.TextButton(self.t("ota_handbook"), icon=ft.Icons.MENU_BOOK_OUTLINED, url=ota.HELP_URL)],
                       wrap=True),
            ], tight=True, spacing=8, width=520),
            actions=[ft.TextButton(self.t("close"), on_click=lambda _e: self.app.page.pop_dialog())],
        ))
