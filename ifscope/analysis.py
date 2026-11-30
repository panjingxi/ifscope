"""Semantic model of the image: what files exist, what the boot script does,
which resource manager provides which path, and in what order."""
from __future__ import annotations

import posixpath
import re
import shlex
from dataclasses import dataclass, field
from typing import Optional

from . import knowledge as K
from .model import Buildfile, Entry, ScriptStep


@dataclass
class PathFact:
    """Why a path is (or isn't) available at a point in the boot."""

    available: bool
    how: str = ""  # 'ifs', 'procnto', 'provider', 'symlink', 'pragma', 'late-provider', 'external'
    step: Optional[int] = None  # providing step index
    detail: str = ""


@dataclass
class Edge:
    src: int  # step index of provider
    dst: int  # step index of consumer (waitfor/reopen/command)
    path: str
    kind: str  # 'waitfor' | 'reopen' | 'exec' | 'late'


@dataclass
class Analysis:
    bf: Buildfile
    resolved: bool = False
    files: dict = field(default_factory=dict)  # target -> [Entry]
    paths: set = field(default_factory=set)  # every concrete path in the IFS (files, dirs, links)
    dirs: set = field(default_factory=set)
    links: dict = field(default_factory=dict)  # IFS symlink path -> destination
    host_dirs: dict = field(default_factory=dict)  # target dir -> Entry for recursive host dirs
    path_dirs: list = field(default_factory=list)
    lib_dirs: list = field(default_factory=list)
    procmgr_links: list = field(default_factory=list)  # (step_idx, link_path, src)
    edges: list = field(default_factory=list)
    step_info: dict = field(default_factory=dict)  # idx -> dict(resolved=..., waits=...)
    external_roots: list = field(default_factory=list)  # (step_idx, prefix) for runtime filesystems

    # ------------------------------------------------------------------
    @property
    def entries(self):
        return [e for e in self.bf.entries if e.kind != "bootstrap"]

    def exists_in_ifs(self, path: str) -> bool:
        path = posixpath.normpath(path)
        if path in self.paths or path in self.dirs:
            return True
        for d in self.host_dirs:
            if path.startswith(d.rstrip("/") + "/"):
                return True  # inside a recursively imported host directory (unknown contents)
        return False

    def resolve_links(self, path: str, upto_step: Optional[int] = None, depth: int = 0) -> list:
        """Return candidate real paths for ``path`` after IFS and procmgr symlinks."""
        out = [posixpath.normpath(path)]
        if depth > 8:
            return out
        for link, dest in list(self.links.items()):
            if path == link or path.startswith(link.rstrip("/") + "/"):
                rest = path[len(link):]
                base = dest if dest.startswith("/") else posixpath.join(posixpath.dirname(link), dest)
                out.extend(self.resolve_links(posixpath.normpath(base + rest), upto_step, depth + 1))
        for idx, link, src in self.procmgr_links:
            if upto_step is not None and idx >= upto_step:
                continue
            if path == link or path.startswith(link.rstrip("/") + "/"):
                rest = path[len(link.rstrip("/")):]
                out.extend(self.resolve_links(posixpath.normpath(src.rstrip("/") + rest), upto_step, depth + 1))
        return list(dict.fromkeys(out))

    def path_fact(self, path: str, at_step: int) -> PathFact:
        """Is ``path`` available when step ``at_step`` runs?"""
        cands = self.resolve_links(path, at_step)
        late = None
        for p in cands:
            if self.exists_in_ifs(p):
                return PathFact(True, "ifs", detail=p)
            for pat in K.PROCNTO_PATHS:
                if re.fullmatch(pat, p):
                    return PathFact(True, "procnto", detail=p)
            for pat in self.bf.pragma_provides:
                if p == pat or re.fullmatch(pat, p):
                    return PathFact(True, "pragma", detail=pat)
            for idx in sorted(self.step_info):
                for pat in self.step_info[idx]["provides"]:
                    if re.fullmatch(pat, p):
                        if idx < at_step:
                            return PathFact(True, "provider", step=idx, detail=pat)
                        if late is None:
                            late = PathFact(False, "late-provider", step=idx, detail=pat)
        if late:
            return late
        return PathFact(False, "", detail=path)

    def is_external(self, path: str, at_step: int) -> bool:
        """True if ``path`` lives on a filesystem mounted or linked at runtime."""
        for p in self.resolve_links(path, at_step):
            for idx, prefix in self.external_roots:
                if idx < at_step and (p == prefix or p.startswith(prefix.rstrip("/") + "/")):
                    return True
        return False


