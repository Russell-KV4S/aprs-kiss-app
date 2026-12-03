"""The APRS & Packet objects API (docs/API.md): our moving objects go out as APRS objects through the app.

Standard library only (urllib), called from a worker thread so the window never waits for the network.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

DEFAULT_URL = "http://127.0.0.1:8765"
TIMEOUT = 10.0
NAME_MAX = 9
EVERY_MINUTES = (5, 10, 15, 30, 60, 120)


class ApiError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def clean_name(name: str) -> str:
    """An APRS object's name as the app takes it: 1–9 printable ASCII characters."""
    import unicodedata  # noqa: PLC0415

    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().strip()
    text = "".join(ch for ch in text if 32 <= ord(ch) < 127)
    if not text:
        raise ValueError("A name of 1–9 letters or digits")
    if len(text) > NAME_MAX:
        raise ValueError(f"At most {NAME_MAX} characters")
    return text


class Client:
    def __init__(self, url: str = DEFAULT_URL, key: str = "") -> None:
        self.url, self.key = url, key

    @property
    def base(self) -> str:
        url = (self.url or DEFAULT_URL).strip().rstrip("/")
        if "://" not in url:
            url = "http://" + url
        return url if url.endswith("/api/v1") else url + "/api/v1"

    def call(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, method=method, data=data, headers={
            "Authorization": f"Bearer {self.key.strip()}", "Content-Type": "application/json",
            "Accept": "application/json", "User-Agent": "aprs-gpx-mover"})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:  # noqa: S310 - the user's own app's address
                raw = r.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as err:
            try:
                message = json.loads(err.read() or b"{}").get("error") or err.reason
            except ValueError:
                message = str(err.reason)
            raise ApiError(err.code, f"{err.code}: {message}") from None
        except (urllib.error.URLError, OSError) as err:
            reason = getattr(err, "reason", err)
            raise ApiError(0, f"The app does not answer at {self.base} ({reason})") from None

    @staticmethod
    def _path(name: str) -> str:
        return "/objects/" + urllib.parse.quote(name, safe="")

    def status(self) -> dict[str, Any]:
        return self.call("GET", "/status")

    def put_object(self, name: str, lat: float, lon: float, *, symbol: str, comment: str, via: str,
                   every_minutes: int) -> dict[str, Any]:
        return self.call("PUT", self._path(name), {
            "lat": round(lat, 6), "lon": round(lon, 6), "symbol": symbol, "comment": comment, "via": via,
            "every_minutes": every_minutes})

    def delete_object(self, name: str) -> None:
        try:
            self.call("DELETE", self._path(name))
        except ApiError as err:
            if err.status != 404:  # gone already: what we wanted
                raise
