"""Light or dark: the user's choice, or on "auto" what the desktop prefers.

Flutter follows the desktop's light/dark preference (on Linux the portal's
org.freedesktop.appearance color-scheme). Many desktops, Linux Mint's Cinnamon among them, leave that
at "no preference" and make things dark only through the theme, so then the GTK theme's name
decides ("Mint-Y-Dark-Aqua", "Adwaita-dark"). The portal is asked through `gdbus`, which works the
same inside the Flatpak sandbox.
"""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
import sys

import flet as ft

_LOGGER = logging.getLogger(__name__)

MODES = ("auto", "light", "dark")
# What lies over the map (tags, bars, boxes, buttons) is slightly see-through, its text and pictures are not: the map
# shows faintly under all of it. Coloured ones with white letters a little less, to stay as readable.
# A thin edge instead of a shadow, which would show through as grey.
GLASS = 0.8
GLASS_COLOR = 0.86
GLASS_EDGE = 0.18
GLASS_DIALOG = 0.88  # a window with more to read
_PORTAL = ["gdbus", "call", "--session", "--dest", "org.freedesktop.portal.Desktop",
           "--object-path", "/org/freedesktop/portal/desktop",
           "--method", "org.freedesktop.portal.Settings.ReadOne"]


def _read(namespace: str, key: str) -> str | None:
    try:
        out = subprocess.run([*_PORTAL, namespace, key], capture_output=True, text=True, timeout=2, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout


def parse_color_scheme(text: str | None) -> bool | None:
    """'(<uint32 1>,)' → True (dark), 2 → False (light), 0 or unknown → None."""
    m = re.search(r"uint32 (\d+)", text or "")
    return {1: True, 2: False}.get(int(m.group(1))) if m else None


def theme_is_dark(name: str | None) -> bool:
    return "dark" in (name or "").lower()


def desktop_prefers_dark() -> bool | None:
    """True/False when the Linux desktop says so, None when it can't be told (or not Linux). Blocking."""
    if not sys.platform.startswith("linux") or not shutil.which("gdbus"):
        return None
    pref = parse_color_scheme(_read("org.freedesktop.appearance", "color-scheme"))
    if pref is not None:
        return pref
    m = re.search(r"'([^']*)'", _read("org.gnome.desktop.interface", "gtk-theme") or "")
    return theme_is_dark(m.group(1)) if m else None


def theme_mode(choice: str, desktop_dark: bool | None) -> ft.ThemeMode:
    if choice == "light":
        return ft.ThemeMode.LIGHT
    if choice == "dark":
        return ft.ThemeMode.DARK
    if desktop_dark is None:
        return ft.ThemeMode.SYSTEM
    return ft.ThemeMode.DARK if desktop_dark else ft.ThemeMode.LIGHT



# ─── the colours ─────
# Soft and quiet schemes the user picks from (Settings › App): one muted accent each, surfaces a little warm in
# the light and a calm blue-grey charcoal in the dark. Nothing loud – the map and the stations' own colours
# (green radio, red errors…) stand out against it. "classic" is the indigo the app had before.
SCHEMES = ("sage", "slate", "sand", "classic")
DEFAULT_SCHEME = "sage"

_LIGHT = dict(
    secondary="#5B6779", on_secondary="#FFFFFF", secondary_container="#DDE3EC", on_secondary_container="#18202B",
    tertiary="#86684F", on_tertiary="#FFFFFF", tertiary_container="#F1E1D3", on_tertiary_container="#2D1D10",
    error="#B3403A", on_error="#FFFFFF", error_container="#F8DAD6", on_error_container="#410E0B",
    surface="#F7F7F4", on_surface="#1D201F", on_surface_variant="#59615D",
    surface_container_lowest="#FFFFFF", surface_container_low="#F2F3EF", surface_container="#ECEEEA",
    surface_container_high="#E6E9E4", surface_container_highest="#E0E3DE",
    surface_dim="#D9DCD7", surface_bright="#FBFBF9",
    outline="#8F9792", outline_variant="#C9CFCB",
    inverse_surface="#2E3230", on_inverse_surface="#EFF1EE", shadow="#000000", scrim="#000000",
)
_DARK = dict(
    secondary="#B8C3D4", on_secondary="#222B38", secondary_container="#38414F", on_secondary_container="#D9E1EE",
    tertiary="#DCC0A6", on_tertiary="#3B2A1B", tertiary_container="#54412F", on_tertiary_container="#F4E0CD",
    error="#EFA69F", on_error="#561A15", error_container="#73302A", on_error_container="#FADAD6",
    surface="#16191D", on_surface="#E3E6E9", on_surface_variant="#A8AFB6",
    surface_container_lowest="#101317", surface_container_low="#1A1D22", surface_container="#1E2227",
    surface_container_high="#252A30", surface_container_highest="#2C3138",
    surface_dim="#131619", surface_bright="#33383F",
    outline="#6E767E", outline_variant="#3A4148",
    inverse_surface="#E3E6E9", on_inverse_surface="#2B2F33", shadow="#000000", scrim="#000000",
)
# scheme: (seed, light accent, dark accent) – primary, its text, its container, the container's text
_ACCENTS = {
    "sage": ("#6F9E8E", ("#3F7464", "#FFFFFF", "#D3E9DF", "#0F2A22"), ("#9CC5B4", "#0F2A22", "#2E4A40", "#CFE8DD")),
    "slate": ("#6E8CAD", ("#46698E", "#FFFFFF", "#D6E3F1", "#11233A"), ("#A9C4E2", "#15283D", "#33475E", "#D6E5F5")),
    "sand": ("#A88664", ("#85633F", "#FFFFFF", "#F1E0CC", "#2E1C0A"), ("#DDBE9A", "#3D2A15", "#57422C", "#F5E3CF")),
}


def scheme_name(name: str | None) -> str:
    return name if name in SCHEMES else DEFAULT_SCHEME


def palette(dark: bool, scheme: str = DEFAULT_SCHEME) -> dict | None:
    """Every colour of a scheme (None: classic, made by Flutter from the indigo seed)."""
    scheme = scheme_name(scheme)
    if scheme == "classic":
        return None
    _seed, light, dark_ = _ACCENTS[scheme]
    p, on_p, cont, on_cont = dark_ if dark else light
    return {**(_DARK if dark else _LIGHT), "primary": p, "on_primary": on_p, "primary_container": cont,
            "on_primary_container": on_cont, "surface_tint": p, "inverse_primary": (light if dark else dark_)[0]}


RADIUS = 8  # buttons, chips and fields: slightly rounded corners, not pills


def _shapes(extra: dict) -> None:
    """Every button, chip and form field with the same slightly rounded corners."""
    corner = ft.RoundedRectangleBorder(radius=RADIUS)
    style = ft.ButtonStyle(shape=corner)
    extra.setdefault("filled_button_theme", ft.FilledButtonTheme(style=style))
    extra.setdefault("outlined_button_theme", ft.OutlinedButtonTheme(style=style))
    extra.setdefault("text_button_theme", ft.TextButtonTheme(style=style))
    extra.setdefault("button_theme", ft.ButtonTheme(style=style))
    extra.setdefault("segmented_button_theme", ft.SegmentedButtonTheme(style=style))
    extra.setdefault("chip_theme", ft.ChipTheme(shape=corner))
    # lines in lists: their ⋮ / switch / time at the right end, as on a phone
    extra.setdefault("list_tile_theme", ft.ListTileTheme(content_padding=ft.Padding.only(left=16, right=4)))
    extra.setdefault("floating_action_button_theme", ft.FloatingActionButtonTheme(shape=ft.RoundedRectangleBorder(radius=12)))
    field = extra.get("input_decoration_theme") or ft.InputDecorationTheme()
    if field.border is None:
        field.border = ft.OutlineInputBorder(border_radius=RADIUS)
    extra["input_decoration_theme"] = field


def base(dark: bool, scheme: str = DEFAULT_SCHEME, **extra) -> ft.Theme:
    """The app's look in the chosen scheme: its colours, cards with a thin frame instead of a shadow."""
    _shapes(extra)
    s = palette(dark, scheme)
    if s is None:
        return ft.Theme(color_scheme_seed=ft.Colors.INDIGO, **extra)
    extra.setdefault("card_theme", ft.CardTheme(
        elevation=0, color=s["surface_container_low"],
        shape=ft.RoundedRectangleBorder(radius=12, side=ft.BorderSide(1, s["outline_variant"]))))
    extra.setdefault("divider_color", s["outline_variant"])
    return ft.Theme(color_scheme_seed=_ACCENTS[scheme_name(scheme)][0], color_scheme=ft.ColorScheme(**s),
                    scaffold_bgcolor=s["surface"], **extra)


def glass_dialog() -> dict:
    """An AlertDialog about something on the map: slightly see-through too, the map around it hardly darkened (it
    would show through as a dark one), and no shadow."""
    return {"bgcolor": ft.Colors.with_opacity(GLASS_DIALOG, ft.Colors.SURFACE_CONTAINER_HIGH), "elevation": 0,
            "barrier_color": ft.Colors.with_opacity(0.12, ft.Colors.BLACK)}
