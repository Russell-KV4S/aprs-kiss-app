"""The window's title bar dark or light with the app's look (Linux on X11).

On X11 the title bar is drawn by the window manager (Cinnamon's Muffin, Mutter, Xfwm…) in the desktop's theme, so a
dark app could sit under a light bar. Those window managers draw a window's bar dark when the window has the
property _GTK_THEME_VARIANT = "dark" (GTK sets it for an app that prefers a dark theme); the app sets it on its own
window here, through libX11. Nothing on Wayland (there the bar follows the desktop) or on other systems.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import logging
import os
import sys

_LOG = logging.getLogger(__name__)

# the window's WM_CLASS: the Flatpak's app id, or the binary's name in the .deb and the tarball
_NAMES = ("aprs_kiss_app", "aprs-kiss", "aprs_kiss")


class _ClassHint(ctypes.Structure):
    _fields_ = [("res_name", ctypes.c_void_p), ("res_class", ctypes.c_void_p)]  # freed with XFree


def usable() -> bool:
    return (sys.platform.startswith("linux") and bool(os.environ.get("DISPLAY"))
            and os.environ.get("XDG_SESSION_TYPE", "x11") != "wayland")


def _x11():
    x = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
    x.XOpenDisplay.restype = ctypes.c_void_p
    x.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x.XDefaultRootWindow.restype = ctypes.c_ulong
    x.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
    x.XInternAtom.restype = ctypes.c_ulong
    x.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    x.XGetWindowProperty.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_long, ctypes.c_long,
                                     ctypes.c_int, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong),
                                     ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_ulong),
                                     ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_void_p)]
    x.XGetClassHint.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(_ClassHint)]
    x.XChangeProperty.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
    x.XDeleteProperty.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong]
    x.XFree.argtypes = [ctypes.c_void_p]
    x.XFlush.argtypes = [ctypes.c_void_p]
    x.XCloseDisplay.argtypes = [ctypes.c_void_p]
    return x


def _windows(x, d) -> list[int]:
    """The top-level windows the window manager knows (_NET_CLIENT_LIST)."""
    kind, fmt, n, after, data = ctypes.c_ulong(), ctypes.c_int(), ctypes.c_ulong(), ctypes.c_ulong(), ctypes.c_void_p()
    prop = x.XInternAtom(d, b"_NET_CLIENT_LIST", 1)
    if not prop or x.XGetWindowProperty(d, x.XDefaultRootWindow(d), prop, 0, 4096, 0, 0, ctypes.byref(kind),
                                        ctypes.byref(fmt), ctypes.byref(n), ctypes.byref(after),
                                        ctypes.byref(data)) != 0 or not data.value:
        return []
    try:
        if fmt.value != 32:
            return []
        return list(ctypes.cast(data, ctypes.POINTER(ctypes.c_ulong))[:n.value])  # format 32 = C longs
    finally:
        x.XFree(data)


def _ours(x, d, window: int) -> bool:
    hint = _ClassHint()
    if not x.XGetClassHint(d, window, ctypes.byref(hint)):
        return False
    names = []
    for ptr in (hint.res_name, hint.res_class):
        if ptr:
            names.append(ctypes.string_at(ptr).decode("utf-8", "replace").lower())
            x.XFree(ptr)
    return any(n in name for n in _NAMES for name in names)


def set_dark(dark: bool | None) -> bool:
    """The bar dark (True), light (False) or the desktop's (None). True when the window was found. Blocks briefly."""
    if not usable():
        return False
    try:
        x = _x11()
        d = x.XOpenDisplay(None)
    except OSError:
        return False
    if not d:
        return False
    try:
        mine = [w for w in _windows(x, d) if _ours(x, d, w)]
        prop = x.XInternAtom(d, b"_GTK_THEME_VARIANT", 0)
        utf8 = x.XInternAtom(d, b"UTF8_STRING", 0)
        for w in mine:
            if dark is None:
                x.XDeleteProperty(d, w, prop)
            else:
                value = b"dark" if dark else b"light"
                x.XChangeProperty(d, w, prop, utf8, 8, 0, value, len(value))
        x.XFlush(d)
        return bool(mine)
    except Exception as err:  # noqa: BLE001 - a nicety: never in the way of the app
        _LOG.debug("title bar: %s", err)
        return False
    finally:
        x.XCloseDisplay(d)
