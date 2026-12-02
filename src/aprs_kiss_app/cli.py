"""`aprs-kiss` command (pip/pipx install).

    aprs-kiss [--start MODE]

--start MODE: what runs after the start, for this run only (the app's own setting is kept):
last, tracker, digi, igate, digigate, bbs. The same can be set by APRS_KISS_START.
"""

import sys

import flet as ft

from aprs_kiss_core.startmode import MODES

from .app import main


def run() -> None:
    if any(a in ("-h", "--help") for a in sys.argv[1:]):
        print(__doc__.strip().replace("last, tracker, digi, igate, digigate, bbs", ", ".join(MODES)))
        return
    ft.run(main)
