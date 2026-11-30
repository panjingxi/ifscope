"""Command line interface: ``ifscope lint|inventory|graph|report|rules``."""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import __version__
from .analysis import analyze
from .bootgraph import dot, graph_dict, mermaid
from .html import render
from .inventory import inventory, summary, to_csv, to_table
from .model import SEVERITY_RANK
from .parser import ParseOptions, Parser
from .report import counts, text, to_github, to_json, to_sarif
from .resolver import Resolver
from .rules import RULES, run_rules


def _common(p):
    p.add_argument("buildfile", help="mkifs buildfile (.build / .bld)")
    p.add_argument("-s", "--search", action="append", default=[], metavar="DIR",
                   help="host directory holding the binaries/libraries named in the buildfile (repeatable); "
                        "enables ELF analysis (DT_NEEDED, SONAME, PT_INTERP, CPU)")
    p.add_argument("-r", "--root", action="append", default=[], metavar="DIR",
                   help="like mkifs -r: a root with ${PROCESSOR}/{bin,sbin,lib,usr/lib,...} underneath (repeatable)")
    p.add_argument("--qnx-target", default=None, metavar="DIR",
                   help="QNX_TARGET directory (defaults to $QNX_TARGET when --use-env-qnx-target is given)")
    p.add_argument("--use-env-qnx-target", action="store_true", help="resolve host files under $QNX_TARGET")
    p.add_argument("-D", "--define", action="append", default=[], metavar="VAR=VALUE",
                   help="define a buildfile variable such as QNX_TARGET=/opt/qnx800/target/qnx")


def _load(args):
    env = {}
    for d in args.define:
        if "=" in d:
            k, v = d.split("=", 1)
            env[k] = v
    qt = args.qnx_target or (os.environ.get("QNX_TARGET") if args.use_env_qnx_target else None)
    if qt:
        env.setdefault("QNX_TARGET", qt)
    if not os.path.isfile(args.buildfile):
        print(f"ifscope: error: buildfile not found: {args.buildfile}", file=sys.stderr)
        sys.exit(2)
    bf = Parser(args.buildfile, options=ParseOptions(env=env)).parse()
    resolved = False
    if args.search or args.root or qt:
        Resolver(bf, search=args.search, roots=args.root, qnx_target=qt, env=env).run()
        resolved = True
    return bf, analyze(bf, resolved=resolved)


def _split_ids(values):
    out = set()
    for v in values or []:
        out.update(x.strip().upper() for x in v.split(",") if x.strip())
    return out


def cmd_lint(args):
    bf, a = _load(args)
    diags = run_rules(a, disabled=_split_ids(args.disable), only=_split_ids(args.only))
    if args.min_severity:
        diags = [d for d in diags if SEVERITY_RANK[d.severity] >= SEVERITY_RANK[args.min_severity]]
    fmt = args.format
    if fmt == "text":
        if args.color == "auto":
            color = (sys.stdout.isatty() or bool(os.environ.get("FORCE_COLOR"))) and not os.environ.get("NO_COLOR")
        else:
            color = args.color == "always"
        out = text(diags, bf, color=color)
    elif fmt == "json":
        out = to_json(diags, bf)
    elif fmt == "sarif":
        out = to_sarif(diags, bf)
    elif fmt == "github":
        out = to_github(diags)
    _emit(out, args.output)
    threshold = SEVERITY_RANK.get(args.fail_on, 0)
    worst = max([SEVERITY_RANK[d.severity] for d in diags] + [0])
    return 1 if threshold and worst >= threshold else 0


def cmd_inventory(args):
    bf, a = _load(args)
    rows = inventory(a)
    if args.format == "json":
        out = json.dumps({"buildfile": bf.path, "summary": summary(rows), "items": rows}, indent=2)
    elif args.format == "csv":
        out = to_csv(rows)
    else:
        out = to_table(rows)
    _emit(out, args.output)
    return 0


