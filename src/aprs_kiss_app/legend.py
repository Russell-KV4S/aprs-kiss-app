"""The legend for the map and the station list, and the shared "stations from the internet" choice."""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

import flet as ft

from .symbols import UNKNOWN, picture, symbol_info

if TYPE_CHECKING:
    from .app import App

# Label colours on the map and in the list.
COLOR_RF = ft.Colors.BLUE
COLOR_IS = ft.Colors.BLUE_GREY
COLOR_TRACKED = ft.Colors.ORANGE
COLOR_ME = ft.Colors.RED

# On the map the labels are always light (the map itself is light, also in the dark theme), with deeper
# shades of the same colours, which read well on white.
MAP_TEXT = {COLOR_RF: "#1565C0", COLOR_IS: "#546E7A", COLOR_TRACKED: "#E65100", COLOR_ME: "#C62828"}
MAP_TEXT_OTHER = "#263238"


BAND_TEXT = {"2 m": "#2E7D32", "70 cm": "#C2185B",  # a repeater's band at a glance: 2 m green, 70 cm magenta
             "°C": "#0277BD"}  # a weather station's temperature
BAND_TEXT_OTHER = "#5D4037"

# The tag's background: how the station's packets came in the last hour – by radio only (green), by radio and
# from the internet (a lighter green, still told apart), from the internet only (white, as before).
VIA_SECONDS = 3600
TAG_BG = {"rf": "#B9E0BB", "both": "#DBEFDC", "is": "#FFFFFF",
          "me": "#D32F2F",  # our own station: full red with white letters, like nothing else on the map
          "tr": "#1565C0"}  # a tracked callsign (Settings): full blue with white letters
SOLID_TAGS = ("me", "tr")


def heard_via(entry: dict, now: float) -> str:
    """'rf', 'both' or 'is': where the station's packets came from in the last hour (nothing in the last hour:
    as last heard)."""
    rf = now - (entry.get("last_rf") or 0) <= VIA_SECONDS
    net = now - (entry.get("last_is") or 0) <= VIA_SECONDS
    if not rf and not net:  # quiet for an hour: as it was last heard
        rf = (entry.get("last_rf") or 0) >= (entry.get("last_is") or 0) and bool(entry.get("last_rf"))
        net = not rf
    return "both" if rf and net else "rf" if rf else "is"


def map_label(text: str, color=None, bold: bool = False, opacity: float = 1.0, sub: str | None = None,
              band: str | None = None, via: str | None = None) -> ft.Control:
    """A station's name on the map: dark text on a light, slightly see-through tag with a soft shadow.

    sub: a second, smaller line (a repeater's frequency), coloured by its band.
    via: 'rf', 'both' or 'is' (heard_via), or 'me' (our own: red) or 'tr' (tracked: blue), both with white letters: the tag's background; None white."""
    name = ft.Text(text, size=11, no_wrap=True,
                   color=ft.Colors.WHITE if via in SOLID_TAGS else MAP_TEXT.get(color, MAP_TEXT_OTHER),
                   weight=ft.FontWeight.BOLD if bold else ft.FontWeight.W_600)
    if sub:
        name = ft.Column([name, ft.Text(sub, size=10, no_wrap=True, weight=ft.FontWeight.BOLD,
                                        color=ft.Colors.WHITE if via in SOLID_TAGS  # a red or blue tag: white
                                        else BAND_TEXT.get(band, BAND_TEXT_OTHER))],
                         spacing=0, tight=True, horizontal_alignment=ft.CrossAxisAlignment.CENTER)
    return ft.Container(
        name,
        bgcolor=ft.Colors.with_opacity(1.0 if via in SOLID_TAGS else 0.92, TAG_BG.get(via or "is", "#FFFFFF")),
        border=ft.Border.all(0.8, ft.Colors.with_opacity(0.18, ft.Colors.BLACK)),
        shadow=ft.BoxShadow(blur_radius=3, spread_radius=0, color=ft.Colors.with_opacity(0.25, ft.Colors.BLACK),
                            offset=ft.Offset(0, 1)),
        padding=ft.Padding.symmetric(horizontal=5, vertical=1), border_radius=6, opacity=opacity,
    )


COLOR_EMERGENCY = "#D32F2F"  # a station in Mic-E EMERGENCY


def emergency(entry: dict) -> bool:
    return entry.get("mic_e") == "000"


def station_color(app: App, entry: dict) -> str:
    if emergency(entry):
        return COLOR_EMERGENCY
    if entry["call"].upper() in app.tracked():
        return COLOR_TRACKED
    return COLOR_RF if entry.get("last_rf") else COLOR_IS


