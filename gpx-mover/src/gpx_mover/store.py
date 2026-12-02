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