def cmd_graph(args):
    bf, a = _load(args)
    if args.format == "mermaid":
        out = mermaid(a, include_messages=args.messages)
        if args.markdown:
            out = "```mermaid\n" + out + "```\n"
    elif args.format == "dot":
        out = dot(a)
    else:
        out = json.dumps(graph_dict(a), indent=2)
    _emit(out, args.output)
    return 0


def cmd_report(args):
    bf, a = _load(args)
    diags = run_rules(a, disabled=_split_ids(args.disable))
    html = render(a, diags)
    out = args.output or (os.path.splitext(os.path.basename(args.buildfile))[0] + ".ifscope.html")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(html)
    c = counts(diags)
    print(f"wrote {out}  ({c['error']} errors, {c['warning']} warnings, {c['info']} info)")
    return 0


def cmd_rules(args):
    if args.format == "json":
        print(json.dumps([{"id": r.id, "severity": r.severity, "title": r.title, "category": r.category, "doc": r.doc}
                          for r in sorted(RULES.values(), key=lambda r: r.id)], indent=2))
        return 0
    if args.format == "markdown":
        print("| ID | Severity | Category | Rule |\n|---|---|---|---|")
        for r in sorted(RULES.values(), key=lambda r: r.id):
            print(f"| `{r.id}` | {r.severity} | {r.category} | {r.title} |")
        return 0
    for r in sorted(RULES.values(), key=lambda r: r.id):
        print(f"{r.id}  {r.severity:<8} {r.category:<16} {r.title}")
    return 0


def _emit(out, path):
    if path:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(out if out.endswith("\n") else out + "\n")
    else:
        sys.stdout.write(out if out.endswith("\n") else out + "\n")


def build_parser():
    p = argparse.ArgumentParser(prog="ifscope",
                                description="Lint, analyze and visualize QNX 8.0 IFS buildfiles (mkifs) — no QNX SDP needed.")
    p.add_argument("--version", action="version", version=f"ifscope {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    lp = sub.add_parser("lint", help="check a buildfile and report problems")
    _common(lp)
    lp.add_argument("-f", "--format", choices=["text", "json", "sarif", "github"], default="text")
    lp.add_argument("-o", "--output", help="write to a file instead of stdout")
    lp.add_argument("--disable", action="append", help="comma-separated rule IDs to skip")
    lp.add_argument("--only", action="append", help="comma-separated rule IDs to run exclusively")
    lp.add_argument("--min-severity", choices=["info", "warning", "error"], help="hide findings below this severity")
    lp.add_argument("--fail-on", choices=["error", "warning", "info", "never"], default="error",
                    help="exit with status 1 if a finding at or above this severity exists (default: error)")
    lp.add_argument("--color", choices=["auto", "always", "never"], default="auto")
    lp.set_defaults(func=cmd_lint)

    ip = sub.add_parser("inventory", help="list every file that goes into the image")
    _common(ip)
    ip.add_argument("-f", "--format", choices=["table", "json", "csv"], default="table")
    ip.add_argument("-o", "--output")
    ip.set_defaults(func=cmd_inventory)

    gp = sub.add_parser("graph", help="render the startup script as a boot-sequence graph")
    _common(gp)
    gp.add_argument("-f", "--format", choices=["mermaid", "dot", "json"], default="mermaid")
    gp.add_argument("--markdown", action="store_true", help="wrap Mermaid output in a ```mermaid fence")
    gp.add_argument("--messages", action="store_true", help="include display_msg lines")
    gp.add_argument("-o", "--output")
    gp.set_defaults(func=cmd_graph)

    rp = sub.add_parser("report", help="write a self-contained HTML report")
    _common(rp)
    rp.add_argument("-o", "--output", help="output .html path")
    rp.add_argument("--disable", action="append")
    rp.set_defaults(func=cmd_report)

    rl = sub.add_parser("rules", help="list all lint rules")
    rl.add_argument("-f", "--format", choices=["text", "json", "markdown"], default="text")
    rl.set_defaults(func=cmd_rules)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    if getattr(args, "fail_on", None) == "never":
        args.fail_on = None
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