def _norm_list(value: str) -> list:
    return [posixpath.normpath(p) for p in value.split(":") if p]


def _parse_helper_lines(text: str) -> list:
    """Extract (argv, background) commands from a small shell script."""
    cmds = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        for part in re.split(r"\s*(?:;|&&|\|\||\|)\s*", line):
            part = re.sub(r"\s[0-9]?>{1,2}\s*&?\S+", " ", " " + part).strip()  # drop redirections
            if not part:
                continue
            bg = part.endswith("&")
            part = part.rstrip("&").strip()
            try:
                toks = shlex.split(part)
            except ValueError:
                toks = part.split()
            while toks and toks[0] in ("if", "then", "else", "elif", "do", "while", "until", "!", "{", "exec", "nohup"):
                toks.pop(0)
            while toks and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", toks[0]):
                toks.pop(0)
            if not toks or toks[0] in K.SHELL_WORDS or toks[0].startswith("$") or toks[0].startswith("("):
                if toks and toks[0] == "waitfor":
                    pass
                else:
                    continue
            cmds.append((toks, bg))
    return cmds


def analyze(bf: Buildfile, resolved: bool = False) -> Analysis:
    a = Analysis(bf=bf, resolved=resolved)
    # ---- the file system --------------------------------------------------
    for e in a.entries:
        a.files.setdefault(e.target, []).append(e)
        if e.kind == "link":
            a.links[e.target] = e.spec_host
            a.paths.add(e.target)
        elif e.kind == "dir":
            a.dirs.add(e.target)
        else:
            a.paths.add(e.target)
            if e.soname_target:
                a.paths.add(e.soname_target)
            if e.host_is_dir:
                a.host_dirs[e.target] = e
                a.dirs.add(e.target)
        # every parent is a directory
        d = posixpath.dirname(e.target)
        while d and d != "/":
            a.dirs.add(d)
            d = posixpath.dirname(d)
    a.dirs.add("/")
    # bootstrap executables land in /proc/boot (or the prefix)
    bs = bf.bootstrap
    if bs:
        for exe in bs.executables:
            a.paths.add("/proc/boot/" + exe.name.rsplit("/", 1)[-1])
        a.dirs.add("/proc/boot")
    env = dict(bs.env) if bs else {}
    a.path_dirs = _norm_list(env.get("PATH", "")) or list(K.DEFAULT_PATH)
    a.lib_dirs = _norm_list(env.get("LD_LIBRARY_PATH", "")) or list(K.DEFAULT_LIBPATH)

    # ---- the boot script: providers, helpers, symlinks ----------------------
    inline_by_target = {e.target: e for e in a.entries if e.kind in ("inline", "script")}
    for step in bf.script_steps:
        info = {"provides": [], "inner": [], "waits": [], "inner_waits": [], "helper": None}
        a.step_info[step.index] = info
        if step.kind == "internal":
            if step.name == "procmgr_symlink" and len(step.argv) >= 3:
                src, link = step.argv[1], step.argv[2]
                if not src.startswith("/"):
                    src = posixpath.normpath(posixpath.join(posixpath.dirname(link.rstrip("/")) or "/", src))
                a.procmgr_links.append((step.index, posixpath.normpath(link), posixpath.normpath(src)))
            if step.name in ("waitfor", "reopen") and len(step.argv) >= 2:
                info["waits"].append(step.argv[1])
            continue
        if step.kind != "command":
            continue
        argv = step.argv
        inner = []
        name = argv[0]
        base = name.rsplit("/", 1)[-1]
        # sh -c "..." / ksh -c "..."
        if base in K.SHELLS and "-c" in argv:
            i = argv.index("-c")
            if i + 1 < len(argv):
                inner.extend(_parse_helper_lines(argv[i + 1]))
        # ksh /proc/boot/helper.sh   or   /proc/boot/helper.sh
        script_target = None
        if base in K.SHELLS:
            for arg in argv[1:]:
                if not arg.startswith("-"):
                    script_target = arg
                    break
        elif name.startswith("/") and name in inline_by_target:
            script_target = name
        elif not name.startswith("/"):
            for d in a.path_dirs:
                cand = posixpath.join(d, name)
                if cand in inline_by_target and inline_by_target[cand].kind == "inline":
                    script_target = cand
                    break
        if script_target:
            st = script_target if script_target.startswith("/") else None
            if st is None:
                for d in a.path_dirs:
                    if posixpath.join(d, script_target) in inline_by_target:
                        st = posixpath.join(d, script_target)
                        break
            if st and st in inline_by_target:
                info["helper"] = st
                step.helper_script = st
                inner.extend(_parse_helper_lines(inline_by_target[st].inline or ""))
        info["inner"] = inner
        step.inner_commands = [i[0] for i in inner]
        provides = list(K.provides_for(name, argv))
        for toks, _bg in inner:
            provides.extend(K.provides_for(toks[0], toks))
            if toks[0] == "waitfor" and len(toks) > 1:
                info["inner_waits"].append(toks[1])
        info["provides"] = list(dict.fromkeys(provides))
        step.provides = info["provides"]
        # runtime filesystems
        for toks in [argv] + [t for t, _ in inner]:
            b = toks[0].rsplit("/", 1)[-1]
            if b in ("fs-nfs3", "fs-cifs", "mount", "mount_ifs") or b.startswith("devb-"):
                for pat in K.provides_for(toks[0], toks):
                    if pat.endswith("(/.*)?") and not pat.startswith("/dev"):
                        prefix = pat[: -len("(/.*)?")].replace("\\", "")
                        a.external_roots.append((step.index, prefix))
    # procmgr_symlink to runtime-mounted locations count as external roots too
    for idx, link, src in a.procmgr_links:
        if not a.exists_in_ifs(src):
            a.external_roots.append((idx, link))

    # ---- dependency edges ---------------------------------------------------------
    for step in bf.script_steps:
        info = a.step_info.get(step.index)
        if not info:
            continue
        for w in info["waits"]:
            fact = a.path_fact(w, step.index)
            kind = "reopen" if step.name == "reopen" else "waitfor"
            if fact.step is not None:
                a.edges.append(Edge(fact.step, step.index, w, kind if fact.available else "late"))
        for w in info.get("inner_waits", []):
            # waits inside a helper script: usually satisfied by the helper itself
            if any(re.fullmatch(p, w) for p in info["provides"]):
                continue
            fact = a.path_fact(w, step.index)
            if fact.step is not None and fact.available:
                a.edges.append(Edge(fact.step, step.index, w, "waitfor"))
    return a


def find_command(a: Analysis, name: str, at_step: int, path_dirs: Optional[list] = None):
    """Locate a script command in the image.

    Returns (status, path) where status is one of
    'found', 'off-path', 'external', 'missing'.
    """
    dirs = path_dirs or a.path_dirs
    if name.startswith("/"):
        for p in a.resolve_links(name, at_step):
            if a.exists_in_ifs(p):
                return "found", p
        if a.is_external(name, at_step):
            return "external", name
        return "missing", name
    for d in dirs:
        cand = posixpath.join(d, name)
        for p in a.resolve_links(cand, at_step):
            if a.exists_in_ifs(p):
                return "found", p
    # elsewhere in the image?
    for t in sorted(a.paths):
        if t.rsplit("/", 1)[-1] == name:
            return "off-path", t
    for d in dirs:
        if a.is_external(posixpath.join(d, name), at_step):
            return "external", posixpath.join(d, name)
    return "missing", name
