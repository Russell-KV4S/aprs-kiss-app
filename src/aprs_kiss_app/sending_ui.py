"""The window in the middle of the screen while our position goes out: there the moment the button is tapped, before
anything else is done, and until the packet is on the air (or why it is not).

A KISS TNC does not say when it has transmitted. The window stays while the packet is handed over to it (seconds over a
slow Bluetooth LE link) and then for as long as the packet takes on the air, counted from its length.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time

import flet as ft

from aprs_kiss_core.station import TransmitRefused

_LOGGER = logging.getLogger(__name__)

DRAW_SECONDS = 0.05  # for the window to get on the screen before the sending gives the phone other work
LEAST_SECONDS = 0.7  # over the internet it takes no time: long enough to be read
DONE_SECONDS = 1.8  # the good end closes by itself; a failure waits for a tap


class SendingWindow:
    def __init__(self, app, title: str) -> None:
        self.app = app
        self.sign = ft.Container(ft.ProgressRing(width=44, height=44, stroke_width=4), height=52,
                                 alignment=ft.Alignment.CENTER)
        self.title = ft.Text(title, size=20, weight=ft.FontWeight.BOLD, text_align=ft.TextAlign.CENTER)
        self.detail = ft.Text("", text_align=ft.TextAlign.CENTER, visible=False)
        self.close_btn = ft.TextButton(app.t("close"), on_click=lambda _e: self.close(), visible=False)
        # a tap beside it closes it (the sending goes on, its end then comes as a message bar)
        self.dialog = ft.AlertDialog(content=ft.Column(
            [self.sign, self.title, self.detail, self.close_btn], tight=True, spacing=12, width=260,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER))

    def show(self) -> None:
        self.app.show_dialog(self.dialog)

    def close(self) -> None:
        with contextlib.suppress(Exception):  # the page is gone
            self.app.close_dialog(self.dialog)

    def end(self, title: str, detail: str = "", error: bool = False) -> None:
        if not self.dialog.open:  # closed meanwhile
            self.app.toast(": ".join(x for x in (title, detail) if x), error=error)
            return
        self.sign.content = ft.Icon(ft.Icons.ERROR_OUTLINE if error else ft.Icons.CHECK_CIRCLE, size=48,
                                    color=ft.Colors.ERROR if error else ft.Colors.GREEN)
        self.title.value = title
        self.detail.value, self.detail.visible = detail, bool(detail)
        self.close_btn.visible = error
        with contextlib.suppress(Exception):
            self.dialog.update()


async def send_position(app) -> None:
    """Our position now, with the window from the tap to the end."""
    if getattr(app, "_position_sending", False):  # tapped again: it is on its way already
        return
    app._position_sending = True  # noqa: SLF001
    t, engine = app.t, app.engine
    radio = engine.station.tx_enabled
    window = SendingWindow(app, t("position_sending" if radio else "position_sending_net"))
    try:
        window.show()  # first of all: nothing before it that could take time
        start = time.monotonic()
        await asyncio.sleep(DRAW_SECONDS)
        failed = await _send(app)
        if failed is not None:
            window.end(t("not_sent"), failed, error=True)
            return
        missed = engine.station.rf_missed if radio else ""
        until = max(start + LEAST_SECONDS, app.air_until if radio and not missed else 0)
        await asyncio.sleep(max(0.0, until - time.monotonic()))
        if missed:  # APRS-IS has it, the radio does not: not the good end it may look like
            window.end(t("position_sent"), t("position_only_net", why=t.error(missed)), error=True)
            return
        window.end(t("position_sent"), t("via_radio" if radio else "via_internet"))
        await asyncio.sleep(DONE_SECONDS)
        window.close()
    finally:
        app._position_sending = False  # noqa: SLF001


async def _send(app) -> str | None:
    """None when it went out, else why not, in the user's words."""
    if not app.engine.my_position():
        return app.t("position_hint")
    try:
        await app.engine.send_position()
    except TransmitRefused as err:  # off, or too many in ten minutes, or BBS SERVER is on
        if str(err) == "Transmitting is switched off":
            return app.t("tx_off")
        return app.t.error(str(err))
    except (ConnectionError, ValueError, OSError) as err:
        return app.t.error(str(err)) or type(err).__name__
    except Exception as err:  # noqa: BLE001 - the window must not hang there for ever
        _LOGGER.exception("Sending the position")
        return str(err) or type(err).__name__
    return None
