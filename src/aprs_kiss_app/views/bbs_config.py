"""BBS SERVER, the sysop's tabs: the settings as a form, the users, and the BBS files in an editor (computers only).

Everything lives in the BBS folder (bbs.toml, users.toml, welcome.txt, help.txt, info.txt), as before; these tabs only
spare the sysop a text editor. A running BBS takes the changes at once (it reloads its settings and users).
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

import flet as ft

from aprs_kiss_core.bbs import BbsConfigError
from aprs_kiss_core.bbs.storage import (
    EDITABLE,
    PLACEHOLDERS,
    TEXT_FILES,
    BbsSettings,
    Store,
    User,
    Users,
    base_call,
    default_text,
    fill,
    load_settings,
    prepare_folder,
    read_text,
    save_file,
    update_settings,
)

from .base import MONO, clock, field_label

if TYPE_CHECKING:
    from .bbs import BbsView

SAMPLE_CALL = "N0CALL"  # the caller the preview shows


def _number(field: ft.TextField, low: int = 0) -> int:
    name = field_label(field)
    try:
        value = int((field.value or "").strip())
    except ValueError:
        raise ValueError(name) from None
    if value < low:
        raise ValueError(f"{name} >= {low}")
    return value


def deny_list(text: str) -> list[str]:
    """Callsigns typed with commas, spaces or on lines: without SSID, upper case, each once."""
    out: list[str] = []
    for part in text.replace(",", " ").replace(";", " ").split():
        call = base_call(part)
        if call and call not in out:
            out.append(call)
    return out


class BbsConfig:
    """The three tabs; `view` is the BBS screen (its app, engine and translations)."""

    def __init__(self, view: BbsView) -> None:
        self.view, self.app, self.engine, self.t = view, view.app, view.engine, view.t
        self.drafts: dict[str, str] = {}  # file -> text edited and not saved yet
        self.file = "welcome.txt"
        self._cursor: int | None = None
        self.settings_panel = self._build_settings()
        self.users_panel = self._build_users()
        self.files_panel = self._build_files()

    # ─── shared ───────────────────────────────────────────────────────────

    @property
    def folder(self):
        return self.engine.bbs_folder()

    def _prepare(self) -> None:
        prepare_folder(self.folder, self.t.language)

    def _applied(self) -> None:
        """A running BBS reads its files again (they were checked before they were written)."""
        if self.engine.bbs:
            self.engine.bbs_reload()

    def _users(self) -> Users:
        """The running BBS's users (the same ones it saves), else the file's."""
        return self.engine.bbs.users if self.engine.bbs else Users(self.folder)

    def _bbs_call(self) -> str:
        if self.engine.bbs:
            return self.engine.bbs.call
        conf = self.engine.config
        return f"{base_call(conf.callsign) or SAMPLE_CALL}-{conf.bbs_ssid}"

    def _done(self, status: ft.Text, text: str, error: bool = False) -> None:
        status.value, status.color = text, ft.Colors.ERROR if error else ft.Colors.GREEN
        self.app.update_shown()

    # ─── Settings (bbs.toml as a form) ────────────────────────────────────

    def _build_settings(self) -> ft.Control:
        t = self.t
        num = dict(keyboard_type=ft.KeyboardType.NUMBER, input_filter=ft.NumbersOnlyInputFilter(), dense=True)
        self.s_name = ft.TextField(label=t("bbs_name"), width=320, dense=True)
        self.s_sysop = ft.TextField(label=t("bbs_sysop"), width=200, dense=True,
                                    capitalization=ft.TextCapitalization.CHARACTERS)
        self.s_address = ft.TextField(label=t("bbs_address"), hint_text="N0CALL-1.#PLZ.CZE.EU", width=420, dense=True,
                                      capitalization=ft.TextCapitalization.CHARACTERS)
        self.s_sessions = ft.TextField(label=t("bbs_max_sessions"), width=200, **num)
        self.s_idle = ft.TextField(label=t("bbs_idle_sec"), width=260, **num)
        self.s_tx = ft.TextField(label=t("bbs_max_tx"), width=420, **num)
        self.s_max = ft.TextField(label=t("bbs_max_messages"), width=320, **num)
        self.s_lines = ft.TextField(label=t("bbs_max_lines"), width=240, **num)
        self.s_keep_p = ft.TextField(label=t("bbs_keep_personal"), width=320, **num)
        self.s_keep_b = ft.TextField(label=t("bbs_keep_bulletins"), width=320, **num)
        self.s_access = ft.Dropdown(label=t("bbs_access"), width=420, dense=True, options=[
            ft.DropdownOption(key="all", text=t("bbs_access_all")),
            ft.DropdownOption(key="list", text=t("bbs_access_list"))])
        self.s_deny = ft.TextField(label=t("bbs_deny"), hint_text="N0CALL, N1CALL", expand=True, dense=True,
                                   capitalization=ft.TextCapitalization.CHARACTERS)
        self.s_ask = ft.Checkbox(label=t("bbs_ask_name"))
        self.s_beacon_every = ft.TextField(label=t("bbs_beacon_every"), width=320, **num)
        self.s_beacon_text = ft.TextField(label=t("bbs_beacon_text"), expand=True, dense=True,
                                          text_style=ft.TextStyle(font_family=MONO))
        self.s_status = ft.Text(size=12)

        def head(key: str) -> ft.Control:
            return ft.Text(t(key), weight=ft.FontWeight.BOLD, color=ft.Colors.PRIMARY)

        def note(key: str) -> ft.Control:
            return ft.Text(t(key), size=12, color=ft.Colors.ON_SURFACE_VARIANT)

        return ft.Column([
            head("bbs_sec_bbs"),
            ft.Row([self.s_name, self.s_sysop, self.s_address], wrap=True),
            note("bbs_sysop_hint"),
            head("bbs_sec_limits"),
            ft.Row([self.s_sessions, self.s_idle, self.s_tx], wrap=True),
            ft.Row([self.s_max, self.s_lines], wrap=True),
            ft.Row([self.s_keep_p, self.s_keep_b], wrap=True),
            note("bbs_keep_hint"),
            head("bbs_sec_access"),
            ft.Row([self.s_access, self.s_ask], wrap=True, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ft.Row([self.s_deny]),
            head("bbs_sec_beacon"),
            ft.Row([self.s_beacon_every]),
            ft.Row([self.s_beacon_text]),
            note("bbs_beacon_hint"),
            ft.Row([ft.FilledButton(t("bbs_cfg_save"), icon=ft.Icons.SAVE, on_click=self._save_settings),
                    ft.TextButton(t("bbs_file_revert"), icon=ft.Icons.UNDO, on_click=lambda _e: self.load_settings()),
                    self.s_status], wrap=True, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        ], spacing=10, scroll=ft.ScrollMode.AUTO, expand=True)

    def load_settings(self) -> None:
        """The form from bbs.toml as it is on disk now (also after it was edited as a file)."""
        try:
            self._prepare()
            st, error = load_settings(self.folder), ""
        except (BbsConfigError, OSError) as err:
            st, error = BbsSettings(), str(err)
        self.s_name.value, self.s_sysop.value, self.s_address.value = st.name, st.sysop, st.address
        for field, value in ((self.s_sessions, st.max_sessions), (self.s_idle, st.idle_timeout_sec),
                             (self.s_tx, st.max_tx_min), (self.s_max, st.max_messages),
                             (self.s_lines, st.max_message_lines), (self.s_keep_p, st.keep_personal_days),
                             (self.s_keep_b, st.keep_bulletins_days), (self.s_beacon_every, st.beacon_every_min)):
            field.value = str(value)
        self.s_access.value = st.access_mode
        self.s_deny.value = ", ".join(st.deny)
        self.s_ask.value = st.ask_name
        self.s_beacon_text.value = st.beacon_text
        self.s_status.value, self.s_status.color = error, ft.Colors.ERROR if error else None

    def settings_values(self) -> dict[tuple[str, str], Any]:
        """The form as bbs.toml values (raises ValueError naming the field that is wrong)."""
        sysop = (self.s_sysop.value or "").strip()
        return {
            ("bbs", "name"): (self.s_name.value or "").strip() or BbsSettings.name,
            ("bbs", "address"): (self.s_address.value or "").strip().upper(),
            ("bbs", "sysop"): base_call(sysop) if sysop else "",
            ("limits", "max_sessions"): _number(self.s_sessions, 1),
            ("limits", "idle_timeout_sec"): _number(self.s_idle, 10),
            ("limits", "max_tx_min"): _number(self.s_tx),
            ("limits", "max_messages"): _number(self.s_max),
            ("limits", "max_message_lines"): _number(self.s_lines, 1),
            ("limits", "keep_personal_days"): _number(self.s_keep_p),
            ("limits", "keep_bulletins_days"): _number(self.s_keep_b),
            ("access", "mode"): self.s_access.value if self.s_access.value in ("all", "list") else "all",
            ("access", "deny"): deny_list(self.s_deny.value or ""),
            ("access", "ask_name"): bool(self.s_ask.value),
            ("beacon", "every_min"): _number(self.s_beacon_every),
            ("beacon", "text"): self.s_beacon_text.value or "",
        }

    def _save_settings(self, _e=None) -> None:
        try:
            values = self.settings_values()
            self._prepare()
            update_settings(self.folder, values)  # one value at a time: the comments in the file stay
            self._applied()
        except ValueError as err:  # BbsConfigError too
            self._done(self.s_status, f"{self.t('invalid')}: {err}", error=True)
            return
        self.drafts.pop("bbs.toml", None)
        self.load_settings()
        self._done(self.s_status, self.t("bbs_saved_live" if self.engine.bbs else "bbs_saved_ok"))

    # ─── Users ────────────────────────────────────────────────────────────

    def _build_users(self) -> ft.Control:
        t = self.t
        self.u_new = ft.TextField(label=t("bbs_user_call"), width=200, dense=True, on_submit=self._add_user,
                                  capitalization=ft.TextCapitalization.CHARACTERS)
        self.u_status = ft.Text(size=12)
        self.u_note = ft.Text(size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        self.u_rows = ft.Column(spacing=0)
        self.u_denied = ft.Row(wrap=True, spacing=6)
        return ft.Column([
            self.u_note,
            ft.Row([self.u_new, ft.FilledButton(t("bbs_user_add"), icon=ft.Icons.PERSON_ADD, on_click=self._add_user),
                    self.u_status], wrap=True, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            self.u_rows,
            ft.Text(t("bbs_blocked"), weight=ft.FontWeight.BOLD),
            self.u_denied,
        ], spacing=10, scroll=ft.ScrollMode.AUTO, expand=True)

    def load_users(self) -> None:
        t = self.t
        try:
            users = self._users()
            st = self.engine.bbs.settings if self.engine.bbs else load_settings(self.folder)
        except (BbsConfigError, OSError) as err:
            self.u_rows.controls, self.u_denied.controls = [ft.Text(str(err), color=ft.Colors.ERROR)], []
            return
        sysop = st.sysop or base_call(self.engine.config.callsign)
        self.u_note.value = t("bbs_users_list" if st.access_mode == "list" else "bbs_users_all", sysop=sysop)
        rows = sorted(users.users.values(), key=lambda u: -u.last)
        self.u_rows.controls = [self._user_row(u, sysop, u.call in st.deny) for u in rows] or [
            ft.Text(t("bbs_no_users"), color=ft.Colors.ON_SURFACE_VARIANT)]
        self.u_denied.controls = [
            ft.Chip(label=ft.Text(call), leading=ft.Icon(ft.Icons.BLOCK, size=16), delete_icon_tooltip=t("bbs_unblock"),
                    on_delete=lambda _e, c=call: self._block(c, False))
            for call in st.deny] or [ft.Text(t("bbs_none_blocked"), color=ft.Colors.ON_SURFACE_VARIANT, size=12)]

    def _user_row(self, u: User, sysop: str, denied: bool) -> ft.Control:
        t = self.t
        about = " · ".join(x for x in (u.name, u.qth, u.home and f"@ {u.home}") if x)
        seen = t("bbs_user_seen", n=u.connections, when=clock(u.last)) if u.last else t("bbs_user_never")
        is_main = u.call == sysop
        return ft.Container(ft.Row([
            ft.Column([
                ft.Row([ft.Text(u.call, font_family=MONO, weight=ft.FontWeight.BOLD),
                        *([ft.Icon(ft.Icons.BLOCK, size=16, color=ft.Colors.ERROR, tooltip=t("bbs_blocked"))]
                          if denied else [])], spacing=6),
                ft.Text(" · ".join(x for x in (about, seen) if x), size=12, color=ft.Colors.ON_SURFACE_VARIANT),
            ], spacing=0, expand=True, tight=True),
            ft.Checkbox(label=t("bbs_user_sysop"), value=u.sysop or is_main, disabled=is_main,
                        tooltip=t("bbs_user_main") if is_main else None,
                        on_change=lambda e, c=u.call: self._set_sysop(c, bool(e.control.value))),
            ft.IconButton(ft.Icons.LOCK_OPEN if denied else ft.Icons.BLOCK, disabled=is_main,
                          tooltip=t("bbs_unblock" if denied else "bbs_block"),
                          on_click=lambda _e, c=u.call, d=denied: self._block(c, not d)),
            ft.IconButton(ft.Icons.DELETE_OUTLINE, tooltip=t("bbs_user_delete"), disabled=is_main,
                          on_click=lambda _e, c=u.call: self._delete_user(c)),
        ], vertical_alignment=ft.CrossAxisAlignment.CENTER),
            padding=ft.Padding.symmetric(vertical=4, horizontal=8), border_radius=6,
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOWEST)

    def _change_users(self, change) -> None:
        try:
            self._prepare()
            users = self._users()
            change(users)
            users.save()
        except (BbsConfigError, OSError, ValueError) as err:
            self._done(self.u_status, f"{self.t('invalid')}: {err}", error=True)
            return
        self.drafts.pop("users.toml", None)
        self.load_users()
        self._done(self.u_status, self.t("bbs_saved_ok"))

    def _add_user(self, _e=None) -> None:
        call = base_call(self.u_new.value or "")
        if not call:
            return

        def add(users: Users) -> None:
            users.add(call)

        self.u_new.value = ""
        self._change_users(add)

    def _set_sysop(self, call: str, on: bool) -> None:
        def change(users: Users) -> None:
            users.add(call).sysop = on

        self._change_users(change)

    def _delete_user(self, call: str) -> None:
        self._change_users(lambda users: users.remove(call))

    def _block(self, call: str, on: bool) -> None:
        try:
            self._prepare()
            deny = list(load_settings(self.folder).deny)
            if on and call not in deny:
                deny.append(call)
            elif not on:
                deny = [c for c in deny if c != call]
            update_settings(self.folder, {("access", "deny"): deny})
            self._applied()
        except (BbsConfigError, OSError) as err:
            self._done(self.u_status, f"{self.t('invalid')}: {err}", error=True)
            return
        self.drafts.pop("bbs.toml", None)
        self.load_users()
        self.load_settings()
        self._done(self.u_status, self.t("bbs_saved_ok"))

    # ─── Files (an editor for the five files) ─────────────────────────────

    def _build_files(self) -> ft.Control:
        t = self.t
        self.f_pick = ft.Dropdown(label=t("bbs_file"), width=260, dense=True, value=self.file,
                                  options=[ft.DropdownOption(key=n, text=n) for n in EDITABLE],
                                  on_select=lambda _e: self._switch(self.f_pick.value or self.file))
        self.f_about = ft.Text(size=12, color=ft.Colors.ON_SURFACE_VARIANT, expand=True)
        self.f_text = ft.TextField(multiline=True, expand=True, min_lines=14, max_lines=26, text_size=13,
                                   text_style=ft.TextStyle(font_family=MONO), on_change=self._edited,
                                   on_selection_change=self._selected)
        self.f_status = ft.Text(size=12)
        self.f_chips = ft.Row([
            ft.Chip(label=ft.Text("{" + p + "}", font_family=MONO, size=12), tooltip=t(f"bbs_ph_{p}"),
                    on_click=lambda _e, p=p: self._insert("{" + p + "}"))
            for p in PLACEHOLDERS], wrap=True, spacing=4, run_spacing=4)
        self.f_preview_btn = ft.OutlinedButton(t("bbs_file_preview"), icon=ft.Icons.VISIBILITY, on_click=self._preview)
        return ft.Column([
            ft.Row([self.f_pick, self.f_about], vertical_alignment=ft.CrossAxisAlignment.CENTER),
            self.f_chips,
            ft.Row([self.f_text]),
            ft.Row([ft.FilledButton(t("bbs_cfg_save"), icon=ft.Icons.SAVE, on_click=self._save_file),
                    self.f_preview_btn,
                    ft.TextButton(t("bbs_file_revert"), icon=ft.Icons.UNDO, on_click=self._revert),
                    ft.TextButton(t("bbs_file_default"), icon=ft.Icons.RESTORE, on_click=self._default),
                    self.f_status], wrap=True, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        ], spacing=8, scroll=ft.ScrollMode.AUTO, expand=True)

    def load_file(self) -> None:
        """The file chosen, from its unsaved draft or from disk."""
        try:
            self._prepare()
        except OSError:
            pass
        name = self.file
        self.f_pick.value = name
        self.f_pick.options = [ft.DropdownOption(key=n, text=n + (" *" if n in self.drafts else "")) for n in EDITABLE]
        self.f_text.value = self.drafts.get(name, read_text(self.folder, name))
        self.f_about.value = self.t(f"bbs_about_{name.split('.')[0]}")
        text_file = name in TEXT_FILES
        self.f_chips.visible = self.f_preview_btn.visible = text_file
        self._cursor = None

    def _switch(self, name: str) -> None:
        self._keep_draft()
        self.file = name
        self.f_status.value = ""
        self.load_file()
        self.app.update_shown()

    def _keep_draft(self) -> None:
        text = self.f_text.value or ""
        if text != read_text(self.folder, self.file):
            self.drafts[self.file] = text
        else:
            self.drafts.pop(self.file, None)

    def _edited(self, _e) -> None:
        if self.file not in self.drafts:  # the first change: the file gets its "*"
            self.drafts[self.file] = self.f_text.value or ""
            self.f_pick.options = [ft.DropdownOption(key=n, text=n + (" *" if n in self.drafts else ""))
                                   for n in EDITABLE]
            self.f_status.value = ""
            self.app.update_shown()
        else:
            self.drafts[self.file] = self.f_text.value or ""

    def _selected(self, e) -> None:
        sel = getattr(e, "selection", None)
        if sel is not None:
            self._cursor = max(sel.base_offset, sel.extent_offset)

    def _insert(self, text: str) -> None:
        value = self.f_text.value or ""
        at = self._cursor if self._cursor is not None and 0 <= self._cursor <= len(value) else len(value)
        self.f_text.value = value[:at] + text + value[at:]
        self._cursor = at + len(text)
        self._edited(None)
        self.app.update_shown()

    def _save_file(self, _e=None) -> None:
        name, text = self.file, self.f_text.value or ""
        try:
            save_file(self.folder, name, text)
            self._applied()
        except (BbsConfigError, OSError) as err:
            self._done(self.f_status, str(err), error=True)
            return
        self.drafts.pop(name, None)
        self.load_file()
        if name == "bbs.toml":
            self.load_settings()
        if name in ("bbs.toml", "users.toml"):
            self.load_users()
        self._done(self.f_status, self.t("bbs_saved_live" if self.engine.bbs else "bbs_saved_ok"))

    def _revert(self, _e=None) -> None:
        self.drafts.pop(self.file, None)
        self.load_file()
        self.f_status.value = ""
        self.app.update_shown()

    def _default(self, _e=None) -> None:
        """The file as a new BBS has it, in the editor; saved only with Save."""
        self.f_text.value = default_text(self.file, self.t.language)
        self._edited(None)
        self._done(self.f_status, self.t("bbs_file_default_hint"))

    def preview_values(self) -> dict[str, Any]:
        user = User(SAMPLE_CALL, name=SAMPLE_CALL)
        if self.engine.bbs:
            return self.engine.bbs.values(user)
        try:
            st = load_settings(self.folder)
        except BbsConfigError:
            st = BbsSettings()
        msgs = Store(self.folder).messages
        return {"call": user.call, "name": user.name, "bbs": self._bbs_call(), "bbsname": st.name,
                "sysop": st.sysop or base_call(self.engine.config.callsign) or SAMPLE_CALL,
                "new": sum(1 for m in msgs.values() if m.kind == "B"), "mine": 0, "total": len(msgs)}

    def _preview(self, _e=None) -> None:
        text = fill(self.f_text.value or "", self.preview_values())
        self.app.show_dialog(ft.AlertDialog(
            title=ft.Text(self.t("bbs_file_preview_title", file=self.file, call=SAMPLE_CALL)),
            content=ft.Container(
                ft.Text(text.rstrip("\n"), font_family=MONO, size=13, selectable=True, color=ft.Colors.GREEN_200),
                bgcolor=ft.Colors.BLACK, padding=12, border_radius=6, width=640),
            actions=[ft.TextButton(self.t("close"), on_click=lambda _e: self.app.page.pop_dialog())],
        ))

    # ─── called by the BBS screen ─────────────────────────────────────────

    def load(self, tab: str) -> None:
        if tab == "settings":
            self.load_settings()
        elif tab == "users":
            self.load_users()
        elif tab == "files":
            self.load_file()

    def stamp(self) -> int:
        """Changes the users tab should show while open (a new user connected, a name typed)."""
        users = self.engine.bbs.users.users if self.engine.bbs else {}
        return hash(tuple((u.call, u.name, u.qth, u.connections, u.sysop) for u in users.values())) ^ int(time.time() // 60)
