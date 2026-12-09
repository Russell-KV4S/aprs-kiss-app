"""All the standard APRS queries to one station, in a dialog: what each asks, the query itself, a tap sends it
(aprs_kiss_core.queries.STANDARD). From a station's details (More › All queries…) and the network analysis
(by radio, over the path back)."""

from __future__ import annotations

import flet as ft

from aprs_kiss_core import queries

ICONS = {
    "?APRS?": ft.Icons.LIST_ALT, "?APRSP": ft.Icons.MY_LOCATION, "?APRSS": ft.Icons.INFO_OUTLINE,
    "?APRSD": ft.Icons.CELL_TOWER, "?APRSL": ft.Icons.SETTINGS_INPUT_ANTENNA, "?APRSH": ft.Icons.HEARING,
    "?APRST": ft.Icons.MULTIPLE_STOP, "?APRSO": ft.Icons.PLACE_OUTLINED, "?APRSM": ft.Icons.MARK_EMAIL_UNREAD_OUTLINED,
    "?DX": ft.Icons.SOCIAL_DISTANCE, "?IGATE": ft.Icons.ROUTER_OUTLINED, "?VER": ft.Icons.APPS,
    "?CPU": ft.Icons.MEMORY,
}


def open_queries(app, call: str, via: str = "both", path: list[str] | None = None) -> None:
    """The dialog for `call`; stays open, so several can be asked one after another."""
    t, engine = app.t, app.engine

    async def send(query: str) -> None:
        if await app.guard(engine.send_aprs_message(call, query, via=via, path=path)):
            app.toast(t("q_asked_code", call=call, query=query), seconds=6)

    def tile(query: str, key: str) -> ft.Control:
        return ft.ListTile(
            leading=ft.Icon(ICONS.get(query, ft.Icons.HELP_OUTLINE), color=ft.Colors.PRIMARY, size=20),
            title=ft.Text(t(key)), subtitle=ft.Text(query, font_family="monospace", size=12),
            trailing=ft.Icon(ft.Icons.SEND, size=18, color=ft.Colors.ON_SURFACE_VARIANT),
            dense=True, on_click=lambda _e, q=query: app.page.run_task(send, q))

    # ?APRSH <call>: did it hear this callsign (ours, unless another is typed)?
    other = ft.TextField(label=t("callsign"), value=str(engine.me) if engine.config.configured else "", width=180,
                         dense=True, capitalization=ft.TextCapitalization.CHARACTERS)

    def heard(_e) -> None:
        if (other.value or "").strip():
            app.page.run_task(send, queries.heard_call(other.value or ""))

    heard_row = ft.Row([ft.Icon(ICONS["?APRSH"], color=ft.Colors.PRIMARY, size=20),
                        ft.Text(t("q_hc"), expand=True), other,
                        ft.IconButton(ft.Icons.SEND, tooltip=t("q_send"), on_click=heard)],
                       spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER, wrap=app.compact)
    content = ft.Column([
        ft.Text(t("q_all_hint"), size=12, color=ft.Colors.ON_SURFACE_VARIANT),
        *[tile(q, key) for q, key in queries.STANDARD],
        ft.Container(heard_row, padding=ft.Padding.symmetric(horizontal=16)),
    ], tight=True, spacing=0, width=520, scroll=ft.ScrollMode.AUTO)
    app.show_dialog(ft.AlertDialog(
        title=ft.Row([ft.Icon(ft.Icons.QUESTION_ANSWER_OUTLINED), ft.Text(t("q_all_title", call=call))], spacing=10),
        content=content,
        actions=[ft.TextButton(t("close"), on_click=lambda _e: app.pop_dialog())],
    ))
