"""The frame monitor: every frame received and sent, TNC style."""

from __future__ import annotations

import asyncio
import datetime as dt
from pathlib import Path

import flet as ft

from aprs_kiss_core import packetlog
from aprs_kiss_core.monitorfilter import MonitorFilter

from .base import MONO, View, capped_append, clock, toggle

LIMIT = 500
PACKET_ROWS = 300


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
        self.lines_box = ft.Column([
            ft.Row([hint, self.internet, self.dedupe, self.quiet, self.hide_s, self.pause_btn, clear], spacing=0,
                   alignment=ft.MainAxisAlignment.END),
            ft.Container(ft.SelectionArea(self.lines), expand=True, border_radius=8,
                         bgcolor=ft.Colors.SURFACE_CONTAINER_LOWEST),
        ], expand=True)
        # the raw frames: field by field and in hex, saved as a capture for Wireshark, a capture opened again
        self.capture: list[packetlog.Entry] | None = None  # a capture file being looked through (None: live)
        self.packets = ft.ListView(expand=True, spacing=0, auto_scroll=True, auto_scroll_animation=0,
                                   padding=ft.Padding.all(6))
        self.capture_note = ft.Text(size=12, color=ft.Colors.PRIMARY, expand=True)
        self.live_btn = ft.TextButton(self.t("pk_live"), icon=ft.Icons.SENSORS, on_click=self._live, visible=False)
        self.packets_box = ft.Column([
            ft.Row([self.capture_note, self.live_btn,
                    ft.TextButton(self.t("pk_export"), icon=ft.Icons.SAVE_ALT, on_click=self._export),
                    ft.TextButton(self.t("pk_open"), icon=ft.Icons.FOLDER_OPEN, on_click=self._open)],
                   alignment=ft.MainAxisAlignment.END),
            ft.Container(self.packets, expand=True, border_radius=8, bgcolor=ft.Colors.SURFACE_CONTAINER_LOWEST),
        ], expand=True, visible=False)
        self.tab = ft.SegmentedButton(
            selected=["lines"], show_selected_icon=False, on_change=self._tab_changed,
            segments=[ft.Segment(value="lines", label=ft.Text(self.t("pk_tab_lines")), icon=ft.Icon(ft.Icons.SUBJECT)),
                      ft.Segment(value="packets", label=ft.Text(self.t("pk_tab_packets")),
                                 icon=ft.Icon(ft.Icons.DATA_OBJECT))])
        return ft.Column([ft.Row([self.tab]), self.lines_box, self.packets_box], expand=True)

    # ─── the packet log (raw frames) ──────────────────────────────────────

    def _tab_changed(self, e) -> None:
        packets = "packets" in e.control.selected
        self.lines_box.visible, self.packets_box.visible = not packets, packets
        if packets:
            self._fill_packets()
        self.app.update_shown()

    def _packet_row(self, entry: packetlog.Entry) -> ft.Control:
        when = dt.datetime.fromtimestamp(entry.time).strftime("%H:%M:%S") if self.capture is None else \
            dt.datetime.fromtimestamp(entry.time).strftime("%Y-%m-%d %H:%M:%S")
        return ft.Container(
            ft.Text(f"{when} {'>>' if entry.out else '<<'} {packetlog.summary(entry.raw)}", font_family=MONO, size=12,
                    color=ft.Colors.ORANGE if entry.out else None, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
            padding=ft.Padding.symmetric(vertical=2, horizontal=4), border_radius=4, ink=True,
            on_click=lambda _e, en=entry: self._packet_detail(en))

    def _fill_packets(self) -> None:
        source = self.capture if self.capture is not None else list(self.engine.packet_log.entries)
        self.packets.controls = [self._packet_row(e) for e in source[-PACKET_ROWS:]]
        self.live_btn.visible = self.capture is not None
        self.capture_note.value = (self.t("pk_capture", n=len(self.capture)) if self.capture is not None
                                   else self.t("pk_hint"))

    def _packet_detail(self, entry: packetlog.Entry) -> None:
        rows = [ft.Row([ft.Text(k, width=90, size=12, color=ft.Colors.ON_SURFACE_VARIANT),
                        ft.Text(v, font_family=MONO, size=12, selectable=True, expand=True)])
                for k, v in packetlog.fields(entry.raw)]
        self.app.show_dialog(ft.AlertDialog(
            title=ft.Text(f"{clock(entry.time)} {self.t('pk_sent') if entry.out else self.t('pk_heard')}"),
            content=ft.Column([*rows, ft.Divider(),
                               ft.Text(packetlog.hexdump(entry.raw), font_family=MONO, size=11, selectable=True)],
                              tight=True, scroll=ft.ScrollMode.AUTO, width=640),
            actions=[ft.TextButton(self.t("close"), on_click=lambda _e: self.app.page.pop_dialog())],
        ))

    async def _export(self, _e) -> None:
        entries = self.capture if self.capture is not None else list(self.engine.packet_log.entries)
        if not entries:
            self.app.toast(self.t("pk_empty"))
            return
        data = packetlog.to_pcap(entries)
        name = f"aprs-kiss-{dt.datetime.now():%Y-%m-%d-%H%M}.pcap"
        try:
            path = await ft.FilePicker().save_file(dialog_title=self.t("pk_export"), file_name=name,
                                                   allowed_extensions=["pcap"],
                                                   **({"src_bytes": data} if self.app.mobile else {}))
            if path and not self.app.mobile:
                await asyncio.to_thread(Path(path).write_bytes, data)
        except Exception as err:  # noqa: BLE001
            self.app.toast(str(err), error=True)
            return
        if path or self.app.mobile:
            self.app.toast(self.t("pk_saved", n=len(entries)))

    async def _open(self, _e) -> None:
        try:
            files = await ft.FilePicker().pick_files(
                dialog_title=self.t("pk_open"), allowed_extensions=["pcap", "cap"],
                with_data=bool(self.app.mobile or getattr(self.app.page, "web", False)))
            if not files:
                return
            raw = getattr(files[0], "bytes", None)
            if raw is not None:
                data = bytes(raw)
            elif files[0].path:
                data = await asyncio.to_thread(Path(files[0].path).read_bytes)
            else:
                return
            self.capture = packetlog.from_pcap(data)
        except (ValueError, OSError) as err:
            self.app.toast(str(err), error=True)
            return
        except Exception as err:  # noqa: BLE001
            self.app.toast(str(err), error=True)
            return
        self._fill_packets()
        self.app.update_shown()

    def _live(self, _e) -> None:
        self.capture = None
        self._fill_packets()
        self.app.update_shown()

    def _line(self, line: str) -> ft.Text:
        outgoing = " >> " in line[:12]
        internet = is_internet(line)
        color = ft.Colors.ORANGE if outgoing else (ft.Colors.BLUE_GREY if internet else None)
        return ft.Text(line, font_family=MONO, size=12, color=color, no_wrap=False)

    def on_event(self, kind, data) -> None:
        if kind == "monitor" and not self.paused and self._wanted(data["line"]):
            capped_append(self.lines, self._line(data["line"]), LIMIT)
        if (kind == "monitor" and self.built and self.packets_box.visible and self.capture is None
                and not self.paused and self.engine.packet_log.entries and not data["line"][12:17] == "[IS] "):
            capped_append(self.packets, self._packet_row(self.engine.packet_log.entries[-1]), PACKET_ROWS)

    def _toggle(self, _e) -> None:
        self.paused = not self.paused
        self.pause_btn.selected = self.paused  # lit while paused; a tap goes on
        self.pause_btn.tooltip = self.t("resume") if self.paused else self.t("pause")
        if not self.paused:
            self.lines.controls = self._all_lines()
            if self.packets_box.visible and self.capture is None:
                self._fill_packets()
        self.app.update_shown()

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
        self.app.update_shown()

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
        self.app.update_shown()

    def _clear(self, _e) -> None:
        self.engine.monitor.clear()
        self.engine.monitor_rf.clear()
        self.engine.packet_log.clear()
        self.lines.controls.clear()
        self.packets.controls.clear()
        self.app.update_shown()
