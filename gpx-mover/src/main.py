"""Entry point of APRS GPX Mover (`flet run` / `flet build` start here)."""

import flet as ft

from gpx_mover.ui import main

if __name__ == "__main__":
    ft.run(main)
