import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from ifscope.analysis import analyze  # noqa: E402
from ifscope.parser import parse_text  # noqa: E402
from ifscope.resolver import Resolver  # noqa: E402
from ifscope.rules import run_rules  # noqa: E402

EXAMPLES = os.path.join(ROOT, "examples")


@pytest.fixture(scope="session")
def examples_dir():
    return EXAMPLES


@pytest.fixture(scope="session")
def sysroot(tmp_path_factory):
    import make_sysroot

    out = tmp_path_factory.mktemp("sysroot")
    make_sysroot.build(str(out), EXAMPLES)
    return str(out)


def lint_text(text, search=None, path=None, tmp_path=None):
    """Parse + analyze + lint a buildfile given as text; return (diags, analysis)."""
    if tmp_path is not None and path is None:
        path = os.path.join(str(tmp_path), "test.build")
        with open(path, "w") as fh:
            fh.write(text)
    bf = parse_text(text, path=path or "test.build")
    resolved = False
    if search:
        Resolver(bf, search=search).run()
        resolved = True
    a = analyze(bf, resolved=resolved)
    return run_rules(a), a


def ids(diags):
    return sorted({d.rule_id for d in diags})


BOOT = """[virtual=x86_64,multiboot] boot = {
    startup-x86
    PATH=/proc/boot LD_LIBRARY_PATH=/proc/boot procnto-smp-instr
}
"""
