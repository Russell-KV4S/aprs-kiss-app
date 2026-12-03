"""Android: "Update" downloads the new .apk in the app and installs it over itself (one tap in Android's dialog).

The dialog shows the download, then – the first time – asks to allow "Install unknown apps" for us, then hands
the package to Android's installer. Anything going wrong offers the old way: the download in the browser.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import TYPE_CHECKING

import flet as ft

from . import android_update

if TYPE_CHECKING:
    from .app import App

_running: dict = {}  # the one download going on: {"cancel": bool}


async def run(app: App) -> None:
    t = app.t
    st = app.update_state
    if _running:
        return  # a second tap while it downloads
    _running["cancel"] = False
    state = {"done": 0, "total": st.apk_size}
    bar = ft.ProgressBar(value=0, width=420)
    text = ft.Text(t("upd_downloading", done=0, total=_mb(st.apk_size) or "…"))
    note = ft.Text(t("upd_note"), size=12, color=ft.Colors.ON_SURFACE_VARIANT)
    cancel = ft.TextButton(t("cancel"))
    action = ft.FilledButton(t("upd_install"), icon=ft.Icons.SYSTEM_UPDATE, visible=False)
    browser = ft.TextButton(t("upd_browser"), icon=ft.Icons.OPEN_IN_BROWSER, visible=False)
    closed = False

    def close(_e=None) -> None:
        nonlocal closed
        _running["cancel"] = True
        if not closed:
            closed = True
            with contextlib.suppress(Exception):
                app.page.pop_dialog()

    def dismissed(_e=None) -> None:
        nonlocal closed
        closed = True
        _running["cancel"] = True

    async def in_browser(_e=None) -> None:
        close()
        await ft.UrlLauncher().launch_url(st.apk_url)
        app.toast(t("update_apk_hint"), seconds=10)

    cancel.on_click = close
    browser.on_click = in_browser
    dialog = ft.AlertDialog(title=ft.Text(t("upd_title", version=st.latest)),
                            content=ft.Column([text, bar, note], tight=True, spacing=10, width=420),
                            actions=[browser, cancel, action], on_dismiss=dismissed, modal=True)
    app.show_dialog(dialog)

    def show(message: str, error: bool = False) -> None:
        text.value = message
        text.color = ft.Colors.ERROR if error else None
        if not closed:
            with contextlib.suppress(RuntimeError):
                dialog.update()

    def progress(done: int, total: int) -> None:
        state["done"], state["total"] = done, total

    async def watch() -> None:  # the bar follows the download (the thread only writes the numbers)
        while not task.done():
            total = state["total"]
            bar.value = state["done"] / total if total else None
            show(t("upd_downloading", done=_mb(state["done"]), total=_mb(total) or "…"))
            await asyncio.sleep(0.5)

    try:
        folder = await asyncio.to_thread(android_update.cache_folder)
        task = asyncio.ensure_future(asyncio.to_thread(
            android_update.download, st.apk_url, folder, st.apk_sha256, st.apk_size, progress,
            lambda: _running.get("cancel", False)))
        await asyncio.gather(task, watch())
        path = task.result()
    except android_update.UpdateError as err:
        _running.clear()
        if err.code == "upd_cancelled" or closed:
            return
        bar.value = 0
        show(t(err.code, error=err.detail, mb=err.detail), error=True)
        browser.visible = True
        cancel.content = t("close")
        with contextlib.suppress(RuntimeError):
            dialog.update()
        return
    except Exception as err:  # noqa: BLE001 - not Android after all, or the bridge failed: the browser then
        _running.clear()
        show(t("upd_failed", error=str(err) or type(err).__name__), error=True)
        browser.visible = True
        with contextlib.suppress(RuntimeError):
            dialog.update()
        return
    _running.clear()
    if closed:
        return
    bar.value = 1

    async def install(_e=None) -> None:
        try:
            if not await asyncio.to_thread(android_update.can_install):
                show(t("upd_permission"))
                action.content = t("upd_install")
                await asyncio.to_thread(android_update.open_permission)
                return  # back from the settings, the same button installs
            await asyncio.to_thread(android_update.install, path)
            show(t("upd_confirm"))
        except Exception as err:  # noqa: BLE001
            show(t("upd_failed", error=str(err) or type(err).__name__), error=True)
            browser.visible = True
            with contextlib.suppress(RuntimeError):
                dialog.update()

    action.on_click = install
    action.visible = True
    cancel.content = t("close")
    show(t("upd_ready"))
    await install()


def _mb(n: int) -> str:
    return f"{n / (1024 * 1024):.0f}" if n else ""
