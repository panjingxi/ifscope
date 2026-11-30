"""ELF inspection with pyelftools (DT_NEEDED, DT_SONAME, PT_INTERP, machine)."""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from typing import Optional

try:  # pyelftools is a soft dependency: everything else works without it
    from elftools.common.exceptions import ELFError
    from elftools.elf.dynamic import DynamicSection
    from elftools.elf.elffile import ELFFile
    HAVE_ELFTOOLS = True
except Exception:  # pragma: no cover
    HAVE_ELFTOOLS = False


@dataclass
class ElfInfo:
    path: str
    machine: str
    elfclass: int
    etype: str
    interp: Optional[str] = None
    soname: Optional[str] = None
    needed: list = field(default_factory=list)
    rpath: list = field(default_factory=list)

    @property
    def is_shared_object(self) -> bool:
        return self.etype == "ET_DYN" and self.interp is None and self.soname is not None

    @property
    def is_dynamic(self) -> bool:
        return bool(self.needed) or self.interp is not None


def is_elf(path: str) -> bool:
    try:
        with open(path, "rb") as fh:
            return fh.read(4) == b"\x7fELF"
    except OSError:
        return False


@lru_cache(maxsize=4096)
def read_elf(path: str) -> Optional[ElfInfo]:
    if not HAVE_ELFTOOLS or not is_elf(path):
        return None
    try:
        with open(path, "rb") as fh:
            elf = ELFFile(fh)
            info = ElfInfo(path=path, machine=elf["e_machine"], elfclass=elf.elfclass,
                           etype=elf["e_type"])
            for seg in elf.iter_segments():
                if seg["p_type"] == "PT_INTERP":
                    info.interp = seg.get_interp_name()
            for sec in elf.iter_sections():
                if isinstance(sec, DynamicSection):
                    for tag in sec.iter_tags():
                        if tag.entry.d_tag == "DT_NEEDED":
                            info.needed.append(tag.needed)
                        elif tag.entry.d_tag == "DT_SONAME":
                            info.soname = tag.soname
                        elif tag.entry.d_tag in ("DT_RPATH", "DT_RUNPATH"):
                            info.rpath.extend(getattr(tag, "rpath", getattr(tag, "runpath", "")).split(":"))
            return info
    except (ELFError, OSError, KeyError, ValueError, AttributeError):
        return None
