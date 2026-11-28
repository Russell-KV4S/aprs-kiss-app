#!/usr/bin/env python3
"""An APRSdos map (*.MAP) of an area, made from the app's bundled offline map – for screenshots and trying the
APRSdos import without an old map at hand.

    python3 tools/aprsdos_sample.py OUT.MAP [south west north east]      (default: around Pilsen)
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from aprs_kiss_app.offline_map import Region, clip, data  # noqa: E402
from aprs_kiss_core.objects import plain  # noqa: E402

PPD = 240  # pixels per degree: 4 per minute


def make(south: float, west: float, north: float, east: float) -> str:
    d = data()
    region = Region(south, north, west, east, step=0.002, zoom_key=10)
    lines = [f"{north},latitude of origin", f"{-west},longitude of origin (west positive)", f"{PPD},pixels per degree",
             f"{(south + north) / 2:.3f},center latitude", f"{-(west + east) / 2:.3f},center longitude",
             "50,map range", "0,(reserved)", "*Made by APRS & Packet from Natural Earth data"]

    def point(lat: float, lon: float) -> str:
        x = round((lon - west) * PPD) or 1  # X = 0 is kept for the separators
        return f"{x},{round((north - lat) * PPD)}"

    for key, colour, name in (("borders", 6, "border"), ("coast", 11, "coast"), ("roads", 12, "main road"),
                              ("motorways", 13, "motorway")):
        for piece in clip(d.get(key, []), region):
            lines += ["0,0", f"{colour},{name}", *[point(lat, lon) for lat, lon in piece]]
    lines += ["0,-1", "0,labels"]
    for name, lat, lon, *rest in d.get("cities", []) + d.get("towns", []):
        if south <= lat <= north and west <= lon <= east:
            big = len(rest) > 1 or (rest and rest[0] > 100000)
            lines.append(f"{plain(name)[:12]},{lat},{-lon},{64 if big else 16}")  # DOS had no Czech letters
    return "\r\n".join(lines) + "\r\n"


if __name__ == "__main__":
    out = Path(sys.argv[1])
    box = [float(v) for v in sys.argv[2:6]] or [49.3, 12.6, 50.1, 14.1]
    out.write_text(make(*box), encoding="cp437", errors="replace")
    print(out, out.stat().st_size, "bytes")
