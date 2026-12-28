"""A notification of the phone's own system: Android (android_notify) or an iPhone and iPad (ios_notify).

What is announced, and when, is the same on both. Anywhere else nothing happens.
"""

from __future__ import annotations

import sys

from . import android_notify, ios_notify


def ask_permission() -> None:
    if sys.platform == "ios":
        ios_notify.ask_permission()
    else:
        android_notify.ask_permission()


def notify(title: str, text: str, channel_name: str, channel: str = android_notify.CHANNEL,
           nid: int = android_notify.NOTIFICATION_ID, silent: bool = False, sub: str | None = None, number: int = 0,
           timeout_ms: int = 0, sound: bool = True, quiet: bool = False, link: str = "", key: str = "") -> bool:
    """False when it could not be shown. The channels, `silent` (the app beeps itself) and `number` are Android's.
    `link`: the conversation it belongs to, which a tap opens ("messages/N0CALL"): the phone shows those of one
    conversation as a group. `key`: which message of it; each has a notification of its own.
    `quiet`: only a reminder, without a banner on iOS and without a new one on Android while it is shown.
    `sound` is for iOS, where the app itself makes none off screen."""
    if sys.platform == "ios":
        return ios_notify.notify(title, text, nid, sub=sub, timeout_ms=timeout_ms, sound=sound, quiet=quiet,
                                 link=link, key=key)
    return android_notify.notify(title, text, channel_name, channel=channel, nid=nid, silent=silent, sub=sub,
                                 number=number, timeout_ms=timeout_ms, quiet=quiet, link=link, key=key)


def cancel(nid: int = android_notify.NOTIFICATION_ID, link: str = "") -> None:
    """With a link: all the notifications of that conversation."""
    if sys.platform == "ios":
        ios_notify.cancel(nid, link)
    else:
        android_notify.cancel(nid, link)
