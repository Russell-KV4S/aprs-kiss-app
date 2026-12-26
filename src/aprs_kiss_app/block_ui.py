"""Block a station and report it: from a conversation, a message, a chat line, a bulletin or a station's details.

Blocked (Config.blocked_calls): its messages, packet chat, bulletins and offered files are not shown or announced,
with any SSID; the map and a Mic-E EMERGENCY are not touched. Google Play asks both of every app in which people
write to each other. A report is an e-mail the user sends themselves, to distribution.CONTACT.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import TYPE_CHECKING
from urllib.parse import quote

import flet as ft

from . import distribution

if TYPE_CHECKING:
    from .app import App


def base(call: str) -> str:
    return call.strip().upper().split("-")[0]


def menu_items(app: App, call: str, text: str = "", when: float | None = None,
               done: Callable[[], None] | None = None) -> list[ft.PopupMenuItem]:
    """Block / Unblock and Report, for a ⋮ menu; nothing for our own callsign."""
    if not call or base(call) == base(app.engine.config.callsign or ""):
        return []
    t, blocked = app.t, app.engine.config.is_blocked(call)
    items = [ft.PopupMenuItem(t("blk_unblock" if blocked else "blk_block", call=base(call)),
                              icon=ft.Icons.LOCK_OPEN if blocked else ft.Icons.BLOCK,
                              on_click=lambda _e: (_set(app, call, False, done) if blocked else ask(app, call, done)))]
    if distribution.CONTACT:
        items.append(ft.PopupMenuItem(t("rep_report", call=base(call)), icon=ft.Icons.FLAG_OUTLINED,
                                      on_click=lambda _e: report(app, call, text, when)))
    return items


def ask(app: App, call: str, done: Callable[[], None] | None = None) -> None:
    t = app.t

    def yes(_e) -> None:
        app.pop_dialog()
        _set(app, call, True, done)

    app.show_dialog(ft.AlertDialog(
        title=ft.Text(t("blk_block", call=base(call))),
        content=ft.Text(t("blk_ask", call=base(call), section=f"{t('settings')} › {t('messaging_section')}")),
        actions=[ft.TextButton(t("cancel"), on_click=lambda _e: app.pop_dialog()),
                 ft.FilledButton(t("blk_block", call=base(call)), icon=ft.Icons.BLOCK, on_click=yes)],
    ))


def _set(app: App, call: str, on: bool, done: Callable[[], None] | None = None) -> None:
    conf = app.engine.config
    conf.set_blocked(call, on)
    app.save_config_soon()
    if app.has_view("settings"):  # its field shows it, and saving Settings does not bring the old list back
        field = getattr(app.view("settings"), "blocked_calls", None)
        if field is not None:
            field.value = conf.blocked_calls
    app.toast(app.t("blk_done" if on else "blk_undone", call=base(call)))
    if done:
        done()


def mail_url(app: App, call: str, text: str = "", when: float | None = None) -> str:
    """mailto: with the callsign and the message; the user adds what is wrong and sends it."""
    lines = [f"Station: {call}"]
    if when:
        lines.append("Time: " + time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(when)))
    if text:
        lines.append(f"Message: {text}")
    lines += ["", "What is wrong:", ""]
    return (f"mailto:{distribution.CONTACT}?subject={quote(f'APRS & Packet: report of {call}')}"
            f"&body={quote(chr(10).join(lines))}")


def report(app: App, call: str, text: str = "", when: float | None = None) -> None:
    t = app.t

    async def yes(_e) -> None:
        app.pop_dialog()
        await ft.UrlLauncher().launch_url(mail_url(app, call, text, when))

    app.show_dialog(ft.AlertDialog(
        title=ft.Text(t("rep_report", call=base(call))),
        content=ft.Text(t("rep_ask")),
        actions=[ft.TextButton(t("cancel"), on_click=lambda _e: app.pop_dialog()),
                 ft.FilledButton(t("rep_report", call=base(call)), icon=ft.Icons.MAIL_OUTLINE, on_click=yes)],
    ))
