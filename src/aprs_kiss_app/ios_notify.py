"""iPhone, iPad: the system's notifications.

notify() shows one at once: a message and the like, while the app runs off screen (Settings › App › Keep running in
the background). iOS shows none of an app that is on screen.

"Tracker stopped" is set beforehand, for when iOS has suspended the app while it was tracking off screen.

iOS suspends the app soon after Location Services goes off (and sometimes for reasons of its own); a suspended app
can do nothing, not even tell. So while the tracker runs off screen, the app keeps a notification of the system
waiting AFTER_SECONDS ahead and puts it off again and again. Once the app no longer runs, nobody puts it off and iOS
shows it.

Python reaches the UserNotifications framework through the Objective-C runtime (ctypes). Anywhere but on iOS this
does nothing.
"""

from __future__ import annotations

import ctypes
import logging
import sys
import time
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .app import App

_LOGGER = logging.getLogger(__name__)
AFTER_SECONDS = 300  # the app silent for this long (at least AFTER_SECONDS - EVERY_SECONDS): iOS shows it
EVERY_SECONDS = 60  # put off this often
IDENTIFIER = "aprs_kiss_tracker_stopped"  # always the same: a new one takes the place of the last
_PASSIVE = 0  # UNNotificationInterruptionLevelPassive (iOS 15): to the list, no banner, no sound, screen left dark
_SOUND_AND_ALERT = 2 | 4  # UNAuthorizationOptionSound | UNAuthorizationOptionAlert
_BLOCK_IS_GLOBAL = 1 << 28


class _BlockDescriptor(ctypes.Structure):
    _fields_ = [("reserved", ctypes.c_ulong), ("size", ctypes.c_ulong)]


class _Block(ctypes.Structure):
    _fields_ = [("isa", ctypes.c_void_p), ("flags", ctypes.c_int), ("reserved", ctypes.c_int),
                ("invoke", ctypes.c_void_p), ("descriptor", ctypes.POINTER(_BlockDescriptor))]


class _ObjC:
    """The few calls of the Objective-C runtime needed here."""

    def __init__(self) -> None:
        self.lib = lib = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
        ctypes.CDLL("/System/Library/Frameworks/UserNotifications.framework/UserNotifications")
        lib.objc_getClass.restype = lib.sel_registerName.restype = ctypes.c_void_p
        lib.objc_getClass.argtypes = lib.sel_registerName.argtypes = [ctypes.c_char_p]
        lib.objc_autoreleasePoolPush.restype = ctypes.c_void_p
        lib.objc_autoreleasePoolPop.argtypes = [ctypes.c_void_p]
        self._send = ctypes.cast(lib.objc_msgSend, ctypes.c_void_p).value
        # a completion handler that does nothing: getpid takes no notice of what it is called with
        system = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
        self._descriptor = _BlockDescriptor(0, ctypes.sizeof(_Block))
        self.nothing = _Block(ctypes.addressof(ctypes.c_void_p.in_dll(system, "_NSConcreteGlobalBlock")),
                              _BLOCK_IS_GLOBAL, 0, ctypes.cast(system.getpid, ctypes.c_void_p).value,
                              ctypes.pointer(self._descriptor))

    def cls(self, name: str) -> int:
        found = self.lib.objc_getClass(name.encode())
        if not found:
            raise OSError(f"no class {name}")
        return found

    def send(self, target: int, selector: str, *args: tuple[Any, Any]) -> int | None:
        """[target selector…], each argument with its C type; the result is an object or nothing."""
        call = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, *(kind for kind, _value in args))
        return call(self._send)(target, self.lib.sel_registerName(selector.encode()), *(value for _kind, value in args))

    def knows(self, target: int, selector: str) -> bool:
        """An older iOS may not have it."""
        call = ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
        name = self.lib.sel_registerName
        return call(self._send)(target, name(b"respondsToSelector:"), name(selector.encode()))

    def string(self, target: int | None) -> str:
        """An NSString's text."""
        found = self.send(target, "UTF8String") if target else None
        return ctypes.string_at(found).decode() if found else ""

    def text(self, text: str) -> int | None:
        return self.send(self.cls("NSString"), "stringWithUTF8String:", (ctypes.c_char_p, text.encode()))


_objc: _ObjC | None = None
_ends: dict[int, float] = {}  # shown for a limited time: when expire() takes it back (iOS has nothing for that)


def _with_center(action) -> bool:
    """action(objc, the notification center) in an autorelease pool of its own; False when it could not."""
    global _objc
    if sys.platform != "ios":
        return False
    try:
        if _objc is None:
            _objc = _ObjC()
        pool = _objc.lib.objc_autoreleasePoolPush()
        try:
            action(_objc, _objc.send(_objc.cls("UNUserNotificationCenter"), "currentNotificationCenter"))
        finally:
            _objc.lib.objc_autoreleasePoolPop(pool)
    except (OSError, AttributeError, ValueError, ctypes.ArgumentError) as err:
        _LOGGER.info("iOS notification: %s", err)
        return False
    return True