def visible(app: App, entry: dict) -> bool:
    """Stations seen only on APRS-IS are shown when the user wants them."""
    return bool(entry.get("last_rf")) or app.engine.config.show_internet


def heard_at(app: App, entry: dict) -> float:
    """When the station was last heard, as the map and the list count it: with the internet hidden, by radio only –
    a station heard by radio yesterday and on APRS-IS now is not "heard 0 min ago" for someone without a radio."""
    if app.engine.config.show_internet:
        return entry.get("last_heard") or 0
    return entry.get("last_rf") or 0


def internet_checkbox(app: App) -> ft.Checkbox:
    """The same choice on the map and in the list; changing it saves it and updates both."""
    return ft.Checkbox(label=app.t("show_internet"), value=app.engine.config.show_internet,
                       on_change=lambda e: app.set_show_internet(bool(e.control.value)))


def _row(left: ft.Control, text: str) -> ft.Control:
    return ft.Row([ft.Container(left, width=64, alignment=ft.Alignment.CENTER), ft.Text(text, expand=True)],
                  spacing=8)


def _swatch(color, bold=False) -> ft.Control:
    return map_label("OK1ABC", color, bold)  # just as on the map


def symbol_icon(app: App, table: str | None, code: str | None, fallback: str, size: float = 24) -> ft.Control:
    """A symbol as the map shows it: the aprs.fi picture (with its overlay character), or the emoji when the
    map is set to the old look or the set has no picture of it."""
    pics = picture(table, code) if app.engine.config.map_aprs_symbols else None
    if not pics:
        return ft.Text(fallback, size=size * 0.8)
    images = [ft.Image(src=pic, width=size, height=size, fit=ft.BoxFit.CONTAIN) for pic in pics if pic]
    return ft.Stack(images, width=size, height=size)


def show_legend(app: App) -> None:
    t = app.t
    lang = t.language
    entries = [e for e in app.engine.station.heard.values() if visible(app, e)]
    counts: Counter[tuple[str, str]] = Counter()
    first: dict[tuple[str, str], tuple] = {}  # which symbol each line is (for its picture)
    unknown: Counter[str] = Counter()
    for e in entries:
        pic, name, known = symbol_info(e.get("symbol_table"), e.get("symbol"), lang)
        if known:
            counts[(pic, name)] += 1
            first.setdefault((pic, name), (e.get("symbol_table"), e.get("symbol")))
        else:
            unknown[name or "?"] += 1

    rows: list[ft.Control] = [
        ft.Text(t("legend_colours"), weight=ft.FontWeight.BOLD),
        _row(_swatch(COLOR_RF, True), t("legend_rf")),
        _row(_swatch(COLOR_IS), t("legend_is")),
        _row(map_label("OK1ABC", COLOR_TRACKED, True, via="tr"), t("legend_tracked")),
        _row(map_label("OK1ABC", COLOR_ME, True, via="me"), t("legend_me")),
        _row(map_label("OK1ABC", COLOR_RF, True, via="rf"), t("legend_tag_rf")),
        _row(map_label("OK1ABC", COLOR_RF, True, via="both"), t("legend_tag_both")),
        _row(map_label("OK1ABC", COLOR_IS, via="is"), t("legend_tag_is")),
        ft.Divider(height=8),
        ft.Text(t("legend_symbols"), weight=ft.FontWeight.BOLD),
        ft.Text(t("legend_symbols_hint"), size=12, color=ft.Colors.ON_SURFACE_VARIANT),
    ]
    for (pic, name), n in sorted(counts.items(), key=lambda kv: -kv[1]):
        rows.append(_row(symbol_icon(app, *first[(pic, name)], pic), f"{name} ({n})"))
    if unknown:
        codes = ", ".join(f"{code} ({n})" for code, n in unknown.most_common())
        rows.append(_row(ft.Text(UNKNOWN, size=20), f"{t('legend_unknown')}: {codes}"))
    if not counts and not unknown:
        rows.append(ft.Text(t("no_stations"), color=ft.Colors.ON_SURFACE_VARIANT))

    app.show_dialog(ft.AlertDialog(
        title=ft.Text(t("legend")),
        content=ft.Column(rows, tight=True, spacing=6, width=440, scroll=ft.ScrollMode.AUTO),
        actions=[ft.TextButton(t("close"), on_click=lambda _e: app.page.pop_dialog())],
    ))
