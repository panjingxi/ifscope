"""Output formats for lint results: text, JSON, SARIF 2.1.0, GitHub annotations."""
from __future__ import annotations

import json
import os

from . import __version__
from . import knowledge as K
from .rules import RULES

COLORS = {"error": "\033[1;31m", "warning": "\033[1;33m", "info": "\033[1;36m"}
DIM, BOLD, RESET = "\033[2m", "\033[1m", "\033[0m"


def counts(diags) -> dict:
    c = {"error": 0, "warning": 0, "info": 0}
    for d in diags:
        c[d.severity] = c.get(d.severity, 0) + 1
    return c


def _rel(path: str) -> str:
    try:
        r = os.path.relpath(path)
        return r if not r.startswith("../..") else path
    except ValueError:
        return path


def text(diags, bf, color: bool = True, show_source: bool = True) -> str:
    out = []
    for d in diags:
        sev = d.severity
        c = COLORS.get(sev, "") if color else ""
        r = RESET if color else ""
        b = BOLD if color else ""
        dim = DIM if color else ""
        out.append(f"{b}{_rel(d.loc.file)}:{d.loc.line}:{d.loc.col}{r}: {c}{sev}{r} {dim}[{d.rule_id}]{r} {d.message}")
        if show_source:
            src = bf.text_lines.get(d.loc.file)
            if src and 0 < d.loc.line <= len(src):
                line = src[d.loc.line - 1].rstrip()
                if line.strip():
                    out.append(f"  {dim}{d.loc.line:>4} |{r} {line.strip()[:110]}")
        if d.hint:
            out.append(f"       {dim}hint:{r} {d.hint}")
    c = counts(diags)
    summary = f"{c['error']} error(s), {c['warning']} warning(s), {c['info']} info"
    if color:
        tone = COLORS["error"] if c["error"] else (COLORS["warning"] if c["warning"] else "\033[1;32m")
        summary = f"{tone}{summary}{RESET}"
    out.append("")
    out.append(f"{_rel(bf.path)}: {summary}")
    return "\n".join(out)


def to_json(diags, bf, extra=None) -> str:
    doc = {
        "tool": "ifscope",
        "version": __version__,
        "buildfile": bf.path,
        "summary": counts(diags),
        "diagnostics": [d.to_dict() for d in diags],
    }
    if extra:
        doc.update(extra)
    return json.dumps(doc, indent=2)


_SARIF_LEVEL = {"error": "error", "warning": "warning", "info": "note"}


def to_sarif(diags, bf, base_dir=None) -> str:
    base_dir = base_dir or os.getcwd()
    used = sorted({d.rule_id for d in diags})
    rules = []
    for rid in used:
        r = RULES.get(rid)
        rules.append({
            "id": rid,
            "name": (r.title if r else rid).replace(" ", ""),
            "shortDescription": {"text": r.title if r else rid},
            "helpUri": r.doc if r else None,
            "properties": {"category": r.category if r else "", "tags": ["qnx", "mkifs", "buildfile"]},
            "defaultConfiguration": {"level": _SARIF_LEVEL[r.severity] if r else "warning"},
        })
    results = []
    for d in diags:
        try:
            uri = os.path.relpath(d.loc.file, base_dir).replace(os.sep, "/")
        except ValueError:
            uri = d.loc.file
        msg = d.message + (f" — hint: {d.hint}" if d.hint else "")
        results.append({
            "ruleId": d.rule_id,
            "ruleIndex": used.index(d.rule_id),
            "level": _SARIF_LEVEL[d.severity],
            "message": {"text": msg},
            "locations": [{
                "physicalLocation": {
                    "artifactLocation": {"uri": uri, "uriBaseId": "%SRCROOT%"},
                    "region": {"startLine": d.loc.line, "startColumn": max(1, d.loc.col)},
                }
            }],
        })
    doc = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {
                "name": "ifscope",
                "version": __version__,
                "informationUri": K.DOC_MKIFS,
                "rules": rules,
            }},
            "results": results,
        }],
    }
    return json.dumps(doc, indent=2)


def to_github(diags) -> str:
    """GitHub Actions workflow commands (inline PR annotations)."""
    level = {"error": "error", "warning": "warning", "info": "notice"}
    lines = []
    for d in diags:
        msg = (d.message + (f" (hint: {d.hint})" if d.hint else "")).replace("%", "%25").replace("\n", "%0A")
        lines.append(f"::{level[d.severity]} file={_rel(d.loc.file)},line={d.loc.line},title={d.rule_id}::{msg}")
    return "\n".join(lines)
