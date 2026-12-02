"""The window: routes from GPX files on a map, objects moving along them, and the panel to run them.

Wide screens (computers, tablets) have the panel beside the map; phones switch between the map and the panel.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import math
import time
from collections.abc import Callable
from pathlib import Path

import flet as ft
import flet_map as fm

from . import api, geo, sim, store

_LOGGER = logging.getLogger(__name__)

TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
USER_AGENT = "io.github.aprs_gpx_mover"
WIDE = 900  # from this width the panel is beside the map
PANEL_W = 420
ROUTE_COLORS = ("#7B1FA2", "#1565C0", "#E65100", "#2E7D32", "#C2185B", "#00838F", "#5D4037", "#283593")
OBJECT_COLORS = ("#D32F2F", "#1976D2", "#388E3C", "#F57C00", "#7B1FA2", "#0097A7", "#5D4037", "#C2185B")
DOT, NAME_H = 30, 20  # an object on the map: its dot, the name under it
WP_DOT = 22  # a waypoint on the map: its number in the route's colour
MAX_DRAWN = 2500  # points of one route drawn at most
RETRY_S = 15  # after a failed send, again this soon
SEND_EVERY = (15, 30, 60, 120, 300, 600)
APP_EVERY = (10, 15, 30, 60, 120)  # every_minutes the app repeats an object that stopped changing (radio: ≥ 10)
SYMBOLS = {
    "/[": "Jogger / runner", "/b": "Bicycle", "/>": "Car", "/<": "Motorcycle", "/k": "Truck", "/j": "Jeep",
    "/U": "Bus", "/R": "RV", "/e": "Horse", "/s": "Power boat", "/Y": "Sailboat", "/X": "Helicopter",
    "/'": "Small aircraft", "/O": "Balloon", "/E": "Event", "/;": "Camp", "/a": "Ambulance", "/f": "Fire truck",
}
SYMBOL_ICONS = {
    "/[": ft.Icons.DIRECTIONS_RUN, "/b": ft.Icons.DIRECTIONS_BIKE, "/>": ft.Icons.DIRECTIONS_CAR,
    "/<": ft.Icons.TWO_WHEELER, "/k": ft.Icons.LOCAL_SHIPPING, "/j": ft.Icons.DIRECTIONS_CAR,
    "/U": ft.Icons.DIRECTIONS_BUS, "/R": ft.Icons.RV_HOOKUP, "/e": ft.Icons.PETS, "/s": ft.Icons.DIRECTIONS_BOAT,
    "/Y": ft.Icons.SAILING, "/X": ft.Icons.AIRPLANEMODE_ACTIVE, "/'": ft.Icons.AIRPLANEMODE_ACTIVE,
    "/O": ft.Icons.AIR, "/E": ft.Icons.VISIBILITY, "/;": ft.Icons.CABIN, "/a": ft.Icons.EMERGENCY,
    "/f": ft.Icons.FIRE_TRUCK,
}
OPEN_AT_START: list[str] = []  # GPX files from the command line
UNITS = list(sim.SPEED_UNITS) + list(sim.PACE_UNITS)


def km(m: float, unit: str) -> str:
    """A distance in the units the object's speed is in (miles with mph and min/mi)."""
    if unit in ("mph", "min/mi"):
        return f"{m / 1609.344:.2f} mi"
    if unit == "kn":
        return f"{m / 1852:.2f} NM"
    return f"{m / 1000:.2f} km"


def speed_text(value: float, unit: str) -> str:
    """A speed as typed: 12.5 (km/h, mph, kn) or 5:30 (a pace, minutes per km or mile)."""
    if unit in sim.PACE_UNITS:
        mins, secs = divmod(round(value * 60), 60)
        return f"{mins}:{secs:02d}"
    return f"{value:.1f}"


def parse_speed(text: str | None) -> float:
    """What speed_text makes, back (ValueError when it is not a number)."""
    text = (text or "").strip().replace(",", ".")
    if ":" in text:  # a pace as minutes:seconds
        a, _, b = text.partition(":")
        return float(a) + float(b or 0) / 60
    return float(text)


def ll(lat: float, lon: float) -> fm.MapLatitudeLongitude:
    return fm.MapLatitudeLongitude(lat, lon)


def thinned(points: list[tuple[float, float]], limit: int = MAX_DRAWN) -> list[tuple[float, float]]:
    if len(points) <= limit:
        return points
    step = len(points) / (limit - 1)
    return [points[int(i * step)] for i in range(limit - 1)] + [points[-1]]


def label(text: str, color: str | None = None, bold: bool = False) -> ft.Control:
    """A name on the map: dark text on a light tag."""
    return ft.Container(
        ft.Text(text, size=11, no_wrap=True, color=color or "#202020",
                weight=ft.FontWeight.BOLD if bold else ft.FontWeight.W_600),
        bgcolor=ft.Colors.with_opacity(0.85, ft.Colors.WHITE), border_radius=4,
        padding=ft.Padding.symmetric(horizontal=4, vertical=1))


