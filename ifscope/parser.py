"""A tolerant parser for QNX 8.0 ``mkifs`` buildfiles.

The parser follows the grammar documented in the QNX SDP 8.0 Utilities
Reference (``mkifs`` > Buildfiles). It never raises on malformed input: syntax
problems become :class:`~ifscope.model.Diagnostic` objects so that the linter
can report everything in one pass, the way a developer wants to see it.
"""
from __future__ import annotations

import os
import posixpath
import re
import shlex
from typing import Optional

from . import knowledge as K
from .model import Attr, BootExe, Bootstrap, Buildfile, Diagnostic, Entry, Loc, ScriptStep

PRAGMA_RE = re.compile(r"ifscope:\s*(disable-file|disable|provides)\s*=\s*([^#]+)")
VAR_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)")


class ParseOptions:
    def __init__(self, env: Optional[dict] = None, search_includes: Optional[list] = None):
        self.env = dict(env or {})
        self.search_includes = list(search_includes or [])


# ---------------------------------------------------------------------------
# small lexical helpers
# ---------------------------------------------------------------------------

def _ends_with_continuation(line: str) -> bool:
    s = line.rstrip("\r\n")
    n = len(s) - len(s.rstrip("\\"))
    return n % 2 == 1


def _strip_comment(text: str):
    """Split ``text`` into (code, comment, glued) honouring quotes.

    ``glued`` is True when a ``#`` directly follows a non-blank character,
    which the mkifs reference documents as incorrect.
    """
    in_q = False
    depth = 0
    i = 0
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == '"':
            in_q = not in_q
        elif not in_q and c == "[":
            depth += 1
        elif not in_q and c == "]" and depth:
            depth -= 1
        elif c == "#" and not in_q and depth == 0:
            glued = i > 0 and not text[i - 1].isspace()
            return text[:i], text[i + 1:], glued
        i += 1
    return text, None, False


def _split_attr_tokens(body: str, with_quotes: bool = False):
    toks, quoted, cur, q, in_q, i = [], [], "", False, False, 0
    while i < len(body):
        c = body[i]
        if c == "\\" and i + 1 < len(body):
            cur += body[i + 1]
            i += 2
            continue
        if c == '"':
            in_q = not in_q
            q = True
            i += 1
            continue
        if c.isspace() and not in_q:
            if cur or q:
                toks.append(cur)
                quoted.append(q)
                cur, q = "", False
        else:
            cur += c
        i += 1
    if cur or q:
        toks.append(cur)
        quoted.append(q)
    return (toks, quoted) if with_quotes else toks


def _find_close_bracket(text: str, start: int) -> int:
    in_q = False
    i = start
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == '"':
            in_q = not in_q
        elif c == "]" and not in_q:
            return i
        i += 1
    return -1


def _unquote(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] == '"':
        return s[1:-1]
    return s


def _split_spec(spec: str):
    """Split ``target=host`` at the first unquoted ``=``."""
    in_q = False
    for i, c in enumerate(spec):
        if c == '"':
            in_q = not in_q
        elif c == "=" and not in_q:
            return spec[:i].strip(), spec[i + 1:].strip()
    return None, spec.strip()


def expand_vars(value: str, env: dict, unknown: set) -> str:
    def rep(m):
        name = m.group(1) or m.group(2)
        if name in env:
            return env[name]
        unknown.add(name)
        return m.group(0)

    return VAR_RE.sub(rep, value)


# ---------------------------------------------------------------------------
# attribute parsing
# ---------------------------------------------------------------------------

