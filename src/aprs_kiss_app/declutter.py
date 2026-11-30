"""Markers that would cover each other on screen are moved a little apart.

Stations at the same place (a digipeater and an iGate on one mast, OK0XY-10 and OK0XY-1) or a few metres
apart would otherwise be one unreadable heap. At the map's zoom each station gets a screen position (Web
Mercator pixels). The markers are placed one by one: each at its own place when that is free, otherwise at
the nearest free spot on small rings around its own place (never further than MAX_SHIFT pixels, so a
station never wanders off to somebody else's town). A thin line on the map joins a moved marker to where
the station really is; where two lines would cross, the two markers swap places (then up to SWAP_SHIFT). Zooming in, the markers no longer overlap and all stay at their places.
"""

from __future__ import annotations

import math

TILE = 256
CLOSE_X = 66  # pixels: markers nearer than this side by side…
CLOSE_Y = 48  # …and this one above the other cover each other's label
# pixels: the circles tried around a station's own place (with the normal text size; larger text, larger circles)
RINGS = (54, 78, 104, 132, 160, 190, 220)
DIRECTIONS = 16
MAX_SHIFT = RINGS[-1]
SWAP_SHIFT = MAX_SHIFT * 1.5  # untangling crossed lines may take a marker this far (else crowds stay crossed)
# Closer than this on screen (side by side, one above the other): as good as one place. One of them staying
# would cover the other's dot with its symbol (the disc sits above the point) or the top of its tag, and the
# dot would look like the first station's; so neither stays.
SAME_X = 34
SAME_Y = 32
GAP = 4  # pixels: at least this much air between two markers' boxes
DOT = 8  # pixels: a station's own place (the dot its line points to) is kept this far out of other markers' boxes
MIN_ZOOM = 9.0  # further out (a whole region) the markers stay where they are: spreading would be a web of lines
SPREAD_SCALE_M = 500  # the map's scale bar shows this or less: markers are spread; further out they stay where the
# stations are, over each other (the user's wish: no web of lines over a whole town)
SCALE_BAR_PX = 90  # the scale bar's longest length (offline_map.ScaleBar.MAX_PX)


def spreads(zoom: float, lat: float) -> bool:
    """Whether markers are spread at this zoom: the scale bar (a round 1, 2, 5 × 10^n m in at most 90 px) shows
    500 m or less, i.e. 90 px are under a kilometre."""
    per_px = 156543.03392 * math.cos(math.radians(max(-85.0, min(85.0, lat)))) / 2 ** zoom
    return per_px * SCALE_BAR_PX < 2 * SPREAD_SCALE_M


def to_px(lat: float, lon: float, zoom: float) -> tuple[float, float]:
    scale = TILE * 2 ** zoom
    lat = max(-85.0, min(85.0, lat))
    x = (lon + 180.0) / 360.0 * scale
    y = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * scale
    return x, y


def from_px(x: float, y: float, zoom: float) -> tuple[float, float]:
    scale = TILE * 2 ** zoom
    lon = x / scale * 360.0 - 180.0
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / scale))))
    return lat, lon


def _offsets(scale: float = 1.0) -> list[tuple[float, float]]:
    out = [(0.0, 0.0)]
    for ring, r in enumerate(r * scale for r in RINGS):
        turn = math.pi / DIRECTIONS * (ring % 2)  # every other ring turned by half a step
        for k in range(DIRECTIONS):
            a = -math.pi / 2 + 2 * math.pi * k / DIRECTIONS + turn  # the first one straight above
            out.append((r * math.cos(a), r * math.sin(a)))
    return out


OFFSETS = _offsets()


def label_size(name: str, sub: str | None = None, scale: float = 1.0) -> tuple[float, float]:
    """How much of the screen a marker covers (pixels): the symbol's disc over a tag as wide as its text – a
    long repeater line ("438.525 · 70 cm · D-Star") makes it two or three times a callsign's width. scale: how
    much larger the text is than usual (a phone set to larger text: measured by the map)."""
    width = max(len(name) * 7.0, len(sub) * 6.0 if sub else 0) * scale + 12
    return max(40.0, width), 30 + (34.0 if sub else 20.0) * scale


