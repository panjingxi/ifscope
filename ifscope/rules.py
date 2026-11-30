"""Lint rules for QNX 8.0 IFS buildfiles.

Each rule has a stable ID, a default severity, a category and a reference to
the QNX 8.0 documentation it is derived from. Parse-time rules (IFS001-IFS008,
IFS011-IFS013, IFS021, IFS063, IFS070, IFS205, IFS206) are emitted by the
parser; the rest run here over the semantic :class:`~ifscope.analysis.Analysis`.
"""
from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass
from typing import Callable, Iterable, Optional

from . import knowledge as K
from .analysis import Analysis, analyze, find_command
from .model import SEVERITY_RANK, Diagnostic, Loc


@dataclass
class Rule:
    id: str
    severity: str
    title: str
    category: str
    doc: str
    func: Optional[Callable] = None


RULES: dict = {}


def _register(id, severity, title, category, doc=K.DOC_MKIFS, func=None):
    RULES[id] = Rule(id, severity, title, category, doc, func)


# Parse-time rules (documented here so `ifscope rules` lists them)
_register("IFS001", "error", "Unbalanced braces / unterminated inline file", "syntax")
_register("IFS002", "error", "Unterminated attribute list", "syntax")
_register("IFS003", "warning", "Unknown or misused mkifs attribute", "syntax")
_register("IFS004", "warning", "Multiple attribute groups on one line", "syntax")
_register("IFS005", "error", "Spaces around '=' in an attribute", "syntax")
_register("IFS006", "warning", "Comment '#' not preceded by a space", "syntax")
_register("IFS007", "error", "Inline content on the same line as '{'", "syntax")
_register("IFS008", "error", "Inline file closed mid-line by an unescaped '}'", "syntax")
_register("IFS011", "error", "Bootfile is not the first file specification", "boot")
_register("IFS012", "error", "More than one bootfile", "boot")
_register("IFS013", "error", "'physical=' is not implemented", "boot")
_register("IFS021", "info", "Multiple +script files are merged", "script")
_register("IFS063", "error", "Included buildfile missing or circular", "syntax")
_register("IFS070", "warning", "Backslash used as a path separator", "portability")
_register("IFS205", "warning", "Shell syntax not supported by startup scripts", "script")
_register("IFS206", "warning", "Invalid startup-script modifier", "script")


def rule(id, severity, title, category, doc=K.DOC_MKIFS):
    def deco(fn):
        _register(id, severity, title, category, doc, fn)
        return fn
    return deco


def D(rule_id, message, loc, hint="", severity=None):
    return Diagnostic(rule_id, severity or RULES[rule_id].severity, message, loc, hint)


# ---------------------------------------------------------------------------
# boot / bootstrap
# ---------------------------------------------------------------------------

@rule("IFS010", "error", "Missing [virtual=] bootfile", "boot")
def r_missing_virtual(a: Analysis):
    if a.bf.bootstrap is None:
        loc = Loc(a.bf.path, 1)
        if a.bf.script_entries:
            yield D("IFS010", "buildfile has a startup script but no [virtual=cpu,bootfile] bootstrap; the image won't boot",
                    loc, hint="add e.g. [virtual=x86_64,multiboot] boot = { startup-x86 ; procnto-smp-instr } as the first entry")
        else:
            yield D("IFS010", "no [virtual=...] bootfile: this builds a non-bootable image filesystem",
                    loc, hint="ignore if this is a secondary IFS; otherwise add a bootstrap block", severity="info")


@rule("IFS014", "error", "Bootstrap must start with startup-* and end with procnto", "boot")
def r_bootstrap_order(a: Analysis):
    bs = a.bf.bootstrap
    if not bs:
        return
    exes = bs.executables
    if not exes:
        yield D("IFS014", "bootstrap block has no executables", bs.loc,
                hint="list startup-<board> first and procnto-smp-instr last")
        return
    if not exes[0].name.rsplit("/", 1)[-1].startswith("startup-"):
        yield D("IFS014", f"first bootstrap executable is '{exes[0].name}', expected a startup-* program",
                exes[0].loc, hint="the QNX OS startup executable for your board must come first")
    last = exes[-1].name.rsplit("/", 1)[-1]
    if not last.startswith("procnto"):
        yield D("IFS014", f"last bootstrap executable is '{exes[-1].name}', expected procnto",
                exes[-1].loc, hint="procnto-smp-instr must be the last bootstrap executable")
    elif last != "procnto-smp-instr":
        yield D("IFS014", f"'{last}': QNX 8.0 ships the kernel as procnto-smp-instr", exes[-1].loc,
                hint="use procnto-smp-instr", severity="warning")