def parse_attr_body(body: str, loc: Loc, diags: list) -> list:
    tokens, quoted = _split_attr_tokens(body, with_quotes=True)
    attrs = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        # "perms = 0755" / "perms =0755" -> spaces around '='
        if i + 1 < len(tokens) and (tokens[i + 1] == "=" or tokens[i + 1].startswith("=")) and re.fullmatch(r"\??[A-Za-z_]\w*", tok):
            # joined form for recovery
            value = tokens[i + 1][1:] if tokens[i + 1] != "=" else (tokens[i + 2] if i + 2 < len(tokens) else "")
            diags.append(Diagnostic(
                "IFS005", "error",
                f"spaces around '=' in attribute '{tok}' — mkifs treats these as separate attributes",
                loc, hint=f"write it as [{tok}={value}] (no spaces around '=')"))
            attrs.append(Attr(tok.lstrip("?"), "=", value, loc, tok.startswith("?"), raw=f"{tok}={value}"))
            i += 3 if tokens[i + 1] == "=" else 2
            continue
        cond = tok.startswith("?")
        t = tok[1:] if cond else tok
        if t[:1] in "+-" and "=" not in t:
            attrs.append(Attr(t[1:], t[0], None, loc, cond, raw=tok))
        elif "=" in t:
            name, value = t.split("=", 1)
            if value == "" and not quoted[i] and i + 1 < len(tokens) and name in K.VALUE_ATTRS:
                diags.append(Diagnostic(
                    "IFS005", "error",
                    f"spaces after '=' in attribute '{name}=' — the value '{tokens[i + 1]}' is parsed as another attribute",
                    loc, hint=f"write it as [{name}={tokens[i + 1]}]"))
                value = tokens[i + 1]
                i += 1
            attrs.append(Attr(name, "=", value, loc, cond, raw=tok))
        else:
            attrs.append(Attr(t, "=", "", loc, cond, raw=tok))
        i += 1
    return attrs


# ---------------------------------------------------------------------------
# main parser
# ---------------------------------------------------------------------------

class _State:
    def __init__(self):
        self.attrs: dict = {}

    def apply(self, attrs, into=None):
        target = self.attrs if into is None else into
        for a in attrs:
            if a.conditional and a.name in target:
                continue
            target[a.name] = a
        return target


