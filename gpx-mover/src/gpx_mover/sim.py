"""Objects moving along routes: where each one is now, from its pace and the time it has been moving.

An object's place along its route is `anchor_m + speed * (moving time since anchor)`. Starting, pausing and jumping to
a waypoint each set a new anchor. A jump also sets a new speed: the distance from where it started to the waypoint,
over the time it has been moving – its real average pace so far.
"""

from __future__ import annotations

from dataclasses import dataclass

from .geo import Route, Waypoint

READY, RUNNING, PAUSED, FINISHED = "ready", "running", "paused", "finished"

# speed units: (label, metres per second for 1 of it); paces (time per distance) are their own kind
SPEED_UNITS = {"km/h": 1000 / 3600, "mph": 1609.344 / 3600, "kn": 1852 / 3600}
PACE_UNITS = {"min/km": 1000.0, "min/mi": 1609.344}  # metres of the distance


@dataclass(frozen=True)
class Preset:
    """A typical object at an event: the lead and the tail (the sweep) of a run or a ride."""

    key: str
    label: str
    name: str  # a suggested object name (1–9 characters)
    symbol: str
    comment: str
    imperial: tuple[float, str]  # its speed in round numbers, in miles…
    metric: tuple[float, str]  # …and in kilometres

    def speed(self, imperial: bool) -> tuple[float, str]:
        return self.imperial if imperial else self.metric


# Club races and organized rides, not elite fields: the lead about where the first finishers run or ride, the
# tail about where a course's cut-off (or the sweep) is.
PRESETS = (
    Preset("lead_run", "Lead runner", "LEADRUN", "/[", "Lead runner", (6.0, "min/mi"), (3.75, "min/km")),
    Preset("tail_run", "Tail runner", "TAILRUN", "/[", "Tail runner / sweep", (15.0, "min/mi"), (9.333, "min/km")),
    Preset("lead_bike", "Lead cyclist", "LEADBIKE", "/b", "Lead cyclist", (18.0, "mph"), (30.0, "km/h")),
    Preset("tail_bike", "Tail cyclist", "TAILBIKE", "/b", "Tail cyclist / sweep", (10.0, "mph"), (16.0, "km/h")),
)
IMPERIAL_UNITS = ("mph", "min/mi")


def to_mps(value: float, unit: str) -> float:
    if unit in SPEED_UNITS:
        return value * SPEED_UNITS[unit]
    if unit in PACE_UNITS:
        if value <= 0:
            raise ValueError("A pace is more than 0")
        return PACE_UNITS[unit] / (value * 60)
    raise ValueError(f"Unknown unit {unit}")


def from_mps(mps: float, unit: str) -> float:
    if unit in SPEED_UNITS:
        return mps / SPEED_UNITS[unit]
    if unit in PACE_UNITS:
        return PACE_UNITS[unit] / mps / 60 if mps > 0 else float("inf")
    raise ValueError(f"Unknown unit {unit}")


def show_speed(mps: float, unit: str) -> str:
    v = from_mps(mps, unit)
    if unit in PACE_UNITS:
        if v == float("inf"):
            return f"–:– {unit}"
        m, s = divmod(round(v * 60), 60)
        return f"{m}:{s:02d} {unit}"
    return f"{v:.1f} {unit}"


