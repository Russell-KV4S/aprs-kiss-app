"""Android: the new version downloaded and installed by the app itself (the GitHub build only).

The .apk of the release goes into the app's own cache (checked against the SHA-256 GitHub publishes), then the
system installer is asked to install it over us: Android shows "Update this app?", one tap, and replaces the app
(settings and data stay – the same signing key). The first time Android also wants "Install unknown apps" allowed
for APRS & Packet; we open that page of the settings. Google Play does not allow this, so the Google Play build
has no REQUEST_INSTALL_PACKAGES and never gets here (distribution.store_updates()).
"""

from __future__ import annotations

import hashlib
import logging
import re
import shutil
import urllib.request
from collections.abc import Callable
from pathlib import Path

from aprs_kiss_core.config import VERSION

from . import updates

_LOGGER = logging.getLogger(__name__)

CHUNK = 256 * 1024
TIMEOUT = 30
APK_MIME = "application/vnd.android.package-archive"
FOLDER = "updates"  # under the app's cache; FileProvider's "cache" path covers it (Flet's provider_paths.xml)


class UpdateError(Exception):
    """code: what went wrong, for the text shown (upd_failed / upd_bad_file / upd_no_space)."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(detail or code)
        self.code, self.detail = code, detail


def _activity():
    from .android_notify import _activity as activity  # noqa: PLC0415

    return activity()


def cache_folder() -> Path:
    _jnius, activity = _activity()
    return Path(str(activity.getCacheDir().getAbsolutePath())) / FOLDER


def apk_name(url: str, suffix: str = ".apk") -> str:
    """The file name at the end of the release asset's URL; it must end with `suffix` (.apk, or -setup.exe on
    Windows)."""
    name = url.rsplit("/", 1)[-1].split("?", 1)[0]
    if not name.endswith(suffix) or "/" in name or "\\" in name or name.startswith("."):
        raise UpdateError("upd_failed", f"not a {suffix} file")
    return name


def download(url: str, folder: Path, sha256: str = "", size: int = 0,
             progress: Callable[[int, int], None] | None = None,
             cancelled: Callable[[], bool] | None = None, suffix: str = ".apk") -> Path:
    """The .apk (or, with `suffix`, the Windows installer) into `folder` (blocking: run it in a thread). A
    finished, matching file is reused; a part file is written first and renamed only once complete and checked.
    Raises UpdateError."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / apk_name(url, suffix)
    want = sha256.lower().removeprefix("sha256:")
    if target.exists() and want and _sha256(target) == want:
        return target
    for old in folder.glob(f"*{suffix}*"):  # other versions, or a broken try
        old.unlink(missing_ok=True)
    if size and shutil.disk_usage(folder).free < size + 20 * 1024 * 1024:
        raise UpdateError("upd_no_space", str(size // (1024 * 1024) + 20))
    part = target.with_name(target.name + ".part")
    digest = hashlib.sha256()
    req = urllib.request.Request(url, headers={"User-Agent": f"aprs-kiss/{VERSION}"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT, context=updates._tls()) as resp, \
                part.open("wb") as out:  # noqa: S310 - the release's own https URL
            total = int(resp.headers.get("Content-Length") or size or 0)
            done = 0
            while True:
                if cancelled and cancelled():
                    raise UpdateError("upd_cancelled")
                block = resp.read(CHUNK)
                if not block:
                    break
                out.write(block)
                digest.update(block)
                done += len(block)
                if progress:
                    progress(done, total)
        if total and done != total:
            raise UpdateError("upd_failed", f"{done} of {total} bytes")
        if want and digest.hexdigest() != want:
            raise UpdateError("upd_bad_file")
        part.replace(target)
        return target
    except OSError as err:
        raise UpdateError("upd_failed", str(err) or type(err).__name__) from err
    finally:
        part.unlink(missing_ok=True)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def clean(folder: Path | None = None) -> None:
    """Remove downloaded packages that are not newer than this version (after the update went in, they only
    take space); one still waiting to be installed stays."""
    try:
        folder = folder or cache_folder()
        for path in folder.glob("*.apk*"):
            m = re.search(r"-(\d+(?:\.\d+)+)-android\.apk$", path.name)
            if path.name.endswith(".part") or not m or not updates.is_newer(m.group(1)):
                path.unlink(missing_ok=True)
    except Exception as err:  # noqa: BLE001 - not Android
        _LOGGER.debug("Update cache: %s", err)


def can_install() -> bool:
    """Android 8+: is "Install unknown apps" allowed for us? (Older ones ask in the installer itself.)"""
    jnius, activity = _activity()
    if jnius.autoclass("android.os.Build$VERSION").SDK_INT < 26:
        return True
    return bool(activity.getPackageManager().canRequestPackageInstalls())


def open_permission() -> None:
    """The settings page where "Install unknown apps" is allowed for this app."""
    jnius, activity = _activity()
    Intent = jnius.autoclass("android.content.Intent")
    Uri = jnius.autoclass("android.net.Uri")
    Settings = jnius.autoclass("android.provider.Settings")
    intent = Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse(f"package:{activity.getPackageName()}"))
    activity.startActivity(intent)


def install(path: Path) -> None:
    """Hand the package to Android's installer ("Update this app?"); it replaces the app when confirmed."""
    jnius, activity = _activity()
    Intent = jnius.autoclass("android.content.Intent")
    File = jnius.autoclass("java.io.File")
    FileProvider = jnius.autoclass("androidx.core.content.FileProvider")
    uri = FileProvider.getUriForFile(activity, f"{activity.getPackageName()}.provider", File(str(path)))
    intent = Intent(Intent.ACTION_VIEW)
    intent.setDataAndType(uri, APK_MIME)
    intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK)
    activity.startActivity(intent)