@rule("IFS015", "warning", "Unknown bootfile or CPU", "boot")
def r_bootfile(a: Analysis):
    bs = a.bf.bootstrap
    if not bs:
        return
    if bs.cpu not in K.BOOTFILES:
        yield D("IFS015", f"unknown CPU '{bs.cpu}' in virtual= (QNX 8.0 targets: x86_64, aarch64le)", bs.loc,
                hint="use [virtual=x86_64,<bootfile>] or [virtual=aarch64le,<bootfile>]")
    elif bs.bootfile not in K.BOOTFILES[bs.cpu]:
        valid = ", ".join(sorted(K.BOOTFILES[bs.cpu]))
        yield D("IFS015", f"bootfile '{bs.bootfile}' isn't a standard {bs.cpu} bootfile", bs.loc,
                hint=f"standard {bs.cpu} bootfiles: {valid} (custom .boot files on MKIFS_PATH are fine)")
    if not bs.cpu_explicit:
        yield D("IFS015", f"virtual= doesn't name a CPU; mkifs falls back to $PROCESSOR or x86_64", bs.loc,
                hint="be explicit, e.g. [virtual=aarch64le,raw]", severity="info")


@rule("IFS022", "warning", "Bootable image without a startup script", "script")
def r_no_script(a: Analysis):
    if a.bf.bootstrap and not a.bf.script_entries:
        yield D("IFS022", "bootable image has no [+script] startup script; procnto will start nothing",
                a.bf.bootstrap.loc, hint="add [+script] .script = { ... } with your drivers and a shell")


# ---------------------------------------------------------------------------
# file table
# ---------------------------------------------------------------------------

@rule("IFS020", "error", "Duplicate target path", "files")
def r_duplicates(a: Analysis):
    for target, entries in a.files.items():
        if len(entries) < 2:
            continue
        strict = [e for e in entries if e.attr("dupignore") is not True]
        if len(strict) >= 2:
            first = strict[0]
            for e in strict[1:]:
                yield D("IFS020", f"duplicate target path '{target}' (first defined on line {first.loc.line})",
                        e.loc, hint="remove one entry, or mark the overridable one with [+dupignore]")
        else:
            kept = entries[0] if not strict else strict[0]
            for e in entries:
                if e is not kept:
                    yield D("IFS020", f"'{target}' is defined more than once; this entry is ignored (+dupignore)",
                            e.loc, severity="info")


PERMS_RE = re.compile(r"^(\*|[0-7]{1,4}|([ugoa]*[-+=][rwxsgt]*)(,[ugoa]*[-+=][rwxsgt]*)*)$")


def _octal_perms(spec: str) -> Optional[int]:
    if spec and re.fullmatch(r"[0-7]{1,4}", spec):
        return int(spec, 8)
    return None


@rule("IFS030", "warning", "World-writable file or directory", "security")
def r_world_writable(a: Analysis):
    for e in a.entries:
        for key in ("perms", "dperms"):
            v = e.attr(key)
            if v is None:
                continue
            o = _octal_perms(v)
            sym_ow = bool(re.search(r"(^|,)[ug]*[oa]*o[ugoa]*[+=][rxst]*w|(^|,)[+=][rxst]*w|(^|,)a[+=][rxst]*w", v))
            if (o is not None and o & 0o002) or (o is None and sym_ow):
                if e.kind == "link":
                    continue
                yield D("IFS030", f"'{e.target}' is world-writable ({key}={v})", e.loc,
                        hint="drop the 'other' write bit (e.g. 0755 / 0644) unless this is intentional")


