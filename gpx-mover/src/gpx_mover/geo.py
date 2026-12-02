"""GPX files as routes to follow: each track or route in a file is a line with a length, and the waypoints near it
are places along it (how far from the start, maybe more than once on an out-and-back course).

Only the standard library: this runs everywhere the app runs (computers, phones, the web).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET  # noqa: N817 - no DTDs or external entities are read by ElementTree

EARTH_M = 6371008.8
WAYPOINT_NEAR_M = 250.0  # a waypoint this close to the line is on the route
MAX_GPX_BYTES = 50 * 1024 * 1024


class GpxError(ValueError):
    """Not a GPX file, or no track or route in it."""


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_M * math.asin(min(1.0, math.sqrt(a)))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


@dataclass
class Waypoint:
    name: str
    lat: float
    lon: float
    at_m: list[float] = field(default_factory=list)  # where along the route it is passed (sorted)
    number: int = 0  # 1, 2, 3... in the order the route first passes them

    @property
    def label(self) -> str:
        return f"{self.number}. {self.name}" if self.number else self.name

    def nearest_ahead(self, now_m: float, slack_m: float = 50.0) -> float:
        """The pass to jump to from `now_m`: the first one not (much) behind, else the last one."""
        for d in self.at_m:
            if d >= now_m - slack_m:
                return d
        return self.at_m[-1]


@dataclass
class Route:
    """One track (its segments joined) or one route of a GPX file."""

    key: str  # unique in the program: "<file>#<n>"
    name: str
    file: str
    points: list[tuple[float, float]]
    waypoints: list[Waypoint] = field(default_factory=list)
    cum: list[float] = field(default_factory=list)  # distance from the start to each point

    def __post_init__(self) -> None:
        if not self.cum:
            self.cum = [0.0]
            for a, b in zip(self.points, self.points[1:]):
                self.cum.append(self.cum[-1] + distance_m(*a, *b))

    @property
    def length_m(self) -> float:
        return self.cum[-1]

    def _segment(self, d: float) -> int:
        """The index i of the segment points[i]→points[i+1] holding distance d."""
        lo, hi = 0, len(self.cum) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if self.cum[mid] <= d:
                lo = mid
            else:
                hi = mid
        return lo

    def point_at(self, d: float) -> tuple[float, float, float]:
        """(lat, lon, course in degrees) at distance d from the start (clamped to the route)."""
        if len(self.points) == 1:
            return (*self.points[0], 0.0)
        d = min(max(d, 0.0), self.length_m)
        i = self._segment(d)
        (la1, lo1), (la2, lo2) = self.points[i], self.points[i + 1]
        seg = self.cum[i + 1] - self.cum[i]
        f = 0.0 if seg <= 0 else (d - self.cum[i]) / seg
        return la1 + (la2 - la1) * f, lo1 + (lo2 - lo1) * f, bearing_deg(la1, lo1, la2, lo2)

    def line_until(self, d: float) -> list[tuple[float, float]]:
        """The route from its start to distance d (the way already gone)."""
        if d <= 0 or len(self.points) < 2:
            return []
        i = self._segment(min(d, self.length_m))
        lat, lon, _ = self.point_at(d)
        return self.points[: i + 1] + [(lat, lon)]

    def passes(self, lat: float, lon: float, near_m: float = WAYPOINT_NEAR_M) -> list[float]:
        """Where along the route it comes within `near_m` of (lat, lon): one distance for each time it passes."""
        if len(self.points) == 1:
            return [0.0] if distance_m(*self.points[0], lat, lon) <= near_m else []
        kx = math.cos(math.radians(lat)) * EARTH_M * math.pi / 180  # metres per degree of longitude here
        ky = EARTH_M * math.pi / 180
        hits: list[tuple[int, float, float]] = []  # (segment, along, off) of each close segment
        for i, ((la1, lo1), (la2, lo2)) in enumerate(zip(self.points, self.points[1:])):
            ax, ay = (lo1 - lon) * kx, (la1 - lat) * ky
            bx, by = (lo2 - lon) * kx, (la2 - lat) * ky
            dx, dy = bx - ax, by - ay
            seg2 = dx * dx + dy * dy
            f = 0.0 if seg2 == 0 else min(1.0, max(0.0, -(ax * dx + ay * dy) / seg2))
            off = math.hypot(ax + dx * f, ay + dy * f)
            if off <= near_m:
                hits.append((i, self.cum[i] + (self.cum[i + 1] - self.cum[i]) * f, off))
        # close segments one after another are one pass (its closest point counts); the route going away and
        # coming back (an out-and-back course, a lap) is another
        out: list[float] = []
        best: tuple[float, float] | None = None
        prev: tuple[int, float] | None = None
        for i, along, off in hits:
            if best is not None and prev is not None and i != prev[0] + 1 and along - prev[1] > 2 * near_m:
                out.append(best[0])
                best = None
            if best is None or off < best[1]:
                best = (along, off)
            prev = (i, along)
        if best is not None:
            out.append(best[0])
        return out


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _children(el: ET.Element, name: str) -> list[ET.Element]:
    return [c for c in el if _local(c.tag) == name]


def _text(el: ET.Element, name: str) -> str:
    for c in el:
        if _local(c.tag) == name and c.text:
            return c.text.strip()
    return ""


def _pt(el: ET.Element) -> tuple[float, float] | None:
    try:
        lat, lon = float(el.get("lat", "")), float(el.get("lon", ""))
    except ValueError:
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return lat, lon


def parse_gpx(data: bytes, file: str = "route.gpx") -> list[Route]:
    """Every track and route in a GPX file, each with the waypoints along it."""
    if len(data) > MAX_GPX_BYTES:
        raise GpxError("The file is too big")
    if b"<!DOCTYPE" in data[:2048] or b"<!ENTITY" in data[:4096]:
        raise GpxError("Not a GPX file (it has a DTD)")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as err:
        raise GpxError(f"Not a GPX file: {err}") from None
    if _local(root.tag) != "gpx":
        raise GpxError("Not a GPX file")
    stem = file.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    loose: list[Waypoint] = []
    for w in _children(root, "wpt"):
        p = _pt(w)
        if p:
            loose.append(Waypoint(_text(w, "name") or _text(w, "desc") or f"WP{len(loose) + 1}", *p))
    routes: list[Route] = []
    n = 0
    for trk in _children(root, "trk"):
        pts = [p for seg in _children(trk, "trkseg") for p in map(_pt, _children(seg, "trkpt")) if p]
        if pts:
            n += 1
            routes.append(Route(f"{stem}#{n}", _text(trk, "name") or f"Track {n}", stem, pts))
    for rte in _children(root, "rte"):
        rtepts = _children(rte, "rtept")
        pts = [p for p in map(_pt, rtepts) if p]
        if not pts:
            continue
        n += 1
        route = Route(f"{stem}#{n}", _text(rte, "name") or f"Route {n}", stem, pts)
        for el in rtepts:  # named route points are waypoints of their own route
            p, name = _pt(el), _text(el, "name")
            if p and name:
                route.waypoints.append(Waypoint(name, *p))
        routes.append(route)
    if not routes:
        raise GpxError("No track or route in the file")
    for route in routes:
        own = list(route.waypoints)
        route.waypoints = []
        seen: set[tuple[str, float, float]] = set()
        for w in own + loose:
            key = (w.name, round(w.lat, 6), round(w.lon, 6))
            if key in seen:
                continue
            at = route.passes(w.lat, w.lon)
            if at:
                seen.add(key)
                route.waypoints.append(Waypoint(w.name, w.lat, w.lon, at))
        route.waypoints.sort(key=lambda w: w.at_m[0])
        for n, w in enumerate(route.waypoints, 1):
            w.number = n
    return routes


def fit_zoom(points: list[tuple[float, float]], width_px: float = 800, height_px: float = 600) -> tuple[float, float, float]:
    """(lat, lon, zoom) that shows all the points in a map of that size."""
    lats = [p[0] for p in points]
    lons = [p[1] for p in points]
    n, s, e, w = max(lats), min(lats), max(lons), min(lons)
    lat, lon = (n + s) / 2, (e + w) / 2

    def merc(la: float) -> float:
        la = max(-85.0, min(85.0, la))
        return math.log(math.tan(math.pi / 4 + math.radians(la) / 2))

    zooms = [18.0]
    if e > w:
        zooms.append(math.log2(width_px * 360 / (256 * (e - w))))
    if n > s:
        zooms.append(math.log2(height_px * 2 * math.pi / (256 * (merc(n) - merc(s)))))
    return lat, lon, max(1.0, min(zooms) - 0.3)
