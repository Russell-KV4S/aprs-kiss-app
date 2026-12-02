"""Weather radar over the map: where the latest picture of the rain comes from.

Two free tile services, no key needed:

- the Iowa Environmental Mesonet (IEM) NEXRAD mosaic and single-site RIDGE2 products for the United States:
  - Base Reflectivity (Mosaic) — `n0q`
  - Super-Res Reflectivity (single site) — `n0b`
  - Base Velocity (single site) — `n0u`
  - Storm Relative Velocity (single site) — `n0s`
  - Composite Reflectivity / HSR (Mosaic) — `hsr`
  - Echo Tops (Mosaic) — `eet`
  - 1-Hour Precipitation (Mosaic) — `n1p`
- LibreWXR for the rest of the world: in Europe the EUMETNET OPERA composite (the radars of most European
  countries, Czechia among them), elsewhere other national composites; to zoom 12, free for any use with
  credit (CC BY 4.0, https://github.com/JoshuaKimsey/LibreWXR). Its API is RainViewer's, so the address of a
  picture comes from weather-maps.json the same way.

The map picks the one for where it looks. Each picture has its own tile address, so a new one is
loaded and never mistaken for the one before; the time of the picture goes in the map's credit line.
"""

from __future__ import annotations

import functools
import json
import math
import pathlib
import ssl
import time
import urllib.request
from dataclasses import dataclass
from datetime import datetime

IEM_META = "https://mesonet.agron.iastate.edu/data/gis/images/4326/USCOMP/n0q_0.json"
IEM_EET_META = "https://mesonet.agron.iastate.edu/data/gis/images/4326/USCOMP/eet_0.json"
IEM_TILES = "https://mesonet.agron.iastate.edu/cache/tile.py/1.0.0/nexrad-n0q-900913/{z}/{x}/{y}.png"
IEM_RIDGE_TILES = "https://mesonet.agron.iastate.edu/cache/tile.py/1.0.0/ridge::{site}-{code}-0/{{z}}/{{x}}/{{y}}.png"
LIBREWXR_META = "https://api.librewxr.net/public/weather-maps.json"
# size 256, colour scheme 6 (NEXRAD Level III: the same colours as the US mosaic), smoothed, snow shown
LIBREWXR_TILES = "{host}{path}/256/{{z}}/{{x}}/{{y}}/6/1_1.png"
LIBREWXR_MAX_ZOOM = 12
LIBREWXR_CREDIT = "LibreWXR, EUMETNET OPERA"

# The NEXRAD mosaic's area (west, south, east, north): the lower 48 states. Alaska, Hawaii and
# Puerto Rico are outside it and get LibreWXR (or single-site NEXRAD products when selected).
US_BOUNDS = (-126.0, 23.0, -65.0, 51.0)

REFRESH_SECONDS = 300  # ask for a newer picture this often while the radar is shown
STALE_SECONDS = 1800  # a picture older than this is not shown: it would pass for the weather now
TIMEOUT = 10

DEFAULT_PRODUCT = "n0q"
PRODUCTS: dict[str, dict[str, str | bool]] = {
    "n0q": {
        "name": "Base Reflectivity",
        "short": "NEXRAD",
        "single_site": False,
        "tiles": IEM_TILES,
        "meta": IEM_META,
    },
    "n0b": {
        "name": "Super-Res Reflectivity",
        "short": "N0B",
        "single_site": True,
        "code": "N0B",
    },
    "n0u": {
        "name": "Base Velocity",
        "short": "N0U",
        "single_site": True,
        "code": "N0U",
    },
    "n0s": {
        "name": "Storm Relative Velocity",
        "short": "N0S",
        "single_site": True,
        "code": "N0S",
    },
    "hsr": {
        "name": "Composite Reflectivity (HSR)",
        "short": "HSR",
        "single_site": False,
        "tiles": "https://mesonet.agron.iastate.edu/cache/tile.py/1.0.0/q2-hsr-900913/{z}/{x}/{y}.png",
        "meta": IEM_META,
    },
    "eet": {
        "name": "Echo Tops",
        "short": "EET",
        "single_site": False,
        "tiles": "https://mesonet.agron.iastate.edu/cache/tile.py/1.0.0/nexrad-eet-900913/{z}/{x}/{y}.png",
        "meta": IEM_EET_META,
    },
    "n1p": {
        "name": "1-Hour Precipitation",
        "short": "N1P",
        "single_site": False,
        "tiles": "https://mesonet.agron.iastate.edu/cache/tile.py/1.0.0/q2-n1p-900913/{z}/{x}/{y}.png",
        "meta": IEM_META,
    },
}
PRODUCT_IDS = tuple(PRODUCTS)

_SITES_PATH = pathlib.Path(__file__).with_name("nexrad_sites.json")


@functools.lru_cache(maxsize=1)
def load_nexrad_sites() -> tuple[dict[str, str | float], ...]:
    """Bundled NEXRAD WSR-88D radar site coordinates."""
    try:
        data = json.loads(_SITES_PATH.read_text(encoding="utf-8"))
        return tuple(s for s in data if isinstance(s, dict) and s.get("id"))
    except (OSError, ValueError):
        return ()


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def nearest_site(lat: float, lon: float, max_km: float = 400.0) -> dict[str, str | float] | None:
    """Closest NEXRAD WSR-88D site within `max_km`, or None if outside coverage."""
    best: dict[str, str | float] | None = None
    best_km = max_km
    for site in load_nexrad_sites():
        km = _haversine_km(lat, lon, float(site["lat"]), float(site["lon"]))
        if km <= best_km:
            best_km = km
            best = {**site, "km": round(km, 1)}
    return best


