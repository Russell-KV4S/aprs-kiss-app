"""Our own APRS objects (APRS 1.01, chapter 11): a place sent under its own name – a repeater, an event,
a meeting point – that others see on their maps as "object of OUR-CALL".

  ;NAME_____*DDHHMMzDDMM.mmN/DDDMM.mmEsComment       a live object (the name padded to 9 characters)
  ;NAME_____*…                                       '_' instead of '*': killed, it goes off the maps

Nobody confirms an object, so it is repeated: soon after it is made or changed, then at a steady rate. A killed
one is sent a few times more so that the stations which missed the first copy drop it too. A switched-off one
goes out as killed the same way, but stays in our list with all it says, to be switched on again.
"""

from __future__ import annotations

import re
import time
import unicodedata
from typing import Any

from . import aprs

NAME_MAX = 9
COMMENT_MAX = aprs.MAX_COMMENT  # the frequency, tone and offset count in it
MINUTES = (5, 10, 15, 30, 60, 120)  # how often ours go out (picked when making one)
MIN_RADIO_MINUTES = 10  # more often only over the internet: on the radio channel everybody shares it
DEFAULT_MINUTES = 30
FIRST_GAPS = (60, 300)  # the copies right after a change, for those who missed the first one (seconds)
KILL_GAPS = (60, 300)  # a killed object: sent again after these gaps, then forgotten
MAX_OBJECTS = 20
_TYPOGRAPHY = str.maketrans({"–": "-", "—": "-", "„": '"', "“": '"', "”": '"', "‚": "'", "‘": "'", "’": "'",
                             "…": "...", "°": " ", "\u00a0": " "})
_NAME_OK = re.compile(r"[\x20-\x7e]+")


def plain(text: str) -> str:
    """Without accents ('Plzeň' → 'Plzen'): an object goes out in ASCII, and others' radios and maps show that."""
    text = unicodedata.normalize("NFKD", (text or "").translate(_TYPOGRAPHY))
    return "".join(c for c in text if not unicodedata.combining(c) and " " <= c <= "~")


def clean_name(name: str) -> str:
    """The name as sent: printable ASCII (accents dropped), no '|' or '~', at most 9 characters (no spaces at its
    ends)."""
    name = plain(name).strip()
    if not name:
        raise ValueError("The object has no name")
    if len(name) > NAME_MAX:
        raise ValueError(f"The name is at most {NAME_MAX} characters")
    if not _NAME_OK.fullmatch(name) or any(c in name for c in "|~"):
        raise ValueError("The name may only have letters without accents, digits and simple characters")
    return name


def frequency_text(mhz: float | None, tone: float | None = None, offset_khz: float | None = None) -> str:
    """APRS frequency spec, the way maps and radios read it: '145.600MHz T088 -060' (the tone in Hz, the
    offset in tens of kHz with its sign). '' without a frequency."""
    if not mhz:
        return ""
    if not 0.1 <= mhz < 10000:
        raise ValueError("Frequency out of range")
    out = f"{mhz:07.3f}MHz"
    if tone:
        if not 60 <= tone <= 260:
            raise ValueError("Tone out of range")
        out += f" T{round(tone):03d}"
    elif offset_khz:
        out += " Toff"
    if offset_khz:
        tens = round(abs(offset_khz) / 10)
        if tens > 999:
            raise ValueError("Offset out of range")
        out += f" {'+' if offset_khz > 0 else '-'}{tens:03d}"
    return out


def comment_text(entry: dict[str, Any]) -> str:
    """What follows the symbol: the frequency spec (if any), then the comment, at most 43 characters."""
    freq = frequency_text(entry.get("mhz"), entry.get("tone"), entry.get("offset_khz"))
    text = aprs.clean_text(plain(entry.get("comment") or ""), COMMENT_MAX)
    return aprs.clean_text(f"{freq} {text}" if freq and text else freq or text, COMMENT_MAX)


def info(name: str, lat: float, lon: float, symbol: str = "/r", comment: str = "", alive: bool = True,
         now: float | None = None) -> str:
    """The information field of an object report, timestamped in UTC (day, hour, minute)."""
    pos = aprs.position(lat, lon, symbol, "", messaging=False)[1:]  # 'DDMM.mmN/DDDMM.mmEs'
    stamp = time.strftime("%d%H%Mz", time.gmtime(time.time() if now is None else now))
    return f";{clean_name(name).ljust(NAME_MAX)}{'*' if alive else '_'}{stamp}{pos}{aprs.clean_text(plain(comment), COMMENT_MAX)}"


def entry_info(entry: dict[str, Any], now: float | None = None) -> str:
    return info(entry["name"], entry["lat"], entry["lon"], entry["symbol"], comment_text(entry),
                alive=not (entry.get("killed") or entry.get("off")), now=now)


