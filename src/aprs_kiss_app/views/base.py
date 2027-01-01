"""What every screen of the app has in common, and small helpers."""

from __future__ import annotations

import contextlib
import datetime as dt
import inspect
import math
import time
import weakref
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

import flet as ft
from aprs_kiss_core import templates as msg_templates
from aprs_kiss_core import units

if TYPE_CHECKING:
    from ..app import App

MONO = "monospace"
LONG_LABEL = 28  # characters: longer field labels go above the field on a phone


class View:
    """One screen. `control` is built once; `refresh` brings it up to date when it is shown."""

    key = ""
    icon = ft.Icons.CIRCLE
    selected_icon: ft.IconData | None = None

    # Heavy screens (maps, long forms) are built the first time they are shown: switching modes or
    # starting the app then sends far less to the window. Their on_event only marks them stale.
    lazy = False
    in_menu = True  # False: reached from another screen (APRS Thursday from Messages › Services), not the menu
    keep_alive = False  # stays under the other screens instead of being hidden (the map)

    def __init__(self, app: App) -> None:
        self.app = app
        self._control: ft.Control | None = None
        if not self.lazy:
            self._control = adapt(self.build(), app.fit_width)

    @property
    def built(self) -> bool:
        return self._control is not None

    @property
    def control(self) -> ft.Control:
        if self._control is None:
            self._control = adapt(self.build(), self.app.fit_width)
        return self._control

    @property
    def t(self):
        return self.app.t

    @property
    def engine(self):
        return self.app.engine

    def build(self) -> ft.Control:
        raise NotImplementedError

    def on_event(self, kind: str, data: dict[str, Any]) -> None:
        """Called for every engine event, also while hidden. No page.update() here: the app batches it."""

    def refresh(self) -> None:
        """Called when the view is shown and, while shown, after events (rate limited by the app)."""

    def shown(self) -> None:
        self.refresh()

    def refresh_hidden(self) -> None:
        """Instead of `refresh` while the app cannot be seen (App.screen_hidden), for every built view: only what
        must go on unseen (sounds, notifications). No drawing for its own sake, and no page.update()."""

    def resumed(self) -> None:
        """The app is back on screen: catch up on what was left alone meanwhile."""

    def parts(self) -> list[ft.Control] | None:
        """What of the screen a refresh may have changed, to be sent to the phone; None: the whole screen. A screen
        with a long list returns its small parts, and the list only when it was built again (sending the whole
        screen makes Flet compare every bubble of the list each time)."""
        return None

    def can_back(self) -> bool:
        """Something inside the screen to go back from (an open conversation on a phone)."""
        return False

    def go_back(self) -> None:
        """Android's back gesture when can_back(): one step back inside the screen."""


def short_path(path) -> str:
    """A path with the home folder as ~, shorter to read (and without the user name)."""
    from pathlib import Path  # noqa: PLC0415

    text, home = str(path), str(Path.home())
    return "~" + text[len(home):] if text == home or text.startswith(home + "/") or text.startswith(home + "\\") else text


def clock(ts: float | None) -> str:
    if not ts:
        return ""
    if time.time() - ts > 20 * 3600:
        return units.current.date_time_text(ts)
    return units.current.time_text(ts, seconds=True)


def send_button(tooltip: str, on_click) -> ft.IconButton:
    """The send button of every message field: the same filled round button everywhere."""
    state = ft.ControlState
    return ft.IconButton(ft.Icons.SEND, tooltip=tooltip, on_click=on_click, style=ft.ButtonStyle(
        bgcolor={state.DISABLED: ft.Colors.SURFACE_CONTAINER_HIGHEST, state.DEFAULT: ft.Colors.PRIMARY},
        color={state.DISABLED: ft.Colors.OUTLINE, state.DEFAULT: ft.Colors.ON_PRIMARY}))


def composer_field(field: ft.TextField) -> ft.TextField:
    """The field a message is written in looks the same everywhere: the same height, font and lines."""
    field.dense = True
    field.text_style = None  # the app's font (the terminal's had its own monospace)
    field.text_size = None
    if field.multiline:
        field.min_lines, field.max_lines = 1, 3
    return field


