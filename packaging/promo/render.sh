#!/bin/bash
# render.sh lang v w h out
D=$(cd "$(dirname "$0")" && pwd)
google-chrome --headless=new --disable-gpu --hide-scrollbars --user-data-dir=$D/../chrome-flyer --force-device-scale-factor=2 \
  --window-size=$3,$4 --virtual-time-budget=3000 --screenshot=$D/$5 "file://$D/flyer.html?lang=$1&v=$2" >/dev/null 2>&1
