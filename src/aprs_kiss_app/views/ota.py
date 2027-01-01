"""APRS On The Air: the OTA bot made easy. Who is on the air (CQ!), chasing one of them, hosting our own op
(HOST, +30 min, time left, who waits on our QSL, QSL, a message to all, the end), planning ops ahead (PLAN,
UNPLAN), PING, and the whole talk with the bot underneath."""

from __future__ import annotations

import contextlib
import datetime as dt
import json
import time
from pathlib import Path

import flet as ft

from aprs_kiss_core import logupload, ota, units
from aprs_kiss_core import templates as msg_templates

from .base import (View, ViaPicker, composer, send_button, clock, stamp, with_days, distance_km, distance_short,
                   message_text, insert_text, template_list, template_menu, template_values)
from .messages import STATE_ICONS
from .thursday import duration


def ota_text_room(head: str) -> int:
    """How many characters are left for the text after `head` in one APRS message (67)."""
    return 67 - len(head)


FEED_MAX = 150  # the newest lines drawn (all are kept): hundreds of bubbles made the screen slow to answer


class OtaView(View):
    key = "ota"
    icon = ft.Icons.TERRAIN_OUTLINED
    selected_icon = ft.Icons.TERRAIN

    _sending = False  # a command to the bot is on its way

    def build(self) -> ft.Control:
        self._signature = None
        self._feed_sig = None
        self._ops_sig = None
        self._op_rows: dict = {}  # what a row shows → the row, kept between refreshes
        self._bubbles: dict = {}  # (entry, its sent state) → its bubble, kept between refreshes
        self._dividers: dict = {}  # (day, today) → its day divider, kept as the bubbles are
        compact = self.app.compact
        self.status = ft.Text(size=15, weight=ft.FontWeight.BOLD, expand=True)
        # a command on its way to the bot (radio and internet take a moment): seen, so nobody taps again
        self.busy = ft.ProgressRing(width=18, height=18, stroke_width=2, visible=self._sending)
        # every QSO kept, with what it adds up to: up here, the buttons below fill a phone's row already
        self.log_btn = ft.IconButton(ft.Icons.MENU_BOOK_OUTLINED, tooltip=self.t("ota_log_title"), on_click=self._show_log)
        # new ops on the air, also while the app is in the background: a notification (on/off)
        self.watch_btn = ft.IconButton(on_click=self._toggle_watch)
        self._show_watch()
        self.header = header = ft.Container(
            ft.Row([ft.Icon(ft.Icons.TERRAIN, color=ft.Colors.PRIMARY), self.status, self.busy, self.watch_btn, self.log_btn,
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
        self.time_btn = ft.OutlinedButton(self.t("ota_time"), icon=ft.Icons.TIMER_OUTLINED, tooltip=self.t("ota_time_tip"),
                                          on_click=lambda _e: self._send_now("TIME!"))
        self.blast_btn = ft.OutlinedButton(self.t("ota_blast"), icon=ft.Icons.CAMPAIGN_OUTLINED, on_click=self._blast)
        self.done_btn = ft.OutlinedButton(self.t("ota_done"), icon=ft.Icons.STOP_CIRCLE_OUTLINED, on_click=self._done)
        self.chasers = ft.Column(spacing=4, tight=True)
        # ops ahead: announced (PLAN), listed with a way to take each back (UNPLAN); and is the bot hearing us
        self.plan_btn = ft.OutlinedButton(self.t("ota_plan"), icon=ft.Icons.EVENT_OUTLINED, on_click=self._plan)
        self.ping_btn = ft.OutlinedButton(self.t("ota_ping"), icon=ft.Icons.NETWORK_PING, tooltip=self.t("ota_ping_tip"),
                                          on_click=lambda _e: self._send_now("PING"))
        self.plans = ft.Column(spacing=4, tight=True)
        # who is on the air: a window over the screen, opened by this button (the list took half a phone's screen)
        self.ops_btn = ft.OutlinedButton(self.t("ota_refresh"), icon=ft.Icons.PODCASTS, on_click=self._show_ops)
        self.host_box = ft.Column([ft.Row([self.host_btn, self.ops_btn, self.plan_btn, self.ping_btn, self.stay_btn,
                                           self.time_btn, self.chasers_btn, self.blast_btn, self.done_btn],
                                          wrap=True, spacing=8, run_spacing=6),
                                   self.plans, self.chasers], spacing=6, tight=True)
        # the ops on the air, as the bot last told them
        self.cq_btn = ft.TextButton(self.t("hear_refresh"), icon=ft.Icons.REFRESH, tooltip="CQ!", on_click=lambda _e: self._send_now("CQ!"))
        self.ops_title = ft.Text(weight=ft.FontWeight.BOLD, expand=True)
        self.ops = ft.Column(spacing=6, tight=True)
        # the talk with the bot
        self.feed = ft.ListView(expand=True, spacing=6, auto_scroll=True, auto_scroll_animation=0,
                                padding=ft.Padding.all(10))
        self.text = ft.TextField(hint_text=self.t("ota_command"), expand=True, dense=True, max_length=67,
                                 on_submit=self._send, capitalization=ft.TextCapitalization.CHARACTERS)
        self.via_picker = ViaPicker(self.app, "ota_via", lambda: "both")
        send = send_button(self.t("send"), self._send)
        self.composer = composer(self.text, [self.via_picker.control, template_menu(self.app, self.text)], send)
        self._parts: list[ft.Control] = []  # filled by refresh: what it changed
        return ft.Column(
            [
                header,
                self.host_box,
                ft.Container(ft.SelectionArea(self.feed), expand=True, border_radius=8,
                             bgcolor=ft.Colors.SURFACE_CONTAINER_LOWEST),
                self.composer,
            ],
            expand=True, spacing=8,
        )

    def _watch_text(self) -> str:
        until = self.engine.config.ota_watch_until
        if until > time.time():
            return self.t("ota_watch_on", until=units.current.time_text(until))
        return self.t("ota_watch_off")

    def _show_watch(self) -> None:
        on = self.engine.config.ota_watch_until > time.time()
        self.watch_btn.icon = ft.Icons.NOTIFICATIONS_ACTIVE if on else ft.Icons.NOTIFICATIONS_NONE
        self.watch_btn.icon_color = ft.Colors.PRIMARY if on else None
        self.watch_btn.tooltip = self._watch_text()

    def show_watch(self) -> None:
        """Its time is over (the app's clock switched it off): the bell shows it."""
        if getattr(self, "watch_btn", None) is not None:
            self._show_watch()

    def _toggle_watch(self, _e=None) -> None:
        from ..app import OTA_WATCH_HOURS  # noqa: PLC0415

        conf = self.engine.config
        on = conf.ota_watch_until > time.time()
        conf.ota_watch_until = 0.0 if on else time.time() + OTA_WATCH_HOURS * 3600
        self.app.save_config_soon()
        self._show_watch()
        self.app.toast(self._watch_text(), seconds=6)
        self.app.update_shown()

    def on_event(self, kind, data) -> None:
        if kind == "ota":
            self._signature = None

    # ─── what is shown ────────────────────────────────────────────────

    def shown(self) -> None:
        """Opened: the bot's answers are read (the count in the menu goes)."""
        self.engine.ota_read()
        self._signature = None
        self.app.ota_read()
        self.refresh()

    def refresh(self) -> None:
        now = time.time()
        eng = self.engine
        if self.app.current_key == self.key:  # came while on screen: read at once
            eng.ota_read()
        st = eng.ota_state
        st.expire(now)  # the op we called is over: no more waiting for its QSL (saved with the next change)
        hosting = eng.ota_hosting(now)
        st.drop_past_plans(now)  # its time went by (saved with the next change)
        if self._sending:
            self.status.value = self.t("ota_sending")
        elif st.awaiting_beacon:
            self.status.value = self.t("ota_beacon")
        elif hosting:
            self.status.value = self.t("ota_hosting", t=duration(st.host_until - now))
        elif st.chasing:
            self.status.value = self.t("ota_chasing", call=st.chasing)
        else:
            self.status.value = self.t("ota_idle")
        self.busy.visible = self._sending
        # the rest only when something in it changed (not every few seconds: on a phone each rebuild of the lists
        # was sent whole and made the screen slow to answer taps)
        signature = (hosting, st.chasing, tuple(st.chasers), st.awaiting_beacon, eng.aprsis is not None,
                     len(eng.ota_log), int(now // 60), tuple(st.plans))
        self._parts = [self.header, self.composer]
        if signature == self._signature and not self._feed_changed():
            return
        self._parts.append(self.host_box)
        self._signature = signature
        self.host_btn.visible = not hosting
        for b in (self.stay_btn, self.time_btn, self.chasers_btn, self.blast_btn, self.done_btn):
            b.visible = hosting
        self.chasers.controls = [self._chaser_row(c) for c in st.chasers] if hosting else []
        for b in (self.ops_btn, self.plan_btn, self.ping_btn):
            b.visible = not hosting
        self.plans.controls = [self._plan_row(p) for p in st.plans] if not hosting else []
        self.log_btn.badge = (ft.Badge(label=str(len(eng.ota_log)), bgcolor=ft.Colors.PRIMARY, text_color=ft.Colors.ON_PRIMARY)
                              if eng.ota_log else None)  # not red: nothing unread, just how many
        self._fill_ops(now)
        self.via_picker.sync()
        self._fill_feed()

    def _feed_changed(self) -> bool:
        eng = self.engine
        last = eng.ota[-1] if eng.ota else None
        states = tuple(eng.message_state(e.get("msg_no")) for e in list(eng.ota)[-20:] if e.get("kind") == "out")
        sig = (len(eng.ota), id(last), states, len(eng.ota_ops), eng.ota_ops_heard, tuple(sorted(eng.ota_state.worked)))
        return sig != self._feed_sig

    def _fill_feed(self) -> None:
        """The talk with the bot: a bubble is built once and kept (rebuilt only when its sent state changes), so
        a refresh sends the phone only what is new, not every bubble again."""
        eng = self.engine
        cache: dict = {}

        def bubble(e: dict) -> ft.Control:
            key = (id(e), eng.message_state(e.get("msg_no")) if e.get("kind") == "out" else None)
            cache[key] = self._bubbles.get(key) or self._bubble(e)
            return cache[key]

        controls = with_days(self.t, list(eng.ota)[-FEED_MAX:], bubble, dividers=self._dividers)
        shown = {id(c) for c in controls}
        self._dividers = {k: v for k, v in self._dividers.items() if id(v) in shown}
        self._bubbles = cache
        last = eng.ota[-1] if eng.ota else None
        self._feed_sig = (len(eng.ota), id(last),
                          tuple(eng.message_state(e.get("msg_no")) for e in list(eng.ota)[-20:] if e.get("kind") == "out"),
                          len(eng.ota_ops), eng.ota_ops_heard, tuple(sorted(eng.ota_state.worked)))
        if [id(c) for c in controls] != [id(c) for c in self.feed.controls]:  # nothing new: nothing sent
            self.feed.controls = controls or [ft.Text(self.t("ota_empty"), color=ft.Colors.ON_SURFACE_VARIANT)]
            self._parts.append(self.feed)

    def parts(self) -> list[ft.Control] | None:
        return self._parts if self.built and self._parts else None

    def _fill_ops(self, now: float) -> None:
        eng = self.engine
        def worked(station: str, when: float) -> bool:
            return eng.ota_state.has_worked(station, when, eng.ota_ops.get(station))
        # those we already have a QSL from at the end: the list starts with who is still to be called
        ops = sorted(eng.ota_ops.values(), key=lambda o: (worked(o.station, now), o.minutes_left(now) is None,
                                                          o.minutes_left(now) or 0))
        ops = [o for o in ops if o.minutes_left(now) != 0]
        heard = eng.ota_ops_heard
        self.ops_title.value = (self.t("ota_on_air", n=len(ops)) + (f" · {clock(heard)}" if heard else ""))
        self.ops_btn.content = self.t("ota_refresh") + (f" ({len(ops)})" if heard else "")
        here = eng.my_position()
        rows: list[ft.Control] = []
        kept: dict = {}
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
            done = worked(op.station, now)
            logged = None if done else eng.ota_logged(op.station)
            row_key = (op.station, tuple(bits), op.description, me, done, logged)
            if row_key in self._op_rows:  # the same as shown: the same row (nothing sent again)
                kept[row_key] = self._op_rows[row_key]
                rows.append(kept[row_key])
                continue
            name: list[ft.Control] = [ft.Text(op.station, weight=ft.FontWeight.BOLD,
                                              color=ft.Colors.PRIMARY if me else None)]
            if done:  # its QSL is in: worked already
                name += [ft.Icon(ft.Icons.CHECK_CIRCLE, size=16, color=ft.Colors.GREEN),
                         ft.Text(self.t("ota_worked"), size=12, color=ft.Colors.GREEN)]
            elif logged is not None:  # worked in an earlier op: this one scores again
                name.append(ft.Text(self.t("ota_in_log", date=units.current.date_text(logged)), size=12,
                                    color=ft.Colors.ON_SURFACE_VARIANT))
            chase = (ft.OutlinedButton if done else ft.FilledTonalButton)(
                self.t("ota_chase"), icon=ft.Icons.CALL_MADE, on_click=lambda _e, s=op.station: self._chase_from_list(s))
            kept[row_key] = ft.Row([
                ft.Column([ft.Row(name, spacing=6, tight=True, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                           ft.Text(" · ".join(b for b in bits if b) + (f" · {op.description}" if op.description else ""),
                                   size=12, color=ft.Colors.ON_SURFACE_VARIANT, max_lines=2,
                                   overflow=ft.TextOverflow.ELLIPSIS)],
                          spacing=0, tight=True, expand=True),
                ft.IconButton(ft.Icons.INFO_OUTLINE, icon_size=20, tooltip=self.t("ota_info_tip"),  # answer: in the row
                              on_click=lambda _e, s=op.station: self._send_now(f"INFO! {s}")),
                chase,
            ], spacing=4, vertical_alignment=ft.CrossAxisAlignment.CENTER)
            rows.append(kept[row_key])
        self._op_rows = kept
        if not rows:
            rows = [ft.Text(self.t("ota_none"), size=13, color=ft.Colors.ON_SURFACE_VARIANT)]
        if [id(c) for c in rows] != [id(c) for c in self.ops.controls]:
            self.ops.controls = rows
        many = len(rows) > 5  # a scrolled list: only when long (else the window grows to the whole screen)
        self.ops.height = 380 if many else None
        self.ops.scroll = ft.ScrollMode.AUTO if many else None

    def _show_ops(self, _e=None) -> None:
        """Who is on the air, in a window; asked anew (CQ!) when nobody was asked yet or long ago and the bot
        would answer now."""
        eng = self.engine
        if time.time() - eng.ota_ops_heard > 5 * 60 and not eng.ota_wait("CQ!"):
            self.app.page.run_task(self._quiet_cq)
        self._fill_ops(time.time())
        self.app.show_dialog(ft.AlertDialog(
            title=ft.Row([ft.Icon(ft.Icons.PODCASTS, color=ft.Colors.PRIMARY), self.ops_title],
                         spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            content=ft.Container(self.ops, width=480),
            actions=[self.cq_btn, ft.TextButton(self.t("close"), on_click=lambda _e: self.app.pop_dialog())],
            actions_alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        ))

    async def _quiet_cq(self) -> None:
        """The list asked anew on its own: when it cannot go (transmitting off, no internet), the last list
        known stays, without an error (Refresh still says why)."""
        try:
            await self.engine.send_ota("CQ!", self.via_picker.value())
        except Exception:  # noqa: BLE001
            return
        self._signature = None
        self.refresh()
        self.app.update_shown()

    def _show_log(self, _e=None) -> None:
        """The log: what it adds up to, the awards, then every QSO, the newest first."""
        eng = self.engine
        now = time.time()
        day = time.localtime(now)
        st = ota.stats(eng.ota_log, now, time.mktime((day.tm_year, day.tm_mon, day.tm_mday, 0, 0, 0, 0, 0, -1)))

        def tile(value, label: str) -> ft.Control:
            return ft.Container(
                ft.Column([ft.Text(str(value), size=22, weight=ft.FontWeight.BOLD, color=ft.Colors.PRIMARY),
                           ft.Text(label, size=12, color=ft.Colors.ON_SURFACE_VARIANT)],
                          spacing=0, tight=True, horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                width=96, padding=ft.Padding.symmetric(vertical=6), border_radius=8,
                border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT), alignment=ft.Alignment.CENTER)

        rows: list[ft.Control] = []
        if not eng.ota_log:
            rows.append(ft.Text(self.t("ota_log_empty"), color=ft.Colors.ON_SURFACE_VARIANT))
        else:
            rows.append(ft.Row([tile(st["total"], self.t("ota_stat_total")), tile(st["chased"], self.t("ota_stat_chased")),
                                tile(st["hosted"], self.t("ota_stat_hosted")),
                                tile(st["stations"], self.t("ota_stat_stations")),
                                tile(st["today"], self.t("ota_stat_today"))], wrap=True, spacing=6, run_spacing=6))
            far = st["far"]
            if far:
                rows.append(ft.Row([ft.Icon(ft.Icons.STRAIGHTEN, size=18, color=ft.Colors.PRIMARY),
                                    ft.Text(self.t("ota_stat_far", km=units.current.distance_text(far["km"]),
                                                   call=far["station"]), expand=True)], spacing=8))
        if eng.ota_awards:
            rows.append(ft.Row([ft.Icon(ft.Icons.EMOJI_EVENTS, size=18, color=ft.Colors.AMBER),
                                ft.Text(self.t("ota_awards"), weight=ft.FontWeight.BOLD)], spacing=8))
            rows.append(ft.Row([ft.Container(ft.Text(a["name"], size=12), padding=ft.Padding.symmetric(horizontal=10, vertical=4),
                                             border_radius=12, bgcolor=ft.Colors.with_opacity(0.2, ft.Colors.AMBER),
                                             tooltip=units.current.date_time_text(a["time"]))
                                for a in reversed(eng.ota_awards)], wrap=True, spacing=6, run_spacing=6))
        if eng.ota_log:
            rows.append(ft.Row([self._upload_button(s) for s in logupload.SERVICES], wrap=True, spacing=16,
                               run_spacing=6))
            rows.append(ft.Divider(height=8))
        for q in reversed(eng.ota_log):
            chase = q.get("role") == "chase"
            bits = [units.current.date_time_text(q["time"]), q.get("grid") or ""]
            if q.get("km") is not None:
                bits.append(units.current.distance_short(q["km"]))
            if q.get("text"):
                bits.append(q["text"])
            bits += [f"{name} ✓" for key, name in logupload.SERVICES.items() if q.get(key)]
            rows.append(ft.Row([
                ft.Icon(ft.Icons.CALL_MADE if chase else ft.Icons.CELL_TOWER, size=18, color=ft.Colors.PRIMARY,
                        tooltip=self.t("ota_role_chase" if chase else "ota_role_host")),
                ft.Column([ft.Text(q["station"], weight=ft.FontWeight.BOLD),
                           ft.Text(" · ".join(b for b in bits if b), size=12, color=ft.Colors.ON_SURFACE_VARIANT)],
                          spacing=0, tight=True, expand=True),
            ], spacing=10, vertical_alignment=ft.CrossAxisAlignment.START))
        long = len(eng.ota_log) > 4
        self.app.show_dialog(ft.AlertDialog(
            title=ft.Row([ft.Icon(ft.Icons.MENU_BOOK_OUTLINED, color=ft.Colors.PRIMARY),
                          ft.Text(self.t("ota_log_title"), expand=True)], spacing=8),
            content=ft.Column(rows, spacing=8, tight=True, width=520, height=460 if long else None,
                              scroll=ft.ScrollMode.AUTO if long else None),
            actions=[*([ft.PopupMenuButton(  # the band only when wanted: the QSO may have gone over the internet
                content=ft.Row([ft.Icon(ft.Icons.SAVE_ALT, color=ft.Colors.PRIMARY, size=18),
                                ft.Text(self.t("ota_adif"), color=ft.Colors.PRIMARY)], spacing=6, tight=True),
                items=[ft.PopupMenuItem(self.t("ota_adif_no_band"),
                                        on_click=lambda _e: self.app.page.run_task(self._export_adif, None)),
                       ft.PopupMenuItem(self.t("ota_adif_2m"),
                                        on_click=lambda _e: self.app.page.run_task(self._export_adif, "2m"))])]
                       if eng.ota_log else []),
                     ft.TextButton(self.t("close"), on_click=lambda _e: self.app.pop_dialog())],
        ))

    def _upload_button(self, service: str) -> ft.Control:
        """"Upload to QRZ (3)": the QSOs not yet there; the band is picked, as both services need one."""
        label = self.t("ota_upload", service=logupload.SERVICES[service])
        n = len(self.engine.ota_pending(service))
        return ft.PopupMenuButton(
            content=ft.Row([ft.Icon(ft.Icons.CLOUD_UPLOAD_OUTLINED, color=ft.Colors.PRIMARY, size=18),
                            ft.Text(f"{label} ({n})", color=ft.Colors.PRIMARY)], spacing=6, tight=True),
            items=[ft.PopupMenuItem(text, on_click=lambda _e, b=band: self._ask_upload(service, b))
                   for band, text in (("2m", "2 m"), ("70cm", "70 cm"))])

    def _ask_upload(self, service: str, band: str) -> None:
        """Before anything leaves: how many QSOs, where to, with which band."""
        name = logupload.SERVICES[service]
        if not self.engine.ota_login(service):
            self.app.toast(self.t("ota_upload_no_login", service=name), error=True)
            return
        n = len(self.engine.ota_pending(service))
        if not n:
            self.app.toast(self.t("ota_upload_none", service=name))
            return
        asked = False

        def go(_e=None) -> None:
            nonlocal asked
            if asked:  # a second tap while the window closes
                return
            asked = True
            self.app.pop_dialog()  # the question
            self.app.pop_dialog()  # the log under it: opened again, it shows the new marks
            self.app.toast(self.t("ota_uploading", service=name))
            self.app.page.run_task(self._upload, service, band)

        title = self.t("ota_upload", service=name)
        self.app.show_dialog(ft.AlertDialog(
            title=ft.Text(title),
            content=ft.Text(self.t("ota_upload_confirm", n=n, service=name, band=band), width=440),
            actions=[ft.TextButton(self.t("cancel"), on_click=lambda _e: self.app.pop_dialog()),
                     ft.FilledButton(title, on_click=go)],
        ))

    async def _upload(self, service: str, band: str) -> None:
        name = logupload.SERVICES[service]
        got = await self.engine.ota_upload(service, band)
        text = self.t("ota_upload_done", service=name, sent=got["sent"], dup=got["dup"], failed=got["failed"])
        if got["error"]:
            text += f" · {got['error']}"
        self.app.toast(text, error=bool(got["error"]), seconds=10)

    async def _export_adif(self, band: str | None) -> None:
        """The log for another logbook: an .adi file where the user picks."""
        data = self.engine.ota_adif(band).encode("ascii")
        call = ota.base_call(str(self.engine.me)) or "APRS"
        try:
            path = await ft.FilePicker().save_file(dialog_title=self.t("ota_adif"),
                                                   file_name=f"{call}_APRSOTA_{time.strftime('%Y-%m-%d')}.adi",
                                                   src_bytes=data)
            if path and not self.app.mobile:  # a computer: the picker only gives the place, the file is ours to write
                Path(path).write_bytes(data)
            if path:
                self.app.toast(self.t("routes_saved", path=path))
        except Exception as err:  # noqa: BLE001
            self.app.toast(str(err), error=True)

    def _chase_from_list(self, station: str) -> None:
        self.app.pop_dialog()  # the list closes; the call's own dialog comes instead
        self._chase(station)

    def _chaser_row(self, call: str) -> ft.Control:
        return ft.Container(
            ft.Row([ft.Icon(ft.Icons.PERSON_OUTLINE, size=18), ft.Text(call, weight=ft.FontWeight.BOLD, expand=True),
                    ft.FilledButton(self.t("ota_qsl"), icon=ft.Icons.CHECK, on_click=lambda _e, c=call: self._qsl(c))],
                   vertical_alignment=ft.CrossAxisAlignment.CENTER),
            padding=ft.Padding.only(left=10, right=4, top=2, bottom=2), border_radius=8,
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
        )

    def _plan_row(self, start: float) -> ft.Control:
        """One of our planned ops: when (our clock, and as the bot has it), and a way to take it back."""
        return ft.Container(
            ft.Row([ft.Icon(ft.Icons.EVENT, size=18, color=ft.Colors.PRIMARY),
                    ft.Text(f"{units.current.date_time_text(start)} ({ota.plan_time(start)[11:]})", expand=True),
                    ft.TextButton(self.t("ota_unplan"), icon=ft.Icons.EVENT_BUSY_OUTLINED,
                                  on_click=lambda _e, p=start: self._unplan(p))],
                   vertical_alignment=ft.CrossAxisAlignment.CENTER),
            padding=ft.Padding.only(left=10, right=4, top=2, bottom=2), border_radius=8,
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
        )

    def _bubble(self, e: dict) -> ft.Control:
        kind = e.get("kind")
        meta: list[ft.Control] = [ft.Text(stamp(e["time"]), size=11, color=ft.Colors.ON_SURFACE_VARIANT)]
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
        """A command to the bot; not sent (with why) when the bot would not answer it now. One at a time: while a
        command is on its way (radio and internet take a moment), another tap does not send it again."""
        if self._sending:
            return False
        wait = self.engine.ota_wait(text)
        if wait:
            self.app.toast(self.t("ota_wait", t=duration(wait)), error=True)
            return False
        self._sending = True
        self._show_busy()
        try:
            ok = await self.app.guard(self.engine.send_ota(text, self.via_picker.value()))
        finally:
            self._sending = False
        self._signature = None
        self.refresh()
        self.app.update_shown()
        return ok

    def _show_busy(self) -> None:
        """The spinner and "Sending…" in the header at once, before the radio or the internet answers."""
        self.busy.visible = self._sending
        if self._sending:
            self.status.value = self.t("ota_sending")
        if self.built:
            self.app.page.update(self.busy, self.status)

    def _send_now(self, text: str) -> None:
        self.app.page.run_task(self._go, text)

    async def _send(self, _e) -> None:
        text = (self.text.value or "").strip()
        if not text or self._sending:
            return
        self.text.value = ""  # cleared at once: the tap is seen to have worked
        self.text.update()
        if not await self._go(text):
            self.text.value = text  # not sent: the text back, to try again
            self.text.update()

    def _last_replies(self) -> dict[str, str]:
        """The template last sent from each of the dialogs (chase, host, qsl…), as written."""
        try:
            saved = json.loads(self.engine.config.ota_replies or "{}")
        except ValueError:
            return {}
        return saved if isinstance(saved, dict) else {}

    def _ask(self, kind: str, title: str, hint: str, command, note: str | None = None, value: str = "",
             action: str | None = None, call: str | None = None, required: bool = False) -> None:
        """A small dialog: one line of text, then `command(text)` is sent (`required`: not without the text).
        The field starts with the template last sent from this `kind` of dialog, while it is still in the list."""
        prefill = ""
        last = self._last_replies().get(kind)
        if last in template_list(self.app):
            prefill = value = msg_templates.fill(last, template_values(self.app, call))[:50].strip()
        picks: list[tuple[str, str]] = []  # (the template, the text it put in)
        field = ft.TextField(hint_text=hint, value=value, autofocus=True, dense=True, max_length=50)

        done = False
        closed = False
        label = action or self.t("send")
        send_btn = ft.FilledButton(label)
        cancel_btn = ft.TextButton(self.t("cancel"))
        dialog: ft.AlertDialog

        def close_dialog(_e=None) -> None:
            nonlocal closed
            if not closed:
                closed = True
                self.app.pop_dialog()

        def on_dismiss(_e=None) -> None:
            nonlocal closed
            closed = True

        cancel_btn.on_click = close_dialog

        def working(on: bool) -> None:
            """A spinner on the button at once: the tap was seen, the command is on its way."""
            if closed:
                return
            field.disabled = cancel_btn.disabled = send_btn.disabled = on
            send_btn.content = (ft.Row([ft.ProgressRing(width=16, height=16, stroke_width=2),
                                        ft.Text(self.t("ota_sending"))], spacing=8, tight=True) if on else label)
            with contextlib.suppress(RuntimeError):
                dialog.update()

        async def go(_e=None) -> None:
            """A second tap while it is being sent does nothing; the dialog closes once the command went out (or
            stays, with the spinner gone, when it could not – the reason in a bar)."""
            nonlocal done, closed
            if done or (required and not (field.value or "").strip()):
                return
            done = True
            typed = (field.value or "").strip()
            text = command(typed)
            working(True)
            ok = await self._go(text)
            if ok:
                used = [template for template, filled in picks if filled in typed]
                if used:
                    self.engine.config.ota_replies = json.dumps(self._last_replies() | {kind: used[-1]},
                                                                ensure_ascii=False)
                    self.app.save_config_soon()
                if not closed:
                    closed = True
                    self.app.pop_dialog()
                    self.app.update_shown()
                return
            done = False
            working(False)

        send_btn.on_click = go
        field.on_submit = go

        def picked(template: str) -> None:
            picks.append((template, msg_templates.fill(template, template_values(self.app, call)).strip()))

        def insert(text: str) -> None:
            nonlocal prefill
            if prefill and field.value == prefill:
                field.value = ""  # the untouched default gives way to the one picked, not added to
            prefill = ""
            insert_text(self.app, field, text)

        menu = template_menu(self.app, insert, call=lambda: call, picked=picked)
        line = ft.Row([ft.Container(field, expand=True), menu],
                      vertical_alignment=ft.CrossAxisAlignment.START)
        content = [line] + ([ft.Text(note, size=12, color=ft.Colors.ON_SURFACE_VARIANT)] if note else [])
        dialog = ft.AlertDialog(
            title=ft.Text(title),
            content=ft.Column(content, tight=True, spacing=8, width=440),
            actions=[cancel_btn, send_btn],
            on_dismiss=on_dismiss,
        )
        self.app.show_dialog(dialog)

    def _chase(self, station: str) -> None:
        self._ask("chase", self.t("ota_chase_title", call=station), self.t("ota_chase_hint"),
                  lambda text: f"CHASE {station} {text}".strip(), self.t("ota_chase_note"),
                  action=self.t("ota_chase"), call=station)

    def _host(self, _e=None) -> None:
        self._ask("host", self.t("ota_host"), self.t("ota_host_hint"), lambda text: f"HOST {text}".strip(),
                  self.t("ota_host_note"), action=self.t("ota_host_go"))

    def _qsl(self, call: str) -> None:
        self._ask("qsl", self.t("ota_qsl_title", call=call), self.t("ota_qsl_hint"),
                  lambda text: f"QSL {call} {text}".strip(), value="73", action=self.t("ota_qsl"), call=call)

    def _done(self, _e=None) -> None:
        self._ask("done", self.t("ota_done_title"), self.t("ota_done_hint"), lambda text: f"DONE {text}".strip(),
                  action=self.t("ota_done"))

    def _blast(self, _e=None) -> None:
        self._ask("blast", self.t("ota_blast_title"), self.t("ota_blast_hint"), lambda text: f"BLAST {text}",
                  action=self.t("ota_blast"), required=True)

    def _unplan(self, start: float) -> None:
        """A plan taken back: asked first (the bot tells Discord, and a plan made again goes to the end of the
        list there)."""
        def go(_e=None) -> None:
            self.app.pop_dialog()
            self._send_now(f"UNPLAN {ota.plan_time(start)}")

        self.app.show_dialog(ft.AlertDialog(
            title=ft.Text(self.t("ota_unplan_title", when=units.current.date_time_text(start))),
            actions=[ft.TextButton(self.t("ota_unplan_keep"), on_click=lambda _e: self.app.pop_dialog()),
                     ft.FilledButton(self.t("ota_unplan"), on_click=go)],
        ))

    def _plan(self, _e=None) -> None:
        """A planned op: the day (today and the next 7), the start in our own time, what it is; what goes to the
        bot (in UTC) shown as it is typed, and not sent when the bot would refuse it (it says why once a day,
        then nothing)."""
        now = time.time()
        today = dt.date.today()
        days = [today + dt.timedelta(days=i) for i in range(ota.PLAN_MAX_DAYS + 1)]
        soon = dt.datetime.fromtimestamp(now + 3600).replace(minute=0, second=0, microsecond=0)
        day = ft.Dropdown(label=self.t("ota_plan_day"), value=soon.date().isoformat(), dense=True, expand=True,
                          options=[ft.DropdownOption(key=d.isoformat(),
                                                     text=units.current.date_text(time.mktime(d.timetuple())))
                                   for d in days])
        clock_field = ft.TextField(label=self.t("ota_plan_time"), value=soon.strftime("%H:%M"), dense=True, width=120,
                                   keyboard_type=ft.KeyboardType.DATETIME)
        what = ft.TextField(hint_text=self.t("ota_plan_hint"), dense=True, max_length=ota_text_room("PLAN 2026-01-01T00:00Z "))
        sends = ft.Text(size=12, font_family="monospace", color=ft.Colors.ON_SURFACE_VARIANT, selectable=True)
        problem = ft.Text(size=12, color=ft.Colors.ERROR, visible=False)
        go_btn = ft.FilledButton(self.t("ota_plan_go"))
        closed = False

        def command() -> str | None:
            """The PLAN command for what is filled in; None (the reason shown) when it would not go."""
            start = ota.plan_start(dt.date.fromisoformat(day.value or today.isoformat()).timetuple()[:3],
                                   clock_field.value or "")
            why = "bad_time" if start is None else ota.plan_problem(start, time.time(), self.engine.ota_state.plans)
            problem.value = self.t(f"ota_plan_{why}") if why else ""
            problem.visible = bool(why)
            go_btn.disabled = bool(why)
            text = f"PLAN {ota.plan_time(start)} {(what.value or '').strip()}".strip() if start is not None else ""
            sends.value = self.t("ota_plan_sends", text=text) if text and not why else ""
            return None if why else text

        def changed(_e=None) -> None:
            command()
            with contextlib.suppress(RuntimeError):
                dialog.update()

        def picked(e) -> None:
            if e.control.value:
                clock_field.value = e.control.value.strftime("%H:%M")
                changed()

        def pick_time(_e=None) -> None:
            start = ota.plan_start(today.timetuple()[:3], clock_field.value or "")
            value = dt.datetime.fromtimestamp(start).time() if start is not None else soon.time()
            self.app.page.show_dialog(ft.TimePicker(value=value, on_change=picked, cancel_text=self.t("cancel"),
                                                    confirm_text="OK", help_text=self.t("ota_plan_time")))

        def on_dismiss(_e=None) -> None:
            nonlocal closed
            closed = True

        async def go(_e=None) -> None:
            nonlocal closed
            text = command()
            if not text or go_btn.disabled:
                return
            go_btn.disabled = True
            changed()
            if await self._go(text):
                if not closed:
                    closed = True
                    self.app.pop_dialog()
                    self.app.update_shown()
                return
            changed()  # not sent (why: in a bar): the button back

        day.on_select = changed
        clock_field.on_change = changed
        what.on_change = changed
        what.on_submit = go
        go_btn.on_click = go
        dialog = ft.AlertDialog(
            title=ft.Text(self.t("ota_plan")),
            content=ft.Column([
                ft.Row([day, clock_field, ft.IconButton(ft.Icons.SCHEDULE, tooltip=self.t("ota_plan_pick"),
                                                        on_click=pick_time)],
                       vertical_alignment=ft.CrossAxisAlignment.CENTER),
                what, sends, problem,
                ft.Text(self.t("ota_plan_note"), size=12, color=ft.Colors.ON_SURFACE_VARIANT),
                ft.TextButton(self.t("ota_plans_site"), icon=ft.Icons.PUBLIC, url=ota.PLANS_URL),
            ], tight=True, spacing=8, width=460),
            actions=[ft.TextButton(self.t("cancel"), on_click=lambda _e: self.app.pop_dialog()), go_btn],
            on_dismiss=on_dismiss,
        )
        command()
        self.app.show_dialog(dialog)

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
            actions=[ft.TextButton(self.t("close"), on_click=lambda _e: self.app.pop_dialog())],
        ))
