"""Local loopback HTTP bridge for Android Auto and native messaging notifications.

Runs inside the Python app on 127.0.0.1 with an ephemeral port and per-run bearer token.
Only the native Android Car App Service and notification reply receiver talk to it.
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import json
import logging
import math
import os
import secrets
import time
import urllib.parse
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import aprs, radar, units
from .ax25 import Address
from .config import VERSION
from .station import TransmitRefused

if TYPE_CHECKING:
    from .engine import Engine

_LOGGER = logging.getLogger(__name__)

PREFIX = "/car/v1"
MAX_BODY = 64 * 1024
TIMEOUT = 15.0
BRIDGE_FILE = "car_bridge.json"
CAR_CLASS = "io.github.michalsiman.aprs_kiss_app.car.CarBridge"


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def _bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def _cardinal(deg: float) -> str:
    dirs = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
    return dirs[int((deg + 22.5) // 45) % 8]


def _dist_and_bearing(here: tuple[float, float] | None, lat: Any, lon: Any) -> tuple[float | None, str | None]:
    if not here or lat is None or lon is None:
        return None, None
    try:
        la, lo = float(lat), float(lon)
    except (TypeError, ValueError):
        return None, None
    return round(_haversine_km(here[0], here[1], la, lo), 2), _cardinal(_bearing_deg(here[0], here[1], la, lo))


_bridge_cls = None
_bridge_cls_checked = False


def _car_class_name() -> str:
    try:
        import jnius  # noqa: PLC0415

        host = os.getenv("MAIN_ACTIVITY_HOST_CLASS_NAME")
        if host:
            pkg = jnius.autoclass(host).mActivity.getPackageName()
            if pkg:
                return f"{pkg}.car.CarBridge"
    except Exception:  # noqa: BLE001
        pass
    return CAR_CLASS


def _android_bridge_class():
    """Return the cached pyjnius CarBridge class, or None outside Android."""
    global _bridge_cls, _bridge_cls_checked
    if _bridge_cls_checked:
        return _bridge_cls
    _bridge_cls_checked = True
    try:
        import jnius  # noqa: PLC0415

        _bridge_cls = jnius.autoclass(_car_class_name())
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("Android CarBridge class unavailable: %s", err)
        _bridge_cls = None
    return _bridge_cls


def has_android_listeners() -> bool:
    """True when at least one Android Auto screen is currently attached."""
    cls = _android_bridge_class()
    if cls is None:
        return False
    try:
        return bool(cls.hasListeners())
    except Exception:  # noqa: BLE001
        return False


def configure_android_bridge(port: int, token: str) -> None:
    """Pass loopback port and token to the Kotlin CarBridge singleton (no-op outside Android)."""
    cls = _android_bridge_class()
    if cls is None:
        return
    try:
        cls.configure(int(port), str(token))
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("Android CarBridge.configure skipped: %s", err)


def notify_android_bridge(reason: str = "update") -> None:
    """Wake any attached Android Auto screens to re-fetch state (no-op outside Android)."""
    cls = _android_bridge_class()
    if cls is None:
        return
    try:
        if not cls.hasListeners():
            return
        cls.notifyChanged(str(reason))
    except Exception:  # noqa: BLE001
        pass


class _BridgeError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


class CarBridgeServer:
    """Loopback JSON API for Android Auto and notification actions."""

    def __init__(
        self,
        engine: Engine,
        folder: Path,
        *,
        get_unread: Callable[[], dict[str, int]] | None = None,
        mark_read: Callable[[str], None] | None = None,
        on_config_changed: Callable[[], None] | None = None,
        send_via: Callable[[], str] | None = None,
    ) -> None:
        self.engine = engine
        self.folder = Path(folder)
        self._get_unread = get_unread or (lambda: {})
        self._mark_read = mark_read
        self._on_config_changed = on_config_changed
        self._send_via = send_via
        self.token = secrets.token_urlsafe(24)
        self.port = 0
        self.server: asyncio.base_events.Server | None = None
        self._radar_cache: tuple[str, str, float, radar.Frame | None] | None = None
        self._radar_lock = asyncio.Lock()

    async def start(self) -> int:
        if self.server is not None:
            return self.port
        self.server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        sock = self.server.sockets[0]
        self.port = int(sock.getsockname()[1])
        self._write_credentials()
        configure_android_bridge(self.port, self.token)
        _LOGGER.info("Android Auto bridge listening on 127.0.0.1:%d", self.port)
        return self.port

    async def stop(self) -> None:
        srv, self.server = self.server, None
        self.port = 0
        if srv is not None:
            srv.close()
            with contextlib.suppress(Exception):
                await srv.wait_closed()
        with contextlib.suppress(OSError):
            (self.folder / BRIDGE_FILE).unlink()

    def invalidate_radar(self) -> None:
        self._radar_cache = None

    def _write_credentials(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / BRIDGE_FILE
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"port": self.port, "token": self.token}), encoding="utf-8")
        if os.name == "posix":
            with contextlib.suppress(OSError):
                os.chmod(tmp, 0o600)
        tmp.replace(path)

    def _default_via(self) -> str:
        if self._send_via:
            return self._send_via()
        conf = self.engine.config
        if conf.message_via in ("radio", "internet", "both"):
            return conf.message_via
        return "both" if conf.beacon_is else "radio"

    def _settings_payload(self) -> dict[str, Any]:
        conf = self.engine.config
        return {
            "view_radius_mi": int(conf.car_view_radius_mi),
            "radar_enabled": bool(conf.car_radar),
            "radar_product": conf.car_radar_product,
            "stations_sort": conf.car_stations_sort,
            "quick_messages": conf.car_quick_list(),
        }

    async def _get_radar_frame(self) -> dict[str, Any] | None:
        conf = self.engine.config
        if not conf.car_radar:
            return None
        pos = self.engine.my_position()
        lat, lon = pos if pos else (0.0, 0.0)
        source = radar.source_for(lat, lon) if pos else "iem"
        product = conf.car_radar_product if conf.car_radar_product in radar.PRODUCT_IDS else radar.DEFAULT_PRODUCT
        now_mono = time.monotonic()
        cached = self._radar_cache
        if cached and cached[0] == source and cached[1] == product and now_mono - cached[2] < radar.REFRESH_SECONDS:
            frame = cached[3]
        else:
            async with self._radar_lock:
                now_mono = time.monotonic()
                cached = self._radar_cache
                if cached and cached[0] == source and cached[1] == product and now_mono - cached[2] < radar.REFRESH_SECONDS:
                    frame = cached[3]
                else:
                    try:
                        frame = await asyncio.to_thread(
                            radar.fetch, source, f"aprs-kiss/{VERSION}", product,
                            lat if pos else None, lon if pos else None,
                        )
                        if frame.stale(time.time()):
                            frame = None
                    except (OSError, ValueError) as err:
                        _LOGGER.debug("Car radar fetch failed: %s", err)
                        frame = None
                    self._radar_cache = (source, product, time.monotonic(), frame)
        if not frame:
            return None
        return {
            "source": frame.source,
            "url": frame.url,
            "time": frame.time,
            "credit": frame.credit,
            "max_native_zoom": frame.max_native_zoom,
            "bounds": list(frame.bounds) if frame.bounds else None,
            "product": frame.product,
            "site": frame.site,
        }

    def _conversations_payload(self, here: tuple[float, float] | None, unread: dict[str, int]) -> list[dict[str, Any]]:
        groups: dict[str, list[dict[str, Any]]] = {}
        for m in self.engine.messages:
            party = (m["from"] if m["direction"] == "in" else m["to"]).upper()
            groups.setdefault(party, []).append(m)
        ordered = sorted(groups.items(), key=lambda kv: -kv[1][-1].get("time", 0))
        out = []
        heard = self.engine.station.heard
        for call, msgs in ordered:
            last = msgs[-1]
            entry = heard.get(call) or {}
            km, brg = _dist_and_bearing(here, entry.get("latitude"), entry.get("longitude"))
            out.append({
                "call": call,
                "last_text": str(last.get("text") or ""),
                "last_time": float(last.get("time") or 0),
                "direction": str(last.get("direction") or "in"),
                "unread": int(unread.get(call, 0)),
                "distance_km": km,
                "bearing": brg,
            })
        return out

    async def _state(self) -> dict[str, Any]:
        conf = self.engine.config
        here = self.engine.my_position()
        fix = self.engine.gps_fix()
        pos = None
        if here:
            pos = {
                "lat": here[0],
                "lon": here[1],
                "course": fix.course if fix else None,
                "speed_kmh": fix.speed_kmh if fix else None,
            }
        unread = self._get_unread()
        st = self.engine.status()
        radar_frame = await self._get_radar_frame()
        return {
            "callsign": str(self.engine.me),
            "tx_enabled": bool(st.get("tx_enabled")),
            "connected": bool(st.get("connected")),
            "position": pos,
            "units_miles": bool(units.current.miles),
            "settings": self._settings_payload(),
            "radar_products": [
                {"id": pid, "name": str(spec["name"]), "short": str(spec["short"]), "single_site": bool(spec["single_site"])}
                for pid, spec in radar.PRODUCTS.items()
            ],
            "radar_frame": radar_frame,
            "unread_total": sum(unread.values()),
            "conversations": self._conversations_payload(here, unread),
        }

    def _stations(self, sort: str, limit: int) -> dict[str, Any]:
        conf = self.engine.config
        here = self.engine.my_position()
        now = time.time()
        max_age = int(conf.map_max_age_min or 0) * 60
        unread = self._get_unread()
        rows: list[dict[str, Any]] = []
        for entry in self.engine.station.heard.values():
            if not conf.show_internet and not entry.get("last_rf"):
                continue
            last_heard = float((entry.get("last_rf") or 0) if not conf.show_internet else (entry.get("last_heard") or 0))
            if max_age and now - last_heard > max_age:
                continue
            lat = entry.get("latitude")
            lon = entry.get("longitude")
            km, brg = _dist_and_bearing(here, lat, lon)
            call = str(entry["call"]).upper()
            wx = entry.get("weather") or {}
            rows.append({
                "call": call,
                "lat": float(lat) if lat is not None else None,
                "lon": float(lon) if lon is not None else None,
                "last_heard": last_heard,
                "age_sec": max(0, int(now - last_heard)),
                "distance_km": km,
                "bearing": brg,
                "via": "rf" if entry.get("last_rf") else "is",
                "symbol_table": entry.get("symbol_table") or "/",
                "symbol": entry.get("symbol") or "-",
                "comment": str(entry.get("comment") or entry.get("status") or ""),
                "speed_kmh": entry.get("speed_kmh"),
                "course": entry.get("course"),
                "temp_c": wx.get("temperature_c"),
                "unread": int(unread.get(call, 0)),
            })
        if sort == "distance":
            rows.sort(key=lambda r: (r["distance_km"] if r["distance_km"] is not None else float("inf"), -r["last_heard"]))
        else:
            rows.sort(key=lambda r: -r["last_heard"])
        return {"sort": sort, "total": len(rows), "stations": rows[:max(1, min(limit, 300))]}

    def _messages_for(self, call: str) -> dict[str, Any]:
        target = call.strip().upper()
        if not target:
            raise _BridgeError(400, "Callsign required")
        here = self.engine.my_position()
        entry = self.engine.station.heard.get(target) or {}
        lat = entry.get("latitude")
        lon = entry.get("longitude")
        km, brg = _dist_and_bearing(here, lat, lon)
        items = []
        for m in self.engine.messages:
            party = (m["from"] if m["direction"] == "in" else m["to"]).upper()
            if party != target:
                continue
            state = self.engine.message_state(m.get("msg_no")) if m["direction"] == "out" else None
            items.append({
                "direction": str(m.get("direction") or "in"),
                "from": str(m.get("from") or ""),
                "to": str(m.get("to") or ""),
                "text": str(m.get("text") or ""),
                "time": float(m.get("time") or 0),
                "state": state,
                "via": m.get("via"),
            })
        return {
            "call": target,
            "lat": float(lat) if lat is not None else None,
            "lon": float(lon) if lon is not None else None,
            "distance_km": km,
            "bearing": brg,
            "quick_messages": self.engine.config.car_quick_list(target),
            "messages": items[-30:],
        }

    async def _send_message(self, body: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(body, dict):
            raise _BridgeError(400, "JSON object expected")
        to_raw = str(body.get("to") or "").strip().upper()
        text = str(body.get("text") or "").strip()
        if not to_raw or not text:
            raise _BridgeError(400, "to and text are required")
        try:
            to = str(Address.parse(to_raw))
        except ValueError as err:
            raise _BridgeError(400, f"Invalid callsign: {err}") from None
        via = self._default_via()
        parts = aprs.message_parts(text)
        if not parts:
            raise _BridgeError(400, "text is empty")
        try:
            for part in parts:
                await self.engine.send_aprs_message(to, part, via=via)
        except TransmitRefused as err:
            raise _BridgeError(409, str(err)) from None
        except ConnectionError as err:
            raise _BridgeError(503, str(err)) from None
        if self._mark_read:
            self._mark_read(to)
        notify_android_bridge("message_sent")
        return {"ok": True, "to": to, "parts": len(parts)}

    def _mark_read_req(self, body: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(body, dict):
            raise _BridgeError(400, "JSON object expected")
        call = str(body.get("call") or "").strip().upper()
        if not call:
            raise _BridgeError(400, "call is required")
        if self._mark_read:
            self._mark_read(call)
        notify_android_bridge("mark_read")
        return {"ok": True, "call": call}

    def _patch_settings(self, body: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(body, dict):
            raise _BridgeError(400, "JSON object expected")
        conf = self.engine.config
        radar_changed = False
        if "view_radius_mi" in body:
            try:
                val = int(body["view_radius_mi"])
            except (TypeError, ValueError):
                raise _BridgeError(400, "view_radius_mi must be an integer") from None
            conf.car_view_radius_mi = min(200, max(1, val))
        if "radar_enabled" in body:
            if not isinstance(body["radar_enabled"], bool):
                raise _BridgeError(400, "radar_enabled must be boolean")
            conf.car_radar = body["radar_enabled"]
            radar_changed = True
        if "radar_product" in body:
            prod = str(body["radar_product"] or "").strip().lower()
            if prod not in radar.PRODUCT_IDS:
                raise _BridgeError(400, f"Unknown radar_product: {prod}")
            conf.car_radar_product = prod
            radar_changed = True
        if "stations_sort" in body:
            sort = str(body["stations_sort"] or "").strip().lower()
            if sort not in ("time", "distance"):
                raise _BridgeError(400, "stations_sort must be 'time' or 'distance'")
            conf.car_stations_sort = sort
        if radar_changed:
            self._radar_cache = None
        if self._on_config_changed:
            self._on_config_changed()
        notify_android_bridge("settings")
        return self._settings_payload()

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            raw = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=TIMEOUT)
        except (asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, OSError):
            writer.close()
            return
        try:
            lines = raw.decode("latin-1").split("\r\n")
            method, target, *_ = lines[0].split(" ", 2)
            headers: dict[str, str] = {}
            for line in lines[1:]:
                if ":" in line:
                    k, v = line.split(":", 1)
                    headers[k.strip().lower()] = v.strip()
            auth = headers.get("authorization", "")
            expected = f"Bearer {self.token}"
            if not hmac.compare_digest(auth, expected):
                await self._write_json(writer, 401, {"error": "Unauthorized"})
                return
            length = 0
            if "content-length" in headers:
                try:
                    length = int(headers["content-length"])
                except ValueError:
                    await self._write_json(writer, 400, {"error": "Invalid Content-Length"})
                    return
                if length < 0:
                    await self._write_json(writer, 400, {"error": "Invalid Content-Length"})
                    return
                if length > MAX_BODY:
                    await self._write_json(writer, 413, {"error": "Body too large"})
                    return
            body_bytes = await asyncio.wait_for(reader.readexactly(length), timeout=TIMEOUT) if length else b""
            parsed = urllib.parse.urlsplit(target)
            path = parsed.path
            query = urllib.parse.parse_qs(parsed.query)
            status, payload = await self._dispatch(method.upper(), path, query, body_bytes)
            await self._write_json(writer, status, payload)
        except _BridgeError as err:
            await self._write_json(writer, err.status, {"error": str(err)})
        except Exception:  # noqa: BLE001
            _LOGGER.exception("CarBridge request failed")
            await self._write_json(writer, 500, {"error": "Internal error"})
        finally:
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()

    async def _dispatch(
        self, method: str, path: str, query: dict[str, list[str]], body_bytes: bytes
    ) -> tuple[int, dict[str, Any]]:
        if method == "GET" and path == f"{PREFIX}/state":
            return 200, await self._state()
        if method == "GET" and path == f"{PREFIX}/stations":
            sort = (query.get("sort") or [self.engine.config.car_stations_sort])[0]
            if sort not in ("time", "distance"):
                sort = "time"
            try:
                limit = int((query.get("limit") or ["100"])[0])
            except ValueError:
                limit = 100
            return 200, self._stations(sort, limit)
        if method == "GET" and path.startswith(f"{PREFIX}/messages/"):
            call = urllib.parse.unquote(path[len(f"{PREFIX}/messages/"):])
            return 200, self._messages_for(call)
        if method in ("POST", "PATCH"):
            try:
                body = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
            except (UnicodeDecodeError, ValueError):
                raise _BridgeError(400, "Invalid JSON") from None
            if method == "POST" and path == f"{PREFIX}/messages/send":
                return 200, await self._send_message(body)
            if method == "POST" and path == f"{PREFIX}/messages/mark_read":
                return 200, self._mark_read_req(body)
            if method == "PATCH" and path == f"{PREFIX}/settings":
                return 200, self._patch_settings(body)
        return 404, {"error": "Not found"}

    @staticmethod
    async def _write_json(writer: asyncio.StreamWriter, status: int, payload: dict[str, Any]) -> None:
        reasons = {200: "OK", 400: "Bad Request", 401: "Unauthorized", 404: "Not Found",
                   409: "Conflict", 413: "Payload Too Large", 500: "Internal Server Error", 503: "Service Unavailable"}
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        head = (
            f"HTTP/1.1 {status} {reasons.get(status, 'Error')}\r\n"
            f"Content-Type: application/json; charset=utf-8\r\n"
            f"Content-Length: {len(raw)}\r\n"
            f"Connection: close\r\n\r\n"
        ).encode("ascii")
        writer.write(head + raw)
        await writer.drain()
