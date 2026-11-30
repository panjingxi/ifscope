#!/usr/bin/env python3
"""Create a *synthetic* host sysroot for the example buildfiles.

ifscope's shared-library checks read real ELF metadata (DT_NEEDED, DT_SONAME,
PT_INTERP, e_machine). A QNX SDP isn't needed to run ifscope, so the demos
use metadata-only ELF stubs generated here instead of proprietary QNX
binaries. Sizes are padded to plausible values so the inventory's size
estimate looks realistic; the files contain no code.

usage: python scripts/make_sysroot.py [OUT_DIR]   (default: examples/sysroot)
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from ifscope.fakeelf import make_elf  # noqa: E402
from ifscope.parser import parse_file  # noqa: E402

LDQNX = "/usr/lib/ldqnx-64.so.2"
K = 1024

# name -> (soname, needed, size)
LIBS = {
    "ldqnx-64.so.2": ("ldqnx-64.so.2", [], 120 * K),
    "libc.so": ("libc.so.6", [], 780 * K),
    "libgcc_s.so": ("libgcc_s.so.1", ["libc.so.6"], 88 * K),
    "libm.so": ("libm.so.3", ["libc.so.6"], 240 * K),
    "libsocket.so": ("libsocket.so.4", ["libc.so.6"], 170 * K),
    "libslog2.so": ("libslog2.so.1", ["libc.so.6"], 40 * K),
    "libpci.so": ("libpci.so.3", ["libc.so.6"], 60 * K),
    "libcam.so": ("libcam.so.2", ["libc.so.6"], 70 * K),
    "libfdt.so": ("libfdt.so.1", ["libc.so.6"], 45 * K),
}
MODULE_NEEDS = {
    "io-blk.so": ["libc.so.6", "libcam.so.2"],
    "cam-disk.so": ["libc.so.6", "libcam.so.2"],
    "fs-qnx6.so": ["libc.so.6"],
    "fs-dos.so": ["libc.so.6"],
    "devs-": ["libc.so.6", "libsocket.so.4"],
    "mods-fdt": ["libc.so.6", "libsocket.so.4", "libfdt.so.1"],
    "mods-phy_fdt": ["libc.so.6", "libsocket.so.4", "libfdt.so.1"],
    "mods-": ["libc.so.6", "libsocket.so.4"],
    "pci_hw-": ["libc.so.6", "libpci.so.3"],
    "devnp-": ["libc.so.6", "libsocket.so.3"],  # QNX 7.x io-pkt driver
}
PROGRAMS = {
    "slogger2": (["libc.so.6", "libslog2.so.1"], 90 * K),
    "pipe": (["libc.so.6"], 30 * K),
    "mqueue": (["libc.so.6"], 40 * K),
    "random": (["libc.so.6"], 50 * K),
    "pci-server": (["libc.so.6", "libpci.so.3"], 150 * K),
    "io-sock": (["libc.so.6", "libsocket.so.4", "libm.so.3", "libgcc_s.so.1"], 1900 * K),
    "dhcpcd": (["libc.so.6", "libsocket.so.4"], 230 * K),
    "ksh": (["libc.so.6"], 290 * K),
    "mount": (["libc.so.6"], 30 * K),
    "pidin": (["libc.so.6"], 60 * K),
    "slog2info": (["libc.so.6", "libslog2.so.1"], 50 * K),
    "waitfor": (["libc.so.6"], 15 * K),
    "sensord": (["libc.so.6", "libm.so.3", "libslog2.so.1"], 64 * K),
    "telemetryd": (["libc.so.6", "libtelemetry.so.1"], 110 * K),  # libtelemetry deliberately missing
    "io-pkt-v6-hc": (["libc.so.6", "libsocket.so.3"], 1200 * K),  # QNX 7.x binary
}
DEFAULT_PROGRAM = (["libc.so.6"], 80 * K)


def stub_for(host: str, cpu: str, out_root: str):
    name = os.path.basename(host)
    path = os.path.join(out_root, cpu, host)
    machine = cpu
    if name.endswith("_aarch64"):
        machine = "aarch64le"
    if name.startswith("ld"):
        soname, needed, size = LIBS["ldqnx-64.so.2"]
        return make_elf(path, machine=machine, soname=soname, needed=needed, pad=size)
    if name in LIBS:
        soname, needed, size = LIBS[name]
        return make_elf(path, machine=machine, soname=soname, needed=needed, pad=size)
    if name.endswith(".so") or ".so." in name:
        needed = ["libc.so.6"]
        for prefix, n in MODULE_NEEDS.items():
            if name == prefix or name.startswith(prefix):
                needed = n
                break
        return make_elf(path, machine=machine, soname=name, needed=needed, pad=48 * K)
    if host.startswith("/") or name in ("hosts", "profile"):
        return None
    needed, size = PROGRAMS.get(name.replace("_aarch64", ""), DEFAULT_PROGRAM)
    return make_elf(path, machine=machine, needed=needed, interp=LDQNX, pad=size)


def build(out_root: str, examples_dir: str):
    made = 0
    for fn in sorted(os.listdir(examples_dir)):
        if not fn.endswith(".build"):
            continue
        bf = parse_file(os.path.join(examples_dir, fn))
        cpu = bf.bootstrap.cpu if bf.bootstrap else "x86_64"
        for e in bf.entries:
            if e.kind == "file" and e.spec_host and not os.path.isabs(e.spec_host):
                if stub_for(e.spec_host, cpu, out_root):
                    made += 1
    return made


if __name__ == "__main__":
    root = os.path.dirname(HERE)
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(root, "examples", "sysroot")
    n = build(out, os.path.join(root, "examples"))
    print(f"generated {n} ELF stubs under {out}")
