"""#APRSThursday: the weekly HOTG net through ANSRVR, with its own feed apart from the inbox."""

from __future__ import annotations

import time

import flet as ft

from aprs_kiss_core import thursday, units

from .base import View, ViaPicker, composer, send_button, message_text, stamp, template_menu, with_days
from .messages import STATE_ICONS


def duration(seconds: float) -> str:
    """'2 d 5 h', '3 h 12 min', '7 min'."""
    s = max(0, int(seconds))
    d, h, m = s // 86400, s % 86400 // 3600, s % 3600 // 60
    if d:
        return f"{d} d {h} h"
    if h:
        return f"{h} h {m} min"
    return f"{max(m, 1)} min"


def local_time(ts: float) -> str:
    return units.current.date_time_text(ts)


FEED_MAX = 150  # the newest messages drawn (all are kept): hundreds of bubbles made the screen slow to answer


class ThursdayView(View):
    key = "thursday"
    icon = ft.Icons.EVENT_OUTLINED
    selected_icon = ft.Icons.EVENT

    def build(self) -> ft.Control:
        self._signature = None
        self._feed_sig = None
        self._bubbles: dict = {}  # (entry, its sent state) → its bubble, kept between refreshes
        self._dividers: dict = {}
        self._parts: list[ft.Control] = []  # filled by refresh
        self.status = ft.Text(size=15, weight=ft.FontWeight.BOLD, expand=True)
        self.member = ft.Text(color=ft.Colors.ON_SURFACE_VARIANT)
        self.wait = ft.Text(size=12, color=ft.Colors.ON_SURFACE_VARIANT, visible=False)
        self.feed = ft.ListView(expand=True, spacing=8, auto_scroll=True, auto_scroll_animation=0, padding=ft.Padding.all(12))
        self.text = ft.TextField(hint_text=self.t("th_placeholder"), expand=True, dense=True,
                                 max_length=thursday.MAX_TEXT, on_submit=self._send)
        compact = self.app.compact
        self.via_picker = ViaPicker(self.app, "thursday_via", lambda: "internet")  # remembered, as in Messages
        self.via = self.via_picker.control
        self.send_btn = send_button(self.t("th_send"), self._send)
        self.leave_btn = ft.TextButton(self.t("th_leave"), icon=ft.Icons.LOGOUT, on_click=self._leave)
        self.composer = composer(self.text, [self.via, template_menu(self.app, self.text)], self.send_btn)
        # one short line: when it starts (or ends); what it is, the group and the map are behind the "i"
        self.header = header = ft.Container(
            ft.Row([ft.Icon(ft.Icons.EVENT, color=ft.Colors.PRIMARY), self.status,
                    ft.IconButton(ft.Icons.INFO_OUTLINE, tooltip=self.t("about"), on_click=self._info)],
                   spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            padding=ft.Padding.only(left=12, right=4, top=4, bottom=4), border_radius=8,
            bgcolor=ft.Colors.SURFACE_CONTAINER,
        )
        return ft.Column(
            [
                header,
                ft.Container(ft.SelectionArea(self.feed), expand=True, border_radius=8,
                             bgcolor=ft.Colors.SURFACE_CONTAINER_LOWEST),
                self.composer,
                self.wait,
            ],
            expand=True,
        )

    def on_event(self, kind, data) -> None:
        if kind == "thursday":
            self._signature = None

    def refresh(self) -> None:
        now = time.time()
        eng = self.engine
        start, end = thursday.window(now)
        until = eng.thursday_member_until(now)
        wait = eng.thursday_wait(now)
        states = tuple(eng.message_state(e.get("msg_no")) for e in eng.thursday if e.get("msg_no"))
        signature = (len(eng.thursday), states, int(now // 30), bool(until), int(wait // 30),
                     eng.aprsis is not None)
        if signature == self._signature:
            self._parts = [self.header, self.composer, self.wait]  # small: the feed only when it changed
            return
        self._signature = signature
        if thursday.is_active(now):
            self.status.value = self.t("th_running", t=duration(end - now))
        else:
            self.status.value = self.t("th_starts_in", t=duration(start - now))
            self.status.tooltip = self.t("th_next", when=local_time(start), t=duration(start - now))
        self.member.value = (self.t("th_member", when=local_time(until)) if until
                             else self.t("th_not_member"))
        self.leave_btn.visible = bool(until)
        self.wait.visible = bool(wait)
        self.wait.value = self.t("th_wait", t=duration(wait)) if wait else ""
        self.send_btn.disabled = bool(wait)
        self.via_picker.sync()
        self._parts = [self.header, self.member, self.leave_btn, self.wait, self.composer]  # (those not on screen are skipped)
        shown = list(eng.thursday)[-FEED_MAX:]
        feed_sig = (len(eng.thursday), id(shown[-1]) if shown else None, states, time.strftime("%Y%m%d"))
        if feed_sig != self._feed_sig:  # a new message or a changed sent state (or a new day): the list again
            self._feed_sig = feed_sig
            cache: dict = {}

            def bubble(e: dict) -> ft.Control:
                key = (id(e), self.engine.message_state(e.get("msg_no")) if e.get("msg_no") else None)
                cache[key] = self._bubbles.get(key) or self._bubble(e)
                return cache[key]

            controls = with_days(self.t, shown, bubble, dividers=self._dividers)
            self._bubbles = cache
            ids = {id(c) for c in controls}
            self._dividers = {k: v for k, v in self._dividers.items() if id(v) in ids}
            self.feed.controls = controls or [ft.Text(self.t("th_empty"), color=ft.Colors.ON_SURFACE_VARIANT)]
            self._parts.append(self.feed)

    def parts(self) -> list[ft.Control] | None:
        return self._parts if self.built else None

    def _bubble(self, e: dict) -> ft.Control:
        kind = e.get("kind")
        out = kind in ("out", "leave")
        meta: list[ft.Control] = [ft.Text(stamp(e["time"]), size=11, color=ft.Colors.ON_SURFACE_VARIANT)]
        if e.get("via") in ("radio", "internet", "both"):
            meta.append(ft.Text(self.t(f"via_{e['via']}"), size=11, color=ft.Colors.ON_SURFACE_VARIANT))
        if out:
            state = self.engine.message_state(e.get("msg_no"))
            if state in STATE_ICONS:
                icon, color = STATE_ICONS[state]
                meta.append(ft.Icon(icon, size=14, color=color, tooltip=self.t(f"state_{state}")))
        if kind == "server":
            return ft.Row([ft.Text(f"{e['from']}: {e['text']}", size=12, italic=True,
                                   color=ft.Colors.ON_SURFACE_VARIANT), *meta], spacing=6, wrap=True)
        sender = [] if out else [ft.Text(e["from"], weight=ft.FontWeight.BOLD, size=12,
                                         color=ft.Colors.PRIMARY)]
        bubble = ft.Container(
            ft.Column([*sender, message_text(self.app, e["text"]), ft.Row(meta, spacing=6, tight=True)],
                      spacing=2, tight=True),
            padding=ft.Padding.symmetric(horizontal=12, vertical=8), border_radius=12,
            bgcolor=ft.Colors.PRIMARY_CONTAINER if out else ft.Colors.SURFACE_CONTAINER_HIGH,
            # as wide as the text, at most the row: a long message wraps instead of running off the screen
            expand=True, expand_loose=True,
        )
        gap = ft.Container(width=40)  # the other side stays a little free, as in Messages
        return ft.Row([gap, bubble] if out else [bubble, gap],
                      alignment=ft.MainAxisAlignment.END if out else ft.MainAxisAlignment.START)

    def _via(self) -> str:
        return self.via_picker.value()

    _sending = False  # a message is on its way

    async def _send(self, _e) -> None:
        text = (self.text.value or "").strip()
        if not text or self._sending:  # a second tap while it is on its way: no second copy
            return
        self.text.value = ""  # cleared at once: the tap is seen to have worked
        self.app.update_shown()
        self._sending = True
        try:
            ok = await self.app.guard(self.engine.send_thursday(text, self._via()))
        finally:
            self._sending = False
        if ok:
            self._signature = None
            self.refresh()
        else:
            self.text.value = text
        self.app.update_shown()

    def _info(self, _e=None) -> None:
        """What APRS Thursday is, whether we are in the group, the map; leaving the group."""
        now = time.time()
        start, _end = thursday.window(now)
        self.leave_btn.on_click = self._leave_from_dialog
        self.app.show_dialog(ft.AlertDialog(
            title=ft.Text("#APRSThursday"),
            content=ft.Column([
                ft.Text(self.t("th_next", when=local_time(start), t=duration(start - now)), weight=ft.FontWeight.BOLD)
                if not thursday.is_active(now) else ft.Text(self.status.value, weight=ft.FontWeight.BOLD),
                self.member,
                ft.Text(self.t("th_about"), size=13),
                ft.Text(self.t("th_rf_hint"), size=12, color=ft.Colors.ON_SURFACE_VARIANT),
                ft.Row([ft.TextButton(self.t("th_map"), icon=ft.Icons.MAP_OUTLINED, url=thursday.MAP_URL),
                        self.leave_btn], wrap=True),
            ], tight=True, spacing=8, width=520),
            actions=[ft.TextButton(self.t("close"), on_click=lambda _e: self.app.page.pop_dialog())],
        ))

    async def _leave_from_dialog(self, e) -> None:
        self.app.page.pop_dialog()
        self.app.update_shown()  # the dialog goes at once, not after the message is out
        await self._leave(e)

    async def _leave(self, _e) -> None:
        if await self.app.guard(self.engine.leave_thursday(self._via())):
            self._signature = None
            self.refresh()
            self.app.update_shown()