def show_duration(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


@dataclass
class Jump:
    """What a jump to a waypoint did (for the user)."""

    waypoint: str
    from_m: float
    to_m: float
    old_mps: float
    new_mps: float
    speed_changed: bool


@dataclass
class Mover:
    name: str  # the APRS object's name, 1–9 characters
    route: Route
    speed_mps: float
    unit: str = "km/h"  # how its speed is shown (and was typed)
    symbol: str = "/["
    comment: str = ""
    via: str = "both"
    speed_in_comment: bool = True
    state: str = READY
    start_m: float = 0.0  # where it starts along the route
    anchor_m: float = 0.0  # where it was at anchor_t
    anchor_t: float = 0.0  # (wall clock) since when it moves at speed_mps from anchor_m
    moved_s: float = 0.0  # moving time before anchor_t, since the start (pauses left out)
    started_at: float | None = None  # wall clock of the start
    last_sent: float = 0.0  # when its position last went to the app (wall clock)
    sent_at_m: float | None = None  # where it was then
    error: str = ""  # the last error from the app, if the last send failed

    # ─── where it is ─────────────────────────────────────────────

    def at_m(self, now: float) -> float:
        if self.state == RUNNING:
            return min(self.route.length_m, self.anchor_m + self.speed_mps * max(0.0, now - self.anchor_t))
        if self.state == FINISHED:
            return self.route.length_m
        return self.anchor_m

    def moving_s(self, now: float) -> float:
        """How long it has been moving since the start (pauses left out)."""
        return self.moved_s + (max(0.0, now - self.anchor_t) if self.state == RUNNING else 0.0)

    def position(self, now: float) -> tuple[float, float, float]:
        return self.route.point_at(self.at_m(now))

    def remaining_s(self, now: float) -> float | None:
        if self.speed_mps <= 0 or self.state == FINISHED:
            return None if self.state != FINISHED else 0.0
        return (self.route.length_m - self.at_m(now)) / self.speed_mps

    def tick(self, now: float) -> bool:
        """At the end of the route: finished. True when that happened now."""
        if self.state == RUNNING and self.anchor_m + self.speed_mps * (now - self.anchor_t) >= self.route.length_m:
            finish_t = self.anchor_t + (self.route.length_m - self.anchor_m) / self.speed_mps if self.speed_mps else now
            self.moved_s += max(0.0, finish_t - self.anchor_t)
            self.anchor_m, self.anchor_t, self.state = self.route.length_m, now, FINISHED
            return True
        return False

    # ─── what the user does ──────────────────────────────────────

    def start(self, now: float) -> None:
        if self.state == RUNNING:
            return
        if self.state in (READY, FINISHED):
            if self.state == FINISHED:
                self.anchor_m = self.start_m = 0.0
            self.start_m = self.anchor_m
            self.moved_s = 0.0
            self.started_at = now
        self.anchor_t = now
        self.state = RUNNING

    def pause(self, now: float) -> None:
        if self.state != RUNNING:
            return
        self.anchor_m = self.at_m(now)
        self.moved_s = self.moving_s(now)
        self.anchor_t = now
        self.state = PAUSED

    def reset(self) -> None:
        """Back to the start of the route, not moving."""
        self.state, self.anchor_m, self.start_m, self.moved_s, self.started_at = READY, 0.0, 0.0, 0.0, None

    def set_speed(self, mps: float, now: float) -> None:
        if mps <= 0:
            raise ValueError("The speed is more than 0")
        if self.state == RUNNING:  # from here on at the new speed
            self.anchor_m = self.at_m(now)
            self.moved_s = self.moving_s(now)
            self.anchor_t = now
        self.speed_mps = mps

    def waypoint_choices(self, now: float, only: int | None = None,
                         slack_s: float = 120.0) -> list[tuple[float, Waypoint, int]]:
        """The waypoints it can be at, as (distance along, waypoint, pass) – in the order it meets them, the next one
        first, then the ones after it, then those behind it. The next one: the first ahead of where it should be
        now, less a little (up to slack_s of travel, at least 50 m: an object a little ahead of the real one has
        not yet really passed the waypoint it just went by). Once started, never one at or before its start.
        `only`: that waypoint's passes (its number)."""
        passes = sorted(((d, w, i) for w in self.route.waypoints for i, d in enumerate(w.at_m)
                         if only in (None, w.number)), key=lambda p: (p[0], p[1].number))
        if not passes:
            return []
        since = self.at_m(now) - max(50.0, slack_s * self.speed_mps)
        if self.state != READY:
            since = max(since, self.start_m + 1)
        first = next((k for k, p in enumerate(passes) if p[0] >= since), len(passes) - 1)
        return passes[first:] + passes[:first]

    def jump(self, to_m: float, now: float, waypoint: str = "", min_moving_s: float = 10.0) -> Jump:
        """To a place along the route (a waypoint it has reached, really), and on from there. Its speed becomes its
        average from the start to there – unless it has not been moving yet (then it only starts from there)."""
        to_m = min(max(to_m, 0.0), self.route.length_m)
        from_m, old = self.at_m(now), self.speed_mps
        moving = self.moving_s(now)
        gone = to_m - self.start_m
        changed = self.state != READY and moving >= min_moving_s and gone > 0
        if changed:
            self.speed_mps = gone / moving
        if self.state == READY:
            self.start_m = to_m  # not started: it will start from there
        self.moved_s = moving
        self.anchor_m, self.anchor_t = to_m, now
        if self.state == FINISHED and to_m < self.route.length_m:
            self.state = RUNNING
        return Jump(waypoint, from_m, to_m, old, self.speed_mps, changed)

    # ─── kept between runs ───────────────────────────────────────

    SAVED = ("name", "speed_mps", "unit", "symbol", "comment", "via", "speed_in_comment", "state", "start_m",
             "anchor_m", "anchor_t", "moved_s", "started_at", "last_sent")

    def to_dict(self) -> dict:
        return {"route": self.route.key, **{k: getattr(self, k) for k in self.SAVED}}

    @classmethod
    def from_dict(cls, d: dict, route: Route) -> Mover:
        m = cls(d["name"], route, float(d["speed_mps"]))
        for k in cls.SAVED[2:]:
            if k in d:
                setattr(m, k, d[k])
        if m.state not in (READY, RUNNING, PAUSED, FINISHED):
            m.state = READY
        return m

    # ─── what goes to the app ────────────────────────────────────

    def aprs_comment(self, max_len: int = 43) -> str:
        extra = f" {show_speed(self.speed_mps, self.unit)}" if self.speed_in_comment and self.state == RUNNING else ""
        text = self.comment[: max(0, max_len - len(extra))].rstrip() + extra
        return text.strip()[:max_len]