@rule("IFS031", "info", "Inline files without explicit perms/uid/gid depend on the build host", "reproducibility")
def r_inline_host_dependent(a: Analysis):
    affected = [e for e in a.entries if e.kind == "inline"
                and ("perms" not in e.attrs or e.attr("perms") == "*")]
    if affected:
        names = ", ".join(e.target for e in affected[:4]) + (" ..." if len(affected) > 4 else "")
        yield D("IFS031",
                f"{len(affected)} inline file(s) have no explicit perms: they get 0666 on Linux/macOS hosts "
                f"but 0644 on Windows hosts ({names})", affected[0].loc,
                hint="add [perms=0644] (or 0755 for scripts) so images are identical on every build host")
    no_owner = [e for e in a.entries if e.kind in ("inline", "script")
                and ("uid" not in e.attrs or e.attr("uid") == "*")]
    if no_owner:
        yield D("IFS031",
                f"{len(no_owner)} inline file(s) are owned by the uid/gid of whoever runs mkifs "
                f"(0 on Windows hosts)", no_owner[0].loc,
                hint="set [uid=0 gid=0] before inline files for reproducible ownership")


@rule("IFS032", "info", "setuid/setgid executables", "security")
def r_setuid(a: Analysis):
    for e in a.entries:
        v = e.attr("perms")
        o = _octal_perms(v) if v else None
        if (o is not None and o & 0o6000) or (v and re.search(r"[+=][rwx]*[sg]", v or "")):
            owner = e.attr("uid")
            msg = f"'{e.target}' is setuid/setgid (perms={v})"
            hint = "confirm it's required by your security policy (QNX System Security Guide)"
            if owner not in ("0",):
                msg += " and its owner isn't pinned to uid=0"
                hint += "; pin the owner with [uid=0 gid=0]"
            yield D("IFS032", msg, e.loc, hint=hint)


@rule("IFS033", "error", "Invalid perms/uid/gid value", "files")
def r_invalid_values(a: Analysis):
    seen = set()
    for e in a.entries:
        for key, at in e.attrs.items():
            if (key, at.loc) in seen:
                continue
            seen.add((key, at.loc))
            v = at.value
            if key in ("perms", "dperms") and v is not None and not PERMS_RE.match(v):
                yield D("IFS033", f"invalid {key} spec '{v}'", at.loc,
                        hint="use an octal number (0755), '*' or a symbolic mode like u=rwx,go=rx")
            if key in ("uid", "gid") and v is not None and not re.fullmatch(r"\*|\d+", v):
                yield D("IFS033", f"invalid {key} '{v}': must be a number or '*'", at.loc,
                        hint="mkifs takes numeric ids; names aren't resolved")
            if key == "mtime" and v and v != "*" and not re.fullmatch(r"\d{4}-\d\d-\d\d-\d\d:\d\d:\d\d", v):
                yield D("IFS033", f"invalid mtime '{v}'", at.loc, hint="use '*' or YYYY-MM-DD-HH:MM:SS (UTC)")
            if key == "autoso" and v and v not in ("n", "none", "l", "list", "a", "add"):
                yield D("IFS033", f"invalid autoso '{v}'", at.loc, hint="autoso takes none, list or add")
            if key == "sha256" and v and not re.fullmatch(r"[0-9a-fA-F]{64}", v):
                yield D("IFS033", "sha256= must be 64 hex digits", at.loc)
            if key == "sha512" and v and not re.fullmatch(r"[0-9a-fA-F]{128}", v):
                yield D("IFS033", "sha512= must be 128 hex digits", at.loc)


@rule("IFS061", "error", "IFS symlink used as a path component", "files")
def r_link_component(a: Analysis):
    for link in a.links:
        for e in a.entries:
            if e.target.startswith(link.rstrip("/") + "/"):
                yield D("IFS061", f"'{e.target}' goes through the [type=link] symlink '{link}'; mkifs doesn't resolve symlinks",
                        e.loc, hint=f"use the real directory path instead of '{link}'")


HOT_LINKS = {"/tmp", "/bin", "/sbin", "/lib", "/usr/lib", "/usr/bin", "/usr/sbin", "/lib/dll", "/etc", "/var"}


@rule("IFS062", "info", "[type=link] on a frequently used path", "performance")
def r_hot_links(a: Analysis):
    for e in a.entries:
        if e.kind == "link" and e.target in HOT_LINKS:
            hint = "use 'procmgr_symlink <dest> <link>' early in the startup script; it's resolved by the procnto path manager"
            if e.target == "/tmp" and (e.spec_host or "").startswith("/dev/shmem"):
                hint += "; for production, QNX recommends devb-ram mounted at /tmp rather than /dev/shmem"
            yield D("IFS062", f"[type=link] {e.target} lives in the IFS, so every open() through it pays a full path lookup",
                    e.loc, hint=hint)


