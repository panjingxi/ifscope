import os

from conftest import BOOT, ids, lint_text

from ifscope.elfinfo import is_elf, read_elf
from ifscope.fakeelf import make_elf

LD = "/usr/lib/ldqnx-64.so.2"


def _sysroot(tmp_path, machine="x86_64"):
    d = tmp_path / "root"
    make_elf(str(d / "libc.so"), machine=machine, soname="libc.so.6")
    make_elf(str(d / "libfoo.so"), machine=machine, soname="libfoo.so.1", needed=["libc.so.6"])
    make_elf(str(d / "ldqnx-64.so.2"), machine=machine, soname="ldqnx-64.so.2")
    make_elf(str(d / "app"), machine=machine, needed=["libfoo.so.1", "libc.so.6"], interp=LD)
    make_elf(str(d / "armapp"), machine="aarch64le", needed=["libc.so.6"], interp=LD)
    make_elf(str(d / "needsbar"), machine=machine, needed=["libbar.so.2", "libc.so.6"], interp=LD)
    make_elf(str(d / "libunused.so"), machine=machine, soname="libunused.so.1", needed=["libc.so.6"], pad=4096)
    (d / "config.txt").write_text("hello\n")
    return str(d)


def test_fake_elf_roundtrip(tmp_path):
    p = make_elf(str(tmp_path / "x"), machine="aarch64le", needed=["a.so.1", "b.so.2"], soname="x.so.1",
                 interp=LD, pad=100)
    assert is_elf(p)
    info = read_elf(p)
    assert info.machine == "EM_AARCH64"
    assert info.needed == ["a.so.1", "b.so.2"] and info.soname == "x.so.1" and info.interp == LD
    assert read_elf(str(tmp_path)) is None


def test_clean_dynamic_image(tmp_path):
    root = _sysroot(tmp_path)
    text = BOOT + f"[+script uid=0 gid=0 perms=0644] s = {{\napp &\n}}\n/usr/lib/ldqnx-64.so.2=ldqnx-64.so.2\nlibc.so\nlibfoo.so\napp\n"
    diags, a = lint_text(text, search=[root])
    assert diags == [], [d.message for d in diags]
    app = a.files["/proc/boot/app"][0]
    assert app.size and app.elf.needed == ["libfoo.so.1", "libc.so.6"]
    # autolink: libfoo.so is stored under its SONAME
    assert a.files["/proc/boot/libfoo.so"][0].soname_target == "/proc/boot/libfoo.so.1"


def test_missing_needed_IFS052(tmp_path):
    root = _sysroot(tmp_path)
    text = BOOT + "/usr/lib/ldqnx-64.so.2=ldqnx-64.so.2\nlibc.so\nneedsbar\n"
    diags, _ = lint_text(text, search=[root])
    d = [d for d in diags if d.rule_id == "IFS052"]
    assert len(d) == 1 and "libbar.so.2" in d[0].message


def test_unresolved_unversioned_lib_satisfies_needed(tmp_path):
    root = _sysroot(tmp_path)
    os.remove(os.path.join(root, "libfoo.so"))  # host file missing: fall back to name matching
    text = BOOT + "/usr/lib/ldqnx-64.so.2=ldqnx-64.so.2\nlibc.so\nlibfoo.so\napp\n"
    diags, _ = lint_text(text, search=[root])
    assert "IFS052" not in ids(diags)
    assert "IFS054" in ids(diags)  # but the missing host file is reported


def test_arch_mismatch_IFS053(tmp_path):
    root = _sysroot(tmp_path)
    diags, _ = lint_text(BOOT + "/usr/lib/ldqnx-64.so.2=ldqnx-64.so.2\nlibc.so\narmapp\n", search=[root])
    assert "IFS053" in ids(diags)
    diags, _ = lint_text(BOOT + "/usr/lib/ldqnx-64.so.2=ldqnx-64.so.2\nlibc.so\n[+raw] armapp\n", search=[root])
    assert "IFS053" not in ids(diags)


