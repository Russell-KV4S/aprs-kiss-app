"""Winlink e-mail: the mailbox (received, outbox, sent, archive), reading and writing, and one button that
connects to the Winlink servers, sends the outbox and fetches what waits (over the internet for now)."""

from __future__ import annotations

import asyncio
import logging
import time
from pathlib import Path

import flet as ft

from aprs_kiss_core import units, wl2k

from .base import View, template_menu

_LOGGER = logging.getLogger(__name__)

FOLDERS = (wl2k.INBOX, wl2k.OUTBOX, wl2k.SENT, wl2k.ARCHIVE)
FOLDER_ICONS = {wl2k.INBOX: ft.Icons.INBOX, wl2k.OUTBOX: ft.Icons.OUTBOX, wl2k.SENT: ft.Icons.SEND,
                wl2k.ARCHIVE: ft.Icons.ARCHIVE_OUTLINED}
MAX_ATTACH = 2 * 1024 * 1024  # bigger files are refused: Winlink is not for those


def addresses(text: str) -> list[str]:
    return [a.strip() for a in text.replace(";", ",").replace("\n", ",").split(",") if a.strip()]


class WinlinkView(View):
    key = "winlink"
    icon = ft.Icons.MARK_EMAIL_UNREAD_OUTLINED
    selected_icon = ft.Icons.MARK_EMAIL_UNREAD

    def build(self) -> ft.Control:
        t = self.t
        self.folder = wl2k.INBOX
        self._signature = None
        self.status = {"state": "", "text": "", "when": 0.0}
        self.title = ft.Text(size=15, weight=ft.FontWeight.BOLD, expand=True, no_wrap=True,
                             overflow=ft.TextOverflow.ELLIPSIS)
        self.sync_btn = ft.FilledButton(t("wm_connect"), icon=ft.Icons.SYNC, on_click=self._exchange)
        new_btn = (ft.IconButton(ft.Icons.EDIT, tooltip=t("wm_new"), on_click=lambda _e: self._compose())
                   if self.app.compact else
                   ft.OutlinedButton(t("wm_new"), icon=ft.Icons.EDIT, on_click=lambda _e: self._compose()))
        header = ft.Container(
            ft.Row([ft.Icon(ft.Icons.MAIL, color=ft.Colors.PRIMARY), self.title, new_btn, self.sync_btn,
                    ft.IconButton(ft.Icons.INFO_OUTLINE, tooltip=self.t("about"), on_click=self._info)],
                   spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            padding=ft.Padding.only(left=12, right=4, top=4, bottom=4), border_radius=8,
            bgcolor=ft.Colors.SURFACE_CONTAINER)
        self.tabs = ft.Row(spacing=6, wrap=True)
        self.progress = ft.ProgressRing(width=16, height=16, stroke_width=2, visible=False)
        self.status_text = ft.Text(size=12, color=ft.Colors.ON_SURFACE_VARIANT, expand=True)
        status_row = ft.Row([self.progress, self.status_text,
                             ft.TextButton(t("wm_log"), icon=ft.Icons.RECEIPT_LONG, on_click=self._show_log)],
                            spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER)
        self.feed = ft.ListView(expand=True, spacing=6, padding=ft.Padding.all(12))
        return ft.Column([
            header,
            ft.Container(ft.Column([self.tabs, status_row], spacing=4, tight=True),
                         padding=ft.Padding.symmetric(horizontal=8)),
            ft.Container(self.feed, expand=True, border_radius=8, bgcolor=ft.Colors.SURFACE_CONTAINER_LOWEST),
        ], expand=True)

    # ── state ──
    @property
    def box(self) -> wl2k.Mailbox:
        return self.engine.winlink_mailbox()

    def on_event(self, kind, data) -> None:
        if kind != "winlink":
            return
        self._signature = None
        state = data.get("state")
        if state in ("connecting", "exchanging", "done", "error"):
            self.status = {"state": state, "text": data.get("text", ""), "when": time.time(),
                           "received": data.get("received", 0), "sent": data.get("sent", 0)}

    def refresh(self) -> None:
        if not self.built:
            return
        box = self.box
        busy = self.engine.winlink_busy
        msgs = box.messages(self.folder)
        counts = {f: len(list((box.dir / f).glob("*.b2f"))) for f in FOLDERS}
        unread = box.unread()
        signature = (self.folder, tuple((m.mid, box.is_read(m.mid)) for m in msgs), tuple(counts.items()), busy,
                     tuple(self.status.items()), self.engine.winlink_call())
        if signature == self._signature:
            return
        self._signature = signature
        t = self.t
        self.title.value = f"Winlink · {self.engine.winlink_call()}@winlink.org"
        self.sync_btn.disabled = busy
        self.tabs.controls = [self._tab(f, counts[f], unread if f == wl2k.INBOX else 0) for f in FOLDERS]
        self.progress.visible = busy
        self.status_text.value = self._status_text()
        self.status_text.color = ft.Colors.ERROR if self.status.get("state") == "error" else ft.Colors.ON_SURFACE_VARIANT
        if msgs:
            self.feed.controls = [self._row(m) for m in msgs]
        else:
            self.feed.controls = [ft.Text(t("wm_empty"), color=ft.Colors.ON_SURFACE_VARIANT)]

    def _status_text(self) -> str:
        t, s = self.t, self.status
        state = s.get("state")
        if state == "connecting":
            return t("wm_connecting")
        if state == "exchanging":
            return t("wm_exchanging")
        if state == "error":
            return t("wm_error", error=s.get("text", ""))
        if state == "done":
            return t("wm_done", received=s.get("received", 0), sent=s.get("sent", 0),
                     when=units.current.time_text(s["when"]))
        return t("wm_hint")

    def _tab(self, folder: str, count: int, unread: int) -> ft.Control:
        label = self.t(f"wm_{folder}") + (f" ({unread}/{count})" if unread else f" ({count})" if count else "")
        selected = folder == self.folder
        return ft.Chip(label=ft.Text(label), leading=ft.Icon(FOLDER_ICONS[folder], size=18), selected=selected,
                       show_checkmark=False, on_click=lambda _e, f=folder: self._open_folder(f))

    def _open_folder(self, folder: str) -> None:
        self.folder = folder
        self._signature = None
        self.refresh()
        self.app.update_shown()

    def _row(self, m: wl2k.Message) -> ft.Control:
        box = self.box
        incoming = self.folder in (wl2k.INBOX, wl2k.ARCHIVE)
        unread = self.folder == wl2k.INBOX and not box.is_read(m.mid)
        who = wl2k.display_address(m.sender) if incoming else ", ".join(wl2k.display_address(a) for a in m.to + m.cc)
        when = units.current.date_time_text(m.date.timestamp())
        weight = ft.FontWeight.BOLD if unread else ft.FontWeight.NORMAL
        head = [ft.Text(who, size=13, weight=weight, expand=True, no_wrap=True, overflow=ft.TextOverflow.ELLIPSIS)]
        if m.files:
            head.append(ft.Icon(ft.Icons.ATTACH_FILE, size=16, color=ft.Colors.ON_SURFACE_VARIANT))
        head.append(ft.Text(when, size=11, color=ft.Colors.ON_SURFACE_VARIANT))
        preview = " ".join(m.body.split())[:120]
        return ft.Container(
            ft.Column([ft.Row(head, spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                       ft.Text(m.subject, size=15, weight=weight, no_wrap=True, overflow=ft.TextOverflow.ELLIPSIS),
                       ft.Text(preview, size=12, color=ft.Colors.ON_SURFACE_VARIANT, no_wrap=True,
                               overflow=ft.TextOverflow.ELLIPSIS)], spacing=2, tight=True),
            padding=ft.Padding.symmetric(horizontal=12, vertical=8), border_radius=10,
            bgcolor=ft.Colors.PRIMARY_CONTAINER if unread else ft.Colors.SURFACE_CONTAINER_HIGH,
            on_click=lambda _e, mid=m.mid, f=self.folder: self._open(f, mid), ink=True)

    # ── connecting ──
    def _exchange(self, _e=None) -> None:
        if self.engine.winlink_busy:
            return
        if not self.engine.config.configured:
            self.app.toast(self.t("wm_no_call"), error=True)
            return
        if not self.engine.config.winlink_password:
            self.app._ask_winlink_password(self._exchange)  # noqa: SLF001 – the app's shared password dialog
            return
        self.app.page.run_task(self._run_exchange)

    async def _run_exchange(self) -> None:
        try:
            stats = await self.engine.winlink_exchange()
        except wl2k.LoginFailed:
            self.app.toast(self.t("wm_login_failed"), error=True)
            self.engine.config.winlink_password = ""
            self.app._ask_winlink_password(self._exchange)  # noqa: SLF001
        except (ConnectionError, ValueError) as err:
            self.app.toast(self.t("wm_error", error=str(err)), error=True)
        else:
            if stats.received:
                self.folder = wl2k.INBOX
            self.app.toast(self.t("wm_done", received=len(stats.received), sent=len(stats.sent),
                                  when=units.current.time_text()))
        self._signature = None
        self.refresh()
        self.app.update_shown()

    def _show_log(self, _e=None) -> None:
        lines = self.engine.winlink_log or [self.t("wm_no_log")]
        self.app.show_dialog(ft.AlertDialog(
            title=ft.Text(self.t("wm_log")),
            content=ft.Container(ft.ListView([ft.Text(line, size=12, font_family="monospace", selectable=True)
                                              for line in lines], spacing=0), width=620, height=420),
            actions=[ft.TextButton(self.t("close"), on_click=lambda _e: self.app.page.pop_dialog())]))

    # ── reading ──
    def _open(self, folder: str, mid: str) -> None:
        t = self.t
        m = self.box.get(folder, mid)
        if m is None:
            return
        if folder == wl2k.INBOX:
            self.box.mark_read(mid)
            self._signature = None
        meta = [f"{t('wm_from')}: {wl2k.display_address(m.sender)}",
                f"{t('to')}: {', '.join(wl2k.display_address(a) for a in m.to)}"]
        if m.cc:
            meta.append(f"Cc: {', '.join(wl2k.display_address(a) for a in m.cc)}")
        meta.append(units.current.date_time_text(m.date.timestamp(), year=True))
        files = [ft.OutlinedButton(f"{f.name} ({_size(len(f.data))})", icon=ft.Icons.DOWNLOAD,
                                   on_click=lambda _e, f=f: self.app.page.run_task(self._save, f)) for f in m.files]
        actions: list[ft.Control] = []
        if folder in (wl2k.INBOX, wl2k.ARCHIVE):
            actions.append(ft.TextButton(t("wm_reply"), icon=ft.Icons.REPLY, on_click=lambda _e: self._reply(m)))
        actions.append(ft.TextButton(t("wm_forward"), icon=ft.Icons.FORWARD, on_click=lambda _e: self._forward(m)))
        if folder == wl2k.INBOX:
            actions.append(ft.TextButton(t("wm_to_archive"), icon=ft.Icons.ARCHIVE_OUTLINED,
                                         on_click=lambda _e: self._move(m.mid, folder, wl2k.ARCHIVE)))
        actions.append(ft.TextButton(t("bbs_delete"), icon=ft.Icons.DELETE_OUTLINE,
                                     on_click=lambda _e: self._delete(folder, m.mid)))
        actions.append(ft.TextButton(t("close"), on_click=lambda _e: self._close()))
        self.app.show_dialog(ft.AlertDialog(
            title=ft.Text(m.subject, selectable=True),
            content=ft.Column([
                ft.Text("\n".join(meta), size=12, color=ft.Colors.ON_SURFACE_VARIANT, selectable=True),
                ft.Divider(height=1),
                ft.Text(m.body.rstrip(), size=14, selectable=True, font_family="monospace"
                        if any(len(line) > 60 and "  " in line for line in m.body.splitlines()) else None),
                ft.Row(files, wrap=True, spacing=6, visible=bool(files)),
            ], tight=True, spacing=10, width=640, scroll=ft.ScrollMode.AUTO),
            actions=actions))
        self.refresh()
        self.app.update_shown()

    def _close(self) -> None:
        self.app.page.pop_dialog()
        self.refresh()
        self.app.update_shown()

    async def _save(self, f: wl2k.Attachment) -> None:
        try:
            path = await ft.FilePicker().save_file(file_name=f.name, src_bytes=f.data)
            if path and not self.app.mobile:
                await asyncio.to_thread(Path(path).write_bytes, f.data)
        except Exception as err:  # noqa: BLE001 – no picker (some web setups)
            self.app.toast(str(err), error=True)

    def _move(self, mid: str, src: str, dst: str) -> None:
        self.box.move(mid, src, dst)
        self._close_and_refresh()

    def _delete(self, folder: str, mid: str) -> None:
        self.box.delete(folder, mid)
        self._close_and_refresh()

    def _close_and_refresh(self) -> None:
        self._signature = None
        self._close()

    def _reply(self, m: wl2k.Message) -> None:
        self.app.page.pop_dialog()
        subject = m.subject if m.subject.lower().startswith("re:") else f"Re: {m.subject}"
        quoted = "\n".join("> " + line for line in m.body.rstrip().splitlines())
        self._compose([wl2k.display_address(m.sender)], subject, f"\n\n{quoted}\n")

    def _forward(self, m: wl2k.Message) -> None:
        self.app.page.pop_dialog()
        subject = m.subject if m.subject.lower().startswith("fw:") else f"Fw: {m.subject}"
        head = (f"\n\n----- {self.t('wm_forwarded')} -----\n{self.t('wm_from')}: {wl2k.display_address(m.sender)}\n"
                f"{units.current.date_time_text(m.date.timestamp(), year=True)}\n\n")
        self._compose([], subject, head + m.body, files=list(m.files))

    # ── writing ──
    def _compose(self, to: list[str] | None = None, subject: str = "", body: str = "",
                 files: list[wl2k.Attachment] | None = None) -> None:
        t = self.t
        attached: list[wl2k.Attachment] = list(files or [])
        to_f = ft.TextField(label=t("wm_to"), value=", ".join(to or []), hint_text="OK1ABC, name@example.com",
                            autofocus=not to, width=600)
        cc_f = ft.TextField(label="Cc", width=600)
        subj_f = ft.TextField(label=t("wm_subject"), value=subject, max_length=wl2k.message.MAX_SUBJECT, width=600)
        body_f = ft.TextField(label=t("wm_body"), value=body, multiline=True, min_lines=8, max_lines=16, width=600,
                              autofocus=bool(to))
        chips = ft.Row(wrap=True, spacing=6)
        error = ft.Text(color=ft.Colors.ERROR, visible=False)

        def show_files() -> None:
            chips.controls = [ft.Chip(label=ft.Text(f"{f.name} ({_size(len(f.data))})"),
                                      leading=ft.Icon(ft.Icons.ATTACH_FILE, size=16),
                                      on_delete=lambda _e, f=f: (attached.remove(f), show_files(), self.app.update_shown()))
                              for f in attached]

        async def attach(_e) -> None:
            try:
                picked = await ft.FilePicker().pick_files(
                    dialog_title=t("wm_attach"),
                    with_data=bool(self.app.mobile or getattr(self.app.page, "web", False)))
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("File picker failed: %s", err)
                picked = None
            if not picked:
                return
            f = picked[0]
            raw = getattr(f, "bytes", None)
            if raw is not None:
                data = bytes(raw)
            elif f.path:
                try:
                    data = await asyncio.to_thread(Path(f.path).read_bytes)
                except OSError as err:
                    self.app.toast(str(err), error=True)
                    return
            else:
                return
            if len(data) > MAX_ATTACH:
                self.app.toast(t("wm_too_big", size=_size(MAX_ATTACH)), error=True)
                return
            attached.append(wl2k.Attachment(f.name, data))
            show_files()
            self.app.update_shown()

        def queue(send_now: bool) -> None:
            try:
                self.engine.winlink_compose(addresses(to_f.value or ""), (subj_f.value or "").strip(),
                                            body_f.value or "", cc=addresses(cc_f.value or ""), files=attached)
            except ValueError:
                error.value, error.visible = t("wm_missing"), True
                self.app.update_shown()
                return
            self.app.page.pop_dialog()
            self.folder = wl2k.OUTBOX
            self._signature = None
            self.refresh()
            self.app.update_shown()
            if send_now:
                self._exchange()
            else:
                self.app.toast(t("wm_queued"))

        show_files()
        self.app.show_dialog(ft.AlertDialog(
            title=ft.Text(t("wm_new")),
            content=ft.Column([to_f, cc_f, subj_f, body_f,
                               ft.Row([ft.TextButton(t("wm_attach"), icon=ft.Icons.ATTACH_FILE, on_click=attach),
                                       template_menu(self.app, body_f, call=lambda: next(
                                           iter(a.strip() for a in (to_f.value or "").split(",") if a.strip()),
                                           None))]),
                               chips, error], tight=True, spacing=8, width=600, scroll=ft.ScrollMode.AUTO),
            actions=[ft.TextButton(t("cancel"), on_click=lambda _e: self.app.page.pop_dialog()),
                     ft.TextButton(t("wm_later"), icon=ft.Icons.OUTBOX, on_click=lambda _e: queue(False)),
                     ft.FilledButton(t("wm_send"), icon=ft.Icons.SEND, on_click=lambda _e: queue(True))]))

    def _info(self, _e=None) -> None:
        self.app.show_dialog(ft.AlertDialog(
            title=ft.Text("Winlink"),
            content=ft.Column([ft.Text(self.t("wm_about"), size=13),
                               ft.Text(self.t("wm_about_account"), size=12, color=ft.Colors.ON_SURFACE_VARIANT)],
                              tight=True, spacing=8, width=520),
            actions=[ft.TextButton(self.t("close"), on_click=lambda _e: self.app.page.pop_dialog())]))


def _size(n: int) -> str:
    return f"{n} B" if n < 1024 else f"{n / 1024:.0f} kB" if n < 1024 * 1024 else f"{n / 1048576:.1f} MB"
