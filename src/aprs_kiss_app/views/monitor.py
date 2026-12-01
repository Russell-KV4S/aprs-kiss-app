"""The frame monitor: every frame received and sent, TNC style."""

from __future__ import annotations

import flet as ft

from aprs_kiss_core.monitorfilter import MonitorFilter

from .base import MONO, View, capped_append, toggle

LIMIT = 500


def is_internet(line: str) -> bool:
    """Engine monitor lines look like 'HH:MM:SS << [IS] ...' for APRS-IS traffic."""
    return line[12:17] == "[IS] "


class MonitorView(View):
    key = "monitor"
    icon = ft.Icons.LIST_ALT_OUTLINED
    selected_icon = ft.Icons.LIST_ALT

    def build(self) -> ft.Control:
        self.paused = False
        conf = self.engine.config
        self.filter = MonitorFilter(conf.monitor_dedupe, conf.monitor_quiet, conf.monitor_hide_s)
        self.lines = ft.ListView(expand=True, spacing=0, auto_scroll=True, auto_scroll_animation=0, padding=ft.Padding.all(8))
        self.lines.controls = self._all_lines()
        # The same lit / crossed-out icons as on the map: little room taken, the state seen at a glance.
        self.internet = toggle(ft.Icons.PUBLIC_OFF, ft.Icons.PUBLIC, self.engine.config.monitor_internet,
                               self.t("show_internet"), self._internet_changed)
        self.dedupe = toggle(ft.Icons.LAYERS, ft.Icons.LAYERS_CLEAR, conf.monitor_dedupe, self.t("monitor_dedupe"),
                             self._dedupe_changed)
        self.quiet = toggle(ft.Icons.FILTER_LIST, ft.Icons.FILTER_LIST_OFF, conf.monitor_quiet, self.t("monitor_quiet"),
                            self._quiet_changed)
        self.hide_s = toggle(ft.Icons.DONE_ALL, ft.Icons.REMOVE_DONE, conf.monitor_hide_s, self.t("monitor_hide_s"),
                             self._hide_s_changed)
        self.pause_btn = toggle(ft.Icons.PAUSE, ft.Icons.PLAY_ARROW, False, self.t("pause"), self._toggle)
        clear = ft.IconButton(ft.Icons.DELETE_SWEEP_OUTLINED, tooltip=self.t("clear"), on_click=self._clear)
        # on a phone the six buttons fill the row: the hint gives way to them
        hint = ft.Text(self.t("monitor_hint"), color=ft.Colors.ON_SURFACE_VARIANT, expand=True,
                       visible=not self.app.compact)
        return ft.Column(
            [
                ft.Row([hint, self.internet, self.dedupe, self.quiet, self.hide_s, self.pause_btn, clear], spacing=0,
                       alignment=ft.MainAxisAlignment.END),
                ft.Container(ft.SelectionArea(self.lines), expand=True, border_radius=8,
                             bgcolor=ft.Colors.SURFACE_CONTAINER_LOWEST),
            ],
            expand=True,
        )

    def _line(self, line: str) -> ft.Text:
        outgoing = " >> " in line[:12]
        internet = is_internet(line)
        color = ft.Colors.ORANGE if outgoing else (ft.Colors.BLUE_GREY if internet else None)
        return ft.Text(line, font_family=MONO, size=12, color=color, no_wrap=False)

    def on_event(self, kind, data) -> None:
        if kind == "monitor" and not self.paused and self._wanted(data["line"]):
            capped_append(self.lines, self._line(data["line"]), LIMIT)

    def _toggle(self, _e) -> None:
        self.paused = not self.paused
        self.pause_btn.selected = self.paused  # lit while paused; a tap goes on
        self.pause_btn.tooltip = self.t("resume") if self.paused else self.t("pause")
        if not self.paused:
            self.lines.controls = self._all_lines()

    def _wanted(self, line: str) -> bool:
        return (self.engine.config.monitor_internet or not is_internet(line)) and self.filter.wanted(line)

    def _all_lines(self) -> list[ft.Control]:
        source = self.engine.monitor if self.engine.config.monitor_internet else self.engine.monitor_rf
        self.filter.reset()
        return [self._line(line) for line in source if self.filter.wanted(line)][-LIMIT:]

    def _internet_changed(self, e) -> None:
        """Saved like the map's choice; the lines already received are filtered again at once."""
        self.engine.config.monitor_internet = not self.engine.config.monitor_internet
        self.internet.selected = self.engine.config.monitor_internet
        self.app.save_config_soon()
        if not self.paused:
            self.lines.controls = self._all_lines()
        self.app.page.update()

    def _dedupe_changed(self, _e) -> None:
        """Copies of a frame heard again (from more digipeaters) left out, or shown."""
        conf = self.engine.config
        conf.monitor_dedupe = self.filter.dedupe = not conf.monitor_dedupe
        self.dedupe.selected = conf.monitor_dedupe
        self._refilter()

    def _quiet_changed(self, _e) -> None:
        """The nodes' NODES, BEACON and ID broadcasts left out, or shown."""
        conf = self.engine.config
        conf.monitor_quiet = self.filter.quiet = not conf.monitor_quiet
        self.quiet.selected = conf.monitor_quiet
        self._refilter()

    def _hide_s_changed(self, _e) -> None:
        """A connected link's acknowledgements (RR, RNR, REJ) left out, or shown."""
        conf = self.engine.config
        conf.monitor_hide_s = self.filter.hide_s = not conf.monitor_hide_s
        self.hide_s.selected = conf.monitor_hide_s
        self._refilter()

    def _refilter(self) -> None:
        self.app.save_config_soon()
        if not self.paused:
            self.lines.controls = self._all_lines()
        self.app.page.update()

    def _clear(self, _e) -> None:
        self.engine.monitor.clear()
        self.engine.monitor_rf.clear()
        self.lines.controls.clear()