@rule("IFS071", "info", "Undefined buildfile variable", "portability")
def r_unknown_vars(a: Analysis):
    for v in sorted(a.bf.unknown_vars):
        yield D("IFS071", f"variable '${{{v}}}' is not set in ifscope's environment", Loc(a.bf.path, 1),
                hint=f"set {v} when running ifscope (e.g. source qnxsdp-env.sh) so host paths resolve")


# ---------------------------------------------------------------------------
# startup script
# ---------------------------------------------------------------------------

def _script_path_dirs(a: Analysis):
    """Yield (step, PATH dirs in effect) honouring global and per-command PATH=."""
    current = list(a.path_dirs)
    for s in a.bf.script_steps:
        if s.kind == "env" and "PATH" in s.env:
            current = [posixpath.normpath(p) for p in s.env["PATH"].split(":") if p]
        dirs = current
        if "PATH" in s.env and s.kind != "env":
            dirs = [posixpath.normpath(p) for p in s.env["PATH"].split(":") if p]
        yield s, dirs


@rule("IFS201", "error", "Script runs a program that isn't in the image", "script")
def r_missing_command(a: Analysis):
    for s, dirs in _script_path_dirs(a):
        if s.kind != "command":
            continue
        status, where = find_command(a, s.name, s.index, dirs)
        if status == "missing":
            yield D("IFS201", f"'{s.name}' is started by the script but isn't in the image", s.loc,
                    hint=f"add '{s.name}' to the buildfile (e.g. /proc/boot/{s.name.rsplit('/', 1)[-1]}={s.name.rsplit('/', 1)[-1]}) "
                         f"or start it from a filesystem mounted earlier")
        elif status == "external":
            yield D("IFS201", f"'{s.name}' isn't in the image; it must come from a filesystem mounted/linked at runtime ({where})",
                    s.loc, hint="fine if that filesystem is guaranteed to be up; otherwise add it to the IFS", severity="info")
        elif status == "off-path":
            yield D("IFS202", f"'{s.name}' is in the image at '{where}', but that directory isn't on PATH",
                    s.loc, hint=f"use the full path '{where}' or add '{posixpath.dirname(where)}' to PATH in the bootstrap block")


_register("IFS202", "warning", "Program in image but not on PATH", "script")


@rule("IFS203", "warning", "Helper script runs a program that isn't in the image", "script")
def r_helper_missing(a: Analysis):
    for s, dirs in _script_path_dirs(a):
        if s.kind != "command":
            continue
        info = a.step_info.get(s.index) or {}
        reported = set()
        for toks, _bg in info.get("inner", []):
            name = toks[0]
            if name in K.SHELL_WORDS or name in reported or name in K.INTERNAL_COMMANDS - {"waitfor"}:
                continue
            if "$" in name or name.startswith("."):
                continue
            status, _w = find_command(a, name, s.index, dirs)
            if status == "missing":
                reported.add(name)
                where = f"helper script {info['helper']}" if info.get("helper") else "the 'sh -c' command"
                if name == "waitfor":
                    yield D("IFS203", f"{where} calls 'waitfor', but inside a shell script that's the external "
                            f"/bin/waitfor utility (not the procnto built-in) and it isn't in the image", s.loc,
                            hint="add /bin/waitfor=waitfor to the buildfile")
                    continue
                yield D("IFS203", f"'{name}' (run by {where}) isn't in the image", s.loc,
                        hint=f"add '{name}' to the buildfile or guard it in the script")