def test_runtime_linker_from_pt_interp_IFS050(tmp_path):
    root = _sysroot(tmp_path)
    diags, _ = lint_text(BOOT + "libc.so\nlibfoo.so\napp\n", search=[root])
    d = [d for d in diags if d.rule_id == "IFS050"][0]
    assert LD in d.message
    text = BOOT + "[+script] s = {\nprocmgr_symlink /proc/boot/ldqnx-64.so.2 /usr/lib/ldqnx-64.so.2\napp &\n}\nldqnx-64.so.2\nlibc.so\nlibfoo.so\napp\n"
    diags, _ = lint_text(text, search=[root])
    assert "IFS050" not in ids(diags) and "IFS051" not in ids(diags)


def test_dynamic_program_before_linker_symlink_IFS051(tmp_path):
    root = _sysroot(tmp_path)
    text = BOOT + "[+script] s = {\napp &\nprocmgr_symlink /proc/boot/ldqnx-64.so.2 /usr/lib/ldqnx-64.so.2\n}\nldqnx-64.so.2\nlibc.so\nlibfoo.so\napp\n"
    diags, _ = lint_text(text, search=[root])
    assert "IFS051" in ids(diags)


def test_library_off_ld_library_path_IFS055(tmp_path):
    root = _sysroot(tmp_path)
    text = BOOT + "/usr/lib/ldqnx-64.so.2=ldqnx-64.so.2\nlibc.so\n/opt/lib/libfoo.so=libfoo.so\napp\n"
    diags, _ = lint_text(text, search=[root])
    assert "IFS055" in ids(diags)


def test_unused_library_IFS056(tmp_path):
    root = _sysroot(tmp_path)
    text = BOOT + "/usr/lib/ldqnx-64.so.2=ldqnx-64.so.2\nlibc.so\nlibfoo.so\nlibunused.so\napp\n"
    diags, _ = lint_text(text, search=[root])
    d = [d for d in diags if d.rule_id == "IFS056"]
    assert len(d) == 1 and "libunused" in d[0].message


def test_host_file_not_found_IFS054_optional_is_info(tmp_path):
    root = _sysroot(tmp_path)
    diags, _ = lint_text(BOOT + "nothere\n[+optional] maybe\n", search=[root])
    sev = sorted(d.severity for d in diags if d.rule_id == "IFS054")
    assert sev == ["info", "warning"]


def test_search_attribute_and_subdirs(tmp_path):
    root = _sysroot(tmp_path)
    sub = tmp_path / "custom"
    make_elf(str(sub / "pci" / "pci_hw.so"), soname="pci_hw.so", needed=["libc.so.6"])
    text = BOOT + f"[search={sub}] /lib/dll/pci/pci_hw.so=pci/pci_hw.so\nlibc.so\n/usr/lib/ldqnx-64.so.2=ldqnx-64.so.2\n"
    diags, a = lint_text(text, search=[root])
    e = a.files["/lib/dll/pci/pci_hw.so"][0]
    assert e.host_path.endswith("pci/pci_hw.so")
    assert "IFS054" not in ids(diags)


def test_root_layout_like_mkifs_r(tmp_path):
    from ifscope.parser import parse_text
    from ifscope.resolver import Resolver
    r = tmp_path / "r"
    make_elf(str(r / "x86_64" / "sbin" / "devb-eide"), needed=["libc.so.6"], interp=LD)
    bf = parse_text(BOOT + "devb-eide\n")
    Resolver(bf, roots=[str(r)]).run()
    e = [x for x in bf.entries if x.target == "/proc/boot/devb-eide"][0]
    assert e.host_path and e.elf.interp == LD


def test_inventory_sizes_with_sysroot(tmp_path):
    from ifscope.inventory import inventory, summary
    root = _sysroot(tmp_path)
    _diags, a = lint_text(BOOT + "libc.so\nconfig.txt\n/etc/a = {\nabc\n}\n", search=[root])
    rows = inventory(a)
    sizes = {r["target"]: r["size"] for r in rows}
    assert sizes["/proc/boot/config.txt"] == 6 and sizes["/etc/a"] == 4
    assert summary(rows)["estimated_size_bytes"] >= 10
