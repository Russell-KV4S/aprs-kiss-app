"""`aprs-gpx-mover`: the window (or, with --web, a page in the browser)."""

from __future__ import annotations

import argparse

import flet as ft

from . import ui
from .ui import main


def run() -> None:
    p = argparse.ArgumentParser(prog="aprs-gpx-mover", description=__doc__)
    p.add_argument("--web", action="store_true", help="serve it as a web page instead of a window")
    p.add_argument("--port", type=int, default=8550, help="the web page's port (with --web)")
    p.add_argument("gpx", nargs="*", help="GPX files to load at the start")
    args = p.parse_args()
    ui.OPEN_AT_START.extend(args.gpx)
    if args.web:
        ft.run(main, view=ft.AppView.WEB_BROWSER, port=args.port)
    else:
        ft.run(main)


if __name__ == "__main__":
    run()
