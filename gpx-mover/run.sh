#!/bin/sh
# Start APRS GPX Mover (macOS, Linux): makes its Python environment (.venv) the first time, installs it again
# when pyproject.toml changed, then starts it. Arguments go to the program:
#   ./run.sh                     the window
#   ./run.sh race.gpx            with a GPX file loaded
#   ./run.sh --web --port 8550   as a web page
#   ./run.sh --rebuild           make the environment again from scratch
set -eu

cd "$(dirname "$0")"
VENV=.venv
STAMP="$VENV/.installed"

if [ "${1:-}" = "--rebuild" ]; then
    shift
    rm -rf "$VENV"
fi

# A Python 3.10 or newer (Flet needs it); on a Mac the system's python3 is 3.9, Homebrew's are newer.
python_ok() {
    "$1" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null
}

find_python() {
    # 3.12 first: what APRS & Packet itself is built with; then newer, then older ones; Homebrew's folders too
    for name in ${PYTHON:-} python3.12 python3.13 python3.11 python3.10 python3.14 python3 python; do
        for p in "$name" "/opt/homebrew/bin/$name" "/usr/local/bin/$name"; do
            if command -v "$p" >/dev/null 2>&1 && python_ok "$p"; then
                command -v "$p"
                return 0
            fi
        done
    done
    return 1
}

if [ -x "$VENV/bin/python" ] && ! python_ok "$VENV/bin/python"; then
    echo "The environment's Python is older than 3.10: making it again"
    rm -rf "$VENV"
fi

if [ ! -x "$VENV/bin/python" ]; then
    if ! PY=$(find_python); then
        echo "Python 3.10 or newer is needed (Flet needs it)." >&2
        echo "  macOS:  brew install python@3.12" >&2
        echo "  Debian, Ubuntu, Raspberry Pi OS:  sudo apt install python3 python3-venv" >&2
        echo "Or name one: PYTHON=/path/to/python3.12 ./run.sh" >&2
        exit 1
    fi
    echo "Making the environment with $PY ($("$PY" --version 2>&1))"
    "$PY" -m venv "$VENV"
fi

# what to install: the window; the web page too when asked for (--web) or installed once already
EXTRA=desktop
grep -q web "$STAMP" 2>/dev/null && EXTRA="desktop,web"
for arg in "$@"; do
    if [ "$arg" = "--web" ]; then EXTRA="desktop,web"; fi
done

# installed again when pyproject.toml is newer than the last install, or the web part is wanted and missing
if [ ! -f "$STAMP" ] || [ pyproject.toml -nt "$STAMP" ] || [ "$(cat "$STAMP")" != "$EXTRA" ]; then
    echo "Installing (the first time takes a while)..."
    "$VENV/bin/python" -m pip install --quiet --upgrade pip
    "$VENV/bin/python" -m pip install --quiet -e ".[$EXTRA]"
    echo "$EXTRA" > "$STAMP"
fi

exec "$VENV/bin/aprs-gpx-mover" "$@"
