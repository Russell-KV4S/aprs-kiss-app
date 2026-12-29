"""Whether the phone gives the app its precise location.

iOS 14 and Android 12 let the user allow only an approximate one: kilometres off, seldom new, without a speed or a
course. The fixes themselves do not say so reliably, the system does when asked. Flet's Geolocator does not pass this
on, so the app asks the system itself. Anywhere else, and on older phones (always precise there), the answer is None.
"""

from __future__ import annotations

import ctypes
import logging
import sys

from . import ios_notify

_LOGGER = logging.getLogger(__name__)
_REDUCED = 1  # CLAccuracyAuthorizationReducedAccuracy
_FINE = "android.permission.ACCESS_FINE_LOCATION"
_COARSE = "android.permission.ACCESS_COARSE_LOCATION"

_objc: ios_notify._ObjC | None = None


def allowed(android: bool = False) -> bool | None:
    """True: the precise location; False: only an approximate one; None: not known, or no location at all."""
    try:
        if sys.platform == "ios":
            return _ios()
        if android:
            return _android()
    except Exception as err:  # noqa: BLE001 - only a warning depends on it
        _LOGGER.info("Precise location: %s", err)
    return None


def _ios() -> bool | None:
    global _objc
    if _objc is None:
        ctypes.CDLL("/System/Library/Frameworks/CoreLocation.framework/CoreLocation")
        _objc = ios_notify._ObjC()
    pool = _objc.lib.objc_autoreleasePoolPush()
    try:
        # a new one each time: a kept one learns of a change only through a run loop, which Python's thread has not
        manager = _objc.send(_objc.send(_objc.cls("CLLocationManager"), "new"), "autorelease")
        if not _objc.knows(manager, "accuracyAuthorization"):
            return None  # before iOS 14
        return (_objc.send(manager, "accuracyAuthorization") or 0) != _REDUCED
    finally:
        _objc.lib.objc_autoreleasePoolPop(pool)


def _android() -> bool | None:
    from .android_notify import _activity, _sdk  # noqa: PLC0415

    jnius, activity = _activity()
    if _sdk() < 31:
        return None  # before Android 12 the user cannot choose
    granted = jnius.autoclass("android.content.pm.PackageManager").PERMISSION_GRANTED
    if activity.checkSelfPermission(_FINE) == granted:
        return True
    return False if activity.checkSelfPermission(_COARSE) == granted else None
