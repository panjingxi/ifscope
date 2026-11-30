"""Core data model shared by the parser, analyzers and renderers."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


SEVERITIES = ("error", "warning", "info")
SEVERITY_RANK = {"error": 3, "warning": 2, "info": 1, "none": 0}


@dataclass(frozen=True)
class Loc:
    """A position in a buildfile (1-based line and column)."""

    file: str
    line: int
    col: int = 1

    def __str__(self) -> str:  # pragma: no cover - trivial
        return f"{self.file}:{self.line}:{self.col}"


@dataclass
class Diagnostic:
    rule_id: str
    severity: str
    message: str
    loc: Loc
    hint: str = ""
    end_line: Optional[int] = None

    def to_dict(self) -> dict:
        return {
            "rule": self.rule_id,
            "severity": self.severity,
            "message": self.message,
            "file": self.loc.file,
            "line": self.loc.line,
            "column": self.loc.col,
            "end_line": self.end_line or self.loc.line,
            "hint": self.hint,
        }


@dataclass
class Attr:
    """One attribute token such as ``+script``, ``uid=0`` or ``?+bigendian``."""

    name: str
    op: str  # '+', '-', or '='
    value: Optional[str]
    loc: Loc
    conditional: bool = False
    raw: str = ""

    @property
    def enabled(self) -> bool:
        return self.op == "+"

    def text(self) -> str:
        if self.op in "+-":
            return f"{'?' if self.conditional else ''}{self.op}{self.name}"
        if self.value is None or self.value == "":
            return self.name
        return f"{'?' if self.conditional else ''}{self.name}={self.value}"


@dataclass
class ScriptStep:
    """One logical line of a ``[+script]`` startup script."""

    index: int
    loc: Loc
    kind: str  # 'command' | 'internal' | 'env' | 'modifiers'
    raw: str
    name: str = ""
    argv: list = field(default_factory=list)
    env: dict = field(default_factory=dict)
    modifiers: dict = field(default_factory=dict)
    background: bool = False
    # Filled in by the analyzer:
    provides: list = field(default_factory=list)  # list[str] concrete or regex-ish patterns
    helper_script: Optional[str] = None  # target path of an inline helper script it runs
    inner_commands: list = field(default_factory=list)  # commands found in sh -c / helper scripts

    @property
    def label(self) -> str:
        text = " ".join(self.argv) if self.argv else self.raw
        if self.background:
            text += " &"
        return text


@dataclass
class BootExe:
    name: str
    argv: list
    env: dict
    attrs: list
    loc: Loc


@dataclass
class Bootstrap:
    cpu: str
    cpu_explicit: bool
    bootfile: str
    filter_args: str
    loc: Loc
    executables: list = field(default_factory=list)  # list[BootExe]
    env: dict = field(default_factory=dict)
    raw_value: str = ""


@dataclass
class Entry:
    kind: str  # file | inline | link | dir | fifo | bootstrap | script | include
    target: str
    loc: Loc
    spec_target: Optional[str] = None
    spec_host: Optional[str] = None
    attrs: dict = field(default_factory=dict)  # effective attributes: name -> Attr
    local_attrs: list = field(default_factory=list)
    inline: Optional[str] = None
    inline_line: Optional[int] = None  # buildfile line of first inline content line
    end_line: Optional[int] = None
    # Filled by the resolver:
    host_path: Optional[str] = None
    host_is_dir: bool = False
    size: Optional[int] = None
    elf: Optional[object] = None  # ElfInfo
    soname_target: Optional[str] = None  # where autolink places the file (SONAME)

    def attr(self, name: str, default=None):
        a = self.attrs.get(name)
        if a is None:
            return default
        if a.op in "+-":
            return a.op == "+"
        return a.value

    @property
    def basename(self) -> str:
        return self.target.rstrip("/").rsplit("/", 1)[-1]


@dataclass
class Buildfile:
    path: str
    entries: list = field(default_factory=list)
    diagnostics: list = field(default_factory=list)  # parse-time diagnostics
    bootstrap: Optional[Bootstrap] = None
    script_steps: list = field(default_factory=list)
    script_entries: list = field(default_factory=list)
    pragmas_disable_file: set = field(default_factory=set)
    pragmas_disable_line: dict = field(default_factory=dict)  # (file,line) -> set(ids)
    pragma_provides: list = field(default_factory=list)
    included_files: list = field(default_factory=list)
    unknown_vars: set = field(default_factory=set)
    bootable: bool = False
    text_lines: dict = field(default_factory=dict)  # file -> list of lines
