"""Network analysis: how the stations heard reach us – by radio alone (directly or through digipeaters) or with the
internet on the way – what would be left with the internet down, and a query to a station by radio over the path
back (aprs_kiss_core.netanalysis)."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

import flet as ft

from aprs_kiss_core import netanalysis, units

from .base import wrapped_menu

COLORS = {"direct": ft.Colors.GREEN, "digi": ft.Colors.TEAL, "rf_igate": ft.Colors.AMBER,
          "gated": ft.Colors.BLUE, "internet": ft.Colors.BLUE_GREY}
ICONS = {"direct": ft.Icons.SETTINGS_INPUT_ANTENNA, "digi": ft.Icons.REPEAT, "rf_igate": ft.Icons.CELL_TOWER,
         "gated": ft.Icons.PUBLIC, "internet": ft.Icons.CLOUD_OUTLINED}
QUERIES = (("q_p", ft.Icons.MY_LOCATION, "?APRSP"), ("q_s", ft.Icons.INFO_OUTLINE, "?APRSS"),
           ("q_d", ft.Icons.CELL_TOWER, "?APRSD"), ("q_t", ft.Icons.MULTIPLE_STOP, "?APRST"))
MAX_ROWS = 150  # stations listed in one group


def _label(seconds: int) -> str:
    return f"{seconds // 3600} h"


def open_network(app, seconds: int = netanalysis.PERIODS[0]) -> None:
    t, engine = app.t, app.engine
    a = netanalysis.analyze(engine.station.heard, str(engine.me), seconds=seconds)
    period = ft.SegmentedButton(
        selected=[str(seconds)], allow_empty_selection=False,
        segments=[ft.Segment(value=str(p), label=ft.Text(_label(p))) for p in netanalysis.PERIODS],
        on_change=lambda e: (app.pop_dialog(), open_network(app, int(e.control.selected[0]))))

    def show(call: str):
        def go(_e) -> None:
            app.pop_dialog()
            app.show_station(call)
        return go

    def ask(row: dict):
        path = [h for h in row["reply_path"].split(",") if h]

        async def go(query: str) -> None:
            if await app.guard(engine.send_aprs_message(row["call"], query, via="radio", path=path)):
                app.toast(t("q_asked", call=row["call"]), seconds=6)
        from ..query_ui import open_queries  # noqa: PLC0415
        return wrapped_menu([*[ft.PopupMenuItem(t(key), icon=icon, on_click=lambda _e, q=q: app.page.run_task(go, q))
                  for key, icon, q in QUERIES],
                ft.PopupMenuItem(t("q_all"), icon=ft.Icons.QUESTION_ANSWER_OUTLINED,
                                 on_click=lambda _e: open_queries(app, row["call"], via="radio", path=path))])

    def row_tile(row: dict) -> ft.Control:
        cat = row["category"]
        bits = []
        if row["digis"]:
            bits.append(t("net_via", digis=", ".join(row["digis"])))
        if row["reply_path"]:
            bits.append(t("net_back", path=row["reply_path"]))
        if row["igate"]:
            bits.append(t("net_igate", call=row["igate"]))
        when = row["last_rf"] or row["last_is"] or row["last_heard"]
        if when:
            bits.append(units.current.time_text(when))
        trailing = None
        if cat in netanalysis.RF_ONLY:
            trailing = ft.PopupMenuButton(icon=ft.Icons.MORE_VERT, tooltip=t("net_ask"), items=ask(row))
        return ft.ListTile(
            leading=ft.Icon(ICONS[cat], color=COLORS[cat], size=20), dense=True,
            title=ft.Text(row["call"], weight=ft.FontWeight.BOLD),
            subtitle=ft.Text(" · ".join(bits), size=12) if bits else None,
            trailing=trailing, on_click=show(row["call"]) if row["call"] in engine.station.heard else None)

    total = max(a["total"], 1)
    bars, groups = [], []
    for cat in netanalysis.CATEGORIES:
        n = a["counts"][cat]
        bars.append(ft.Column([
            ft.Row([ft.Icon(ICONS[cat], color=COLORS[cat], size=16),
                    ft.Text(t(f"net_cat_{cat}"), size=12, expand=True), ft.Text(str(n), weight=ft.FontWeight.BOLD)],
                   spacing=8),
            ft.ProgressBar(value=n / total, color=COLORS[cat], bgcolor=ft.Colors.with_opacity(0.12, COLORS[cat]),
                           height=5, border_radius=3),
        ], spacing=2, tight=True))
        rows = [r for r in a["rows"] if r["category"] == cat]
        if rows:
            more = len(rows) - MAX_ROWS
            groups.append(ft.ExpansionTile(
                title=ft.Text(f"{t(f'net_cat_{cat}')} ({len(rows)})", size=13),
                leading=ft.Icon(ICONS[cat], color=COLORS[cat]), expanded=cat in netanalysis.RF_ONLY,
                controls=[row_tile(r) for r in rows[:MAX_ROWS]] +
                ([ft.Text(t("net_more", n=more), size=12, italic=True)] if more > 0 else [])))

    digis = [ft.Row([ft.Icon(ft.Icons.REPEAT, size=16, color=ft.Colors.TEAL), ft.Text(call, expand=True),
                     ft.Text(t("net_digi_count", n=n), size=12, color=ft.Colors.ON_SURFACE_VARIANT)], spacing=8)
             for call, n in a["digis"][:20]]

    async def save_csv(_e) -> None:
        data = netanalysis.to_csv(a["rows"]).encode("utf-8")
        name = f"aprs-network-{time.strftime('%Y%m%d-%H%M')}.csv"
        try:
            path = await ft.FilePicker().save_file(dialog_title=t("net_csv"), file_name=name,
                                                   allowed_extensions=["csv"],
                                                   **({"src_bytes": data} if app.mobile else {}))
            if path and not app.mobile:
                await asyncio.to_thread(Path(path).write_bytes, data)
        except Exception as err:  # noqa: BLE001
            app.toast(str(err), error=True)
            return
        if path or app.mobile:
            app.toast(t("net_saved", n=len(a["rows"])))

    if a["total"]:
        body = [ft.Text(t("net_summary", total=a["total"], rf=a["rf_only"]), size=13, weight=ft.FontWeight.BOLD),
                *bars]
        if digis:
            body += [ft.Text(t("net_digis"), size=13, color=ft.Colors.PRIMARY), *digis]
        body += groups
    else:
        body = [ft.Text(t("net_none"), size=12, italic=True, color=ft.Colors.ON_SURFACE_VARIANT)]
    content = ft.Column([period, *body, ft.Text(t("net_about"), size=11, color=ft.Colors.ON_SURFACE_VARIANT)],
                        tight=True, spacing=8, width=560, scroll=ft.ScrollMode.AUTO)
    app.show_dialog(ft.AlertDialog(
        title=ft.Row([ft.Icon(ft.Icons.HUB_OUTLINED), ft.Text(t("net_title"))], spacing=10),
        content=content,
        actions=[*([ft.TextButton(t("net_csv"), icon=ft.Icons.FILE_DOWNLOAD_OUTLINED, on_click=save_csv)]
                   if a["total"] else []),
                 ft.TextButton(t("hear_refresh"), icon=ft.Icons.REFRESH,
                               on_click=lambda _e: (app.pop_dialog(), open_network(app, seconds))),
                 ft.TextButton(t("close"), on_click=lambda _e: app.pop_dialog())],
    ))
