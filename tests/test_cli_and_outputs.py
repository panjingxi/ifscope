import json
import os

import pytest

from ifscope.cli import main

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EX = os.path.join(ROOT, "examples")
BROKEN = os.path.join(EX, "broken-qemu.build")
QEMU = os.path.join(EX, "qemu-x86_64.build")


def test_lint_exit_codes(capsys):
    assert main(["lint", QEMU, "--color", "never"]) == 0
    assert main(["lint", BROKEN, "--color", "never"]) == 1
    assert main(["lint", BROKEN, "--fail-on", "never"]) == 0
    out = capsys.readouterr().out
    assert "[IFS042]" in out and "hint:" in out and "error(s)" in out


def test_lint_missing_file_exits_2(capsys):
    with pytest.raises(SystemExit) as e:
        main(["lint", os.path.join(EX, "nope.build")])
    assert e.value.code == 2


def test_lint_json(capsys):
    main(["lint", BROKEN, "-f", "json", "--fail-on", "never"])
    doc = json.loads(capsys.readouterr().out)
    assert doc["tool"] == "ifscope" and doc["summary"]["error"] >= 10
    d = doc["diagnostics"][0]
    assert {"rule", "severity", "message", "file", "line", "hint"} <= set(d)


def test_lint_sarif_structure(capsys):
    main(["lint", BROKEN, "-f", "sarif", "--fail-on", "never"])
    doc = json.loads(capsys.readouterr().out)
    assert doc["version"] == "2.1.0"
    run = doc["runs"][0]
    rule_ids = [r["id"] for r in run["tool"]["driver"]["rules"]]
    for res in run["results"]:
        assert res["level"] in ("error", "warning", "note")
        assert rule_ids[res["ruleIndex"]] == res["ruleId"]
        region = res["locations"][0]["physicalLocation"]["region"]
        assert region["startLine"] >= 1


def test_lint_github_annotations(capsys):
    main(["lint", BROKEN, "-f", "github", "--fail-on", "never"])
    lines = capsys.readouterr().out.strip().splitlines()
    assert lines and all(l.startswith(("::error ", "::warning ", "::notice ")) for l in lines)
    assert any("title=IFS042" in l for l in lines)


def test_disable_only_and_min_severity(capsys):
    main(["lint", BROKEN, "-f", "json", "--only", "IFS042,IFS043", "--fail-on", "never"])
    doc = json.loads(capsys.readouterr().out)
    assert {d["rule"] for d in doc["diagnostics"]} == {"IFS042", "IFS043"}
    main(["lint", BROKEN, "-f", "json", "--min-severity", "error", "--disable", "IFS201", "--fail-on", "never"])
    doc = json.loads(capsys.readouterr().out)
    assert all(d["severity"] == "error" and d["rule"] != "IFS201" for d in doc["diagnostics"])


def test_inventory_formats(capsys, tmp_path):
    main(["inventory", QEMU])
    out = capsys.readouterr().out
    assert "/proc/boot/procnto-smp-instr" in out and "/sbin/io-sock" in out
    main(["inventory", QEMU, "-f", "json"])
    doc = json.loads(capsys.readouterr().out)
    kinds = doc["summary"]["by_kind"]
    assert kinds["bootstrap"] == 2 and kinds["link"] == 1 and kinds["dir"] == 1
    csv_path = tmp_path / "inv.csv"
    main(["inventory", QEMU, "-f", "csv", "-o", str(csv_path)])
    assert csv_path.read_text().startswith("target,kind,source")


def test_graph_formats(capsys):
    main(["graph", QEMU])
    mm = capsys.readouterr().out
    assert mm.startswith("flowchart TD") and "-. unblocks .->" in mm and "/dev/pci" in mm
    main(["graph", BROKEN, "--markdown"])
    mm = capsys.readouterr().out
    assert mm.startswith("```mermaid") and "STARTS TOO LATE" in mm
    main(["graph", QEMU, "-f", "dot"])
    assert capsys.readouterr().out.startswith("digraph boot")
    main(["graph", QEMU, "-f", "json"])
    doc = json.loads(capsys.readouterr().out)
    assert doc["bootstrap"]["cpu"] == "x86_64"
    cats = {t["category"] for t in doc["timeline"]}
    assert {"service", "wait", "symlink", "shell"} <= cats


def test_html_report_is_self_contained(tmp_path, capsys):
    out = tmp_path / "r.html"
    assert main(["report", BROKEN, "-o", str(out)]) == 0
    html = out.read_text()
    for section in ("Findings", "Bootstrap", "Boot sequence", "Image inventory", "Mermaid source"):
        assert section in html
    assert "<svg" in html and "IFS042" in html
    assert "http://" not in html.replace("http://www.w3.org/2000/svg", "")
    assert "https://cdn" not in html and "<link " not in html


def test_rules_listing(capsys):
    main(["rules", "-f", "json"])
    rules = json.loads(capsys.readouterr().out)
    assert len(rules) >= 45 and len({r["id"] for r in rules}) == len(rules)
    main(["rules", "-f", "markdown"])
    assert capsys.readouterr().out.startswith("| ID |")


def test_define_variable_resolves_host_paths(tmp_path, capsys):
    bf = tmp_path / "v.build"
    (tmp_path / "sys").mkdir()
    (tmp_path / "sys" / "hosts").write_text("127.0.0.1 localhost\n")
    bf.write_text("/etc/hosts=${MYROOT}/hosts\n")
    main(["inventory", str(bf), "-f", "json", "-D", f"MYROOT={tmp_path / 'sys'}", "-s", str(tmp_path)])
    doc = json.loads(capsys.readouterr().out)
    item = doc["items"][0]
    assert item["size"] == 20 and item["host_path"].replace("\\", "/").endswith("sys/hosts")
