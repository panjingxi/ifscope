#!/usr/bin/env bash
# Lint the three clean example images against the synthetic sysroot.
set -e
cd "$(dirname "$0")/.."
[ -d examples/sysroot ] || python scripts/make_sysroot.py >/dev/null
ifscope lint examples/qemu-x86_64.build --search examples/sysroot/x86_64     | tail -n 1
ifscope lint examples/rpi4.build        --search examples/sysroot/aarch64le  | tail -n 1
ifscope lint examples/rpi5.build        --search examples/sysroot/aarch64le  | tail -n 1
