"""Are there newer NWS county and zone shapefiles than the ones nws_areas.json.gz was built from?

    python3 tools/check_nws_areas.py [--download <folder>]

Reads the newest County/c_<date>.zip and WSOM/z_<date>.zip from the NWS pages (tools/build_nws_areas.py says
where they come from) and compares them with the "source" of src/aprs_kiss_core/nws_areas.json.gz.
Prints  ours=…  latest=…  newer=true|false  (lines for $GITHUB_OUTPUT; .github/workflows/nws-areas.yml).
With --download and newer ones: fetches both zips and unpacks them into <folder>, ready for
    python3 tools/build_nws_areas.py <folder>
"""

from __future__ import annotations

import datetime
import gzip
import io
import json
import pathlib
import re
import sys
import urllib.request
import zipfile

BASE = "https://www.weather.gov"
PAGES = {"c": "/gis/Counties", "z": "/gis/PublicZones"}
BUNDLED = pathlib.Path(__file__).resolve().parent.parent / "src" / "aprs_kiss_core" / "nws_areas.json.gz"
# The NWS names its files by date: c_16ap26 = 16 April 2026.
MONTHS = {"ja": 1, "fe": 2, "mr": 3, "ap": 4, "my": 5, "jn": 6, "jl": 7, "au": 8, "se": 9, "oc": 10,
          "nv": 11, "de": 12}
AGENT = "aprs-kiss-app nws-areas check (https://github.com/michalsiman/aprs-kiss-app)"


def date_of(name: str) -> datetime.date:
    """c_16ap26 → 2026-04-16; ValueError for a name not in that form."""
    m = re.fullmatch(r"[a-z]_(\d\d)([a-z]{2})(\d\d)", name)
    if not m or m[2] not in MONTHS:
        raise ValueError(f"not a dated NWS shapefile name: {name}")
    return datetime.date(2000 + int(m[3]), MONTHS[m[2]], int(m[1]))


def get(path: str) -> bytes:
    req = urllib.request.Request(BASE + path, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read()


def newest(kind: str, page: str) -> tuple[str, str]:
    """The newest (name, link) of one kind on its page, e.g. ("c_16ap26", "/source/gis/…/c_16ap26.zip")."""
    links = set(re.findall(rf'href="(/source/gis/Shapefiles/[^"]*/({kind}_\w+)\.zip)"', page))
    if not links:
        raise SystemExit(f"no {kind}_<date>.zip link on {BASE}{PAGES[kind]} – has the page changed?")
    link, name = max(links, key=lambda x: date_of(x[1]))
    return name, link


def ours() -> str:
    return json.loads(gzip.decompress(BUNDLED.read_bytes()))["source"]


def main(args: list[str]) -> None:
    found = {kind: newest(kind, get(path).decode("utf-8", "replace")) for kind, path in PAGES.items()}
    have = ours()
    latest = " ".join(found[kind][0] for kind in PAGES)
    had = dict((n[0], n) for n in have.split())
    newer = any(kind not in had or date_of(name) > date_of(had[kind]) for kind, (name, _) in found.items())
    print(f"ours={have}\nlatest={latest}\nnewer={'true' if newer else 'false'}")
    if newer and args[:1] == ["--download"] and len(args) > 1:
        folder = pathlib.Path(args[1])
        folder.mkdir(parents=True, exist_ok=True)
        for name, link in found.values():
            with zipfile.ZipFile(io.BytesIO(get(link))) as z:
                for member in z.namelist():  # flat: only the files, never a path out of the folder
                    if not member.endswith("/"):
                        (folder / pathlib.PurePosixPath(member).name).write_bytes(z.read(member))
            print(f"downloaded {name}", file=sys.stderr)


if __name__ == "__main__":
    main(sys.argv[1:])