@rule("IFS041", "warning", "waitfor/reopen on a path nothing creates", "boot-order")
def r_waitfor(a: Analysis):
    for s in a.bf.script_steps:
        if s.kind != "internal" or s.name not in ("waitfor", "reopen"):
            continue
        if len(s.argv) < 2:
            if s.name == "waitfor":
                yield D("IFS041", "waitfor without a path", s.loc, hint="usage: waitfor <path> [seconds]")
            continue
        path = s.argv[1]
        fact = a.path_fact(path, s.index)
        if fact.available:
            continue
        if fact.how == "late-provider":
            prov = a.bf.script_steps[fact.step]
            yield D("IFS042", f"{s.name} {path}: it's created by '{prov.name}' on line {prov.loc.line}, which starts later; "
                    f"the boot stalls for the full timeout here",
                    s.loc, hint=f"move '{prov.name}' above this {s.name}")
            continue
        if a.is_external(path, s.index):
            continue
        yield D("IFS041", f"{s.name} {path}: no driver or file in this image creates that path, so boot stalls "
                f"{'until the timeout' if s.name == 'waitfor' else 'for up to 5 s'}", s.loc,
                hint="start the resource manager that registers it first, fix the path, or annotate a custom "
                     "driver with '# ifscope: provides=" + path + "'")
        if s.name == "waitfor" and len(s.argv) >= 3 and not re.fullmatch(r"\d+(\.\d)?", s.argv[2]):
            pass
    for s in a.bf.script_steps:
        if s.kind == "internal" and s.name in ("waitfor", "reopen") and len(s.argv) >= 3:
            if not re.fullmatch(r"\d+(\.\d)?", s.argv[2]):
                yield D("IFS046", f"invalid {s.name} timeout '{s.argv[2]}'", s.loc,
                        hint="seconds with at most one decimal place, e.g. 5 or 2.5")


_register("IFS042", "error", "waitfor before the driver that creates the path", "boot-order")
_register("IFS046", "warning", "Invalid waitfor/reopen timeout", "boot-order")


@rule("IFS043", "warning", "Foreground shell blocks the rest of the script", "boot-order")
def r_foreground_shell(a: Analysis):
    cmds = [s for s in a.bf.script_steps if s.kind in ("command", "internal")]
    for s in a.bf.script_steps:
        if s.kind != "command" or s.background:
            continue
        base = s.name.rsplit("/", 1)[-1]
        if base not in K.SHELLS:
            continue
        operands = [x for x in s.argv[1:] if not x.startswith("-")]
        if "-c" in s.argv or operands:
            continue  # runs a command/script and exits
        later = [c for c in cmds if c.index > s.index]
        if later:
            yield D("IFS043", f"interactive '{s.name}' runs in the foreground; the {len(later)} script line(s) after it never run",
                    s.loc, hint="append '&' (e.g. [+session] ksh &) or move it to the end of the script")


@rule("IFS044", "info", "Session shell without a controlling terminal", "boot-order")
def r_session(a: Analysis):
    reopened = False
    for s in a.bf.script_steps:
        if s.kind == "internal" and s.name == "reopen":
            reopened = True
        if s.kind == "command" and s.modifiers.get("session") and s.name.rsplit("/", 1)[-1] in K.SHELLS and not reopened:
            yield D("IFS044", f"[+session] {s.name} starts before any 'reopen', so it uses procnto's default console",
                    s.loc, hint="add 'reopen /dev/ser1' (or your console device) before starting the shell")


@rule("IFS045", "info", "procmgr_symlink to a path that doesn't exist yet", "boot-order")
def r_procmgr_symlink(a: Analysis):
    for s in a.bf.script_steps:
        if s.kind == "internal" and s.name == "procmgr_symlink":
            if len(s.argv) != 3:
                yield D("IFS045", "procmgr_symlink takes exactly two arguments: src_path link_path", s.loc, severity="error")
                continue
            idx, link, src = next(x for x in a.procmgr_links if x[0] == s.index)
            fact = a.path_fact(src, s.index)
            if not fact.available and not a.is_external(src, s.index):
                yield D("IFS045", f"procmgr_symlink target '{src}' isn't in the image or created before this line",
                        s.loc, hint="fine if a filesystem mounted later provides it; otherwise fix the source path")


# ---------------------------------------------------------------------------
# runtime linker & shared libraries
# ---------------------------------------------------------------------------

def _libs_in_image(a: Analysis):
    """Map library name -> list of target paths (incl. SONAME aliases)."""
    libs = {}
    for e in a.entries:
        if e.kind not in ("file", "link"):
            continue
        names = {e.basename}
        if e.elf is not None and e.elf.soname:
            names.add(e.elf.soname)
        for n in names:
            libs.setdefault(n, []).append(e)
    return libs


def _lib_stem(name: str) -> str:
    return name.split(".so", 1)[0] + ".so" if ".so" in name else name