def spread(points: list[tuple[float, float]], zoom: float, fixed: int | None = None,
           sizes: list[tuple[float, float]] | None = None, scale: float = 1.0) -> list[tuple[float, float]]:
    """Where to draw each point: its own place, or a free spot close to it.

    fixed: a point placed first and never moved (our own station).
    sizes: each marker's (width, height) on screen (label_size); without them every marker counts as
    CLOSE_X × CLOSE_Y. Two markers are free of each other when their boxes do not touch.
    scale: the text size (a phone set to larger text): the circles tried grow with it, as the tags do."""
    shown = list(points)
    if zoom < MIN_ZOOM:
        return shown
    box = sizes or [(CLOSE_X - GAP, CLOSE_Y - GAP)] * len(points)
    cw = max((w for w, _h in box), default=CLOSE_X) + GAP  # a grid cell: as big as the biggest box
    ch = max((h for _w, h in box), default=CLOSE_Y) + GAP
    grid: dict[tuple[int, int], list[tuple[float, float, float, float]]] = {}
    # every station's own place: no marker may cover another station's dot (where its line ends)
    dots: dict[tuple[int, int], list[tuple[int, float, float]]] = {}
    for k, (dx_, dy_) in enumerate(to_px(*pt, zoom) for pt in points):
        dots.setdefault((int(dx_ // cw), int(dy_ // ch)), []).append((k, dx_, dy_))

    def on_dots(i: int, x: float, y: float, w: float, h: float) -> int:
        """How many other stations' dots the box at x, y would cover."""
        cx, cy = int(x // cw), int(y // ch)
        n = 0
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for k, px, py in dots.get((cx + dx, cy + dy), ()):
                    if k != i and abs(px - x) < w / 2 + DOT and abs(py - y) < h / 2 + DOT:
                        n += 1
        return n

    def free(x: float, y: float, w: float, h: float, i: int = -1, dots_too: bool = True) -> bool:
        cx, cy = int(x // cw), int(y // ch)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for px, py, pw, ph in grid.get((cx + dx, cy + dy), ()):
                    if abs(px - x) < (pw + w) / 2 + GAP and abs(py - y) < (ph + h) / 2 + GAP:
                        return False
        return not dots_too or not on_dots(i, x, y, w, h)

    def covered(x: float, y: float, w: float, h: float) -> float:
        """How much of the box at x, y others already cover (pixels²): for a crowd with no free spot left."""
        cx, cy = int(x // cw), int(y // ch)
        area = 0.0
        for dx in (-1, 0, 1):  # a cell is as big as the biggest box: nobody further can touch it
            for dy in (-1, 0, 1):
                for px, py, pw, ph in grid.get((cx + dx, cy + dy), ()):
                    ox = (pw + w) / 2 + GAP - abs(px - x)
                    oy = (ph + h) / 2 + GAP - abs(py - y)
                    if ox > 0 and oy > 0:
                        area += ox * oy
        return area

    def take(x: float, y: float, w: float, h: float) -> None:
        grid.setdefault((int(x // cw), int(y // ch)), []).append((x, y, w, h))

    px = [to_px(*pt, zoom) for pt in points]
    # Several stations at one place (or nearly, see SAME_X / SAME_Y): none of them stays on it. The place itself is kept free for the dot
    # the lines point to, otherwise the first station's marker covered it and nobody could tell where
    # the group really is.
    shared = set()
    cells: dict[tuple[int, int], list[int]] = {}
    for i, (x, y) in enumerate(px):
        cx, cy = int(x // SAME_X), int(y // SAME_Y)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in cells.get((cx + dx, cy + dy), ()):
                    if abs(px[j][0] - x) < SAME_X and abs(px[j][1] - y) < SAME_Y:
                        shared.update((i, j))
        cells.setdefault((cx, cy), []).append(i)
    if fixed in shared:
        shared.discard(fixed)  # our own station stays; the others go round it
    for i in shared:
        take(*px[i], CLOSE_X - GAP, CLOSE_Y - GAP)  # the place is taken (by its dot), kept clear around it

    offsets = OFFSETS if scale <= 1.0 else _offsets(scale)
    order = list(range(len(points)))
    if fixed is not None and 0 <= fixed < len(points):
        order.remove(fixed)
        order.insert(0, fixed)
    for i in order:
        x, y = to_px(*points[i], zoom)
        w, h = box[i]
        if i == fixed:
            take(x, y, w, h)
            continue
        tried = offsets[1:] if i in shared else offsets  # sharing a place: never on it
        for ox, oy in tried:
            if free(x + ox, y + oy, w, h, i):
                break
        else:
            # no spot free of tags and dots: one free of tags at least (a tag over a tag hides both names, a tag
            # over somebody's dot only the end of a line)
            for ox, oy in tried:
                if free(x + ox, y + oy, w, h, i, dots_too=False):
                    break
            else:  # a crowd with no free spot at all: where it covers (and is covered by) the least
                # (a few hundred markers at most on the map: weighing every circle takes milliseconds)
                ox, oy = min(tried, key=lambda o: covered(x + o[0], y + o[1], w, h)
                             + 50 * on_dots(i, x + o[0], y + o[1], w, h))
        if ox or oy:
            shown[i] = from_px(x + ox, y + oy, zoom)
        take(x + ox, y + oy, w, h)
    return untangle(points, shown, zoom, fixed, sizes, MAX_SHIFT * max(1.0, scale) * 1.5)


DISC_UP = 13  # pixels: a line starts at the symbol's disc, this far above the marker's point


def _crosses(a: tuple, b: tuple, c: tuple, d: tuple) -> bool:
    """Segments a–b and c–d cross (touching at an end, e.g. two lines to one dot, is not crossing)."""
    def side(p, q, r) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    d1, d2, d3, d4 = side(c, d, a), side(c, d, b), side(a, b, c), side(a, b, d)
    return ((d1 > 0 > d2) or (d1 < 0 < d2)) and ((d3 > 0 > d4) or (d3 < 0 < d4))


def untangle(points: list[tuple[float, float]], shown: list[tuple[float, float]], zoom: float,
             fixed: int | None = None, sizes: list[tuple[float, float]] | None = None,
             swap_shift: float = SWAP_SHIFT) -> list[tuple[float, float]]:
    """No two lines (from a moved marker to where its station is) cross: when two do, the two markers swap
    their spots. Both spots were free, the lines get shorter in sum, so it ends; a swap that would take a
    marker further than SWAP_SHIFT from its station is not made."""
    shown = list(shown)
    real = [to_px(*pt, zoom) for pt in points]
    at = [to_px(*pt, zoom) for pt in shown]

    def line(i: int):
        return (at[i][0], at[i][1] - DISC_UP), real[i]

    def fits(i: int, spot: tuple[float, float], other: int) -> bool:
        """Marker i at `spot` covers nobody (other than `other`, which leaves that spot)."""
        if not sizes:
            return True
        w, h = sizes[i]
        for k, (kx, ky) in enumerate(at):
            if k in (i, other):
                continue
            kw, kh = sizes[k]
            if abs(kx - spot[0]) < (kw + w) / 2 + GAP and abs(ky - spot[1]) < (kh + h) / 2 + GAP:
                return False
        for k, (rx, ry) in enumerate(real):  # nor on anybody's dot
            if k != i and abs(rx - spot[0]) < w / 2 + DOT and abs(ry - spot[1]) < h / 2 + DOT:
                return False
        return True

    def apart(i: int, j: int) -> bool:
        """The two lines' boxes do not even touch: they cannot cross (most pairs; a quick no)."""
        (ax, ay), (bx, by) = line(i)
        (cx, cy), (dx, dy) = line(j)
        return (max(ax, bx) < min(cx, dx) or max(cx, dx) < min(ax, bx)
                or max(ay, by) < min(cy, dy) or max(cy, dy) < min(ay, by))

    moved = [i for i in range(len(points)) if i != fixed and shown[i] != points[i]]
    for _ in range(60):  # passes over all pairs; a swap shortens the lines, so it settles
        swapped = False
        for n, i in enumerate(moved):
            for j in moved[n + 1:]:
                if apart(i, j) or not _crosses(*line(i), *line(j)):
                    continue
                if math.dist(at[j], real[i]) > swap_shift or math.dist(at[i], real[j]) > swap_shift:
                    continue
                if not (fits(i, at[j], j) and fits(j, at[i], i)):
                    continue  # a wide tag in a narrow one's spot would cover a neighbour
                at[i], at[j] = at[j], at[i]
                shown[i], shown[j] = shown[j], shown[i]
                swapped = True
        if not swapped:
            break
    return shown