class Objects:
    """Our objects: the live ones going out at their rate, and the killed ones until their last copy."""

    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []

    def load(self, stored: Any) -> None:
        self.items = [dict(e) for e in stored if isinstance(e, dict) and e.get("name")] if isinstance(stored, list) else []

    def state(self) -> list[dict[str, Any]]:
        return [dict(e) for e in self.items]

    def live(self) -> list[dict[str, Any]]:
        return [e for e in self.items if not e.get("killed")]

    def on(self) -> list[dict[str, Any]]:
        """Ours that are switched on (going out)."""
        return [e for e in self.live() if not e.get("off")]

    def get(self, name: str) -> dict[str, Any] | None:
        name = (name or "").strip()
        return next((e for e in self.live() if e["name"] == name), None)

    def put(self, name: str, lat: float, lon: float, symbol: str = "/r", comment: str = "", *,
            mhz: float | None = None, tone: float | None = None, offset_khz: float | None = None,
            via: str = "both", minutes: int = DEFAULT_MINUTES, now: float | None = None,
            replaces: str | None = None) -> dict[str, Any]:
        """A new object, or one of ours changed (the same name, or `replaces` when it was renamed: the old name is
        killed then). Checked here: a wrong value raises ValueError before anything is sent."""
        now = time.time() if now is None else now
        name = clean_name(name)
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("Position out of range")
        if len(symbol or "") != 2:
            raise ValueError("Symbol must be two characters: table and code")
        if minutes not in MINUTES:
            raise ValueError("Interval out of range")
        if minutes < MIN_RADIO_MINUTES and via != "internet":
            raise ValueError(f"More often than every {MIN_RADIO_MINUTES} minutes only over the internet")
        frequency_text(mhz, tone, offset_khz)  # checks them
        old = self.get(name)
        if old is None and len(self.live()) >= MAX_OBJECTS:
            raise ValueError(f"At most {MAX_OBJECTS} objects")
        entry = {"name": name, "lat": round(lat, 6), "lon": round(lon, 6), "symbol": symbol,
                 "comment": aprs.clean_text(plain(comment or ""), COMMENT_MAX), "mhz": mhz or None, "tone": tone or None,
                 "offset_khz": offset_khz or None, "via": via, "minutes": minutes,
                 "created": old["created"] if old else now, "sent": 0, "next": now, "last_sent": None, "step": 0}
        self.items = [e for e in self.items if e["name"] != name]  # a killed one with this name comes back to life
        self.items.append(entry)
        if replaces and replaces.strip() != name:
            self.kill(replaces, now)
        return entry

    def switch(self, name: str, on: bool, now: float | None = None) -> dict[str, Any] | None:
        """Switched on: out again at once (soon after, then at its rate). Off: out as killed a few times, then
        quiet, kept in the list."""
        entry = self.get(name)
        if entry is None or bool(entry.get("off")) == (not on):
            return entry
        entry.update(off=not on, next=time.time() if now is None else now, step=0)
        entry.pop("fails", None)
        return entry

    def kill(self, name: str, now: float | None = None) -> dict[str, Any] | None:
        """Ours goes off the maps: sent as killed now, then a few times more."""
        entry = self.get(name)
        if entry is None:
            return None
        if entry.get("off") and entry.get("next") is None:  # switched off and gone from the maps: just forget it
            self.forget(entry["name"])
            return entry
        entry.update(killed=True, next=time.time() if now is None else now, step=0)
        return entry

    def forget(self, name: str) -> None:
        self.items = [e for e in self.items if e["name"] != name]

    def due(self, now: float) -> list[dict[str, Any]]:
        return [e for e in self.items if e.get("next") is not None and e["next"] <= now]

    def sent(self, entry: dict[str, Any], now: float) -> None:
        """One copy went out: when the next one is due (a killed object's last copy: forgotten)."""
        entry["sent"] += 1
        entry["last_sent"] = now
        step = entry.get("step", 0)
        gaps = KILL_GAPS if entry.get("killed") or entry.get("off") else FIRST_GAPS
        if step < len(gaps):
            entry["next"] = now + gaps[step]
            entry["step"] = step + 1
        elif entry.get("killed"):
            self.forget(entry["name"])
        elif entry.get("off"):
            entry["next"] = None  # off the maps: quiet until switched on
        else:
            entry["next"] = now + entry["minutes"] * 60

    def failed(self, entry: dict[str, Any], now: float) -> None:
        """Not sent (transmitting off, the internet down): tried again in a minute. A killed one is given up
        after half an hour of that (it stays on other maps only until they drop old objects)."""
        entry["next"] = now + 60
        if entry.get("killed") or entry.get("off"):
            entry["fails"] = entry.get("fails", 0) + 1
            if entry["fails"] >= 30:
                if entry.get("killed"):
                    self.forget(entry["name"])
                else:
                    entry["next"] = None

    def resume(self, now: float) -> None:
        """After a start: ours go out again soon (others' maps may have dropped them meanwhile)."""
        for e in self.items:
            if e.get("next") is not None:
                e["next"] = min(e["next"], now + 20)