def ask_permission() -> bool:
    """iOS asks the user the first time only."""
    return _with_center(lambda objc, center: objc.send(
        center, "requestAuthorizationWithOptions:completionHandler:",
        (ctypes.c_ulong, _SOUND_AND_ALERT), (ctypes.c_void_p, ctypes.addressof(objc.nothing))))


def remind_in(seconds: float, title: str, text: str) -> bool:
    """iOS shows this after so many seconds, whatever becomes of the app; the one set before is dropped."""
    return _with_center(lambda objc, center: _add(objc, center, IDENTIFIER, title, text, seconds=seconds))


def _add(objc: _ObjC, center: int, identifier: str, title: str, text: str, sub: str | None = None,
         seconds: float | None = None, sound: bool = True, quiet: bool = False, link: str = "") -> None:
    """Seconds None: at once."""
    obj = ctypes.c_void_p
    content = objc.send(objc.send(objc.cls("UNMutableNotificationContent"), "new"), "autorelease")
    objc.send(content, "setTitle:", (obj, objc.text(title)))
    objc.send(content, "setBody:", (obj, objc.text(text)))
    if sub:
        objc.send(content, "setSubtitle:", (obj, objc.text(sub)))
    if link:
        objc.send(content, "setThreadIdentifier:", (obj, objc.text(link)))  # iOS groups them by it
    if sound and not quiet:
        objc.send(content, "setSound:", (obj, objc.send(objc.cls("UNNotificationSound"), "defaultSound")))
    if quiet and objc.knows(content, "setInterruptionLevel:"):
        objc.send(content, "setInterruptionLevel:", (ctypes.c_ulong, _PASSIVE))
    trigger = None if seconds is None else objc.send(
        objc.cls("UNTimeIntervalNotificationTrigger"), "triggerWithTimeInterval:repeats:",
        (ctypes.c_double, float(seconds)), (ctypes.c_bool, False))
    request = objc.send(objc.cls("UNNotificationRequest"), "requestWithIdentifier:content:trigger:",
                        (obj, objc.text(identifier)), (obj, content), (obj, trigger))
    objc.send(center, "addNotificationRequest:withCompletionHandler:", (obj, request), (obj, None))


def _identifier(nid: int | None, link: str = "", key: str = "") -> str:
    return IDENTIFIER if nid is None else "/".join(x for x in (f"aprs_kiss_{nid}", link, key) if x)


def _thread(objc: _ObjC, notification: int) -> tuple[int, str]:
    """A notification's identifier (an NSString) and its conversation."""
    request = objc.send(notification, "request")
    thread = objc.send(objc.send(request, "content"), "threadIdentifier")
    return objc.send(request, "identifier"), objc.string(thread)


_tap: list = []  # what on_tap() gave iOS: kept, iOS holds only pointers to it


def on_tap(callback) -> bool:
    """callback(link) when a notification with a link is tapped; iOS calls it on its own thread. Not for a
    tap that starts the app: iOS tells of that one before Python runs, and the app opens as from its icon."""
    def listen(objc: _ObjC, center: int) -> None:
        obj, lib = ctypes.c_void_p, objc.lib

        def tapped(_self, _cmd, _center, response, done) -> None:
            try:
                _name, link = _thread(objc, objc.send(response, "notification"))
                if link:
                    callback(link)
            except Exception:  # noqa: BLE001 - nothing may escape into iOS
                _LOGGER.exception("Notification tapped")
            finally:  # iOS waits for this: a block, called through the pointer it holds
                ctypes.CFUNCTYPE(None, obj)(ctypes.cast(done, ctypes.POINTER(_Block)).contents.invoke)(done)

        method = ctypes.CFUNCTYPE(None, obj, obj, obj, obj, obj)(tapped)
        lib.objc_allocateClassPair.restype = obj
        lib.objc_allocateClassPair.argtypes = [obj, ctypes.c_char_p, ctypes.c_size_t]
        lib.class_addMethod.argtypes = [obj, obj, obj, ctypes.c_char_p]
        lib.objc_registerClassPair.argtypes = [obj]
        kind = lib.objc_allocateClassPair(objc.cls("NSObject"), f"AprsKissNotificationTap{len(_tap)}".encode(), 0)
        lib.class_addMethod(
            kind, lib.sel_registerName(
                b"userNotificationCenter:didReceiveNotificationResponse:withCompletionHandler:"),
            ctypes.cast(method, obj), b"v@:@@@?")
        lib.objc_registerClassPair(kind)
        delegate = objc.send(kind, "new")
        _tap.append((method, delegate))
        objc.send(center, "setDelegate:", (obj, delegate))

    return _with_center(listen)


