"""Optional: lint real BSP buildfiles you have locally (not shipped with ifscope).

    IFSCOPE_REAL_BUILDFILES=/path/rpi4.build:/path/rpi5.build pytest tests/test_realworld.py

QNX's public RPi4/RPi5 BSP buildfiles (github.com/qnx/bsp_raspberrypi-*) parse
with zero syntax diagnostics and zero errors/warnings in ifscope 0.3.0.
"""
import os

import pytest

from ifscope.analysis import analyze
from ifscope.parser import parse_file
from ifscope.rules import run_rules

FILES = [p for p in os.environ.get("IFSCOPE_REAL_BUILDFILES", "").split(os.pathsep) if p]


@pytest.mark.skipif(not FILES, reason="set IFSCOPE_REAL_BUILDFILES to run")
@pytest.mark.parametrize("path", FILES)
def test_real_buildfile_has_no_errors(path):
    bf = parse_file(path)
    assert bf.bootstrap is not None
    diags = run_rules(analyze(bf))
    bad = [f"{d.rule_id}:{d.loc.line} {d.message}" for d in diags if d.severity == "error"]
    assert not bad, bad
