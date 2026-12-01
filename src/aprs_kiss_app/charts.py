"""Small line graphs of a station's last day (weather, telemetry), drawn on Flet's own canvas: no chart library,
the same on every platform."""

from __future__ import annotations

import time
from collections.abc import Callable

import flet as ft
import flet.canvas as cv

from aprs_kiss_core import units

HEIGHT = 96
LABEL = 11


def line_graph(points: list[tuple[float, float]], title: str, fmt: Callable[[float], str], width: float,
               color: str = ft.Colors.PRIMARY, start: float | None = None, end: float | None = None) -> ft.Control:
    """A title with the latest value, and a line over the time from `start` to `end` with the day's lowest and
    highest values at the side and the times below."""
    points = sorted(points)
    t0 = start if start is not None else points[0][0]
    t1 = end if end is not None else points[-1][0]
    span = max(1.0, t1 - t0)
    values = [v for _t, v in points]
    lo, hi = min(values), max(values)
    if hi - lo < 1e-9:
        lo, hi = lo - 1, hi + 1
    pad = (hi - lo) * 0.08
    lo, hi = lo - pad, hi + pad
    left, right, top, bottom = 4.0, width - 4.0, 4.0, HEIGHT - 4.0

    def xy(t: float, v: float) -> tuple[float, float]:
        return (left + (t - t0) / span * (right - left), bottom - (v - lo) / (hi - lo) * (bottom - top))

    shapes: list[cv.Shape] = []
    grid = ft.Paint(color=ft.Colors.with_opacity(0.25, ft.Colors.ON_SURFACE_VARIANT), stroke_width=1)
    for i in (0, 1, 2):
        y = top + (bottom - top) * i / 2
        shapes.append(cv.Line(left, y, right, y, paint=grid))
    elements = []
    gap = max(3 * 3600.0, span / 8)  # a hole in the reports (out of range): the line breaks
    last_t = None
    for t, v in points:
        x, y = xy(t, v)
        if last_t is None or t - last_t > gap:
            elements.append(cv.Path.MoveTo(x, y))
        else:
            elements.append(cv.Path.LineTo(x, y))
        last_t = t
    shapes.append(cv.Path(elements, paint=ft.Paint(color=color, stroke_width=2, style=ft.PaintingStyle.STROKE,
                                                     stroke_join=ft.StrokeJoin.ROUND)))
    if len(points) <= 60:  # few reports: each one a dot
        for t, v in points:
            x, y = xy(t, v)
            shapes.append(cv.Circle(x, y, 2.5, paint=ft.Paint(color=color)))
    small = ft.TextStyle(size=LABEL, color=ft.Colors.ON_SURFACE_VARIANT)
    latest = points[-1][1]
    head = ft.Row([ft.Text(title, weight=ft.FontWeight.BOLD, size=13, expand=True),
                   ft.Text(fmt(latest), size=13, weight=ft.FontWeight.BOLD, color=color)], spacing=6)
    side = ft.Row([ft.Text(f"↓ {fmt(min(values))}", style=small), ft.Text(f"↑ {fmt(max(values))}", style=small),
                   ft.Container(expand=True),
                   ft.Text(f"{units.current.date_time_text(t0)} – {units.current.date_time_text(t1)}", style=small)],
                  spacing=10)
    return ft.Column([head, cv.Canvas(shapes, width=width, height=HEIGHT), side], spacing=2, tight=True)


def weather_graphs(series: dict[str, list[tuple[float, float]]], t: Callable[..., str], width: float) -> list[ft.Control]:
    u = units.current
    spec = (
        # the line in the units inside (°C, hPa, m/s); the numbers in the units chosen
        ("temperature", "ch_temp", u.temperature_text, ft.Colors.RED_400),
        ("humidity", "ch_hum", lambda v: f"{v:.0f} %", ft.Colors.BLUE_400),
        ("pressure", "ch_pres", u.pressure_text, ft.Colors.PURPLE_300),
        ("wind_speed", "ch_wind", u.wind, ft.Colors.TEAL_400),
        ("wind_gust", "ch_gust", u.wind, ft.Colors.TEAL_200),
        ("rain_1h", "ch_rain", lambda v: f"{u._num(v, 1)} mm", ft.Colors.LIGHT_BLUE_400),
    )
    now = time.time()
    out = []
    for key, label, fmt, color in spec:
        points = series.get(key)
        if not points:
            continue
        out.append(line_graph(points, t(label), fmt, width, color, start=now - 24 * 3600, end=now))
    return out


def telemetry_graphs(channels: list[dict], width: float) -> list[ft.Control]:
    now = time.time()
    colors = (ft.Colors.ORANGE_400, ft.Colors.GREEN_400, ft.Colors.CYAN_400, ft.Colors.PINK_300, ft.Colors.AMBER_400)
    out = []
    for i, ch in enumerate(channels):
        unit = ch.get("unit") or ""

        def fmt(v: float, unit: str = unit) -> str:
            text = units.current._num(v, 2 if abs(v) < 100 else 0)
            return f"{text} {unit}".strip()
        out.append(line_graph(ch["points"], ch["name"], fmt, width, colors[i % len(colors)],
                              start=now - 24 * 3600, end=now))
    return out