class MoverCard:
    """One object in the panel: what it does, and its buttons."""

    def __init__(self, ui: MoverApp, m: sim.Mover, color: str) -> None:
        self.ui, self.m, self.color = ui, m, color
        self.title = ft.Text(m.name, weight=ft.FontWeight.BOLD, size=16)
        self.route = ft.Text(m.route.name, size=12, color=ft.Colors.ON_SURFACE_VARIANT, no_wrap=True,
                             overflow=ft.TextOverflow.ELLIPSIS, expand=True)
        self.state = ft.Text("", size=12, weight=ft.FontWeight.BOLD)
        self.line1 = ft.Text("", size=13)
        self.line2 = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        self.sent = ft.Text("", size=11, color=ft.Colors.ON_SURFACE_VARIANT)
        self.bar = ft.ProgressBar(value=0, color=color, bgcolor=ft.Colors.with_opacity(0.15, color))
        self.play = ft.IconButton(ft.Icons.PLAY_ARROW, tooltip="Start", on_click=lambda _e: ui.start(m))
        self.pause = ft.IconButton(ft.Icons.PAUSE, tooltip="Pause", on_click=lambda _e: ui.pause(m))
        self.flag = ft.IconButton(ft.Icons.FLAG, tooltip="It is at a waypoint…",
                                  on_click=lambda _e: ui.jump_dialog(m))
        buttons = ft.Row([
            self.play, self.pause, self.flag,
            ft.IconButton(ft.Icons.CENTER_FOCUS_STRONG, tooltip="Show on the map",
                          on_click=lambda _e: ui.page.run_task(ui.show_mover, m)),
            ft.IconButton(ft.Icons.EDIT, tooltip="Speed, symbol, comment…", on_click=lambda _e: ui.edit_dialog(m)),
            ft.IconButton(ft.Icons.REPLAY, tooltip="Back to the start", on_click=lambda _e: ui.reset(m)),
            ft.IconButton(ft.Icons.DELETE_OUTLINE, tooltip="Remove", on_click=lambda _e: ui.remove_dialog(m)),
        ], spacing=0, wrap=True)
        self.box = ft.Container(
            ft.Column([
                ft.Row([ft.Icon(SYMBOL_ICONS.get(m.symbol, ft.Icons.PLACE), color=color, size=20), self.title,
                        self.route, self.state], spacing=8),
                self.bar, self.line1, self.line2, self.sent, buttons,
            ], spacing=4, tight=True),
            padding=10, border_radius=10, on_click=lambda _e: ui.select(m.name),
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
        )
        self.refresh(time.time())

    def refresh(self, now: float) -> None:
        m = self.m
        at = m.at_m(now)
        length = m.route.length_m
        self.title.value = m.name
        self.route.value = m.route.name
        self.state.value = {sim.READY: "ready", sim.RUNNING: "moving", sim.PAUSED: "paused",
                            sim.FINISHED: "finished"}[m.state]
        self.state.color = {sim.RUNNING: ft.Colors.GREEN, sim.PAUSED: ft.Colors.ORANGE,
                            sim.FINISHED: ft.Colors.BLUE}.get(m.state, ft.Colors.ON_SURFACE_VARIANT)
        self.bar.value = at / length if length else 0
        self.line1.value = (f"{km(at, m.unit)} of {km(length, m.unit)} · {self.bar.value * 100:.0f}% · "
                            f"{sim.show_speed(m.speed_mps, m.unit)}")
        rest = m.remaining_s(now)
        parts = []
        if m.started_at:
            parts.append(f"moving {sim.show_duration(m.moving_s(now))}")
        if rest is not None and m.state != sim.FINISHED:
            parts.append(f"to the end {sim.show_duration(rest)}")
            if m.state == sim.RUNNING:
                parts.append("at " + time.strftime("%H:%M", time.localtime(now + rest)))
        ahead = [(d, w.number, w.label) for w in m.route.waypoints for d in w.at_m if d > at + 1]
        if ahead and m.speed_mps > 0 and m.state != sim.FINISHED:
            d, _n, nxt = min(ahead)
            parts.append(f"next {nxt} in {km(d - at, m.unit)}")
        self.line2.value = " · ".join(parts) or "press ▶ to start"
        if m.error:
            self.sent.value, self.sent.color = f"Not sent: {m.error}", ft.Colors.ERROR
        elif m.last_sent:
            self.sent.value = "Sent to the app at " + time.strftime("%H:%M:%S", time.localtime(m.last_sent))
            self.sent.color = ft.Colors.ON_SURFACE_VARIANT
        else:
            self.sent.value, self.sent.color = "Not on the air yet", ft.Colors.ON_SURFACE_VARIANT
        self.play.disabled = m.state == sim.RUNNING
        self.play.tooltip = "Resume" if m.state == sim.PAUSED else "Start"
        self.pause.disabled = m.state != sim.RUNNING
        selected = self.ui.selected == m.name
        self.box.border = ft.Border.all(3 if selected else 1, self.color if selected else ft.Colors.OUTLINE_VARIANT)
        self.box.bgcolor = ft.Colors.with_opacity(0.06, self.color) if selected else None