def _lookup_lib(a: Analysis, libs: dict, needed: str):
    if needed in libs:
        return libs[needed]
    stem = _lib_stem(needed)
    out = []
    for n, es in libs.items():
        for e in es:
            # autolink: an unresolved 'libfoo.so' entry becomes libfoo.so.N on the target
            if (e.elf is None or not e.elf.soname) and _lib_stem(n) == stem:
                out.append(e)
    return out


@rule("IFS050", "error", "Runtime linker missing or not at the expected path", "libraries")
def r_runtime_linker(a: Analysis):
    interps = {}
    for e in a.entries:
        if e.elf is not None and e.elf.interp:
            interps.setdefault(e.elf.interp, e)
    ldqnx = [e for e in a.entries if e.basename.startswith("ldqnx")]
    has_libc = any(e.basename.startswith("libc.so") for e in a.entries)
    last_step = len(a.bf.script_steps) + 1
    if not interps and has_libc and not ldqnx:
        e = next(e for e in a.entries if e.basename.startswith("libc.so"))
        yield D("IFS050", "image ships libc.so but no runtime linker (ldqnx-64.so.2); dynamically linked programs won't start",
                e.loc, hint="add /usr/lib/ldqnx-64.so.2=ldqnx-64.so.2 (or include it in /proc/boot and procmgr_symlink it)")
        return
    wanted = dict(interps)
    if not wanted and ldqnx:
        wanted = {K.RUNTIME_LINKER: ldqnx[0]}
    for interp, e in wanted.items():
        fact = a.path_fact(interp, last_step)
        if fact.available:
            # available, but maybe only after dynamic programs were already started
            link_steps = [idx for idx, link, _src in a.procmgr_links if link == interp]
            if fact.how in ("ifs", "procnto", "pragma") and not link_steps:
                continue
            if link_steps:
                first = min(link_steps)
                early = [s for s in a.bf.script_steps if s.kind == "command" and s.index < first]
                dyn = []
                for s in early:
                    status, where = find_command(a, s.name, s.index)
                    ents = a.files.get(where, [])
                    if ents and ents[0].elf is not None and ents[0].elf.interp:
                        dyn.append(s)
                for s in dyn[:3]:
                    yield D("IFS051", f"'{s.name}' is dynamically linked but starts before 'procmgr_symlink ... {interp}' "
                            f"(line {a.bf.script_steps[first].loc.line})", s.loc,
                            hint="create the runtime-linker symlink at the very top of the startup script")
            continue
        yield D("IFS050", f"programs expect the runtime linker at '{interp}', but nothing in the image provides it",
                e.loc, hint=f"add '{interp}=ldqnx-64.so.2' or 'procmgr_symlink /proc/boot/ldqnx-64.so.2 {interp}' "
                            "at the top of the startup script")


_register("IFS051", "error", "Dynamic program started before the runtime linker symlink", "libraries")


@rule("IFS052", "error", "Shared library needed (DT_NEEDED) but missing from the image", "libraries")
def r_needed(a: Analysis):
    libs = _libs_in_image(a)
    reported = set()
    for e in a.entries:
        if e.elf is None or e.attr("raw") is True:
            continue
        for need in e.elf.needed:
            found = _lookup_lib(a, libs, need)
            if not found:
                key = (need, e.target)
                if key in reported:
                    continue
                reported.add(key)
                yield D("IFS052", f"'{e.target}' needs '{need}' (DT_NEEDED) but it isn't in the image",
                        e.loc, hint=f"add '{need}' to the buildfile (e.g. /lib/{need}={need}) or use [autoso=add] on the binary")
                continue
            dirs = set(a.lib_dirs) | {posixpath.normpath(p) for p in e.elf.rpath if p}
            if not any(posixpath.dirname(f.target) in dirs or posixpath.dirname(f.soname_target or "") in dirs for f in found):
                where = found[0].target
                yield D("IFS055", f"'{need}' (needed by '{e.basename}') is at '{where}', which isn't on LD_LIBRARY_PATH "
                        f"({':'.join(a.lib_dirs)})", e.loc,
                        hint=f"move it to a library directory or add '{posixpath.dirname(where)}' to LD_LIBRARY_PATH on the procnto line")


_register("IFS055", "warning", "Needed library isn't on LD_LIBRARY_PATH", "libraries")


