"""Windows: the new version downloaded by the app and installed when the user says so.

The release's installer (…-windows-x64-setup.exe) is downloaded into the app's temporary folder and checked
against the SHA-256 GitHub publishes. Only after the user chooses Install does the app start it – silently, into
the folder the app runs from – and close; the installer replaces the files and starts the new version
(packaging/windows/aprs-kiss.iss, /RESTARTAPP=1). Settings and data are elsewhere and stay.

Only the app built with `flet build windows` (aprs-kiss.exe next to Flutter's DLLs) updates itself; run from
Python, as a web server, or on macOS/Linux, the release page is opened as before.
"""

from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from . import updates

_LOGGER = logging.getLogger(__name__)

SUFFIX = "-windows-x64-setup.exe"
EXE = "aprs-kiss.exe"
FOLDER = "aprs-kiss-updates"


def _process_exe() -> Path | None:
    """The executable of this process (the app's own .exe when built; python.exe when run from Python)."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes  # noqa: PLC0415

        buf = ctypes.create_unicode_buffer(32768)
        n = ctypes.windll.kernel32.GetModuleFileNameW(None, buf, len(buf))
        return Path(buf.value) if n else None
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("Own executable: %s", err)
        return None


def app_folder() -> Path | None:
    """The folder of the built Windows app, when this is it and the user may write there; else None."""
    exe = _process_exe()
    if exe is None or exe.name.lower() != EXE:
        return None
    folder = exe.parent
    if not (folder / "flutter_windows.dll").exists() or not os.access(folder, os.W_OK):
        return None
    return folder


def available(state: updates.UpdateState) -> bool:
    """Can this copy install the update itself (Windows, the built app, a release with the installer and its
    SHA-256 – a program that is run must be checked: without the hash the release page opens instead)?"""
    return bool(state.available and state.win_url and state.win_sha256.startswith("sha256:") and app_folder())


def cache_folder() -> Path:
    base = os.environ.get("FLET_APP_STORAGE_TEMP") or tempfile.gettempdir()
    return Path(base) / FOLDER


def clean(folder: Path | None = None) -> None:
    """Remove installers that are not newer than this version (the update went in); a newer one stays."""
    try:
        folder = folder or cache_folder()
        if not folder.is_dir():
            return
        for path in folder.glob(f"*{SUFFIX}*"):
            m = re.search(r"-(\d+(?:\.\d+)+)" + re.escape(SUFFIX) + "$", path.name)
            if path.name.endswith(".part") or not m or not updates.is_newer(m.group(1)):
                path.unlink(missing_ok=True)
    except OSError as err:
        _LOGGER.debug("Update cache: %s", err)


def installer_args(installer: Path, folder: Path) -> list[str]:
    """Inno Setup without its wizard pages (a progress window only), into the app's own folder, closing this
    app if it is still running and starting the new version afterwards."""
    return [str(installer), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS",
            f"/DIR={folder}", "/RESTARTAPP=1"]


def start_installer(installer: Path, folder: Path) -> None:
    """Start the installer on its own, so it goes on when the app closes. Raises OSError."""
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(installer_args(installer, folder), creationflags=flags, close_fds=True,  # noqa: S603
                     cwd=str(installer.parent))