@dataclass(frozen=True)
class Frame:
    """One radar picture: its tile address, when it was taken (Unix time) and who made it."""

    source: str  # "iem" or "librewxr"
    url: str
    time: float
    credit: str
    max_native_zoom: int = 19
    bounds: tuple[float, float, float, float] | None = None  # (west, south, east, north), None = the world
    product: str = DEFAULT_PRODUCT
    site: str = ""

    def stale(self, now: float) -> bool:
        return now - self.time > STALE_SECONDS


def source_for(lat: float, lon: float) -> str:
    """The service for a place: the NEXRAD mosaic inside its area, LibreWXR elsewhere."""
    w, s, e, n = US_BOUNDS
    return "iem" if s <= lat <= n and w <= lon <= e else "librewxr"


def iem_frame(meta: dict, product: str = DEFAULT_PRODUCT, site: str = "") -> Frame:
    """The latest IEM radar frame from metadata: {"meta": {"valid": "2026-12-01T12:10:00Z", ...}}."""
    if product not in PRODUCTS:
        product = DEFAULT_PRODUCT
    valid = datetime.strptime(meta["meta"]["valid"], "%Y-%m-%dT%H:%M:%SZ")
    stamp = (valid - datetime(1970, 1, 1)).total_seconds()
    spec = PRODUCTS[product]
    if spec["single_site"] and site:
        site_id = site.strip().upper()
        tiles = IEM_RIDGE_TILES.format(site=site_id, code=spec["code"])
        credit = f"{site_id} {spec['short']}"
        return Frame("iem", f"{tiles}?v={int(stamp)}", stamp, credit, bounds=None, product=product, site=site_id)
    if spec["single_site"]:
        product = DEFAULT_PRODUCT
        spec = PRODUCTS[product]
    credit = "IEM NEXRAD" if product == DEFAULT_PRODUCT else f"IEM {spec['short']}"
    # the address stays the latest picture; the time in it makes each one a new address for the map's cache
    return Frame("iem", f"{spec['tiles']}?v={int(stamp)}", stamp, credit, bounds=US_BOUNDS, product=product)


def librewxr_frame(meta: dict) -> Frame:
    """The newest past picture from LibreWXR's weather-maps.json (RainViewer's format):
    {"host": …, "radar": {"past": [{"time", "path"}]}}."""
    past = [f for f in (meta.get("radar") or {}).get("past") or [] if f.get("path") and f.get("time")]
    if not meta.get("host") or not past:
        raise ValueError("no radar frames")
    newest = max(past, key=lambda f: f["time"])
    host = str(meta["host"])
    if not host.startswith("https://"):
        raise ValueError("radar host is not https")
    url = LIBREWXR_TILES.format(host=host.rstrip("/"), path=newest["path"])
    return Frame(
        "librewxr", url, float(newest["time"]), LIBREWXR_CREDIT,
        max_native_zoom=LIBREWXR_MAX_ZOOM, product="librewxr",
    )


def _tls() -> ssl.SSLContext:
    """Certificate checking that also works on Android and iOS, where Python finds no system CA list."""
    try:
        import certifi  # noqa: PLC0415

        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def _fetch_json(url: str, user_agent: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": user_agent})
    with urllib.request.urlopen(req, timeout=TIMEOUT, context=_tls()) as resp:  # noqa: S310 - fixed https URL
        return json.loads(resp.read().decode("utf-8"))


def fetch(
    source: str,
    user_agent: str,
    product: str = DEFAULT_PRODUCT,
    lat: float | None = None,
    lon: float | None = None,
) -> Frame:
    """The latest picture of a service (blocking: run it in a thread). Raises OSError or ValueError."""
    if product not in PRODUCTS:
        product = DEFAULT_PRODUCT
    spec = PRODUCTS[product]
    if spec["single_site"] and lat is not None and lon is not None:
        site_info = nearest_site(lat, lon)
        if site_info:
            site_id = str(site_info["id"])
            try:
                meta = _fetch_json(IEM_META, user_agent)
                return iem_frame(meta, product=product, site=site_id)
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                stamp = float(int(time.time() // 300) * 300)
                tiles = IEM_RIDGE_TILES.format(site=site_id, code=spec["code"])
                return Frame(
                    "iem", f"{tiles}?v={int(stamp)}", stamp,
                    f"{site_id} {spec['short']}", bounds=None, product=product, site=site_id,
                )
        product = DEFAULT_PRODUCT
        spec = PRODUCTS[product]

    if source == "librewxr":
        meta = _fetch_json(LIBREWXR_META, user_agent)
        try:
            return librewxr_frame(meta)
        except (KeyError, TypeError, AttributeError) as err:
            raise ValueError(f"unexpected radar data: {err}") from err

    meta_url = str(spec.get("meta") or IEM_META)
    meta = _fetch_json(meta_url, user_agent)
    try:
        return iem_frame(meta, product=product)
    except (KeyError, TypeError, AttributeError) as err:
        raise ValueError(f"unexpected radar data: {err}") from err
