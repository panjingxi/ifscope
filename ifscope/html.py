"""Self-contained HTML report (no external assets, works offline / as a CI artifact)."""
from __future__ import annotations

import datetime as _dt
import html
import json
import os

from . import __version__
from .bootgraph import mermaid, timeline
from .inventory import human, inventory, summary
from .report import counts
from .rules import RULES

esc = html.escape

CAT_STYLE = {
    "service": ("#e6f6f3", "#0f8b7d", "#0b3d38"),
    "shell": ("#eef0ff", "#5560d6", "#1f2470"),
    "wait": ("#fff4dc", "#d18b00", "#5a3b00"),
    "env": ("#f4ecff", "#8a55d6", "#3b1f70"),
    "symlink": ("#eef2f7", "#64748b", "#1e293b"),
    "run": ("#ffffff", "#94a3b8", "#0f172a"),
    "message": ("#fafafa", "#d4d4d8", "#71717a"),
    "internal": ("#ffffff", "#94a3b8", "#0f172a"),
}
CAT_LABEL = {
    "service": "resource manager / daemon", "shell": "shell", "wait": "waitfor / reopen",
    "env": "environment", "symlink": "procmgr_symlink", "run": "foreground command", "message": "display_msg",
}


def _trunc(s, n):
    return s if len(s) <= n else s[: n - 1] + "…"


