#!/bin/sh
# Brings the reader's code from its working folder into this repository: sh scripts/sync-reader.sh /d/manuscript-reader
# Code only: pictures, readings, models and settings stay on the reader's computer.
set -e
from="$1"; to="$(cd "$(dirname "$0")/.." && pwd)/manuscript-reader"
[ -f "$from/reader/server.py" ] || { echo "No reader in $from"; exit 1; }
for d in app reader tools tests cloud; do rm -rf "$to/$d"; cp -r "$from/$d" "$to/$d"; done
cp "$from"/*.bat "$to"/
rm -rf "$to/app/art" "$to/app/paper"                                   # cut from the collection: tools/art.py makes them
find "$to" -name __pycache__ -type d -prune -exec rm -rf {} +
rm -f "$to"/tools/cloudflared.exe