class Parser:
    def __init__(self, path: str, text: Optional[str] = None, options: Optional[ParseOptions] = None):
        self.root_path = path
        self.options = options or ParseOptions()
        self.bf = Buildfile(path=path)
        self.state = _State()
        self.include_stack: list = []
        self.virtual_consumed = False
        self._first_file_seen = False
        self._root_text = text
        self.env = dict(os.environ)
        self.env.update(self.options.env)

    # -- public ---------------------------------------------------------------
    def parse(self) -> Buildfile:
        text = self._root_text
        if text is None:
            with open(self.root_path, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        # Pre-scan: is this a bootable image? (affects the default prefix)
        self.bf.bootable = bool(re.search(r"\[[^\]]*\b(virtual|physical)=", text))
        cpu = None
        m = re.search(r"\bvirtual=\"?([A-Za-z0-9_]+)[,/]", text)
        if m:
            cpu = m.group(1)
        self.env.setdefault("PROCESSOR", cpu or self.env.get("PROCESSOR") or "x86_64")
        if cpu:
            self.env["PROCESSOR"] = cpu
        self.env["PROCESSOR_BASE"] = K.processor_base(self.env["PROCESSOR"])
        self.env.setdefault("PFS", ":")
        self._parse_text(self.root_path, text)
        self._post_checks()
        return self.bf

    # -- internals --------------------------------------------------------------
    def _diag(self, rule, sev, msg, loc, hint="", end_line=None):
        self.bf.diagnostics.append(Diagnostic(rule, sev, msg, loc, hint, end_line))

    def _pragma(self, comment: str, loc: Loc, code_on_line: bool):
        for m in PRAGMA_RE.finditer(comment):
            kind, val = m.group(1), m.group(2).strip()
            items = [v.strip() for v in re.split(r"[,\s]+", val) if v.strip()]
            if kind == "disable-file":
                self.bf.pragmas_disable_file.update(items)
            elif kind == "disable":
                line = loc.line if code_on_line else loc.line + 1
                self.bf.pragmas_disable_line.setdefault((loc.file, line), set()).update(items)
                if code_on_line:
                    continue
                # Also allow the pragma to apply to its own line (block start)
                self.bf.pragmas_disable_line.setdefault((loc.file, loc.line), set()).update(items)
            elif kind == "provides":
                self.bf.pragma_provides.extend(items)

    def _parse_text(self, path: str, text: str):
        lines = text.split("\n")
        self.bf.text_lines[path] = lines
        n = len(lines)
        i = 0
        while i < n:
            start = i
            line = lines[i]
            # line continuation (outside inline files)
            while _ends_with_continuation(line) and i + 1 < n:
                line = line.rstrip("\r\n")[:-1] + " " + lines[i + 1]
                i += 1
            i += 1
            loc = Loc(path, start + 1, 1)
            code, comment, glued = _strip_comment(line)
            if comment is not None:
                self._pragma(comment, loc, bool(code.strip()))
                if glued and code.strip():
                    self._diag("IFS006", "warning",
                               "'#' directly follows text; mkifs requires a space before a comment",
                               Loc(path, start + 1, len(code) + 1),
                               hint="insert a space before '#', or quote the filename if '#' is part of it")
            stripped = code.strip()
            if not stripped:
                continue
            # attributes
            local_attrs = []
            groups = 0
            rest = stripped
            while rest.startswith("["):
                close = _find_close_bracket(rest, 1)
                if close < 0:
                    self._diag("IFS002", "error", "unterminated attribute list: missing ']'", loc,
                               hint="close the attribute list with ']' (escape a literal ']' as '\\]')")
                    rest = ""
                    break
                body = rest[1:close]
                local_attrs.extend(parse_attr_body(body, Loc(path, start + 1, 1), self.bf.diagnostics))
                groups += 1
                rest = rest[close + 1:].strip()
            if groups > 1 and rest:
                self._diag("IFS004", "warning",
                           "multiple attribute groups on one line; combine them in a single pair of brackets",
                           loc, hint="e.g. write [uid=0 gid=0] file instead of [uid=0] [gid=0] file")
            for a in local_attrs:
                a_loc = a.loc
                if a.name not in K.KNOWN_ATTRS:
                    import difflib
                    close = difflib.get_close_matches(a.name, sorted(K.KNOWN_ATTRS), n=1)
                    self._diag("IFS003", "warning", f"unknown mkifs attribute '{a.name}'", a_loc,
                               hint=(f"did you mean '{close[0]}'?" if close else "see the mkifs attribute list in the QNX 8.0 Utilities Reference"))
                elif a.op in "+-" and a.name not in K.BOOLEAN_ATTRS:
                    self._diag("IFS003", "warning", f"'{a.name}' is a value attribute, not a boolean (+/-)", a_loc,
                               hint=f"use {a.name}=<value>")
                elif a.op == "=" and a.name not in K.VALUE_ATTRS:
                    self._diag("IFS003", "warning", f"'{a.name}' is a boolean attribute; use +{a.name} or -{a.name}", a_loc,
                               hint=f"write [+{a.name}]")
            if not rest:
                # attribute-only line: applies to all following files
                self.state.apply(local_attrs)
                continue
            if rest == "}":
                self._diag("IFS001", "error", "unmatched closing brace '}'", loc,
                           hint="an earlier inline file was probably closed early by an unescaped '}' (escape it as '\\}')")
                continue
            # file specification
            lhs, rhs = _split_spec(rest)
            if rhs.startswith("{"):
                after = rhs[1:].strip()
                if after:
                    self._diag("IFS007", "error",
                               "inline file content on the same line as the opening '{'", loc,
                               hint="move the content to the next line; mkifs requires '{' to end the line")
                i = self._read_inline(path, lines, i, lhs, local_attrs, loc, first_content=after)
                continue
            self._add_file_entry(path, lhs, rhs, local_attrs, loc)

    def _effective(self, local_attrs):
        eff = dict(self.state.attrs)
        return self.state.apply(local_attrs, into=eff)

    def _target_for(self, eff: dict, spec_target: Optional[str], host: Optional[str]) -> str:
        name = spec_target if spec_target is not None else (host or "")
        name = _unquote(name)
        name = expand_vars(name, self.env, self.bf.unknown_vars)
        if "\\" in name:
            name = name.replace("\\", "/")
        if spec_target is None:
            name = name.rstrip("/").rsplit("/", 1)[-1] if not name.startswith("/") else name
        if name.startswith("/"):
            return posixpath.normpath(name)
        mount = eff.get("mount").value if "mount" in eff else "/"
        default_prefix = "proc/boot" if self.bf.bootable else ""
        prefix = eff.get("prefix").value if "prefix" in eff else default_prefix
        mount = _unquote(expand_vars(mount or "/", self.env, self.bf.unknown_vars)) or "/"
        prefix = _unquote(expand_vars(prefix or "", self.env, self.bf.unknown_vars))
        p = posixpath.join("/", mount, prefix, name)
        return posixpath.normpath(p)

    def _note_first_spec(self, eff, loc, is_boot):
        if not self._first_file_seen:
            self._first_file_seen = True
            if self.bf.bootable and not is_boot:
                self._diag("IFS011", "error",
                           "the bootfile ([virtual=...]) must be the first file specification in the buildfile",
                           loc, hint="move the [virtual=...] bootstrap block above every other file entry")

    def _add_file_entry(self, path, lhs, rhs, local_attrs, loc):
        eff = self._effective(local_attrs)
        ftype = eff["type"].value if "type" in eff else "file"
        if "include" in eff and eff["include"].op == "+":
            self._include(path, rhs, eff, loc)
            return
        if "virtual" in eff and not self.virtual_consumed and any(a.name in ("virtual", "physical") for a in local_attrs):
            self._diag("IFS014", "error", "the bootstrap ([virtual=...]) must be an inline block: boot = { ... }", loc,
                       hint="write [virtual=cpu,bootfile] boot = { startup-... ; procnto-smp-instr }")
        self._note_first_spec(eff, loc, False)
        if "\\" in rhs and not rhs.startswith("\\\\"):
            self._diag("IFS070", "warning", f"backslash in path '{rhs}'", loc,
                       hint="use forward slashes; the mkifs reference strongly recommends '/' even on Windows hosts")
        kind = {"link": "link", "dir": "dir", "fifo": "fifo"}.get(ftype, "file")
        if ftype not in K.FILE_TYPES:
            self._diag("IFS003", "warning", f"unknown file type '{ftype}'", loc, hint="valid types: link, fifo, file, dir")
        if kind in ("dir",) and lhs is None:
            target = self._target_for(eff, rhs, None)
            host = None
        elif kind == "link":
            if lhs is None:
                self._diag("IFS061", "error", "[type=link] needs the form link_path=target", loc,
                           hint="e.g. [type=link] /bin/sh=/bin/ksh")
                return
            target = self._target_for(eff, lhs, None)
            host = _unquote(rhs)
        else:
            host = expand_vars(_unquote(rhs), self.env, self.bf.unknown_vars)
            target = self._target_for(eff, lhs, rhs)
        e = Entry(kind=kind, target=target, loc=loc, spec_target=lhs, spec_host=host,
                  attrs=eff, local_attrs=list(local_attrs))
        self.bf.entries.append(e)

    def _include(self, path, rhs, eff, loc):
        name = expand_vars(_unquote(rhs), self.env, self.bf.unknown_vars)
        base_dir = os.path.dirname(os.path.abspath(path))
        cands = []
        if os.path.isabs(name):
            cands.append(name)
        else:
            cands.append(os.path.join(base_dir, name))
            if "search" in eff:
                for d in re.split(r"[:;]", expand_vars(_unquote(eff["search"].value or ""), self.env, self.bf.unknown_vars)):
                    if d:
                        cands.append(os.path.join(d if os.path.isabs(d) else os.path.join(base_dir, d), name))
            for d in self.options.search_includes:
                cands.append(os.path.join(d, name))
        found = next((c for c in cands if os.path.isfile(c)), None)
        if not found:
            optional = "optional" in eff and eff["optional"].op == "+"
            self._diag("IFS063", "info" if optional else "error",
                       f"included buildfile '{name}' not found", loc,
                       hint="check the path or the [search=...] attribute; mkifs stops with an error unless +optional")
            return
        real = os.path.realpath(found)
        if real in self.include_stack or real == os.path.realpath(self.root_path):
            self._diag("IFS063", "error", f"circular include of '{name}'", loc,
                       hint="mkifs treats circular inclusion as an error")
            return
        if real in self.bf.included_files:
            self._diag("IFS063", "info", f"'{name}' is included more than once; repeated inclusion is ignored", loc)
            return
        self.bf.included_files.append(real)
        self.include_stack.append(real)
        with open(found, encoding="utf-8", errors="replace") as fh:
            self._parse_text(found, fh.read())
        self.include_stack.pop()

    def _read_inline(self, path, lines, i, lhs, local_attrs, loc, first_content=""):
        """Read inline content starting at line index ``i``; return next index."""
        buf = []
        if first_content:
            buf.append(first_content + "\n")
        n = len(lines)
        j = i
        closed = False
        close_line = None
        while j < n:
            line = lines[j]
            k = 0
            out = []
            while k < len(line):
                c = line[k]
                if c == "\\" and k + 1 < len(line):
                    out.append(line[k:k + 2])  # keep escapes; unescaped later
                    k += 2
                    continue
                if c == "}":
                    closed = True
                    before = "".join(out)
                    after = line[k + 1:]
                    if before.strip():
                        self._diag("IFS008", "error",
                                   "inline file closed in the middle of a line: an unescaped '}' ends the inline file early",
                                   Loc(path, j + 1, k + 1),
                                   hint="escape literal braces inside inline files as '\\}' (e.g. '$\\{VAR\\}' in shell scripts)")
                        buf.append(before)
                    close_line = j + 1
                    j += 1
                    if after.strip():
                        # mkifs continues parsing the rest of the line as buildfile text
                        rest_code, _c, _g = _strip_comment(after)
                        if rest_code.strip():
                            self._diag("IFS001", "error",
                                       f"unexpected text after closing brace: '{rest_code.strip()}'",
                                       Loc(path, j, k + 2))
                    break
                out.append(c)
                k += 1
            if closed:
                break
            buf.append("".join(out) + "\n")
            j += 1
        if not closed:
            self._diag("IFS001", "error",
                       f"inline file '{lhs}' is never closed: missing '}}'", loc,
                       hint="add a line containing only '}' at the end of the inline file", end_line=n)
        raw = "".join(buf)
        content = re.sub(r"\\(.)", r"\1", raw)
        eff = self._effective(local_attrs)
        is_boot = any(a.name in ("virtual", "physical") for a in local_attrs) or (
            ("virtual" in eff or "physical" in eff) and not self.virtual_consumed)
        self._note_first_spec(eff, loc, is_boot)
        if is_boot:
            self._bootstrap(path, lhs, eff, raw, loc, i + 1, close_line)  # i+1 == first content line no.
        else:
            script = "script" in eff and eff["script"].op == "+"
            kind = "script" if script else "inline"
            e = Entry(kind=kind, target=self._target_for(eff, lhs, None), loc=loc, spec_target=lhs,
                      attrs=eff, local_attrs=list(local_attrs), inline=content,
                      inline_line=i + 1, end_line=close_line)
            self.bf.entries.append(e)
            if script:
                self.bf.script_entries.append(e)
                self._parse_script(path, raw, i + 1, e)
        return j

    # -- bootstrap --------------------------------------------------------------
    def _bootstrap(self, path, lhs, eff, raw, loc, first_line_idx, close_line):
        vattr = eff.get("virtual") or eff.get("physical")
        if self.virtual_consumed:
            self._diag("IFS012", "error", "more than one bootfile ([virtual=...]) in the buildfile", loc,
                       hint="a buildfile can specify the bootfile only once")
        self.virtual_consumed = True
        if vattr.name == "physical":
            self._diag("IFS013", "error", "the 'physical' attribute isn't implemented in QNX 8.0 mkifs", loc,
                       hint="use [virtual=cpu,bootfile] instead")
        value = _unquote(vattr.value or "")
        first, _sp, filt = value.partition(" ")
        if "," in first or "/" in first:
            cpu, bootfile = re.split(r"[,/]", first, 1)
            explicit = True
        else:
            cpu, bootfile, explicit = self.env.get("PROCESSOR", "x86_64"), first, False
        bs = Bootstrap(cpu=cpu, cpu_explicit=explicit, bootfile=bootfile, filter_args=filt.strip(),
                       loc=loc, raw_value=value)
        self.bf.bootstrap = bs
        boot_entry = Entry(kind="bootstrap", target=f"(bootstrap:{lhs})", loc=loc, spec_target=lhs,
                           attrs=eff, inline=raw, inline_line=first_line_idx, end_line=close_line)
        self.bf.entries.append(boot_entry)
        # parse executables
        for ln_no, text in _logical_lines(raw, first_line_idx):
            code, comment, _g = _strip_comment(text)
            if comment is not None:
                self._pragma(comment, Loc(path, ln_no), bool(code.strip()))
            code = code.strip()
            if not code:
                continue
            attrs = []
            while code.startswith("["):
                close = _find_close_bracket(code, 1)
                if close < 0:
                    break
                attrs.extend(parse_attr_body(code[1:close], Loc(path, ln_no), self.bf.diagnostics))
                code = code[close + 1:].strip()
            try:
                toks = shlex.split(code, posix=True)
            except ValueError:
                toks = code.split()
            env = {}
            while toks and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", toks[0]):
                k, v = toks.pop(0).split("=", 1)
                env[k] = v
            if not toks:
                bs.env.update(env)
                continue
            exe = BootExe(name=toks[0], argv=toks, env=env, attrs=attrs, loc=Loc(path, ln_no))
            bs.executables.append(exe)
            bs.env.update(env)

    # -- startup script -----------------------------------------------------------
    def _parse_script(self, path, raw, first_line_idx, entry):
        sticky_mods: dict = {}
        sticky_env: dict = {}
        for ln_no, text in _logical_lines(raw, first_line_idx):
            code, comment, _g = _strip_comment_script(text)
            if comment is not None:
                self._pragma(comment, Loc(path, ln_no), bool(code.strip()))
            code = code.strip()
            if not code:
                continue
            loc = Loc(path, ln_no)
            mods = {}
            while code.startswith("["):
                close = _find_close_bracket(code, 1)
                if close < 0:
                    self._diag("IFS002", "error", "unterminated modifier list in script: missing ']'", loc)
                    code = ""
                    break
                for tok in _split_attr_tokens(code[1:close]):
                    if tok[:1] in "+-":
                        mods[tok[1:]] = tok[0] == "+"
                        if tok[1:] not in K.SCRIPT_MODIFIERS_BOOL:
                            self._diag("IFS206", "warning", f"unknown script modifier '{tok}'", loc,
                                       hint="valid modifiers: argv0=, cpu=, pri=, +/-critical, +/-external, +/-session")
                    elif "=" in tok:
                        k_, v_ = tok.split("=", 1)
                        mods[k_] = v_
                        if k_ not in K.SCRIPT_MODIFIERS_VALUE:
                            self._diag("IFS206", "warning", f"unknown script modifier '{k_}='", loc,
                                       hint="valid modifiers: argv0=, cpu=, pri=, +/-critical, +/-external, +/-session")
                        elif k_ == "pri" and not re.fullmatch(r"\d{1,3}[fro]?", v_):
                            self._diag("IFS206", "warning", f"invalid priority '{v_}'", loc,
                                       hint="pri= takes a number optionally followed by f (FIFO), r (round-robin) or o (other)")
                        elif k_ == "cpu" and not re.fullmatch(r"\d+|\*", v_):
                            self._diag("IFS206", "warning", f"invalid cpu modifier '{v_}'", loc,
                                       hint="cpu= takes a single zero-based CPU index or '*'")
                    else:
                        mods[tok] = True
                code = code[close + 1:].strip()
            idx = len(self.bf.script_steps)
            if not code:
                sticky_mods.update(mods)
                self.bf.script_steps.append(ScriptStep(idx, loc, "modifiers", text.strip(), modifiers=dict(mods)))
                continue
            unsupported = _unsupported_shell_syntax(code)
            if unsupported:
                self._diag("IFS205", "warning",
                           f"startup scripts don't support {unsupported}; procnto runs each line directly", loc,
                           hint="wrap it in 'ksh -c \"...\"' or move it into an inline helper script run by ksh")
            try:
                toks = shlex.split(code, posix=True)
            except ValueError:
                self._diag("IFS205", "warning", "unbalanced quotes in script line", loc)
                toks = code.split()
            background = False
            if toks and toks[-1] == "&":
                background = True
                toks.pop()
            elif toks and toks[-1].endswith("&") and not toks[-1].endswith("&&"):
                background = True
                toks[-1] = toks[-1][:-1]
            env = {}
            while toks and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", toks[0]):
                k, v = toks.pop(0).split("=", 1)
                env[k] = v
            eff_mods = dict(sticky_mods)
            eff_mods.update(mods)
            if not toks:
                sticky_env.update(env)
                self.bf.script_steps.append(ScriptStep(idx, loc, "env", text.strip(), env=env, modifiers=eff_mods))
                continue
            name = toks[0]
            kind = "internal" if (name in K.INTERNAL_COMMANDS and not eff_mods.get("external")) else "command"
            self.bf.script_steps.append(ScriptStep(idx, loc, kind, text.strip(), name=name, argv=toks,
                                                   env=env, modifiers=eff_mods, background=background))

    def _post_checks(self):
        if self.bf.script_entries and len(self.bf.script_entries) > 1:
            first = self.bf.script_entries[0]
            for e in self.bf.script_entries[1:]:
                self._diag("IFS021", "info",
                           f"multiple +script files are merged into '{first.target}'; the name '{e.target}' is ignored",
                           e.loc, hint="this is legal, but keep script names unique and expect one merged script")


def _strip_comment_script(text: str):
    # In scripts a comment starts at '#' at line start or after whitespace (outside quotes)
    in_q = None
    for i, c in enumerate(text):
        if c in "\"'" and (in_q is None or in_q == c):
            in_q = None if in_q else c
        elif c == "#" and in_q is None and (i == 0 or text[i - 1].isspace()):
            return text[:i], text[i + 1:], False
    return text, None, False


def _unsupported_shell_syntax(code: str) -> str:
    in_q = None
    i = 0
    found = []
    while i < len(code):
        c = code[i]
        if c == "\\":
            i += 2
            continue
        if c in "\"'" and (in_q is None or in_q == c):
            in_q = None if in_q else c
        elif in_q is None:
            two = code[i:i + 2]
            if two in ("&&", "||"):
                found.append("command lists ('&&'/'||')")
                i += 2
                continue
            if c == "|":
                found.append("pipes ('|')")
            elif c in "<>":
                found.append("redirection ('>'/'<')")
            elif c == ";":
                found.append("command separators (';')")
            elif c == "`" or two == "$(":
                found.append("command substitution")
        i += 1
    first = code.split()[0] if code.split() else ""
    if first in ("if", "for", "while", "case", "until"):
        found.append("branches/loops")
    return ", ".join(dict.fromkeys(found))


def _logical_lines(raw: str, first_line_no: int):
    """Yield (line_no, text) for inline content, joining backslash-newline continuations."""
    lines = raw.split("\n")
    i = 0
    while i < len(lines):
        start = i
        text = lines[i]
        while text.endswith("\\") and not text.endswith("\\\\") and i + 1 < len(lines):
            text = text[:-1] + " " + lines[i + 1].lstrip()
            i += 1
        i += 1
        yield first_line_no + start, text


def parse_file(path: str, env: Optional[dict] = None) -> Buildfile:
    return Parser(path, options=ParseOptions(env=env)).parse()


def parse_text(text: str, path: str = "<buildfile>", env: Optional[dict] = None) -> Buildfile:
    return Parser(path, text=text, options=ParseOptions(env=env)).parse()
