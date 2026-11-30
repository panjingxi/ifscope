#!/usr/bin/env bash
# Regenerate the README screenshots (needs: pip install playwright && playwright install chromium)
set -euo pipefail
cd "$(dirname "$0")/.."
python scripts/make_sysroot.py >/dev/null
mkdir -p out docs/screenshots
python -m ifscope report examples/broken-qemu.build -s examples/sysroot/x86_64 -o out/broken-qemu.html
python -m ifscope report examples/qemu-x86_64.build -s examples/sysroot/x86_64 -o out/qemu-x86_64.html
python -m ifscope report examples/rpi4.build -s examples/sysroot/aarch64le -o out/rpi4.html
python -m ifscope report examples/rpi5.build -s examples/sysroot/aarch64le -o out/rpi5.html
S=scripts/screenshot.py
python $S out/broken-qemu.html docs/screenshots/report-overview.png --width 1280 --height 980
python $S out/broken-qemu.html docs/screenshots/boot-sequence-broken.png --selector "section:nth-of-type(3)"
python $S out/rpi5.html docs/screenshots/boot-sequence-rpi5.png --selector "section:nth-of-type(3)"
python $S out/qemu-x86_64.html docs/screenshots/inventory-qemu.png --selector "section:nth-of-type(4)"
