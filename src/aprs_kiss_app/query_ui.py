"""The directed queries of APRS 1.2 ch. 15 that the menu has not (aprs_kiss_core.queries.EXTRA, and ?APRSH CALL),
to one station, in a dialog: what each asks, the query itself; a tap sends it, once and without a message number,
and closes the dialog (as the menu closes). From a station's details (More › All queries…) and the network analysis
(by radio, over the path back)."""

from __future__ import annotations

import flet as ft

from aprs_kiss_core import queries

ICONS = {
    "?APRSP": ft.Icons.MY_LOCATION, "?APRSS": ft.Icons.INFO_OUTLINE, "?APRSD": ft.Icons.CELL_TOWER,
    "?APRST": ft.Icons.MULTIPLE_STOP, "?APRSO": ft.Icons.PLACE_OUTLINED, "?APRSM": ft.Icons.MARK_EMAIL_UNREAD_OUTLINED,
    "?APRSH": ft.Icons.HEARING,
}
# the station's More menu and the network analysis menu: (text key, icon, query) of queries.ASK
MENU = tuple((key, ICONS[q], q) for q, key in queries.STANDARD if q in queries.ASK)


def open_queries(app, call: str, via: str = "both", path: list[str] | None = None) -> None:
    """The dialog for `call`."""
    t, engine = app.t, app.engine

    async def send(query: str) -> None:
        app.pop_dialog()
        if await app.guard(engine.send_aprs_message(call, query, via=via, path=path)):
            app.toast(t("q_asked_code", call=call, query=query), seconds=6)

    def tile(query: str, key: str) -> ft.Control:
        return ft.ListTile(
            leading=ft.Icon(ICONS.get(query, ft.Icons.HELP_OUTLINE), color=ft.Colors.PRIMARY, size=20),
            title=ft.Text(t(key)), subtitle=ft.Text(query, font_family="monospace", size=12),
            trailing=ft.Icon(ft.Icons.SEND, size=18, color=ft.Colors.ON_SURFACE_VARIANT),
            dense=True, on_click=lambda _e, q=query: app.page.run_task(send, q))

    # ?APRSH <call>: did it hear this callsign (ours, unless another is typed)? A tile as the others: the callsign
    # field its title, the query below, the same arrow at the end (a tap beside the field, or Enter, sends it)
    other = ft.TextField(label=t("q_hc"), value=str(engine.me) if engine.config.configured else "", dense=True,
                         capitalization=ft.TextCapitalization.CHARACTERS)

    def heard(_e=None) -> None:
        if (other.value or "").strip():
            app.page.run_task(send, queries.heard_call(other.value or ""))

    other.on_submit = heard
    heard_tile = ft.ListTile(
        leading=ft.Icon(ICONS[queries.HEARD_CALL], color=ft.Colors.PRIMARY, size=20),
        title=ft.Container(other, padding=ft.Padding.only(top=6, bottom=2)),
        subtitle=ft.Text(f"{queries.HEARD_CALL} {t('callsign').upper()}", font_family="monospace", size=12),
        trailing=ft.Icon(ft.Icons.SEND, size=18, color=ft.Colors.ON_SURFACE_VARIANT, tooltip=t("q_send")),
        dense=True, on_click=heard)
    content = ft.Column([
        ft.Text(t("q_all_hint"), size=12, color=ft.Colors.ON_SURFACE_VARIANT),
        *[tile(q, key) for q, key in queries.EXTRA],
        heard_tile,
    ], tight=True, spacing=0, width=520)
    app.show_dialog(ft.AlertDialog(
        title=ft.Row([ft.Icon(ft.Icons.QUESTION_ANSWER_OUTLINED), ft.Text(t("q_all_title", call=call))], spacing=10),
        content=content,
        actions=[ft.TextButton(t("close"), on_click=lambda _e: app.pop_dialog())],
    ))
