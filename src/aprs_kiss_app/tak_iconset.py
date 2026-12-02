"""Our APRS symbols as an icon set for ATAK / WinTAK (issue #44): a ZIP with iconset.xml and the pictures.

Imported into a TAK client once (ATAK: Import › Local SD, or open the file; WinTAK: drag it onto the map), it
lets "TAK on the network" draw each APRS station with the same symbol as our map – the events name the picture
(takgate.icon_path). The folders are the set's groups: Primary (table /), Alternate (table \\) and Overlay
(alternate symbols with an overlay character that mean something of their own, such as I& iGate, drawn
together into one picture).
"""

from __future__ import annotations

import io
import zipfile
from importlib import resources

from aprs_kiss_core import takgate

from .symbols import picture

_CODES = [chr(c) for c in range(33, 127)]


def _overlaid(base: bytes, overlay: bytes) -> bytes:
    """The overlay character drawn over the symbol, as on our map."""
    from PIL import Image  # noqa: PLC0415 – only when the set is made

    img = Image.open(io.BytesIO(base)).convert("RGBA")
    top = Image.open(io.BytesIO(overlay)).convert("RGBA").resize(img.size)
    img.alpha_composite(top)
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def iconset_xml() -> str:
    uid = takgate.ICONSET_UID
    return ("<?xml version='1.0' encoding='UTF-8' standalone='yes'?>\n"
            f'<iconset version="1" name="{takgate.ICONSET_NAME.replace("&", "&amp;")}" uid="{uid}" '
            f'defaultGroup="{takgate.ICONSET_GROUPS["/"]}" skipResize="false"/>\n')  # ATAK's own names


def build() -> bytes:
    """The icon set ZIP: every symbol our map has a picture for."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("iconset.xml", iconset_xml())
        for table, group in takgate.ICONSET_GROUPS.items():
            for code in _CODES:
                pic = picture(table, code)
                if pic:
                    zf.writestr(f"{group}/{takgate.icon_file(table, code)}", pic[0])
        for sym in takgate.OVERLAID:
            pic = picture(sym[0], sym[1])
            if pic and pic[1]:
                zf.writestr(f"{takgate.ICONSET_OVERLAY}/{takgate.icon_file(sym[0], sym[1])}",
                            _overlaid(pic[0], pic[1]))
        try:  # where the pictures come from and their licences travel with them
            notice = resources.files("aprs_kiss_app").joinpath("aprs_symbols/COPYRIGHT.md").read_bytes()
            zf.writestr("COPYRIGHT.md", notice)
        except (FileNotFoundError, OSError):
            pass
    return out.getvalue()