class MoverApp:
    def __init__(self, page: ft.Page) -> None:
        self.page = page
        self.settings = store.load()
        self.client = api.Client(self.settings.api_url, self.settings.api_key)
        self.routes: dict[str, geo.Route] = {}
        self.files: dict[str, dict] = {}  # GPX files loaded, by their hash: name, and the key of each route (None: unloaded)
        self.route_file: dict[str, str] = {}  # a route's file
        self._saved = ""  # session.json as last written
        self.route_color: dict[str, str] = {}
        self.route_shown: dict[str, bool] = {}
        self.movers: dict[str, sim.Mover] = {}
        self.cards: dict[str, MoverCard] = {}
        self.mover_color: dict[str, str] = {}
        self.selected: str | None = None
        self._dialog: ft.AlertDialog | None = None
        self.sending: set[str] = set()
        self.app_status = ft.Text("", size=12, no_wrap=True, overflow=ft.TextOverflow.ELLIPSIS, expand=True)
        self.app_dot = ft.Icon(ft.Icons.CIRCLE, size=12, color=ft.Colors.GREY)
        self.mobile = page.web or page.platform in (ft.PagePlatform.ANDROID, ft.PagePlatform.IOS)
        self.narrow_view = 0  # on a phone: 0 the map, 1 the panel

        # the map: the routes under the objects, the way each one went in its colour, waypoints, the objects
        self.map_ready = False  # the map can be moved only once it is on screen
        self._fit_later: list[tuple[float, float]] = []
        self.route_lines = fm.PolylineLayer(polylines=[])
        self.done_lines = fm.PolylineLayer(polylines=[])
        self.waypoint_pins = fm.MarkerLayer(markers=[], rotate=True)
        self.object_pins = fm.MarkerLayer(markers=[], rotate=True)
        self.map = fm.Map(
            expand=True, initial_center=ll(20, 0), initial_zoom=2, max_zoom=19, on_init=self._map_init,
            layers=[fm.TileLayer(url_template=TILES, user_agent_package_name=USER_AGENT, max_zoom=19),
                    self.route_lines, self.done_lines, self.waypoint_pins, self.object_pins,
                    fm.SimpleAttribution(text="© OpenStreetMap contributors", alignment=ft.Alignment.BOTTOM_RIGHT)],
        )
        self.routes_col = ft.Column(spacing=4)
        self.cards_col = ft.Column(spacing=8)
        self.panel = ft.Container(ft.ListView([
            ft.Row([self.app_dot, self.app_status,
                    ft.IconButton(ft.Icons.SETTINGS, tooltip="Settings: the app's API", on_click=self.settings_dialog)],
                   spacing=6),
            ft.Divider(height=1),
            ft.Row([ft.Text("Routes", size=18, weight=ft.FontWeight.BOLD, expand=True),
                    ft.FilledTonalButton("Load GPX", icon=ft.Icons.FILE_OPEN, on_click=self.load_gpx)]),
            self.routes_col,
            ft.Divider(height=1),
            ft.Row([ft.Text("Objects", size=18, weight=ft.FontWeight.BOLD, expand=True),
                    ft.IconButton(ft.Icons.PLAY_CIRCLE, tooltip="Start all that are ready", on_click=self.start_all),
                    ft.IconButton(ft.Icons.PAUSE_CIRCLE, tooltip="Pause all", on_click=self.pause_all),
                    ft.FilledButton("Add", icon=ft.Icons.ADD, on_click=lambda _e: self.add_dialog())]),
            self.cards_col,
        ], spacing=10, padding=12), width=PANEL_W)
        self.nav = ft.NavigationBar(destinations=[
            ft.NavigationBarDestination(icon=ft.Icons.MAP, label="Map"),
            ft.NavigationBarDestination(icon=ft.Icons.LIST, label="Routes & objects"),
        ], on_change=self._nav)
        self.body = ft.Container(expand=True)
        page.title = "APRS GPX Mover"
        page.theme_mode = ft.ThemeMode.SYSTEM
        page.padding = 0
        page.on_resize = lambda _e: self.layout()
        page.add(ft.SafeArea(self.body, expand=True))
        self.layout()
        self.refresh_routes()
        self.refresh_cards()
        self.restore()
        page.run_task(self._loop)
        page.run_task(self.check_app)
        if OPEN_AT_START:
            page.run_task(self.open_files, list(OPEN_AT_START))

    # ─── layout ──────────────────────────────────────────────────

    def wide(self) -> bool:
        return (self.page.width or 1200) >= WIDE

    def layout(self) -> None:
        if self.wide():
            self.panel.width = PANEL_W
            self.body.content = ft.Row([self.panel, ft.VerticalDivider(width=1), self.map], spacing=0, expand=True)
            self.page.navigation_bar = None
        else:
            self.panel.width = None
            self.panel.expand = True
            self.body.content = self.map if self.narrow_view == 0 else self.panel
            self.nav.selected_index = self.narrow_view
            self.page.navigation_bar = self.nav
        self.page.update()

    def _nav(self, e) -> None:
        self.narrow_view = e.control.selected_index
        self.layout()

    def show_map(self) -> None:
        if not self.wide() and self.narrow_view != 0:
            self.narrow_view = 0
            self.layout()

    def toast(self, text: str, error: bool = False, seconds: float = 4) -> None:
        self.page.show_dialog(ft.SnackBar(
            ft.Text(text, color=ft.Colors.ON_ERROR_CONTAINER if error else None),
            bgcolor=ft.Colors.ERROR_CONTAINER if error else None,
            behavior=ft.SnackBarBehavior.FLOATING, duration=int(seconds * 1000)))

    def open_dialog(self, dialog: ft.AlertDialog) -> None:
        self._dialog = dialog
        self.page.show_dialog(dialog)

    def close_dialog(self, _e=None) -> None:
        """The dialog open (not pop_dialog: a toast shown meanwhile is on top of it)."""
        if self._dialog is not None:
            self._dialog.open = False
            self._dialog = None
            self.page.update()

    # ─── the app (APRS & Packet) ─────────────────────────────────

    async def check_app(self, _e=None) -> bool:
        if not self.settings.api_key:
            self.app_dot.color = ft.Colors.GREY
            self.app_status.value = "Not connected: set the app's API key (⚙)"
            self.page.update()
            return False
        try:
            st = await asyncio.to_thread(self.client.status)
        except api.ApiError as err:
            self.app_dot.color = ft.Colors.RED
            self.app_status.value = str(err)
            self.app_status.tooltip = str(err)
            self.page.update()
            return False
        tx = "transmitting on" if st.get("transmit") else "transmitting OFF (internet only)"
        self.app_dot.color = ft.Colors.GREEN if st.get("transmit") else ft.Colors.ORANGE
        self.app_status.value = f"{st.get('callsign') or '(no callsign)'} · APRS & Packet {st.get('version', '')} · {tx}"
        self.app_status.tooltip = self.client.base
        self.page.update()
        return True

    async def send(self, m: sim.Mover) -> None:
        """Its position now to the app, which puts it on the air (and the internet)."""
        if m.name in self.sending or not self.settings.api_key:
            if not self.settings.api_key:
                m.error = "no API key (⚙ Settings)"
            return
        self.sending.add(m.name)
        now = time.time()
        lat, lon, _course = m.position(now)
        try:
            await asyncio.to_thread(
                self.client.put_object, m.name, lat, lon, symbol=m.symbol, comment=m.aprs_comment(), via=m.via,
                every_minutes=self.settings.every_minutes)
            m.error, m.last_sent, m.sent_at_m = "", now, m.at_m(now)
            if self.app_dot.color == ft.Colors.RED:  # it answers again: what it says now
                self.page.run_task(self.check_app)
        except api.ApiError as err:
            m.error = str(err)
            m.last_sent = now - self.settings.send_every_s + RETRY_S  # again soon
            self.app_dot.color = ft.Colors.RED
            self.app_status.value = str(err)
        finally:
            self.sending.discard(m.name)
        if m.name in self.cards:
            self.cards[m.name].refresh(time.time())
            self.page.update()

    async def _loop(self) -> None:
        while True:
            await asyncio.sleep(1.0)
            try:
                self.tick()
            except Exception:  # noqa: BLE001 - one bad tick must not stop them all
                _LOGGER.exception("Tick")
            self.persist()

    def tick(self) -> None:
        now = time.time()
        for m in list(self.movers.values()):
            if m.tick(now):
                self.page.run_task(self.send, m)  # at the end: its last place
                self.toast(f"{m.name} reached the end of {m.route.name}")
            elif m.state == sim.RUNNING and now - m.last_sent >= self.settings.send_every_s:
                self.page.run_task(self.send, m)
            if m.name in self.cards:
                self.cards[m.name].refresh(now)
        self.draw_objects(now)
        self.page.update()

    # ─── routes ──────────────────────────────────────────────────

    async def load_gpx(self, _e=None) -> None:
        try:
            picked = await ft.FilePicker().pick_files(dialog_title="A GPX file", allow_multiple=True,
                                                      with_data=self.mobile)
        except Exception as err:  # noqa: BLE001 - no picker here
            self.toast(f"No file picker: {err}", error=True)
            return
        files = []
        for f in picked or []:
            try:
                files.append((f.name, f.bytes if getattr(f, "bytes", None) else Path(f.path).read_bytes()))
            except (OSError, TypeError) as err:
                self.toast(f"{f.name}: {err}", error=True, seconds=8)
        await self.add_files(files)

    async def open_files(self, paths: list[str]) -> None:
        files = []
        for path in paths:
            try:
                files.append((Path(path).name, Path(path).read_bytes()))
            except OSError as err:
                self.toast(f"{path}: {err}", error=True, seconds=8)
        await self.add_files(files)

    async def add_files(self, files: list[tuple[str, bytes]]) -> None:
        added: list[geo.Route] = []
        for name, data in files:
            file_id = hashlib.sha256(data).hexdigest()[:16]
            if file_id in self.files and any(self.files[file_id]["keys"]):
                self.toast(f"{name} is loaded already")
                continue
            try:
                routes = geo.parse_gpx(data, name)
            except geo.GpxError as err:
                self.toast(f"{name}: {err}", error=True, seconds=8)
                continue
            try:
                store.keep_gpx(file_id, data)
            except OSError as err:
                self.toast(f"{name}: not kept for the next start ({err})", error=True, seconds=8)
            keys = []
            for r in routes:
                key, n = r.key, 2
                while key in self.routes:
                    key, n = f"{r.key}~{n}", n + 1
                keys.append(self._add_route(r, key, file_id))
                added.append(r)
            self.files[file_id] = {"name": name, "keys": keys}
        if not added:
            return
        self.toast(f"{len(added)} route{'s' if len(added) > 1 else ''} loaded: " + ", ".join(r.name for r in added))
        self.refresh_routes()
        self.draw_routes()
        self.page.update()
        await self.fit([p for r in added for p in r.points])

    def refresh_routes(self) -> None:
        rows: list[ft.Control] = []
        for key, r in self.routes.items():
            color = self.route_color[key]
            rows.append(ft.Container(ft.Row([
                ft.Checkbox(value=self.route_shown[key], fill_color=color, tooltip="On the map",
                            on_change=lambda e, k=key: self._show_route(k, e.control.value)),
                ft.Column([
                    ft.Text(r.name, weight=ft.FontWeight.W_600, no_wrap=True, overflow=ft.TextOverflow.ELLIPSIS),
                    ft.Text(f"{r.file} · {r.length_m / 1000:.2f} km ({r.length_m / 1609.344:.2f} mi) · "
                            f"{len(r.waypoints)} waypoints", size=11, color=ft.Colors.ON_SURFACE_VARIANT),
                ], spacing=0, tight=True, expand=True),
                ft.IconButton(ft.Icons.ZOOM_OUT_MAP, tooltip="Show the whole route",
                              on_click=lambda _e, k=key: self.page.run_task(self.fit, self.routes[k].points)),
                ft.IconButton(ft.Icons.PERSON_ADD_ALT, tooltip="A new object on this route",
                              on_click=lambda _e, k=key: self.add_dialog(k)),
                ft.IconButton(ft.Icons.CLOSE, tooltip="Unload", on_click=lambda _e, k=key: self.unload(k)),
            ], spacing=2), border=ft.Border.only(left=ft.BorderSide(4, color)), padding=ft.Padding.only(left=4)))
        if not rows:
            rows.append(ft.Text("Load a GPX file: its tracks and routes are the ways objects can follow, its waypoints "
                                "the places along them.", size=12, color=ft.Colors.ON_SURFACE_VARIANT))
        self.routes_col.controls = rows

    def _show_route(self, key: str, shown: bool) -> None:
        self.route_shown[key] = bool(shown)
        self.draw_routes()
        self.page.update()

    def _add_route(self, r: geo.Route, key: str, file_id: str, color: str | None = None,
                   shown: bool = True) -> str:
        r.key = key
        self.routes[key] = r
        self.route_color[key] = color or ROUTE_COLORS[(len(self.routes) - 1) % len(ROUTE_COLORS)]
        self.route_shown[key] = shown
        self.route_file[key] = file_id
        return key

    def unload(self, key: str) -> None:
        users = [m.name for m in self.movers.values() if m.route.key == key]
        if users:
            self.toast(f"{', '.join(users)} follow{'s' if len(users) == 1 else ''} it: remove them first", error=True)
            return
        for d in (self.routes, self.route_color, self.route_shown):
            d.pop(key, None)
        file_id = self.route_file.pop(key, None)
        f = self.files.get(file_id or "")
        if f:
            f["keys"] = [None if k == key else k for k in f["keys"]]
            if not any(f["keys"]):  # none of its routes left: the file is not needed
                del self.files[file_id]
                store.drop_gpx(file_id)
        self.refresh_routes()
        self.draw_routes()
        self.page.update()

    def draw_routes(self) -> None:
        lines, pins = [], []
        for key, r in self.routes.items():
            if not self.route_shown.get(key):
                continue
            color = self.route_color[key]
            lines.append(fm.PolylineMarker(coordinates=[ll(*p) for p in thinned(r.points)], color=color,
                                           stroke_width=4, border_color=ft.Colors.WHITE, border_stroke_width=1.5))
            for w in r.waypoints:
                pins.append(fm.Marker(
                    coordinates=ll(w.lat, w.lon), width=140, height=WP_DOT + 2 * NAME_H,
                    content=ft.Container(ft.Column([
                        ft.Container(height=NAME_H),  # the dot on the place, the name under it
                        ft.Container(
                            ft.Text(str(w.number), size=11, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                            width=WP_DOT, height=WP_DOT, bgcolor=color, border_radius=WP_DOT / 2,
                            border=ft.Border.all(2, ft.Colors.WHITE), alignment=ft.Alignment.CENTER),
                        label(w.name[:24]),
                    ], spacing=0, tight=True, horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                        on_click=lambda _e, k=key, wp=w: self.waypoint_tapped(k, wp),
                        tooltip=f"{w.label} · " + ", ".join(f"{d / 1000:.2f} km" for d in w.at_m))))
        self.route_lines.polylines = lines
        self.waypoint_pins.markers = pins

    def _map_init(self, _e=None) -> None:
        self.map_ready = True
        if self._fit_later:  # files from the command line came before the map was there
            self.page.run_task(self.fit, self._fit_later, 0.5)  # a moment: a move at once is not done
            self._fit_later = []

    async def fit(self, points: list[tuple[float, float]], wait: float = 0.0) -> None:
        if not points:
            return
        w = (self.page.width or 1200) - (PANEL_W if self.wide() else 0)
        h = (self.page.height or 800) - (0 if self.wide() else 80)
        lat, lon, zoom = geo.fit_zoom(points, max(200, w), max(200, h))
        if not self.map_ready:  # where it starts, and again once it is there
            self.map.initial_center, self.map.initial_zoom = ll(lat, lon), zoom
            self._fit_later = points
            return
        await asyncio.sleep(wait)
        self.show_map()
        try:
            await self.map.center_on(ll(lat, lon), zoom)
        except Exception as err:  # noqa: BLE001 - the map not shown yet
            _LOGGER.debug("Map move: %s", err)

    # ─── kept between runs ───────────────────────────────────────

    def session(self) -> dict:
        return {
            "files": [{"id": fid, "name": f["name"], "keys": f["keys"]} for fid, f in self.files.items()],
            "routes": {k: {"color": self.route_color[k], "shown": self.route_shown[k]} for k in self.routes},
            "objects": [{**m.to_dict(), "color": self.mover_color[n]} for n, m in self.movers.items()],
            "selected": self.selected,
        }

    def persist(self) -> None:
        """The routes and objects to session.json, when they changed."""
        text = store.session_text(self.session())
        if text == self._saved:
            return
        try:
            store.save_session_text(text)
            self._saved = text
        except OSError as err:
            _LOGGER.warning("Routes and objects not saved: %s", err)

    def restore(self) -> None:
        """The routes and objects of the last run. Moving ones are where they would be now."""
        session = store.load_session()
        looks = session.get("routes") or {}
        for f in session.get("files") or []:
            try:
                fid, name, keys = f["id"], f["name"], f["keys"]
                routes = geo.parse_gpx(store.read_gpx(fid), name)
            except (KeyError, TypeError, OSError, geo.GpxError) as err:
                _LOGGER.warning("A GPX file of the last run not loaded: %s", err)
                continue
            kept = []
            for r, key in zip(routes, keys):
                if key and key not in self.routes:
                    look = looks.get(key) or {}
                    kept.append(self._add_route(r, key, fid, look.get("color"), look.get("shown", True)))
                else:
                    kept.append(None)
            if any(kept):
                self.files[fid] = {"name": name, "keys": kept}
        for d in session.get("objects") or []:
            try:
                route = self.routes[d["route"]]
                m = sim.Mover.from_dict(d, route)
            except (KeyError, TypeError, ValueError) as err:
                _LOGGER.warning("An object of the last run not restored: %s", err)
                continue
            if m.name in self.movers:
                continue
            self.movers[m.name] = m
            self.mover_color[m.name] = d.get("color") or OBJECT_COLORS[len(self.mover_color) % len(OBJECT_COLORS)]
            self.cards[m.name] = MoverCard(self, m, self.mover_color[m.name])
        if session.get("selected") in self.movers:
            self.selected = session["selected"]
        self._saved = store.session_text(self.session())
        if self.routes:
            self.refresh_routes()
            self.refresh_cards()
            self.draw_routes()
            self.tick()
            self.page.run_task(self.fit, [p for r in self.routes.values() for p in r.points])

    # ─── objects on the map ──────────────────────────────────────

    def draw_objects(self, now: float) -> None:
        pins, done = [], []
        for name, m in self.movers.items():
            color = self.mover_color[name]
            lat, lon, course = m.position(now)
            selected = name == self.selected
            if selected:
                done.append(fm.PolylineMarker(coordinates=[ll(*p) for p in thinned(m.route.line_until(m.at_m(now)))],
                                              color=color, stroke_width=6))
            arrow = ft.Container(
                ft.Icon(ft.Icons.NAVIGATION if m.state == sim.RUNNING else ft.Icons.CIRCLE, color=ft.Colors.WHITE,
                        size=16 if m.state == sim.RUNNING else 10),
                width=30 if selected else 26, height=30 if selected else 26, bgcolor=color, shape=ft.BoxShape.CIRCLE,
                alignment=ft.Alignment.CENTER, border=ft.Border.all(3 if selected else 2, ft.Colors.WHITE),
                rotate=ft.Rotate(math.radians(course)) if m.state == sim.RUNNING else None)
            pins.append(fm.Marker(  # the dot in the middle, on its place; the name under it
                coordinates=ll(lat, lon), width=120, height=DOT + 2 * NAME_H, alignment=ft.Alignment.CENTER,
                content=ft.Container(ft.Column([
                    ft.Container(arrow, width=DOT, height=DOT, alignment=ft.Alignment.CENTER),
                    ft.Container(label(name, color=color, bold=True), height=NAME_H),
                ], spacing=0, tight=True, horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                    on_click=lambda _e, n=name: self.select(n), padding=ft.Padding.only(top=NAME_H),
                    alignment=ft.Alignment.TOP_CENTER)))
        self.object_pins.markers = pins
        self.done_lines.polylines = done

    def select(self, name: str | None) -> None:
        self.selected = None if self.selected == name else name
        now = time.time()
        for card in self.cards.values():
            card.refresh(now)
        self.draw_objects(now)
        self.page.update()

    async def show_mover(self, m: sim.Mover) -> None:
        self.selected = m.name
        lat, lon, _ = m.position(time.time())
        self.show_map()
        self.tick()
        try:
            await self.map.center_on(ll(lat, lon), 15)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Map move: %s", err)

    def waypoint_tapped(self, route_key: str, wp: geo.Waypoint) -> None:
        """A waypoint on the map: the selected object is there (or the only one on that route)."""
        on_route = [m for m in self.movers.values() if m.route.key == route_key]
        m = self.movers.get(self.selected or "")
        if m is None or m.route.key != route_key:
            m = on_route[0] if len(on_route) == 1 else None
        if m is None:
            self.toast(f"{wp.label}: select an object on this route first (tap it on the map or in the list)"
                       if on_route else f"{wp.label}: no object follows this route yet")
            return
        self.jump_dialog(m, wp.number)

    # ─── what the user does with objects ─────────────────────────

    def start(self, m: sim.Mover) -> None:
        m.start(time.time())
        self.page.run_task(self.send, m)
        self.tick()

    def pause(self, m: sim.Mover) -> None:
        m.pause(time.time())
        self.page.run_task(self.send, m)
        self.tick()

    def start_all(self, _e=None) -> None:
        now = time.time()
        for m in self.movers.values():
            if m.state in (sim.READY, sim.PAUSED):
                m.start(now)
                self.page.run_task(self.send, m)
        self.tick()

    def pause_all(self, _e=None) -> None:
        now = time.time()
        for m in self.movers.values():
            if m.state == sim.RUNNING:
                m.pause(now)
                self.page.run_task(self.send, m)
        self.tick()

    def reset(self, m: sim.Mover) -> None:
        m.reset()
        if m.last_sent:
            self.page.run_task(self.send, m)
        self.tick()

    def refresh_cards(self) -> None:
        if self.movers:
            self.cards_col.controls = [self.cards[n].box for n in self.movers]
        else:
            self.cards_col.controls = [ft.Text(
                "No objects yet. Add one to a route, then ▶ start it: it moves along the route at its pace and goes "
                "out as an APRS object through APRS & Packet.", size=12, color=ft.Colors.ON_SURFACE_VARIANT)]

    def _mover_form(self, m: sim.Mover | None, route_key: str | None) -> tuple[list[ft.Control], Callable[[], dict]]:
        """The fields of the add and edit dialogs, and what reads them (raises ValueError)."""
        s = self.settings
        name = ft.TextField(label="Object name (1–9 characters)", value=m.name if m else "", max_length=9,
                            disabled=m is not None, capitalization=ft.TextCapitalization.CHARACTERS)
        route = ft.Dropdown(label="Route", value=route_key or (next(iter(self.routes), None)),
                            options=[ft.DropdownOption(key=k, text=f"{r.name} ({r.file})")
                                     for k, r in self.routes.items()], disabled=m is not None, width=420)
        unit0 = m.unit if m else s.unit
        speed0 = sim.from_mps(m.speed_mps, unit0) if m else (10.0 if unit0 == "km/h" else 6.0)
        speed = ft.TextField(label="Speed or pace", value=speed_text(speed0, unit0), width=150,
                             hint_text="10.5 or 5:30")
        shown_unit = [unit0]

        def unit_changed(_e) -> None:  # the same speed in the new unit
            try:
                mps = sim.to_mps(parse_speed(speed.value), shown_unit[0])
                speed.value = speed_text(sim.from_mps(mps, unit.value), unit.value)
            except ValueError:
                pass
            shown_unit[0] = unit.value
            self.page.update()

        unit = ft.Dropdown(label="Unit", value=unit0, width=130, on_select=unit_changed,
                           options=[ft.DropdownOption(key=u, text=u) for u in UNITS])
        symbol = ft.Dropdown(label="APRS symbol", value=m.symbol if m else s.symbol, width=420,
                             options=[ft.DropdownOption(key=k, text=f"{v}  {k}") for k, v in SYMBOLS.items()])
        comment = ft.TextField(label="Comment", value=m.comment if m else "", max_length=43)
        via = ft.Dropdown(label="Sent", value=m.via if m else s.via, width=200, options=[
            ft.DropdownOption(key="both", text="radio + internet"), ft.DropdownOption(key="radio", text="radio"),
            ft.DropdownOption(key="internet", text="internet")])
        in_comment = ft.Checkbox(label="Speed in the comment", value=m.speed_in_comment if m else s.speed_in_comment)
        preset_names = {pr.name for pr in sim.PRESETS}
        preset_comments = {pr.comment for pr in sim.PRESETS}

        def use_preset(pr: sim.Preset) -> None:
            value, u = pr.speed(unit.value in sim.IMPERIAL_UNITS)  # miles or kilometres: as the unit shown now
            speed.value, unit.value, shown_unit[0] = speed_text(value, u), u, u
            symbol.value = pr.symbol
            if not (comment.value or "").strip() or comment.value in preset_comments:
                comment.value = pr.comment
            if m is None and (not (name.value or "").strip() or name.value.strip().upper() in preset_names
                              or name.value.strip().upper().rstrip("0123456789") in preset_names):
                name.value = self.free_name(pr.name)
            self.page.update()

        presets = ft.Row([ft.Chip(label=ft.Text(pr.label), on_click=lambda _e, pr=pr: use_preset(pr),
                                  leading=ft.Icon(SYMBOL_ICONS.get(pr.symbol, ft.Icons.PLACE), size=18),
                                  tooltip=" · ".join(f"{speed_text(v, u)} {u}" for v, u in (pr.imperial, pr.metric)))
                          for pr in sim.PRESETS], wrap=True, spacing=6, run_spacing=6)
        fields = [name, route,
                  ft.Text("Typical speeds (miles or kilometres as the unit chosen):", size=12,
                          color=ft.Colors.ON_SURFACE_VARIANT), presets,
                  ft.Row([speed, unit], spacing=8), symbol, comment, ft.Row([via, in_comment], wrap=True)]

        def read() -> dict:
            u = unit.value or "km/h"
            mps = sim.to_mps(parse_speed(speed.value), u)
            if not (0 < mps < 350):
                raise ValueError("Not a speed it can move at")
            if not route.value:
                raise ValueError("Load a GPX file first")
            return {"name": api.clean_name(name.value or ""), "route": route.value, "mps": mps, "unit": u,
                    "symbol": symbol.value or "/[", "comment": (comment.value or "").strip(),
                    "via": via.value or "both", "in_comment": bool(in_comment.value)}

        return fields, read

    def free_name(self, name: str) -> str:
        """The name, or with a number after it when an object has it already (LEADRUN, LEADRUN2…)."""
        if name not in self.movers:
            return name
        for n in range(2, 100):
            candidate = name[: 9 - len(str(n))] + str(n)
            if candidate not in self.movers:
                return candidate
        return name

    def add_dialog(self, route_key: str | None = None) -> None:
        if not self.routes:
            self.toast("Load a GPX file first", error=True)
            return
        fields, read = self._mover_form(None, route_key)
        error = ft.Text("", color=ft.Colors.ERROR, size=12)

        def ok(_e) -> None:
            try:
                v = read()
            except ValueError as err:
                error.value = str(err) or "Check the speed"
                self.page.update()
                return
            if v["name"] in self.movers:
                error.value = f"There is an object {v['name']} already"
                self.page.update()
                return
            m = sim.Mover(v["name"], self.routes[v["route"]], v["mps"], unit=v["unit"], symbol=v["symbol"],
                          comment=v["comment"], via=v["via"], speed_in_comment=v["in_comment"])
            self.movers[m.name] = m
            self.mover_color[m.name] = OBJECT_COLORS[(len(self.mover_color)) % len(OBJECT_COLORS)]
            self.cards[m.name] = MoverCard(self, m, self.mover_color[m.name])
            self.settings.unit, self.settings.symbol, self.settings.via = m.unit, m.symbol, m.via
            self.settings.speed_in_comment = m.speed_in_comment
            self._save_settings()
            self.selected = m.name
            self.refresh_cards()
            self.close_dialog()
            self.tick()

        self.open_dialog(ft.AlertDialog(
            title=ft.Text("A new object"),
            content=ft.Column([*fields, error], tight=True, spacing=10, width=420, scroll=ft.ScrollMode.AUTO),
            actions=[ft.TextButton("Cancel", on_click=self.close_dialog), ft.FilledButton("Add", on_click=ok)]))

    def edit_dialog(self, m: sim.Mover) -> None:
        fields, read = self._mover_form(m, m.route.key)
        error = ft.Text("", color=ft.Colors.ERROR, size=12)

        def ok(_e) -> None:
            try:
                v = read()
            except ValueError as err:
                error.value = str(err) or "Check the speed"
                self.page.update()
                return
            now = time.time()
            if abs(v["mps"] - m.speed_mps) > 1e-9:
                m.set_speed(v["mps"], now)
            m.unit, m.symbol, m.comment, m.via, m.speed_in_comment = (
                v["unit"], v["symbol"], v["comment"], v["via"], v["in_comment"])
            self.cards[m.name] = MoverCard(self, m, self.mover_color[m.name])
            self.refresh_cards()
            self.close_dialog()
            if m.last_sent:
                self.page.run_task(self.send, m)
            self.tick()

        self.open_dialog(ft.AlertDialog(
            title=ft.Text(m.name),
            content=ft.Column([*fields, error], tight=True, spacing=10, width=420, scroll=ft.ScrollMode.AUTO),
            actions=[ft.TextButton("Cancel", on_click=self.close_dialog), ft.FilledButton("Save", on_click=ok)]))

    def jump_dialog(self, m: sim.Mover, waypoint: int | None = None) -> None:
        """It is at a waypoint: there now, on from there, at its real average pace."""
        route = m.route
        if not route.waypoints:
            self.toast(f"{route.name} has no waypoints", error=True)
            return
        now = time.time()
        at = m.at_m(now)
        # in the order it meets them, the next one first (a waypoint tapped on the map: its next pass first)
        passes = m.waypoint_choices(now)
        if waypoint:
            mine = m.waypoint_choices(now, only=waypoint)
            passes = mine + [p for p in passes if p not in mine]
        options = []
        for d, w, i in passes:
            nth = f" (pass {i + 1})" if len(w.at_m) > 1 else ""
            behind = " – behind" if d < at - 1 else ""
            options.append((d, w, ft.DropdownOption(key=f"{w.number}:{i}",
                                                    text=f"{w.label}{nth} · {km(d, m.unit)}{behind}")))
        default = options[0][2].key
        dist = {o.key: d for d, _w, o in options}
        wp_of = {o.key: w for _d, w, o in options}
        info = ft.Text("", size=13)

        def explain(_e=None) -> None:
            d = dist[dd.value]
            moving = m.moving_s(time.time())
            gone = d - m.start_m
            lines = [f"Now {km(at, m.unit)} along; the waypoint is at {km(d, m.unit)} "
                     f"({'+' if d >= at else '−'}{km(abs(d - at), m.unit)})."]
            if m.state == sim.READY:
                lines.append("Not started: it will start from there.")
            elif moving >= 10 and gone > 0:
                new = gone / moving
                lines.append(f"{km(gone, m.unit)} in {sim.show_duration(moving)} of moving: "
                             f"{sim.show_speed(m.speed_mps, m.unit)} → {sim.show_speed(new, m.unit)}")
            else:
                lines.append("Its speed stays as it is.")
            info.value = "\n".join(lines)
            self.page.update()

        dd = ft.Dropdown(label="Waypoint", value=default, options=[o for _d, _w, o in options], on_select=explain,
                         width=420)

        def ok(_e) -> None:
            name = wp_of[dd.value].label
            j = m.jump(dist[dd.value], time.time(), name)
            self.close_dialog()
            if m.state != sim.READY:
                self.page.run_task(self.send, m)
            msg = f"{m.name} at {name}"
            if j.speed_changed:
                msg += f": {sim.show_speed(j.old_mps, m.unit)} → {sim.show_speed(j.new_mps, m.unit)}"
            self.toast(msg)
            self.tick()

        explain_text = ft.Text(f"{m.name} is at this waypoint now: it moves there and goes on along {route.name}. "
                               "Its speed becomes its average from its start to there.", size=12,
                               color=ft.Colors.ON_SURFACE_VARIANT)
        self.open_dialog(ft.AlertDialog(
            title=ft.Text(f"{m.name} is at…"),
            content=ft.Column([explain_text, dd, info], tight=True, spacing=12, width=420),
            actions=[ft.TextButton("Cancel", on_click=self.close_dialog),
                     ft.FilledButton("Move it there", icon=ft.Icons.FLAG, on_click=ok)]))
        explain()

    def remove_dialog(self, m: sim.Mover) -> None:
        delete = ft.Checkbox(label="Delete it in APRS & Packet too (sent as killed: off the maps)",
                             value=self.settings.delete_on_remove and bool(m.last_sent), disabled=not m.last_sent)

        async def ok(_e) -> None:
            self.close_dialog()
            self.movers.pop(m.name, None)
            self.cards.pop(m.name, None)
            if self.selected == m.name:
                self.selected = None
            self.refresh_cards()
            self.tick()
            if m.last_sent:
                self.settings.delete_on_remove = bool(delete.value)
                self._save_settings()
            if delete.value and m.last_sent:
                try:
                    await asyncio.to_thread(self.client.delete_object, m.name)
                    self.toast(f"{m.name} deleted in the app")
                except api.ApiError as err:
                    self.toast(f"{m.name} not deleted in the app: {err}", error=True, seconds=8)

        self.open_dialog(ft.AlertDialog(
            title=ft.Text(f"Remove {m.name}?"), content=delete,
            actions=[ft.TextButton("Cancel", on_click=self.close_dialog),
                     ft.FilledButton("Remove", on_click=ok)]))

    # ─── settings ────────────────────────────────────────────────

    def _save_settings(self) -> None:
        try:
            store.save(self.settings)
        except OSError as err:
            self.toast(f"Settings not saved: {err}", error=True)

    def settings_dialog(self, _e=None) -> None:
        s = self.settings
        url = ft.TextField(label="The app's address", value=s.api_url, hint_text=api.DEFAULT_URL)
        key = ft.TextField(label="Key (APRS & Packet › Settings › API for other programs)", value=s.api_key,
                           password=True, can_reveal_password=True)
        every = ft.Dropdown(label="Send a moving object's position every", value=str(s.send_every_s), options=[
            ft.DropdownOption(key=str(v), text=f"{v} s" if v < 60 else f"{v // 60} min") for v in SEND_EVERY])
        repeat = ft.Dropdown(label="When it stops, the app repeats it every", value=str(s.every_minutes), options=[
            ft.DropdownOption(key=str(v), text=f"{v} min") for v in APP_EVERY])
        result = ft.Text("", size=12)
        note = ft.Text("Every position goes on the air: on a shared radio channel, send no more often than needed "
                       "(several objects send several packets).", size=12, color=ft.Colors.ON_SURFACE_VARIANT)

        def apply() -> None:
            s.api_url = (url.value or "").strip() or api.DEFAULT_URL
            s.api_key = (key.value or "").strip()
            s.send_every_s = int(every.value or 60)
            s.every_minutes = int(repeat.value or 10)
            self.client.url, self.client.key = s.api_url, s.api_key

        async def test(_e) -> None:
            apply()
            result.value, result.color = "Asking the app…", None
            self.page.update()
            ok = await self.check_app()
            result.value = ("Connected: " if ok else "") + (self.app_status.value or "")
            result.color = ft.Colors.GREEN if ok else ft.Colors.ERROR
            self.page.update()

        def save(_e) -> None:
            apply()
            self._save_settings()
            self.close_dialog()
            self.page.run_task(self.check_app)

        self.open_dialog(ft.AlertDialog(
            title=ft.Text("Settings"),
            content=ft.Column([url, key, every, repeat, note, result], tight=True, spacing=12, width=440,
                              scroll=ft.ScrollMode.AUTO),
            actions=[ft.TextButton("Test", icon=ft.Icons.WIFI_TETHERING, on_click=test),
                     ft.TextButton("Cancel", on_click=self.close_dialog), ft.FilledButton("Save", on_click=save)]))


def main(page: ft.Page) -> None:
    logging.basicConfig(level=logging.INFO)
    MoverApp(page)
