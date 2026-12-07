"""Build the outlines of the US weather alert areas (counties and forecast zones) from the NWS shapefiles.

    python3 tools/build_nws_areas.py <folder with the .shp/.dbf files> [<out>] [tolerance in degrees]

<out> defaults to src/aprs_kiss_core/nws_areas.json.gz – the copy that comes with the app, and the one it
downloads to refresh its own (aprs_kiss_core/nwsareas.py: URL);
a name ending .gz is gzipped. Rebuild it when the NWS publishes new shapefiles (a few times a year).

The shapefiles (public domain) are from https://www.weather.gov/gis/AWIPSShapefiles :
    County/c_<date>.zip  – U.S. Counties         → areas "ALC043" (state, C, the county part of its FIPS)
    WSOM/z_<date>.zip    – Public Forecast Zones → areas "ALZ019" (state, Z, the zone)
(the newest of each kind in the folder is taken). Marine and fire zones: not yet.

The result, read by aprs_kiss_core/nwsareas.py:
    {"source": "c_16ap26 z_16ap26", "scale": 1000,
     "areas": {"ALC043": ["Cullman", 34.13, -86.87, [ring, …]], …}}
a ring: the outline simplified (Douglas-Peucker), its points as whole numbers of 1/scale of a degree, the
first one as it is and the next ones as the step from the one before: [lat0, lon0, dlat1, dlon1, …].
Holes (a county inside another) are left out: an area is drawn by its outer edges.
"""

from __future__ import annotations

import gzip
import json
import pathlib
import struct
import sys

sys.setrecursionlimit(10000)
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from build_offline_map import simplify  # noqa: E402

OUT = pathlib.Path(__file__).resolve().parents[1] / "src/aprs_kiss_core/nws_areas.json.gz"
SCALE = 1000
TOLERANCE = 0.005  # degrees (≈ 500 m): plenty for an area on a map


# ─── reading shapefiles (only what these need: polygons and text fields) ───

def read_dbf(path: pathlib.Path) -> list[dict[str, str]]:
    data = path.read_bytes()
    count, header, size = struct.unpack("<IHH", data[4:12])
    fields = []
    for i in range(32, header - 1, 32):
        fields.append((data[i:i + 11].split(b"\0")[0].decode("ascii"), data[i + 16]))
    rows = []
    for n in range(count):
        record = data[header + n * size: header + (n + 1) * size]
        pos, row = 1, {}
        for name, length in fields:
            row[name] = record[pos:pos + length].decode("latin-1").strip()
            pos += length
        rows.append(row)
    return rows


def read_shp(path: pathlib.Path) -> list[list[list[tuple[float, float]]]]:
    """Each record's rings as [(lon, lat), …] (a record with no shape: [])."""
    data = path.read_bytes()
    pos, shapes = 100, []
    while pos < len(data):
        _number, length = struct.unpack(">II", data[pos:pos + 8])
        body = data[pos + 8: pos + 8 + length * 2]
        pos += 8 + length * 2
        kind = struct.unpack("<i", body[:4])[0]
        if kind not in (5, 15, 25):  # polygon (Z, M)
            shapes.append([])
            continue
        parts_n, points_n = struct.unpack("<ii", body[36:44])
        parts = list(struct.unpack(f"<{parts_n}i", body[44:44 + 4 * parts_n])) + [points_n]
        start = 44 + 4 * parts_n
        xy = struct.unpack(f"<{2 * points_n}d", body[start:start + 16 * points_n])
        shapes.append([[(xy[2 * i], xy[2 * i + 1]) for i in range(parts[p], parts[p + 1])]
                       for p in range(parts_n)])
    return shapes


def clockwise(ring: list[tuple[float, float]]) -> bool:
    """An outer ring in a shapefile goes clockwise (a hole the other way)."""
    return sum((x2 - x1) * (y2 + y1) for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1])) > 0


# ─── building ────────────────────────────────────────────────────────────

def encode(ring: list[tuple[float, float]], tolerance: float) -> list[int] | None:
    points = simplify([[lat, lon] for lon, lat in ring], tolerance)
    ints: list[tuple[int, int]] = []
    for lat, lon in points:
        p = (round(lat * SCALE), round(lon * SCALE))
        if not ints or p != ints[-1]:
            ints.append(p)
    if len(ints) > 1 and ints[0] == ints[-1]:
        ints.pop()  # closed by the drawing
    if len(ints) < 3:
        return None  # an islet smaller than the tolerance
    out = [*ints[0]]
    for (a, b), (c, d) in zip(ints, ints[1:]):
        out += [c - a, d - b]
    return out


def code_of(kind: str, row: dict[str, str]) -> str | None:
    state = row.get("STATE", "").upper()
    number = row.get("FIPS", "")[-3:] if kind == "C" else row.get("ZONE", "")
    if len(state) != 2 or not number.isdigit():
        return None
    return f"{state}{kind}{int(number):03d}"


def build(folder: pathlib.Path, tolerance: float = TOLERANCE) -> dict:
    areas: dict[str, list] = {}
    outer: dict[str, list] = {}  # each area's outer rings, before simplifying
    sources = []
    for kind, prefix, name_field in (("C", "c_", "COUNTYNAME"), ("Z", "z_", "NAME")):
        files = sorted(folder.glob(f"{prefix}*.shp"))
        if not files:
            raise SystemExit(f"No {prefix}*.shp in {folder}")
        shp = files[-1]
        sources.append(shp.stem)
        for row, rings in zip(read_dbf(shp.with_suffix(".dbf")), read_shp(shp)):
            code = code_of(kind, row)
            if not code:
                continue
            entry = areas.setdefault(code, [row.get(name_field, "") or code,
                                            round(float(row.get("LAT") or 0), 3),
                                            round(float(row.get("LON") or 0), 3), []])
            outer.setdefault(code, []).extend(ring for ring in rings if clockwise(ring))
    for code, rings in outer.items():
        tol = tolerance
        while True:
            areas[code][3] = [enc for enc in (encode(ring, tol) for ring in rings) if enc]
            if areas[code][3] or tol < 1e-5:
                break
            tol /= 4  # a small area (a town that is a county of its own): less simplified
    return {"source": " ".join(sources), "scale": SCALE,
            "areas": {code: entry for code, entry in sorted(areas.items()) if entry[3]}}


def main(folder: str, out: str | None = None, tolerance: str | None = None) -> None:
    result = build(pathlib.Path(folder), float(tolerance) if tolerance else TOLERANCE)
    body = json.dumps(result, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    path = pathlib.Path(out) if out else OUT
    path.parent.mkdir(parents=True, exist_ok=True)
    data = body
    if path.suffix == ".gz":  # the same input, the same file: no time, and the header's OS byte as "unknown"
        data = gzip.compress(body, 9, mtime=0)  # (some Pythons write 255 there, others the system's own)
        data = data[:9] + b"\xff" + data[10:]
    path.write_bytes(data)
    print(f"{len(result['areas'])} areas, {len(body) / 1e6:.1f} MB ({len(data) / 1e6:.2f} MB written) → {path}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    main(*sys.argv[1:4])
