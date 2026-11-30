"""The shipped example buildfiles double as regression fixtures."""
import os

import pytest
from conftest import ids

from ifscope.analysis import analyze
from ifscope.parser import parse_file
from ifscope.resolver import Resolver
from ifscope.rules import run_rules

CLEAN = [("qemu-x86_64.build", "x86_64"), ("rpi4.build", "aarch64le"), ("rpi5.build", "aarch64le")]


def _lint(path, search=None):
    bf = parse_file(path)
    if search:
        Resolver(bf, search=[search]).run()
    a = analyze(bf, resolved=bool(search))
    return run_rules(a), a


@pytest.mark.parametrize("name,cpu", CLEAN)
def test_clean_examples_have_no_findings(examples_dir, sysroot, name, cpu):
    path = os.path.join(examples_dir, name)
    diags, a = _lint(path)
    assert diags == [], [f"{d.rule_id} {d.message}" for d in diags]
    diags, a = _lint(path, os.path.join(sysroot, cpu))
    assert diags == [], [f"{d.rule_id} {d.message}" for d in diags]
    assert a.bf.bootstrap.cpu == cpu
    # every file entry resolved against the synthetic sysroot
    assert all(e.host_path for e in a.entries if e.kind == "file" and not e.spec_host.startswith("/"))


def test_qemu_boot_graph_edges(examples_dir):
    _d, a = _lint(os.path.join(examples_dir, "qemu-x86_64.build"))
    waits = {(a.bf.script_steps[e.src].name, e.path) for e in a.edges}
    assert ("devc-ser8250", "/dev/ser1") in waits
    assert ("pci-server", "/dev/pci") in waits
    assert ("devb-eide", "/dev/hd0") in waits
    assert ("io-sock", "/dev/socket") in waits


def test_rpi5_helper_scripts_are_followed(examples_dir):
    _d, a = _lint(os.path.join(examples_dir, "rpi5.build"))
    helpers = {s.helper_script for s in a.bf.script_steps if s.helper_script}
    assert helpers == {"/proc/boot/pci_start.sh", "/proc/boot/net_start.sh"}
    # /dev/sd0 comes from a driver launched through `sh -c "..."`
    assert any(e.path == "/dev/sd0" for e in a.edges)


EXPECTED_BROKEN = {
    "IFS001", "IFS003", "IFS005", "IFS008", "IFS020", "IFS030", "IFS031", "IFS041", "IFS042", "IFS043",
    "IFS050", "IFS201", "IFS205", "IFS401", "IFS402", "IFS404",
}
EXPECTED_BROKEN_ELF = EXPECTED_BROKEN | {"IFS052", "IFS053", "IFS056"}


def test_broken_example_finds_every_planted_bug(examples_dir, sysroot):
    path = os.path.join(examples_dir, "broken-qemu.build")
    diags, _ = _lint(path)
    assert set(ids(diags)) == EXPECTED_BROKEN
    diags, _ = _lint(path, os.path.join(sysroot, "x86_64"))
    assert set(ids(diags)) == EXPECTED_BROKEN_ELF
    assert sum(d.severity == "error" for d in diags) >= 15