def timeline_svg(a, diags) -> str:
    tl = timeline(a)
    if not tl:
        return '<p class="muted">No startup script found.</p>'
    flagged = {}
    for d in diags:
        flagged.setdefault(d.loc.line, []).append(d)
    row_h, top = 30, 16
    pill_x, pill_w = 70, 420
    bg_steps = [t for t in tl if t["background"] or t["category"] == "service"]
    lanes = {t["index"]: i for i, t in enumerate(bg_steps)}
    lane_x0 = pill_x + pill_w + 26
    lane_gap = 12
    dev_x = lane_x0 + max(1, len(lanes)) * lane_gap + 40
    dev_w = 200
    width = dev_x + dev_w + 20
    pos = {t["index"]: i for i, t in enumerate(tl)}
    height = top * 2 + row_h * len(tl)
    parts = [f'<svg class="tl" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
             f'xmlns="http://www.w3.org/2000/svg" font-family="ui-sans-serif,system-ui,Segoe UI,Helvetica,Arial" font-size="12">',
             '<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
             '<path d="M0,0 L10,5 L0,10 z" fill="#d18b00"/></marker>'
             '<marker id="arrR" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
             '<path d="M0,0 L10,5 L0,10 z" fill="#dc2626"/></marker></defs>']
    # spine
    parts.append(f'<line x1="{pill_x - 16}" y1="{top}" x2="{pill_x - 16}" y2="{height - top}" stroke="#e2e8f0" stroke-width="2"/>')
    # lifelines for background services
    for t in bg_steps:
        i = pos[t["index"]]
        x = lane_x0 + lanes[t["index"]] * lane_gap
        y = top + i * row_h + row_h / 2
        parts.append(f'<line x1="{x}" y1="{y}" x2="{x}" y2="{height - top}" stroke="#0f8b7d" stroke-opacity=".35" stroke-width="3" stroke-linecap="round"><title>{esc(t["command"])} keeps running</title></line>')
        parts.append(f'<line x1="{pill_x + pill_w}" y1="{y}" x2="{x}" y2="{y}" stroke="#0f8b7d" stroke-opacity=".35" stroke-width="1.5"/>')
        parts.append(f'<circle cx="{x}" cy="{y}" r="4" fill="#0f8b7d"/>')
    # rows
    for t in tl:
        i = pos[t["index"]]
        y = top + i * row_h
        fill, stroke, color = CAT_STYLE.get(t["category"], CAT_STYLE["run"])
        issues = flagged.get(t["line"], [])
        sev = None
        for s in ("error", "warning"):
            if any(d.severity == s for d in issues):
                sev = s
                break
        if sev:
            stroke = "#dc2626" if sev == "error" else "#d97706"
        parts.append(f'<text x="{pill_x - 26}" y="{y + 19}" text-anchor="end" fill="#94a3b8" font-size="11">{t["line"]}</text>')
        parts.append(f'<circle cx="{pill_x - 16}" cy="{y + 15}" r="3.5" fill="{stroke}"/>')
        label = t["label"]
        if t["category"] == "message":
            label = label
        title = esc(label + ("\n" + "\n".join(f"[{d.rule_id}] {d.message}" for d in issues) if issues else ""))
        dash = ' stroke-dasharray="4 3"' if t["category"] in ("message", "env") else ""
        sw = 2 if sev else 1.2
        parts.append(f'<g><title>{title}</title><rect x="{pill_x}" y="{y + 3}" rx="7" width="{pill_w}" height="{row_h - 6}" '
                     f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{dash}/>')
        icon = {"wait": "◷", "service": "⚙", "shell": "›_", "env": "$", "symlink": "↪", "message": "✎", "run": "▶", "internal": "•"}.get(t["category"], "•")
        parts.append(f'<text x="{pill_x + 10}" y="{y + 19}" fill="{stroke if t["category"] != "message" else "#a1a1aa"}" font-weight="700">{esc(icon)}</text>')
        parts.append(f'<text x="{pill_x + 30}" y="{y + 19}" fill="{color}" font-family="ui-monospace,SFMono-Regular,Menlo,Consolas,monospace" font-size="11.5">{esc(_trunc(label, 54))}</text>')
        if sev:
            badge = "#dc2626" if sev == "error" else "#d97706"
            ids = ",".join(sorted({d.rule_id for d in issues if d.severity == sev}))
            bw = 8 + 7 * len(ids)
            parts.append(f'<rect x="{pill_x + pill_w - bw - 6}" y="{y + 8}" rx="4" width="{bw}" height="15" fill="{badge}"/>'
                         f'<text x="{pill_x + pill_w - bw / 2 - 6}" y="{y + 19}" text-anchor="middle" fill="#fff" font-size="10" font-weight="700">{esc(ids)}</text>')
        parts.append("</g>")
    # device nodes and edges
    devs = {}
    for e in a.edges:
        if e.src not in pos or e.dst not in pos:
            continue
        devs.setdefault(e.path, []).append(e)
    used_rows = set()
    for path, edges in devs.items():
        src_row = pos[edges[0].src]
        r = src_row
        while r in used_rows:
            r += 1
        used_rows.add(r)
        dy = top + r * row_h + 3
        late = any(e.kind == "late" for e in edges)
        col = "#dc2626" if late else "#d18b00"
        parts.append(f'<rect x="{dev_x}" y="{dy}" rx="12" width="{dev_w}" height="{row_h - 6}" fill="#fffbeb" stroke="{col}" stroke-width="1.3"/>')
        parts.append(f'<text x="{dev_x + 12}" y="{dy + 16}" fill="#78350f" font-family="ui-monospace,Menlo,Consolas,monospace" font-size="11.5">{esc(_trunc(path, 28))}</text>')
        sx = lane_x0 + lanes.get(edges[0].src, 0) * lane_gap if edges[0].src in lanes else pill_x + pill_w
        sy = top + src_row * row_h + row_h / 2
        parts.append(f'<path d="M{sx},{sy} C{sx + 30},{sy} {dev_x - 30},{dy + 12} {dev_x},{dy + 12}" fill="none" stroke="{col}" stroke-width="1.3" stroke-dasharray="3 3"/>')
        for e in edges:
            ty = top + pos[e.dst] * row_h + row_h / 2
            c2 = "#dc2626" if e.kind == "late" else "#d18b00"
            m = "arrR" if e.kind == "late" else "arr"
            parts.append(f'<path d="M{dev_x + dev_w / 2},{dy + row_h - 6} C{dev_x + dev_w / 2},{ty} {pill_x + pill_w + 60},{ty} {pill_x + pill_w + 2},{ty}" '
                         f'fill="none" stroke="{c2}" stroke-width="1.6" marker-end="url(#{m})"><title>{esc(e.path)} unblocks line {a.bf.script_steps[e.dst].loc.line}</title></path>')
    parts.append("</svg>")
    return "".join(parts)


CSS = """
:root{--ink:#0f172a;--muted:#64748b;--line:#e2e8f0;--bg:#f8fafc;--card:#fff;--accent:#e4572e;--teal:#0f8b7d}
*{box-sizing:border-box}body{margin:0;font:14px/1.5 ui-sans-serif,system-ui,-apple-system,Segoe UI,Helvetica,Arial;color:var(--ink);background:var(--bg)}
header{background:#0b1220;color:#fff;padding:28px 40px 22px}
header h1{margin:0;font-size:22px;letter-spacing:.2px}header h1 span{color:var(--accent)}
header .sub{color:#94a3b8;margin-top:4px;font-size:13px}
.chips{margin-top:12px;display:flex;gap:8px;flex-wrap:wrap}.chip{background:#1e293b;color:#e2e8f0;border-radius:999px;padding:3px 11px;font-size:12px}
.chip b{color:#fff}
main{max-width:1240px;margin:0 auto;padding:24px 40px 60px}
.cards{display:grid;grid-template-columns:repeat(6,1fr);gap:14px;margin-bottom:26px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px}
.card .n{font-size:26px;font-weight:700}.card .l{color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.6px}
.card.err .n{color:#dc2626}.card.warn .n{color:#d97706}.card.info .n{color:#0891b2}
section{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:20px 22px;margin-bottom:22px}
section h2{margin:0 0 4px;font-size:17px}section .desc{color:var(--muted);margin:0 0 14px;font-size:13px}
table{width:100%;border-collapse:collapse;font-size:13px}th{text-align:left;color:var(--muted);font-weight:600;font-size:11.5px;text-transform:uppercase;letter-spacing:.5px;border-bottom:1px solid var(--line);padding:8px;cursor:pointer;user-select:none}
td{border-bottom:1px solid #f1f5f9;padding:7px 8px;vertical-align:top}tr:hover td{background:#f8fafc}
code,.mono{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12.5px}
.sev{display:inline-block;border-radius:6px;padding:1px 8px;font-size:11px;font-weight:700;color:#fff;text-transform:uppercase}
.sev.error{background:#dc2626}.sev.warning{background:#d97706}.sev.info{background:#0891b2}
.rid{color:#475569;font-weight:600}.hint{color:var(--muted);font-size:12.5px;margin-top:2px}
.filters{display:flex;gap:8px;margin-bottom:10px;flex-wrap:wrap}.filters button,.filters input{border:1px solid var(--line);background:#fff;border-radius:8px;padding:5px 12px;font:inherit;font-size:12.5px;cursor:pointer}
.filters button.on{background:var(--ink);color:#fff;border-color:var(--ink)}.filters input{cursor:text;min-width:240px}
.bar{height:6px;background:#e2e8f0;border-radius:4px;min-width:60px}.bar>i{display:block;height:6px;border-radius:4px;background:var(--teal)}
.legend{display:flex;gap:14px;flex-wrap:wrap;font-size:12px;color:var(--muted);margin:4px 0 12px}.legend i{display:inline-block;width:12px;height:12px;border-radius:3px;border:1.5px solid;vertical-align:-2px;margin-right:5px}
.scroll{overflow:auto}.muted{color:var(--muted)}
.boot{display:flex;align-items:center;gap:10px;flex-wrap:wrap}.boot .b{border:1px solid var(--line);border-radius:10px;padding:8px 12px;background:#f8fafc}
.boot .arrow{color:var(--muted)}
pre{background:#0b1220;color:#e2e8f0;padding:14px;border-radius:10px;overflow:auto;font-size:12px;max-height:340px}
.ok{color:#059669;font-weight:600}
footer{color:var(--muted);text-align:center;font-size:12px;margin-top:30px}
@media(max-width:900px){.cards{grid-template-columns:repeat(3,1fr)}main{padding:16px}}
"""

JS = """
function filt(sev,btn){document.querySelectorAll('#findings tbody tr').forEach(r=>{r.style.display=(sev==='all'||r.dataset.sev===sev)?'':'none'});
document.querySelectorAll('.fbtn').forEach(b=>b.classList.remove('on'));btn.classList.add('on')}
function search(inp){const q=inp.value.toLowerCase();document.querySelectorAll('#inv tbody tr').forEach(r=>{r.style.display=r.textContent.toLowerCase().includes(q)?'':'none'})}
function sortTable(id,col,num){const t=document.getElementById(id),b=t.tBodies[0],rows=[...b.rows];const dir=t.dataset.dir==='a'?'d':'a';t.dataset.dir=dir;
rows.sort((x,y)=>{let A=x.cells[col].dataset.v??x.cells[col].textContent,B=y.cells[col].dataset.v??y.cells[col].textContent;if(num){A=+A||0;B=+B||0}return (A>B?1:A<B?-1:0)*(dir==='a'?1:-1)});rows.forEach(r=>b.appendChild(r))}
function copyMM(){navigator.clipboard&&navigator.clipboard.writeText(document.getElementById('mm').textContent)}
"""


def render(a, diags, title=None, generated=None) -> str:
    bf = a.bf
    rows = inventory(a)
    summ = summary(rows)
    c = counts(diags)
    bs = bf.bootstrap
    tl = timeline(a)
    name = os.path.basename(bf.path)
    generated = generated or _dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    chips = []
    if bs:
        chips.append(f'<span class="chip">CPU <b>{esc(bs.cpu)}</b></span>')
        chips.append(f'<span class="chip">bootfile <b>{esc(bs.bootfile)}</b></span>')
    chips.append('<span class="chip">target OS <b>QNX 8.0</b></span>')
    chips.append(f'<span class="chip">{"bootable image" if bf.bootable else "non-bootable IFS"}</span>')
    if bf.included_files:
        chips.append(f'<span class="chip">{len(bf.included_files)} included buildfile(s)</span>')
    chips.append(f'<span class="chip">host analysis <b>{"on" if a.resolved else "off"}</b></span>')

    cards = [
        ("err", c["error"], "errors"), ("warn", c["warning"], "warnings"), ("info", c["info"], "info"),
        ("", summ["items"], "image items"), ("", human(summ["estimated_size_bytes"]) if summ["size_known_items"] else "—", "est. size"),
        ("", len([t for t in tl if t["category"] not in ("message",)]), "boot steps"),
    ]
    out = ["<!doctype html><html lang='en'><head><meta charset='utf-8'>",
           "<meta name='viewport' content='width=device-width,initial-scale=1'>",
           f"<title>{esc(title or 'ifscope — ' + name)}</title><style>{CSS}</style></head><body>",
           f"<header><h1><span>ifscope</span> · {esc(name)}</h1>",
           f"<div class='sub'>QNX 8.0 IFS buildfile report · generated {esc(generated)} · ifscope {__version__}</div>",
           f"<div class='chips'>{''.join(chips)}</div></header><main>",
           "<div class='cards'>" + "".join(f"<div class='card {k}'><div class='n'>{v}</div><div class='l'>{l}</div></div>" for k, v, l in cards) + "</div>"]

    # findings
    out.append("<section><h2>Findings</h2><p class='desc'>Lint results with rule IDs, severity and fix hints. "
               "Suppress a finding with <code># ifscope: disable=IFSxxx</code> on the line.</p>")
    if diags:
        out.append("<div class='filters'>" + "".join(
            f"<button class='fbtn{' on' if s == 'all' else ''}' onclick=\"filt('{s}',this)\">{s} ({len(diags) if s == 'all' else c[s]})</button>"
            for s in ("all", "error", "warning", "info")) + "</div>")
        out.append("<div class='scroll'><table id='findings'><thead><tr><th>Severity</th><th>Rule</th><th>Line</th><th>Message</th></tr></thead><tbody>")
        for d in diags:
            rel = os.path.basename(d.loc.file)
            title_ = RULES[d.rule_id].title if d.rule_id in RULES else ""
            out.append(f"<tr data-sev='{d.severity}'><td><span class='sev {d.severity}'>{d.severity}</span></td>"
                       f"<td><span class='rid' title='{esc(title_)}'>{d.rule_id}</span></td>"
                       f"<td class='mono' style='white-space:nowrap'>{esc(rel)}:{d.loc.line}</td>"
                       f"<td>{esc(d.message)}{f'<div class=hint><b>Fix:</b> {esc(d.hint)}</div>' if d.hint else ''}</td></tr>")
        out.append("</tbody></table></div>")
    else:
        out.append("<p class='ok'>✓ No findings.</p>")
    out.append("</section>")

    # bootstrap
    if bs:
        out.append("<section><h2>Bootstrap</h2><p class='desc'>The <code>[virtual=…]</code> block: startup program, kernel and the "
                   "<code>PATH</code>/<code>LD_LIBRARY_PATH</code> that become <code>_CS_PATH</code>/<code>_CS_LIBPATH</code>.</p><div class='boot'>")
        out.append(f"<div class='b mono'>[virtual={esc(bs.raw_value)}]</div>")
        for exe in bs.executables:
            out.append(f"<span class='arrow'>→</span><div class='b mono'>{esc(' '.join(exe.argv))}</div>")
        out.append("</div>")
        if bs.env:
            out.append("<table style='margin-top:12px'><tbody>" + "".join(
                f"<tr><td class='mono' style='width:180px'>{esc(k)}</td><td class='mono'>{esc(v)}</td></tr>" for k, v in bs.env.items()) + "</tbody></table>")
        out.append("</section>")

    # timeline
    out.append("<section><h2>Boot sequence</h2><p class='desc'>Startup-script lines in execution order. Teal lifelines are "
               "services left running in the background; amber nodes are paths they register, with arrows to the "
               "<code>waitfor</code>/<code>reopen</code> lines they unblock. Red means the wait happens before the provider starts.</p>")
    out.append("<div class='legend'>" + "".join(
        f"<span><i style='background:{CAT_STYLE[k][0]};border-color:{CAT_STYLE[k][1]}'></i>{v}</span>" for k, v in CAT_LABEL.items()) + "</div>")
    out.append(f"<div class='scroll'>{timeline_svg(a, diags)}</div></section>")

    # inventory
    maxsize = max([r["size"] or 0 for r in rows] + [1])
    out.append("<section><h2>Image inventory</h2><p class='desc'>Every item mkifs will place in the IFS: target path, where it comes "
               "from, effective attributes and the size when the host file resolves.</p>")
    out.append("<div class='filters'><input placeholder='filter by path, source, attribute…' oninput='search(this)'></div>")
    out.append("<div class='scroll'><table id='inv'><thead><tr><th onclick=\"sortTable('inv',0)\">Target</th><th onclick=\"sortTable('inv',1)\">Kind</th>"
               "<th onclick=\"sortTable('inv',2)\">Source</th><th onclick=\"sortTable('inv',3)\">Attributes</th><th onclick=\"sortTable('inv',4,1)\">Size</th><th>Line</th></tr></thead><tbody>")
    for r in rows:
        size = r["size"]
        bar = f"<div class='bar' title='{size} bytes'><i style='width:{max(2, int(100 * (size or 0) / maxsize))}%'></i></div>" if size else ""
        extra = ""
        if r.get("elf"):
            el = r["elf"]
            bits = []
            if el.get("soname"):
                bits.append(f"SONAME {el['soname']}")
            if el.get("needed"):
                bits.append("needs " + ", ".join(el["needed"]))
            if bits:
                extra = f"<div class='hint mono'>{esc(' · '.join(bits))}</div>"
        out.append(f"<tr><td class='mono'>{esc(r['target'])}{extra}</td><td>{esc(r['kind'])}</td>"
                   f"<td class='mono' title='{esc(r['host_path'] or '')}'>{esc(r['source'])}</td><td class='mono'>{esc(r['attributes'])}</td>"
                   f"<td data-v='{size or 0}'>{esc(human(size))}{bar}</td><td class='mono'>{r['line']}</td></tr>")
    out.append("</tbody></table></div></section>")

    # mermaid
    mm = mermaid(a)
    out.append("<section><h2>Mermaid source</h2><p class='desc'>Paste into any Mermaid renderer (GitHub Markdown renders "
               "<code>```mermaid</code> blocks natively). <a href='#' onclick='copyMM();return false'>Copy</a></p>")
    out.append(f"<pre id='mm'>{esc(mm)}</pre></section>")
    out.append(f"<footer>Generated by ifscope {__version__} — a host-side analyzer for QNX 8.0 mkifs buildfiles. "
               "No QNX SDP was needed to produce this report.</footer></main>")
    out.append(f"<script>{JS}</script>")
    data = json.dumps({"summary": c, "inventory": summ}).replace("</", "<\\/")
    out.append("<script type='application/json' id='ifscope-data'>" + data + "</script>")
    out.append("</body></html>")
    return "".join(out)