@rule("IFS053", "error", "Binary built for the wrong CPU", "libraries")
def r_arch(a: Analysis):
    bs = a.bf.bootstrap
    if not bs or bs.cpu not in K.ELF_MACHINE:
        return
    want = K.ELF_MACHINE[bs.cpu]
    for e in a.entries:
        if e.elf is not None and e.elf.machine != want and e.attr("raw") is not True:
            got = K.ELF_MACHINE_PRETTY.get(e.elf.machine, e.elf.machine)
            yield D("IFS053", f"'{e.target}' is an {got} ELF but the image targets {bs.cpu}", e.loc,
                    hint=f"point the buildfile/search path at the {bs.cpu} build (e.g. $QNX_TARGET/{bs.cpu}/...)")


@rule("IFS054", "warning", "Host file not found", "files")
def r_host_missing(a: Analysis):
    if not a.resolved:
        return
    for e in a.entries:
        if e.kind == "file" and e.host_path is None and e.spec_host:
            if "${" in e.spec_host:
                continue
            optional = e.attr("optional") is True
            yield D("IFS054", f"host file '{e.spec_host}' for '{e.target}' wasn't found on the search path",
                    e.loc, hint="check --search/--root/QNX_TARGET or the [search=] attribute"
                    + ("; it's +optional so mkifs only warns" if optional else "; mkifs will stop with an error"),
                    severity="info" if optional else None)


@rule("IFS056", "info", "Shared library that nothing in the image needs", "size")
def r_unused_lib(a: Analysis):
    if not a.resolved:
        return
    elfs = [e for e in a.entries if e.elf is not None]
    if not elfs:
        return
    unresolved_bins = [e for e in a.entries if e.kind == "file" and e.host_path is None]
    if unresolved_bins:
        return  # can't prove a library is unused with an incomplete picture
    needed = set()
    for e in elfs:
        needed.update(e.elf.needed)
    for e in elfs:
        if not e.basename.startswith("lib") or "/dll" in e.target:
            continue
        names = {e.basename, e.elf.soname or ""}
        if not names & needed and not any(_lib_stem(n) == _lib_stem(e.basename) for n in needed):
            yield D("IFS056", f"'{e.target}' isn't needed by any binary in the image ({_fmt_size(e.size)})", e.loc,
                    hint="remove it to shrink the IFS, unless it's loaded with dlopen() or used by programs outside the image")


def _fmt_size(n):
    if n is None:
        return "size unknown"
    for unit in ("B", "KiB", "MiB"):
        if n < 1024 or unit == "MiB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


# ---------------------------------------------------------------------------
# QNX 7.x -> 8.0 migration
# ---------------------------------------------------------------------------

@rule("IFS401", "error", "Component discontinued in QNX 8.0", "migration", K.DOC_MIGRATION_BSP)
def r_removed(a: Analysis):
    for s in a.bf.script_steps:
        if s.kind != "command":
            continue
        names = [s.name] + [t[0][0] for t in (a.step_info.get(s.index) or {}).get("inner", [])]
        for n in names:
            b = n.rsplit("/", 1)[-1]
            if b in K.REMOVED_COMMANDS:
                yield D("IFS401", f"'{b}' doesn't exist in QNX 8.0", s.loc, hint=K.REMOVED_COMMANDS[b])
    for e in a.entries:
        if e.basename in K.REMOVED_COMMANDS:
            yield D("IFS401", f"'{e.basename}' doesn't exist in QNX 8.0", e.loc, hint=K.REMOVED_COMMANDS[e.basename])
        if e.target in K.REMOVED_FILES:
            yield D("IFS401", f"'{e.target}': {K.REMOVED_FILES[e.target]}", e.loc, hint="remove this entry")
        for pat, why in K.REMOVED_LIB_PATTERNS:
            if re.fullmatch(pat, e.basename):
                yield D("IFS402", f"'{e.basename}': {why}", e.loc,
                        hint="replace with the matching devs-*.so driver and load it with io-sock -d <name>")


_register("IFS402", "error", "io-pkt driver/module in a QNX 8.0 image", "migration", K.DOC_MIGRATION_BSP)


