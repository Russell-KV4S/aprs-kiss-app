"""Cut the aprs.fi symbol set (github.com/michalsiman/aprs-symbols, a fork of hessu/aprs-symbols) into one PNG
per symbol, for the station icons on the map.

    python3 tools/aprs_symbols.py PATH/TO/aprs-symbols/png

Each sheet (aprs-symbols-64-0/1/2.png: primary table, alternate table, overlay characters) is 16 × 6 symbols
of 64 px, in the order of their character from "!" (33). The pieces go to src/aprs_kiss_app/aprs_symbols/
as p/XX.png, s/XX.png and o/XX.png, XX the character's code in hex ("3e" is ">"); empty places are left out.
"""

import pathlib
import shutil
import sys

from PIL import Image

SIZE = 64
OUT = pathlib.Path(__file__).resolve().parents[1] / "src" / "aprs_kiss_app" / "aprs_symbols"
TABLES = {0: "p", 1: "s", 2: "o"}


def main(source: str) -> None:
    src = pathlib.Path(source)
    if OUT.exists():
        shutil.rmtree(OUT)
    count = 0
    for sheet, folder in TABLES.items():
        image = Image.open(src / f"aprs-symbols-{SIZE}-{sheet}.png").convert("RGBA")
        (OUT / folder).mkdir(parents=True)
        for index in range(94):  # "!" to "~"
            x, y = index % 16 * SIZE, index // 16 * SIZE
            piece = image.crop((x, y, x + SIZE, y + SIZE))
            if piece.getbbox() is None:
                continue
            piece.save(OUT / folder / f"{33 + index:02x}.png", optimize=True)
            count += 1
    copyright_file = src.parent / "COPYRIGHT.md"
    if copyright_file.exists():
        shutil.copy(copyright_file, OUT / "COPYRIGHT.md")
    print(f"{count} symbols in {OUT}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ".")
