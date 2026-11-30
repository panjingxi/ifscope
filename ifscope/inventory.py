"""Image inventory: every item that ends up in the IFS."""
from __future__ import annotations

import csv
import io

from .analysis import Analysis

SHOWN_ATTRS = ("uid", "gid", "perms", "dperms", "type", "script", "optional", "raw", "dupignore",
               "autoso", "keeplinked", "search", "cd", "filter", "phys_align", "module")


def _attr_str(e) -> str:
    parts = []
    for name in SHOWN_ATTRS:
        a = e.attrs.get(name)
        if a is None:
            continue
        if name == "search":
            continue
        if a.op in "+-":
            if a.op == "+":
                parts.append(f"+{name}")
            elif name in ("optional",):
                continue
            else:
                parts.append(f"-{name}")
        elif a.value not in (None, ""):
            if name == "type" and a.value == "file":
                continue
            parts.append(f"{name}={a.value}")
    return " ".join(parts)


def inventory(a: Analysis) -> list:
    rows = []
    bs = a.bf.bootstrap
    if bs:
        for exe in bs.executables:
            rows.append({
                "target": "/proc/boot/" + exe.name.rsplit("/", 1)[-1],
                "kind": "bootstrap",
                "source": exe.name,
                "host_path": None,
                "attributes": " ".join(x.text() for x in exe.attrs),
                "size": None,
                "elf": None,
                "line": exe.loc.line,
                "file": exe.loc.file,
            })
    for e in a.entries:
        if e.kind in ("inline", "script"):
            src = "inline" + (" (+script)" if e.kind == "script" else "")
        elif e.kind == "link":
            src = f"→ {e.spec_host}"
        elif e.kind == "dir":
            src = "(directory)"
        else:
            src = e.spec_host or ""
        elf = None
        if e.elf is not None:
            elf = {
                "machine": e.elf.machine,
                "soname": e.elf.soname,
                "needed": list(e.elf.needed),
                "interp": e.elf.interp,
            }
        rows.append({
            "target": e.target,
            "kind": "dir-tree" if e.host_is_dir else e.kind,
            "source": src,
            "host_path": e.host_path,
            "attributes": _attr_str(e),
            "size": e.size,
            "elf": elf,
            "line": e.loc.line,
            "file": e.loc.file,
            "soname_target": e.soname_target,
        })
    return rows


def summary(rows: list) -> dict:
    known = [r["size"] for r in rows if r["size"] is not None]
    by_kind = {}
    for r in rows:
        by_kind[r["kind"]] = by_kind.get(r["kind"], 0) + 1
    return {
        "items": len(rows),
        "by_kind": by_kind,
        "size_known_items": len(known),
        "estimated_size_bytes": sum(known),
    }


def human(n) -> str:
    if n is None:
        return "—"
    f = float(n)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if f < 1024 or unit == "GiB":
            return f"{int(f)} B" if unit == "B" else f"{f:.1f} {unit}"
        f /= 1024
    return str(n)


def to_csv(rows: list) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["target", "kind", "source", "host_path", "attributes", "size_bytes", "line"])
    for r in rows:
        w.writerow([r["target"], r["kind"], r["source"], r["host_path"] or "", r["attributes"],
                    "" if r["size"] is None else r["size"], r["line"]])
    return buf.getvalue()


def to_table(rows: list, width: int = 120) -> str:
    cols = [("TARGET", "target"), ("KIND", "kind"), ("SOURCE", "source"), ("ATTRIBUTES", "attributes"), ("SIZE", "size")]
    data = []
    for r in rows:
        data.append([r["target"], r["kind"], r["source"], r["attributes"], human(r["size"])])
    widths = [max(len(c[0]), *(len(str(d[i])) for d in data)) if data else len(c[0]) for i, c in enumerate(cols)]
    caps = [44, 9, 34, 30, 10]
    widths = [min(w, c) for w, c in zip(widths, caps)]

    def cut(s, w):
        s = str(s)
        return s if len(s) <= w else s[: w - 1] + "…"

    lines = ["  ".join(c[0].ljust(w) for c, w in zip(cols, widths))]
    lines.append("  ".join("-" * w for w in widths))
    for d in data:
        cells = [cut(v, w).ljust(w) if i < 4 else cut(v, w).rjust(w) for i, (v, w) in enumerate(zip(d, widths))]
        lines.append("  ".join(cells).rstrip())
    s = summary(rows)
    lines.append("")
    lines.append(f"{s['items']} items; estimated size {human(s['estimated_size_bytes'])} "
                 f"({s['size_known_items']} items with known size)")
    return "\n".join(lines)