@rule("IFS403", "warning", "AArch64 io-sock without FDT in startup (-u reg|arg)", "migration", K.DOC_MIGRATION_BSP)
def r_fdt(a: Analysis):
    bs = a.bf.bootstrap
    for s in a.bf.script_steps:
        if s.kind == "command" and s.name.rsplit("/", 1)[-1] == "io-sock":
            for arg in s.argv:
                if arg.startswith("dtb=") or ",dtb=" in arg:
                    yield D("IFS403", "io-sock no longer accepts dtb= in QNX 8.0", s.loc, severity="error",
                            hint="drop dtb= and pass the FDT through startup with '-u reg' or '-u arg'")
    if not bs or bs.cpu != "aarch64le" or not bs.executables:
        return
    uses_fdt = any(s.kind == "command" and s.name.rsplit("/", 1)[-1] == "io-sock" and
                   any("fdt" in x for x in s.argv) for s in a.bf.script_steps)
    if not uses_fdt:
        return
    startup = bs.executables[0]
    args = startup.argv[1:]
    ok = any((x == "-u" and i + 1 < len(args) and args[i + 1] in ("reg", "arg")) or x in ("-ureg", "-uarg")
             for i, x in enumerate(args))
    if not ok:
        yield D("IFS403", f"io-sock loads FDT modules but '{startup.name}' isn't given '-u reg' or '-u arg'",
                startup.loc, hint="QNX 8.0 passes the device tree via the startup asinfo; add '-u reg' to the startup line")


@rule("IFS404", "error", "Removed mount options (mntperms/mntuid/mntgid)", "migration", K.DOC_MIGRATION_FS)
def r_mount_opts(a: Analysis):
    for s in a.bf.script_steps:
        if s.kind != "command":
            continue
        cmds = [s.argv] + [t for t, _ in (a.step_info.get(s.index) or {}).get("inner", [])]
        for argv in cmds:
            for x in argv[1:]:
                for opt in K.REMOVED_MOUNT_OPTIONS:
                    if re.search(rf"(^|[,\s]){opt}=", x):
                        yield D("IFS404", f"'{opt}' was removed in QNX 8.0 ({argv[0]})", s.loc,
                                hint="use perms=/dperms=/fperms=/uid=/gid= options or chmod/chown the mountpoint")


@rule("IFS405", "warning", "chkqnx6fs run unconditionally at boot", "migration", K.DOC_MIGRATION_FS)
def r_chkqnx6fs(a: Analysis):
    for s in a.bf.script_steps:
        if s.kind == "command" and s.name.rsplit("/", 1)[-1] == "chkqnx6fs":
            yield D("IFS405", "chkqnx6fs runs on every boot; it can fail after an OS upgrade if fs-qnx6.so is newer",
                    s.loc, hint="run it conditionally (e.g. only after an unclean shutdown)")


@rule("IFS406", "info", "procnto option ignored in QNX 8.0", "migration", K.DOC_MIGRATION_KERNEL)
def r_procnto_opts(a: Analysis):
    bs = a.bf.bootstrap
    if not bs or not bs.executables:
        return
    p = bs.executables[-1]
    for x in p.argv[1:]:
        if re.fullmatch(r"-n\d*", x):
            yield D("IFS406", "procnto -n (lazy stack allocation) is ignored in QNX 8.0", p.loc, hint="remove -n")


# ---------------------------------------------------------------------------
# engine
# ---------------------------------------------------------------------------

def run_rules(a: Analysis, disabled: Iterable = (), only: Iterable = ()) -> list:
    disabled = set(disabled) | set(a.bf.pragmas_disable_file)
    only = set(only)
    diags = list(a.bf.diagnostics)
    for r in RULES.values():
        if r.func is None:
            continue
        diags.extend(r.func(a) or [])
    out = []
    seen = set()
    for d in diags:
        if d.rule_id in disabled or (only and d.rule_id not in only):
            continue
        line_dis = a.bf.pragmas_disable_line.get((d.loc.file, d.loc.line), set())
        if d.rule_id in line_dis or "all" in line_dis:
            continue
        key = (d.rule_id, d.loc.file, d.loc.line, d.message)
        if key in seen:
            continue
        seen.add(key)
        out.append(d)
    out.sort(key=lambda d: (d.loc.file != a.bf.path, d.loc.file, d.loc.line, -SEVERITY_RANK[d.severity], d.rule_id))
    return out


def lint(bf, resolved=False, disabled=(), only=()):
    a = analyze(bf, resolved=resolved)
    return a, run_rules(a, disabled, only)
