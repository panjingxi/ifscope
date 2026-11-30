"""Resolve buildfile host paths the way mkifs does (search=, -r rootdir, QNX_TARGET)."""
from __future__ import annotations

import os
import re
from typing import Optional

from . import knowledge as K
from .elfinfo import read_elf
from .model import Buildfile, Entry
from .parser import _unquote, expand_vars


class Resolver:
    """Find host files for buildfile entries.

    Search order (mkifs reference, "MKIFS_PATH" and "-r rootdir"):
      1. absolute paths are used as-is;
      2. relative paths containing '/' are tried relative to ``cd=`` / the buildfile dir;
      3. each directory of the entry's ``search=`` attribute;
      4. each ``--search`` directory given to ifscope (flat directories);
      5. each ``--root`` directory (and ``$QNX_TARGET``) expanded with the
         default ``${PROCESSOR}/{sbin,usr/sbin,boot/sys,bin,...}`` layout.
    """

    def __init__(self, bf: Buildfile, search: Optional[list] = None, roots: Optional[list] = None,
                 qnx_target: Optional[str] = None, env: Optional[dict] = None):
        self.bf = bf
        self.search = [os.path.abspath(s) for s in (search or [])]
        self.roots = [os.path.abspath(r) for r in (roots or [])]
        self.qnx_target = qnx_target
        self.env = dict(os.environ)
        self.env.update(env or {})
        cpu = bf.bootstrap.cpu if bf.bootstrap else self.env.get("PROCESSOR", "x86_64")
        self.env["PROCESSOR"] = cpu
        self.env["PROCESSOR_BASE"] = K.processor_base(cpu)
        if qnx_target:
            self.env["QNX_TARGET"] = qnx_target
        self.env.setdefault("PFS", ":")
        self.base_dir = os.path.dirname(os.path.abspath(bf.path))
        self.default_dirs = []
        for root in self.roots + ([qnx_target] if qnx_target else []):
            for sub in K.ROOT_SUBDIRS:
                self.default_dirs.append(os.path.join(root, self.env["PROCESSOR"], sub))
            self.default_dirs.append(os.path.join(root, self.env["PROCESSOR_BASE"], "boot/sys"))
            self.default_dirs.append(os.path.join(root, self.env["PROCESSOR"], "lib/dll/pci"))
        self.enabled = bool(self.search or self.default_dirs)

    def _expand(self, s: str) -> str:
        return expand_vars(s, self.env, set())

    def candidates(self, entry: Entry, host: str) -> list:
        host = self._expand(_unquote(host))
        cd = entry.attrs.get("cd")
        base = self._expand(_unquote(cd.value)) if cd is not None and cd.value else self.base_dir
        if not os.path.isabs(base):
            base = os.path.join(self.base_dir, base)
        out = []
        if os.path.isabs(host):
            return [host]
        if "/" in host:
            out.append(os.path.join(base, host))
        s = entry.attrs.get("search")
        if s is not None and s.value:
            for d in re.split(r"[:;]", self._expand(_unquote(s.value))):
                if not d or "${" in d:
                    continue
                d = d if os.path.isabs(d) else os.path.join(base, d)
                out.append(os.path.join(d, host))
        for d in self.search + self.default_dirs:
            out.append(os.path.join(d, host))
        return out

    def resolve(self, entry: Entry) -> Optional[str]:
        if entry.kind not in ("file",) or not entry.spec_host:
            return None
        for c in self.candidates(entry, entry.spec_host):
            if os.path.exists(c):
                return c
        return None

    def run(self):
        """Resolve every host file, record size and ELF metadata on the entries."""
        for e in self.bf.entries:
            if e.kind == "inline" or e.kind == "script":
                e.size = len((e.inline or "").encode())
                continue
            if e.kind != "file":
                continue
            if not self.enabled and not (e.spec_host and os.path.isabs(e.spec_host)):
                continue
            p = self.resolve(e)
            if not p:
                continue
            e.host_path = p
            if os.path.isdir(p):
                e.host_is_dir = True
                total = 0
                for root, _dirs, files in os.walk(p):
                    for f in files:
                        try:
                            total += os.path.getsize(os.path.join(root, f))
                        except OSError:
                            pass
                e.size = total
                continue
            try:
                e.size = os.path.getsize(p)
            except OSError:
                e.size = None
            info = read_elf(p)
            if info:
                e.elf = info
                if info.soname and e.attr("autolink", True) is not False and info.soname != e.basename:
                    d = e.target.rsplit("/", 1)[0] or "/"
                    e.soname_target = (d.rstrip("/") + "/" + info.soname)
        # bootstrap executables
        return self

    def resolve_name(self, name: str) -> Optional[str]:
        """Resolve a bare program name (used for bootstrap executables)."""
        for d in self.search + self.default_dirs:
            c = os.path.join(d, name)
            if os.path.exists(c):
                return c
        return None