def composer(field: ft.TextField, tools: list | tuple = (), send: ft.Control | None = None,
             count: ft.Control | None = None) -> ft.Column:
    """Where a message is written, the same on every screen (as in Messages): the field across the whole width,
    under it a line with the icons on the left, the counter and the send button on the right. A field with a
    max_length gets its counter in that line instead of under the field, red once nothing more fits."""
    field.expand = None  # in the column: as wide as the screen, not as tall
    composer_field(field)
    if count is None and field.max_length:
        count = ft.Text(f"0/{field.max_length}", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        field.counter = ft.Container(width=0, height=0)  # the field's own counter: hidden, it is in the line
        before = field.on_change

        async def counted(e) -> None:
            used = len(field.value or "")
            count.value = f"{used}/{field.max_length}"
            count.color = ft.Colors.ERROR if used >= field.max_length else ft.Colors.ON_SURFACE_VARIANT
            count.update()
            if before:
                result = before(e)
                if inspect.isawaitable(result):
                    await result

        field.on_change = counted
    line = [*tools, ft.Container(expand=True), *([count] if count else []), *([send] if send else [])]
    return ft.Column([field, ft.Row(line, spacing=4, vertical_alignment=ft.CrossAxisAlignment.CENTER)],
                     spacing=6, tight=True, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)


def day_of(ts: float | None) -> dt.date | None:
    return dt.date.fromtimestamp(ts) if ts else None


def day_label(t, ts: float, today: dt.date | None = None) -> str:
    """'Today', 'Yesterday', else the date (with the year when it is not this year's)."""
    today = today or dt.date.today()
    day = dt.date.fromtimestamp(ts)
    if day == today:
        return t("day_today")
    if day == today - dt.timedelta(days=1):
        return t("day_yesterday")
    return units.current.date_text(ts, year=day.year != today.year)


def day_divider(t, ts: float) -> ft.Control:
    """A faint line across the list with the day in the middle: where a new day's messages begin."""
    line = lambda: ft.Container(height=1, expand=True, bgcolor=ft.Colors.with_opacity(0.35, ft.Colors.PRIMARY))  # noqa: E731
    return ft.Container(
        ft.Row([line(), ft.Text(day_label(t, ts), size=12, weight=ft.FontWeight.W_500, color=ft.Colors.PRIMARY), line()],
               spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        padding=ft.Padding.symmetric(vertical=4))


def with_days(t, items, build: Callable[[Any], ft.Control], when: Callable[[Any], float | None] = lambda e: e.get("time"),
              dividers: dict | None = None) -> list[ft.Control]:
    """The list's controls with a day divider before the first item of every day. `build` makes an item's own
    control (it may be cached); with `dividers` the dividers are kept there too, until the date changes (then
    "today" becomes "yesterday")."""
    out: list[ft.Control] = []
    last = None
    today = dt.date.today()
    for item in items:
        ts = when(item)
        day = day_of(ts)
        if day and day != last:
            if dividers is None:
                out.append(day_divider(t, ts))
            else:
                key = (day, today)
                if key not in dividers:
                    dividers[key] = day_divider(t, ts)
                out.append(dividers[key])
            last = day
        out.append(build(item))
    return out


def stamp(ts: float | None) -> str:
    """A message's time in a list with day dividers: the day is on the divider, so only the time."""
    return units.current.time_text(ts, seconds=True) if ts else ""


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """The initial direction from the first point to the second, degrees from north (0–360)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    return math.degrees(math.atan2(math.sin(dl) * math.cos(p2),
                                   math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl))) % 360


def bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> str:
    return ["N", "NE", "E", "SE", "S", "SW", "W", "NW"][round(bearing_deg(lat1, lon1, lat2, lon2) / 45) % 8]


def distance_text(km: float) -> str:
    """A distance in the units the user has chosen ("4.25 km", "2.64 mi")."""
    return units.current.distance_text(km)


def distance_short(km: float) -> str:
    """A distance for a list ("3.4 km", "12 km", "350 m"; or mi / ft)."""
    return units.current.distance_short(km)


def capped_append(lv: ft.ListView, control: ft.Control, limit: int) -> None:
    lv.controls.append(control)
    if len(lv.controls) > limit:
        del lv.controls[: len(lv.controls) - limit]


def _uppercase(field: ft.TextField) -> None:
    """Callsigns are capitals whatever is typed (phone keyboards often ignore the capitalization hint)."""
    original = field.on_change

    async def on_change(e) -> None:
        value = field.value or ""
        if value != value.upper():
            field.value = value.upper()
            field.update()
        if original:
            result = original(e)
            if hasattr(result, "__await__"):
                await result

    field.on_change = on_change


def _wrapping(box: ft.Checkbox) -> ft.Control:
    """A checkbox whose label wraps onto more lines (Flutter's own label stays on one line)."""
    text, box.label = box.label, None
    handler = box.on_change

    async def toggle(e) -> None:
        if box.disabled:
            return
        box.value = not box.value
        box.update()
        if handler:
            result = handler(ft.Event("change", box))
            if hasattr(result, "__await__"):
                await result

    return ft.Row([box, ft.Container(ft.Text(text), expand=True, on_click=toggle)],
                  spacing=0, visible=box.visible, vertical_alignment=ft.CrossAxisAlignment.CENTER)


def _children(control: ft.Control) -> list:
    out = []
    for name in ("content", "controls", "actions", "title"):
        value = getattr(control, name, None)
        if isinstance(value, ft.Control):
            out.append(value)
        elif isinstance(value, list):
            out.extend(c for c in value if isinstance(c, ft.Control))
    return out


def adapt(control: ft.Control, fit_width: float | None = None) -> ft.Control:
    """Make a built screen or dialog fit: capitals in callsign fields, and on a phone
    (`fit_width` set) no field or box wider than the screen and checkbox labels that wrap."""
    stack, seen = [(control, None)], set()
    while stack:
        c, parent = stack.pop()
        if id(c) in seen:
            continue
        seen.add(id(c))
        if isinstance(c, ft.TextField) and c.capitalization == ft.TextCapitalization.CHARACTERS:
            _uppercase(c)
        if fit_width:
            width = getattr(c, "width", None)
            if isinstance(width, (int, float)) and width > fit_width:
                c.width = fit_width if isinstance(c, (ft.TextField, ft.Dropdown)) else None
            label = getattr(c, "label", None)
            if (isinstance(c, (ft.TextField, ft.Dropdown)) and isinstance(label, str) and len(label) > LONG_LABEL
                    and isinstance(parent, (ft.Column, ft.Row)) and c in parent.controls and not c.expand):
                # a long label would wrap inside the border, over the value: above the field instead
                c.label = None
                c._adapted_label = label  # noqa: SLF001 - kept for error messages and pickers
                parent.controls[parent.controls.index(c)] = ft.Column(
                    [ft.Text(label, size=12, color=ft.Colors.ON_SURFACE_VARIANT), c], spacing=2, visible=c.visible)
            if (isinstance(c, ft.Checkbox) and isinstance(c.label, str) and isinstance(parent, ft.Column)
                    and c in parent.controls):
                parent.controls[parent.controls.index(c)] = _wrapping(c)  # a long label wraps
        stack.extend((child, c) for child in _children(c))
    return control


def field_label(field: ft.Control) -> str | None:
    """A field's label, even after `adapt()` moved a long one above it on a phone."""
    return getattr(field, "label", None) or getattr(field, "_adapted_label", None)


def toggle(icon: str, selected_icon: str, selected: bool, tooltip: str, on_click) -> ft.IconButton:
    """An on/off icon, the same on every screen: the plain (or crossed-out) icon when off, the filled one on a tinted background when on."""
    return ft.IconButton(icon, selected_icon=selected_icon, selected=selected, tooltip=tooltip, on_click=on_click,
                         style=ft.ButtonStyle(bgcolor={ft.ControlState.SELECTED:
                                                       ft.Colors.with_opacity(0.18, ft.Colors.PRIMARY)}))



CHECK_TEXT_WIDTH = 170  # the box, the icon and this fit a pop-up menu (Flutter: at most 280 wide)


def check_item(text: str, icon, value: bool, on_change) -> tuple[ft.PopupMenuItem, ft.Checkbox]:
    """An on/off line in a menu: a box (an empty faint frame when off) with the icon and text as its label.
    The tap belongs to the box, so the menu stays open; it closes with back or a tap outside it."""
    box = ft.Checkbox(
        # a long text (French, Spanish, Ukrainian…) wraps to a second line instead of running out of the menu,
        # which Flutter keeps at most 280 wide; the full width also for a short one: a tap right of it belonged to
        # the menu, which closed and switched nothing
        label=ft.Row([ft.Icon(icon), ft.Text(text, width=CHECK_TEXT_WIDTH)], spacing=12, tight=True),
        value=value, on_change=on_change,
        border_side={ft.ControlState.DEFAULT: ft.BorderSide(1.5, ft.Colors.with_opacity(0.4, ft.Colors.ON_SURFACE)),
                     ft.ControlState.SELECTED: ft.BorderSide(0, ft.Colors.TRANSPARENT)},
    )
    return ft.PopupMenuItem(content=box), box


def walkie_talkie(color, size: float = 24) -> ft.Control:
    """A handheld radio (Material has no such icon): our own drawing, tinted like an icon."""
    return ft.Image(src="walkie_talkie.svg", width=size, height=size, color=color,
                    color_blend_mode=ft.BlendMode.SRC_IN)


class ViaPicker:
    """How a message goes: two on/off icons, the radio and the internet (one or both, never none), remembered
    in a config field until changed. Only the radio while APRS-IS is off (then the icons are hidden)."""

    WAYS = ("radio", "internet", "both")

    def __init__(self, app, field: str, default) -> None:
        self.app, self.field, self.default = app, field, default  # default(): the way while none was chosen
        t = app.t
        self.radio = toggle(walkie_talkie(ft.Colors.with_opacity(0.35, ft.Colors.ON_SURFACE)),
                            walkie_talkie(ft.Colors.PRIMARY), False, t("via_radio"),
                            lambda _e: self._flip(self.radio, self.net))
        self.net = toggle(ft.Icons.PUBLIC, ft.Icons.PUBLIC, False, t("via_internet"),
                          lambda _e: self._flip(self.net, self.radio))
        for b in (self.radio, self.net):  # off: faint; on: the accent colour on a tint
            b.icon_color = ft.Colors.with_opacity(0.35, ft.Colors.ON_SURFACE)
            b.selected_icon_color = ft.Colors.PRIMARY
        self.control = ft.Row([self.radio, self.net], spacing=2, tight=True)
        self.sync()

    def saved(self) -> str:
        way = getattr(self.app.engine.config, self.field, "")
        return way if way in self.WAYS else self.default()

    def sync(self) -> None:
        """Show the saved way (and the icons only with APRS-IS)."""
        way = self.saved()
        self.radio.selected, self.net.selected = way in ("radio", "both"), way in ("internet", "both")
        self.control.visible = self.app.engine.aprsis is not None

    def value(self) -> str:
        if not self.control.visible:
            return "radio"
        radio, net = self.radio.selected, self.net.selected
        return "both" if radio and net else "internet" if net else "radio"

    def _flip(self, button, other) -> None:
        if button.selected and not other.selected:  # one of them stays on: a message must go somewhere
            self.app.toast(self.app.t("via_one_needed"))
            return
        button.selected = not button.selected
        setattr(self.app.engine.config, self.field, self.value())
        self.app.save_config_soon()  # remembered until changed
        self.app.update_shown()


STAY_WIDTH = 250  # the tappable width of a menu line that keeps the menu open


def stay_item(content: ft.Control, on_click, disabled: bool = False) -> tuple[ft.PopupMenuItem, ft.Container]:
    """A menu line whose tap does its thing and leaves the menu open (the tap belongs to the inner box, not to
    the menu item, which would close the menu); back or a tap outside closes it. The box's content can be
    replaced later (refresh)."""
    box = ft.Container(content, on_click=on_click, disabled=disabled, width=STAY_WIDTH,
                       padding=ft.Padding.symmetric(vertical=10), alignment=ft.Alignment.CENTER_LEFT)
    return ft.PopupMenuItem(content=box, disabled=disabled), box


def menu_line(icon, text: str, color=None) -> ft.Control:
    """An icon and a text as a menu item shows them (for stay_item)."""
    return ft.Row([ft.Icon(icon, color=color), ft.Text(text, color=color, max_width=STAY_WIDTH - 40)],
                  spacing=12, tight=True)


def wrapped_menu(items: list[ft.PopupMenuItem]) -> list[ft.PopupMenuItem]:
    """A menu's items with their texts wrapping (menu_line): Flet draws an icon and a text in a fixed width and
    cuts a long text off ("Ask by which route my packet co"). No divider first or last (an empty line)."""
    while items and items[0].content is None:
        items = items[1:]
    while items and items[-1].content is None:
        items = items[:-1]
    for item in items:
        if isinstance(item.content, str) and item.icon is not None:
            item.content, item.icon = menu_line(item.icon, item.content), None
    return items


def message_text(app, text: str, **kwargs) -> ft.Text:
    """A received or sent text; web links in it underlined and clickable, opening after a warning (anybody can
    send anything: the page may be harmful). Without links the text stays selectable."""
    from aprs_kiss_core.links import split_links  # noqa: PLC0415

    parts = split_links(text)
    if not any(url for _piece, url in parts):
        return ft.Text(text, selectable=True, **kwargs)
    spans = [ft.TextSpan(piece, style=ft.TextStyle(color=ft.Colors.PRIMARY, decoration=ft.TextDecoration.UNDERLINE),
                         on_click=lambda _e, url=url: confirm_link(app, url)) if url else ft.TextSpan(piece)
             for piece, url in parts]
    return ft.Text(spans=spans, **kwargs)


def confirm_link(app, url: str) -> None:
    """Before a link from a message opens: where it leads, and that nobody vouches for it."""
    t = app.t

    async def go(_e) -> None:
        app.pop_dialog()
        await ft.UrlLauncher().launch_url(url)

    app.show_dialog(ft.AlertDialog(
        icon=ft.Icon(ft.Icons.WARNING_AMBER_ROUNDED, color=ft.Colors.ERROR),
        title=ft.Text(t("link_title")),
        content=ft.Column([
            ft.Text(url, selectable=True, size=13, font_family="monospace", color=ft.Colors.PRIMARY),
            ft.Text(t("link_warning")),
        ], tight=True, spacing=12, width=420),
        actions=[ft.TextButton(t("cancel"), on_click=lambda _e: app.pop_dialog()),
                 ft.FilledButton(t("link_open"), icon=ft.Icons.OPEN_IN_NEW, on_click=go)],
    ))


def position_menu(app, insert) -> ft.PopupMenuButton:
    """The position button of the chat and of a message: it asks what to put in – where we are now, or a place
    picked on the map – and only writes its coordinates into the text; sending stays with the user."""
    t = app.t

    def mine(_e) -> None:
        here = app.engine.my_position()
        if not here:
            app.toast(t("no_position"), error=True)
            return
        from aprs_kiss_core.geotext import write_position  # noqa: PLC0415

        insert(write_position(*here))

    def on_map(_e) -> None:
        from aprs_kiss_core.geotext import write_position  # noqa: PLC0415

        from .. import pickmap  # noqa: PLC0415

        pickmap.show(app, None, lambda lat, lon: insert(write_position(lat, lon)), title=t("pos_insert_map").rstrip("…"))

    return ft.PopupMenuButton(icon=ft.Icons.MY_LOCATION, tooltip=t("pos_insert"), items=[
        ft.PopupMenuItem(t("pos_insert_here"), icon=ft.Icons.GPS_FIXED, on_click=mine),
        ft.PopupMenuItem(t("pos_insert_map"), icon=ft.Icons.MAP_OUTLINED, on_click=on_map),
    ])


# ─── message templates (any field where a message is written) ─────────────────

_TEMPLATE_MENUS: "weakref.WeakSet[ft.PopupMenuButton]" = weakref.WeakSet()


def template_list(app) -> list[str]:
    conf = app.engine.config
    return msg_templates.templates(conf.msg_templates, conf.terminal_texts)


def template_values(app, call: str | None = None) -> dict[str, str]:
    """What the variables of a template stand for now ({call}: the station written to, when known)."""
    eng = app.engine
    here = eng.my_position()
    grid = dist = None
    if here:
        from aprs_kiss_core.geotext import position_to_locator  # noqa: PLC0415

        grid = position_to_locator(*here)[:6]
        if call:
            entry = eng.station.heard.get(call.upper()) or eng.station.heard.get(call) or {}
            lat, lon = entry.get("latitude"), entry.get("longitude")
            if lat is not None and lon is not None:
                dist = distance_short(distance_km(here[0], here[1], lat, lon))
    return msg_templates.context(str(eng.me), call, grid, dist)


def insert_text(app, field: ft.TextField, text: str) -> None:
    """A text put at the end of what is written in the field (nothing is sent)."""
    old = (field.value or "").rstrip()
    field.value = f"{old} {text}".strip() if old else text
    app.page.update()
    with contextlib.suppress(Exception):
        app.page.run_task(field.focus)


def template_menu(app, insert: Callable[[str], None] | ft.TextField,
                  call: Callable[[], str | None] | None = None,
                  picked: Callable[[str], None] | None = None) -> ft.PopupMenuButton:
    """The template button of a message field: the user's templates (variables filled in when picked) and
    "Manage templates…". `insert` takes the filled text, or is the field itself (the text is added to its end);
    `picked` is told which template it was, as written (its variables not filled in)."""
    put = (lambda text: insert_text(app, insert, text)) if isinstance(insert, ft.TextField) else insert
    menu = ft.PopupMenuButton(icon=ft.Icons.TEXT_SNIPPET_OUTLINED, tooltip=app.t("tpl_button"))

    def pick(template: str) -> None:
        if picked:
            picked(template)
        result = put(msg_templates.fill(template, template_values(app, call() if call else None)))
        if inspect.isawaitable(result):  # an async insert (the terminal sends at once)
            async def run() -> None:
                await result
            app.page.run_task(run)

    def fill_items() -> None:
        items = [ft.PopupMenuItem(content=ft.Text(text, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
                                  on_click=lambda _e, t=text: pick(t)) for text in template_list(app)]
        if items:
            items.append(ft.PopupMenuItem())  # a divider
        items.append(ft.PopupMenuItem(content=ft.Text(app.t("tpl_manage")), icon=ft.Icons.EDIT_OUTLINED,
                                      on_click=lambda _e: edit_templates(app)))
        menu.items = items

    menu.data = fill_items
    fill_items()
    _TEMPLATE_MENUS.add(menu)
    return menu


def edit_templates(app) -> None:
    """The one list of templates for the whole app: one per line, with the variables explained."""
    t = app.t
    field = ft.TextField(value="\n".join(template_list(app)), multiline=True, min_lines=6, max_lines=14,
                         hint_text="73 de {me}", width=520)
    help_text = ft.Text(t("tpl_help"), size=12, color=ft.Colors.ON_SURFACE_VARIANT, selectable=True)

    def save(_e) -> None:
        lines = msg_templates.parse(field.value)
        app.engine.config.msg_templates = "\n".join(lines) if lines else "\n"  # emptied on purpose: no defaults
        app.save_config_soon()
        for menu in list(_TEMPLATE_MENUS):
            with contextlib.suppress(Exception):
                menu.data()
        app.pop_dialog()
        app.toast(t("tpl_saved"))
        app.page.update()

    app.show_dialog(ft.AlertDialog(
        title=ft.Row([ft.Icon(ft.Icons.TEXT_SNIPPET_OUTLINED, color=ft.Colors.PRIMARY), ft.Text(t("tpl_title"))],
                     spacing=8),
        content=ft.Column([field, help_text], tight=True, spacing=8, width=520, scroll=ft.ScrollMode.AUTO),
        actions=[ft.TextButton(t("cancel"), on_click=lambda _e: app.pop_dialog()),
                 ft.FilledButton(t("save"), on_click=save)]))
