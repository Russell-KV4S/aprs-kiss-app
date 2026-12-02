"""The settings, kept between runs in a small JSON file: where the app's API is, its key, how often to send."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from .api import DEFAULT_URL

_LOGGER = logging.getLogger(__name__)
APP_NAME = "aprs-gpx-mover"


@dataclass
class Settings:
    api_url: str = DEFAULT_URL
    api_key: str = ""
    send_every_s: int = 60  # how often a moving object's position goes to the app (and on the air)
    every_minutes: int = 10  # how often the app repeats an object that stopped changing
    via: str = "both"  # radio, internet or both: new objects
    unit: str = "km/h"  # new objects
    symbol: str = "/["  # new objects
    speed_in_comment: bool = True
    delete_on_remove: bool = True  # removing an object here deletes it in the app (off the maps)


def data_dir() -> Path:
    """Apps built with `flet build` (also on Android and iOS) get FLET_APP_STORAGE_DATA."""
    for var in ("APRS_GPX_MOVER_DATA", "FLET_APP_STORAGE_DATA"):
        if os.environ.get(var):
            return Path(os.environ[var])
    home = Path.home()
    if os.name == "nt":
        return Path(os.environ.get("APPDATA") or home) / APP_NAME
    if os.uname().sysname == "Darwin":
        return home / "Library" / "Application Support" / APP_NAME
    return Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / APP_NAME


def load(path: Path | None = None) -> Settings:
    path = path or data_dir() / "settings.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Settings()
    except (OSError, ValueError) as err:
        _LOGGER.warning("Settings not read (%s): defaults", err)
        return Settings()
    known = {f.name for f in fields(Settings)}
    return Settings(**{k: v for k, v in raw.items() if k in known})


def save(settings: Settings, path: Path | None = None) -> None:
    path = path or data_dir() / "settings.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(settings), indent=1), encoding="utf-8")
    if os.name != "nt":
        os.chmod(tmp, 0o600)  # the API key is in it
    tmp.replace(path)


# ─── the routes and objects, between runs ─────────────────────────────────────
#
# session.json: the GPX files loaded (copies kept in gpx/, so the originals may move), which of their routes are
# shown and in what colour, and every object with where it is. A moving object's place is worked out from the
# clock, so after a restart it is where it would be had the mover never stopped.

SESSION_VERSION = 1


def gpx_dir(base: Path | None = None) -> Path:
    return (base or data_dir()) / "gpx"


def keep_gpx(file_id: str, data: bytes, base: Path | None = None) -> None:
    """A copy of a loaded GPX file, named by its content's hash."""
    folder = gpx_dir(base)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{file_id}.gpx"
    if not path.exists():
        path.write_bytes(data)


def read_gpx(file_id: str, base: Path | None = None) -> bytes:
    return (gpx_dir(base) / f"{file_id}.gpx").read_bytes()


def drop_gpx(file_id: str, base: Path | None = None) -> None:
    try:
        (gpx_dir(base) / f"{file_id}.gpx").unlink()
    except OSError:
        pass


def load_session(base: Path | None = None) -> dict:
    path = (base or data_dir()) / "session.json"
    try:
        session = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as err:
        _LOGGER.warning("Routes and objects not read (%s)", err)
        return {}
    return session if isinstance(session, dict) else {}


def session_text(session: dict) -> str:
    return json.dumps({"version": SESSION_VERSION, **session}, indent=1, ensure_ascii=False)


def save_session_text(text: str, base: Path | None = None) -> None:
    path = (base or data_dir()) / "session.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)
