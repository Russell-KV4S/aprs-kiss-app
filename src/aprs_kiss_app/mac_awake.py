"""macOS: no App Nap. The system slows an app nobody can see down to its lowest priority; this one goes on working
then (radio, digipeater, iGate, messages to acknowledge), and what takes milliseconds in front could take seconds.

The app tells the system that it is busy (NSProcessInfo beginActivityWithOptions:reason:), as long as it runs. The
Mac itself may still go to sleep. Python reaches it through the Objective-C runtime (ctypes); anywhere but on macOS
this does nothing.
"""

from __future__ import annotations

import ctypes
import logging
import sys

_LOGGER = logging.getLogger(__name__)
# NSActivityUserInitiatedAllowingIdleSystemSleep: no App Nap, the Mac's own sleep left alone
_OPTIONS = 0x00FFFFFF & ~(1 << 20)
_REASON = b"Radio, digipeater and messages go on while the window is hidden"
_activity: int | None = None  # what the system gave us: kept, or the activity would end


def stay_awake() -> bool:
    """Once per run; True when the system has been told (now or before)."""
    global _activity
    if sys.platform != "darwin":
        return False
    if _activity is None:
        try:
            _activity = _begin()
            _LOGGER.info("App Nap: off while the app runs")
        except (OSError, AttributeError) as err:
            _LOGGER.warning("App Nap could not be switched off: %s", err)
    return _activity is not None


def _begin() -> int:
    lib = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
    ctypes.CDLL("/System/Library/Frameworks/Foundation.framework/Foundation")
    lib.objc_getClass.restype = lib.sel_registerName.restype = lib.objc_autoreleasePoolPush.restype = ctypes.c_void_p
    lib.objc_getClass.argtypes = lib.sel_registerName.argtypes = [ctypes.c_char_p]
    lib.objc_autoreleasePoolPop.argtypes = [ctypes.c_void_p]
    address = ctypes.cast(lib.objc_msgSend, ctypes.c_void_p).value

    def send(target: int, selector: bytes, *args) -> int:
        call = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, *(type(a) for a in args))
        found = call(address)(target, lib.sel_registerName(selector), *args)
        if not found:
            raise OSError(f"{selector.decode()} gave nothing")
        return found

    pool = lib.objc_autoreleasePoolPush()
    try:
        reason = send(lib.objc_getClass(b"NSString"), b"stringWithUTF8String:", ctypes.c_char_p(_REASON))
        info = send(lib.objc_getClass(b"NSProcessInfo"), b"processInfo")
        token = send(info, b"beginActivityWithOptions:reason:", ctypes.c_uint64(_OPTIONS), ctypes.c_void_p(reason))
        return send(token, b"retain")
    finally:
        lib.objc_autoreleasePoolPop(pool)