def notify(title: str, text: str, nid: int, sub: str | None = None, timeout_ms: int = 0, sound: bool = True,
           quiet: bool = False, link: str = "", key: str = "") -> bool:
    """Show a notification now; one with the same number, link and key goes. `link`: the conversation, given to
    on_tap() when tapped; `key`: which message of it.
    `sub`: a line under the title. `quiet`: only to the list of notifications."""
    done = _with_center(lambda objc, center: _add(objc, center, _identifier(nid, link, key), title, text, sub,
                                                  sound=sound, quiet=quiet, link=link))
    _ends.pop(nid, None)
    if done and timeout_ms:
        _ends[nid] = time.time() + timeout_ms / 1000
    return done


def expire() -> None:
    """Now and then: the ones that no longer hold are taken back."""
    now = time.time()
    for nid in [n for n, end in _ends.items() if end <= now]:
        cancel(nid)


def cancel(nid: int | None = None, link: str = "") -> bool:
    """This notification goes, shown or not yet; None: the reminder of the tracker. With a link: all of that
    conversation."""
    if link:
        return _clear(link)
    if nid is not None:
        _ends.pop(nid, None)

    def remove(objc: _ObjC, center: int) -> None:
        ids = objc.send(objc.cls("NSArray"), "arrayWithObject:", (ctypes.c_void_p, objc.text(_identifier(nid))))
        objc.send(center, "removePendingNotificationRequestsWithIdentifiers:", (ctypes.c_void_p, ids))
        objc.send(center, "removeDeliveredNotificationsWithIdentifiers:", (ctypes.c_void_p, ids))

    return _with_center(remove)


_read: set[str] = set()  # conversations whose notifications are to go, until iOS says which are shown
_listing: list = []  # the block iOS answers through: kept, iOS holds only a pointer to it


def _clear(link: str) -> bool:
    """All notifications of a conversation, those of an earlier run too: iOS is asked which it shows and answers
    on a thread of its own."""
    def ask(objc: _ObjC, center: int) -> None:
        if not _listing:
            answer = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p)(_listed)
            nothing = objc.nothing
            _listing.append((answer, _Block(nothing.isa, nothing.flags, 0, ctypes.cast(answer, ctypes.c_void_p).value,
                                            nothing.descriptor)))
        objc.send(center, "getDeliveredNotificationsWithCompletionHandler:",
                  (ctypes.c_void_p, ctypes.addressof(_listing[0][1])))

    _read.add(link)
    return _with_center(ask)


def _listed(_block: int, shown: int) -> None:
    """iOS: these notifications (an NSArray) are shown."""
    try:
        links = {_read.pop() for _ in range(len(_read))}

        def remove(objc: _ObjC, center: int) -> None:
            obj = ctypes.c_void_p
            ids = objc.send(objc.cls("NSMutableArray"), "array")
            each = objc.send(shown, "objectEnumerator")
            while notification := objc.send(each, "nextObject"):
                name, link = _thread(objc, notification)
                if link in links:
                    objc.send(ids, "addObject:", (obj, name))
            objc.send(center, "removeDeliveredNotificationsWithIdentifiers:", (obj, ids))

        if links:
            _with_center(remove)
    except Exception:  # noqa: BLE001 - nothing may escape into iOS
        _LOGGER.exception("Notifications read")


class TrackerReminder:
    """Keeps the reminder waiting while the tracker runs off screen. check() every few seconds and whenever the
    app leaves the screen or comes back."""

    def __init__(self, app: App) -> None:
        self.app = app
        self.due: float | None = 0.0  # when iOS shows it; None: none is set (0: one from the last run may be)

    def check(self) -> None:
        app = self.app
        if not app.ios:
            return
        gps = app.phone_gps
        tracking = bool(app.engine.config.tracker_on and gps.background and gps.wanted)
        if not tracking or not app.screen_hidden():
            self.clear()
            return
        now = time.time()
        if self.due and now >= self.due:  # it was shown, and iOS lets us run again
            if gps.fix_at <= self.due:
                return  # said once: no position since
            _LOGGER.info("Tracker reminder: taken back, positions come again")
            self.clear()
        if self.due and (not gps.healthy or self.due - now > AFTER_SECONDS - EVERY_SECONDS):
            return  # no location: it is not put off, so it tells also while the app still runs
        done = remind_in(AFTER_SECONDS, app.t("tracker_stopped_title"), app.t("tracker_stopped_text"))
        if not self.due:
            _LOGGER.info("Tracker reminder: %s", "set, and put off while the app runs" if done else "not possible")
        self.due = now + AFTER_SECONDS

    def clear(self) -> None:
        if self.due is not None:
            self.due = None
            cancel()
