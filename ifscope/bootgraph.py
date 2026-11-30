"""Boot-sequence model and Mermaid / Graphviz / JSON renderers."""
from __future__ import annotations

import re

from . import knowledge as K
from .analysis import Analysis


def _short(text: str, n: int = 48) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1] + "…"


def step_category(step) -> str:
    if step.kind == "env":
        return "env"
    if step.kind == "modifiers":
        return "modifiers"
    if step.kind == "internal":
        return {"waitfor": "wait", "reopen": "wait", "display_msg": "message",
                "procmgr_symlink": "symlink"}.get(step.name, "internal")
    base = step.name.rsplit("/", 1)[-1]
    if base in K.SHELLS and step.background:
        return "shell"
    return "service" if step.background or step.provides else "run"


def timeline(a: Analysis) -> list:
    """Ordered boot timeline: one record per meaningful script line."""
    out = []
    for s in a.bf.script_steps:
        if s.kind == "modifiers":
            continue
        rec = {
            "index": s.index,
            "line": s.loc.line,
            "category": step_category(s),
            "label": s.label if s.kind != "env" else " ".join(f"{k}={v}" for k, v in s.env.items()),
            "command": s.name,
            "background": s.background,
            "provides": [p.replace("\\", "") for p in s.provides],
            "helper_script": s.helper_script,
            "modifiers": s.modifiers,
            "waits_for": s.argv[1] if s.kind == "internal" and s.name in ("waitfor", "reopen") and len(s.argv) > 1 else None,
            "description": K.describe_provider(s.name) if s.kind == "command" else "",
        }
        out.append(rec)
    return out


def graph_dict(a: Analysis) -> dict:
    return {
        "bootstrap": None if not a.bf.bootstrap else {
            "cpu": a.bf.bootstrap.cpu,
            "bootfile": a.bf.bootstrap.bootfile,
            "executables": [" ".join(e.argv) for e in a.bf.bootstrap.executables],
            "env": a.bf.bootstrap.env,
        },
        "timeline": timeline(a),
        "edges": [{"from": e.src, "to": e.dst, "path": e.path, "kind": e.kind} for e in a.edges],
    }


def _mm_escape(s: str) -> str:
    return s.replace('"', "#quot;").replace("<", "#lt;").replace(">", "#gt;")


def mermaid(a: Analysis, include_messages: bool = False) -> str:
    lines = ["flowchart TD"]
    bs = a.bf.bootstrap
    if bs:
        exes = " → ".join(e.name for e in bs.executables)
        lines.append(f'  boot(["{_mm_escape(f"[virtual={bs.cpu},{bs.bootfile}] " + exes)}"])')
        prev = "boot"
    else:
        prev = None
    tl = [t for t in timeline(a) if include_messages or t["category"] not in ("message",)]
    shown = set()
    for t in tl:
        nid = f"s{t['index']}"
        shown.add(t["index"])
        label = _mm_escape(f"{t['line']}: {_short(t['label'])}")
        cat = t["category"]
        if cat == "wait":
            node = f'{nid}{{{{"{label}"}}}}'
        elif cat in ("service", "shell"):
            node = f'{nid}["{label}"]'
        elif cat == "env":
            node = f'{nid}[/"{label}"/]'
        elif cat == "symlink":
            node = f'{nid}>"{label}"]'
        else:
            node = f'{nid}("{label}")'
        lines.append(f"  {node}")
        lines.append(f"  class {nid} {cat}")
        if prev:
            lines.append(f"  {prev} --> {nid}")
        prev = nid
    dev_ids = {}
    registered = set()
    for e in a.edges:
        if e.src not in shown or e.dst not in shown:
            continue
        did = dev_ids.setdefault(e.path, "d" + re.sub(r"\W", "_", e.path))
        lines.append(f'  {did}[("{_mm_escape(e.path)}")]')
        if (e.src, did) not in registered:
            registered.add((e.src, did))
            lines.append(f"  s{e.src} -. registers .-> {did}")
        style = "-. unblocks .->" if e.kind != "late" else "-. STARTS TOO LATE .->"
        lines.append(f"  {did} {style} s{e.dst}")
    lines += [
        "  classDef service fill:#e6f6f3,stroke:#0f8b7d,color:#0b3d38",
        "  classDef shell fill:#eef0ff,stroke:#5560d6,color:#1f2470",
        "  classDef wait fill:#fff4dc,stroke:#d18b00,color:#5a3b00",
        "  classDef env fill:#f4ecff,stroke:#8a55d6,color:#3b1f70",
        "  classDef symlink fill:#f1f5f9,stroke:#64748b,color:#1e293b",
        "  classDef run fill:#ffffff,stroke:#94a3b8,color:#0f172a",
        "  classDef message fill:#ffffff,stroke:#cbd5e1,color:#64748b",
        "  classDef internal fill:#ffffff,stroke:#94a3b8,color:#0f172a",
    ]
    # de-duplicate device node declarations
    seen, out = set(), []
    for ln in lines:
        if ln.strip().startswith("d") and "[(" in ln:
            if ln in seen:
                continue
            seen.add(ln)
        out.append(ln)
    return "\n".join(out) + "\n"


def dot(a: Analysis) -> str:
    lines = ["digraph boot {", '  rankdir=TB; node [shape=box, fontname="Helvetica", fontsize=10];']
    prev = None
    for t in timeline(a):
        if t["category"] == "message":
            continue
        nid = f"s{t['index']}"
        label = f"{t['line']}: {_short(t['label'])}".replace('"', '\\"')
        shape = {"wait": "hexagon", "env": "parallelogram", "symlink": "cds"}.get(t["category"], "box")
        lines.append(f'  {nid} [label="{label}", shape={shape}];')
        if prev:
            lines.append(f"  {prev} -> {nid};")
        prev = nid
    for e in a.edges:
        lines.append(f'  s{e.src} -> s{e.dst} [style=dashed, label="{e.path}", color="{"red" if e.kind == "late" else "orange"}"];')
    lines.append("}")
    return "\n".join(lines) + "\n"
