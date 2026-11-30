"""Generate tiny, valid ELF64 files with chosen DT_NEEDED / DT_SONAME / PT_INTERP.

Used by the test-suite and the demo "fake sysroot" so that ifscope's shared
library analysis can be exercised without a QNX SDP installation. The files
contain no code; they only carry the metadata ifscope (and readelf) inspect.
"""
from __future__ import annotations

import os
import struct
from typing import Optional

EM = {"x86_64": 62, "aarch64le": 183}


def make_elf(path: str, *, machine: str = "x86_64", needed=(), soname: Optional[str] = None,
             interp: Optional[str] = None, etype: str = "dyn", pad: int = 0) -> str:
    """Write an ELF64 little-endian file to ``path`` and return the path."""
    strtab = b"\x00"
    offsets = {}

    def add(s: str) -> int:
        nonlocal strtab
        if s not in offsets:
            offsets[s] = len(strtab)
            strtab += s.encode() + b"\x00"
        return offsets[s]

    dyn = []
    for n in needed:
        dyn.append((1, add(n)))  # DT_NEEDED
    if soname:
        dyn.append((14, add(soname)))  # DT_SONAME
    shstr = b"\x00"
    names = {}
    for n in (".interp", ".dynstr", ".dynamic", ".text", ".shstrtab"):
        names[n] = len(shstr)
        shstr += n.encode() + b"\x00"

    ehsize, phentsize, shentsize = 64, 56, 64
    phnum = 2 + (1 if interp else 0)  # PT_LOAD, PT_DYNAMIC, [PT_INTERP]
    off = ehsize + phentsize * phnum
    interp_b = (interp.encode() + b"\x00") if interp else b""
    interp_off = off
    off += len(interp_b)
    off = (off + 7) & ~7
    dynstr_off = off
    off += len(strtab)
    off = (off + 7) & ~7
    dynamic_off = off
    dyn_entries = dyn + [(5, dynstr_off), (10, len(strtab)), (0, 0)]  # DT_STRTAB, DT_STRSZ, DT_NULL
    dynamic_b = b"".join(struct.pack("<qQ", t, v) for t, v in dyn_entries)
    off += len(dynamic_b)
    text_off = off
    text_b = b"\x00" * pad
    off += len(text_b)
    shstr_off = off
    off += len(shstr)
    off = (off + 7) & ~7
    shoff = off
    sections = [
        (0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    ]
    idx_dynstr = None
    if interp:
        sections.append((names[".interp"], 1, 2, interp_off, interp_off, len(interp_b), 0, 0, 1, 0))
    idx_dynstr = len(sections)
    sections.append((names[".dynstr"], 3, 2, dynstr_off, dynstr_off, len(strtab), 0, 0, 1, 0))
    sections.append((names[".dynamic"], 6, 3, dynamic_off, dynamic_off, len(dynamic_b), idx_dynstr, 0, 8, 16))
    sections.append((names[".text"], 1, 6, text_off, text_off, len(text_b), 0, 0, 16, 0))
    shstrndx = len(sections)
    sections.append((names[".shstrtab"], 3, 0, 0, shstr_off, len(shstr), 0, 0, 1, 0))
    shnum = len(sections)
    total = shoff + shnum * shentsize

    e_type = {"exec": 2, "dyn": 3, "rel": 1}[etype]
    ident = b"\x7fELF" + bytes([2, 1, 1, 0]) + b"\x00" * 8
    ehdr = ident + struct.pack("<HHIQQQIHHHHHH", e_type, EM[machine], 1, 0, ehsize, shoff, 0,
                               ehsize, phentsize, phnum, shentsize, shnum, shstrndx)
    phdrs = b""
    if interp:
        phdrs += struct.pack("<IIQQQQQQ", 3, 4, interp_off, interp_off, interp_off, len(interp_b), len(interp_b), 1)
    phdrs += struct.pack("<IIQQQQQQ", 1, 5, 0, 0, 0, total, total, 0x1000)  # PT_LOAD
    phdrs += struct.pack("<IIQQQQQQ", 2, 6, dynamic_off, dynamic_off, dynamic_off, len(dynamic_b), len(dynamic_b), 8)

    buf = bytearray(total)
    buf[0:len(ehdr)] = ehdr
    buf[ehsize:ehsize + len(phdrs)] = phdrs
    buf[interp_off:interp_off + len(interp_b)] = interp_b
    buf[dynstr_off:dynstr_off + len(strtab)] = strtab
    buf[dynamic_off:dynamic_off + len(dynamic_b)] = dynamic_b
    buf[shstr_off:shstr_off + len(shstr)] = shstr
    sh = b"".join(struct.pack("<IIQQQQIIQQ", n, t, fl, addr, o, sz, link, info, al, es)
                  for (n, t, fl, addr, o, sz, link, info, al, es) in sections)
    buf[shoff:shoff + len(sh)] = sh
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(bytes(buf))
    return path
