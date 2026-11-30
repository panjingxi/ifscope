import os

from conftest import BOOT, ids, lint_text

from ifscope.parser import parse_text


def test_bootstrap_block_is_parsed():
    bf = parse_text(BOOT)
    bs = bf.bootstrap
    assert bs.cpu == "x86_64" and bs.bootfile == "multiboot" and bs.cpu_explicit
    assert [e.name for e in bs.executables] == ["startup-x86", "procnto-smp-instr"]
    assert bs.env["PATH"] == "/proc/boot"
    assert bf.bootable


def test_virtual_with_filter_args_and_extra_attribute():
    bf = parse_text('[virtual=aarch64le,raw -compress] boot = {\n startup-x\n procnto-smp-instr\n}\n')
    assert bf.bootstrap.cpu == "aarch64le"
    assert bf.bootstrap.bootfile == "raw"
    assert bf.entries[0].attrs["compress"].op == "-"
    bf = parse_text('[virtual="aarch64le,srec -b"] boot = {\n startup-x\n procnto-smp-instr\n}\n')
    assert bf.bootstrap.bootfile == "srec" and bf.bootstrap.filter_args == "-b"


def test_bootstrap_line_continuation():
    text = """[virtual=x86_64,bios] .bootstrap = {
    startup-my_board-smp -v
    PATH=/proc/boot:/bin \\
LD_LIBRARY_PATH=/proc/boot:/lib \\
procnto-smp-instr -v
}
"""
    bf = parse_text(text)
    assert [e.name for e in bf.bootstrap.executables] == ["startup-my_board-smp", "procnto-smp-instr"]
    assert bf.bootstrap.env["LD_LIBRARY_PATH"] == "/proc/boot:/lib"


def test_global_vs_local_attributes():
    bf = parse_text(BOOT + "[uid=0 gid=0]\nfoo\n[perms=0700] bar\nbaz\n")
    files = {e.target: e for e in bf.entries}
    assert files["/proc/boot/foo"].attr("uid") == "0"
    assert files["/proc/boot/bar"].attr("perms") == "0700"
    assert files["/proc/boot/baz"].attr("perms") is None  # local attr doesn't leak
    assert files["/proc/boot/baz"].attr("gid") == "0"


def test_conditional_attribute_does_not_override():
    bf = parse_text("[+raw]\n[?-raw] a\n[?uid=5] b\n")
    e = {x.target: x for x in bf.entries}
    assert e["/a"].attr("raw") is True
    assert e["/b"].attr("uid") == "5"


def test_target_paths_prefix_mount_and_absolute():
    bf = parse_text(BOOT + "ls\n/usr/bin/ls2=ls\nsub/dir/thing\n[prefix=\"\" mount=/ifs] data.bin\n")
    targets = [e.target for e in bf.entries if e.kind == "file"]
    assert targets == ["/proc/boot/ls", "/usr/bin/ls2", "/proc/boot/thing", "/ifs/data.bin"]


def test_non_bootable_default_prefix_is_root():
    bf = parse_text("ls\n")
    assert bf.entries[0].target == "/ls"
    assert not bf.bootable


def test_inline_file_and_escapes():
    bf = parse_text(BOOT + "/etc/x = {\necho \\} ok\nline2\n}\n")
    e = [x for x in bf.entries if x.target == "/etc/x"][0]
    assert e.kind == "inline"
    assert e.inline == "echo } ok\nline2\n"
    assert e.inline_line == 6


def test_quoted_filename_with_space():
    bf = parse_text('"/etc/my file"="host file"\n')
    assert bf.entries[0].target == "/etc/my file"
    assert bf.entries[0].spec_host == "host file"


def test_spaces_around_spec_equals_are_allowed():
    bf = parse_text("[type=link] /etc/ssh = /dev/shmem\n")
    assert bf.entries[0].kind == "link" and bf.entries[0].spec_host == "/dev/shmem"


def test_comment_needs_space_IFS006():
    bf = parse_text("foo#comment\nbar # ok\n")
    assert [d.rule_id for d in bf.diagnostics] == ["IFS006"]
    assert [e.target for e in bf.entries] == ["/foo", "/bar"]


def test_unterminated_attribute_IFS002():
    bf = parse_text("[uid=0 foo\n")
    assert "IFS002" in [d.rule_id for d in bf.diagnostics]


def test_unknown_attribute_with_suggestion_IFS003():
    bf = parse_text("[uidd=0] foo\n")
    d = [d for d in bf.diagnostics if d.rule_id == "IFS003"][0]
    assert "uid" in d.hint


def test_boolean_used_as_value_IFS003():
    bf = parse_text("[script=1] foo\n[+uid] bar\n")
    assert [d.rule_id for d in bf.diagnostics].count("IFS003") == 2


def test_multiple_attribute_groups_IFS004():
    bf = parse_text("[uid=5] [gid=5] filename\n")
    assert "IFS004" in [d.rule_id for d in bf.diagnostics]
    assert bf.entries[0].attr("gid") == "5"


def test_spaces_around_equals_IFS005():
    bf = parse_text("[perms = 0755] foo\n[uid= 0] bar\n")
    assert [d.rule_id for d in bf.diagnostics].count("IFS005") == 2
    assert bf.entries[0].attr("perms") == "0755"


def test_inline_content_on_brace_line_IFS007():
    bf = parse_text("/etc/a = { hello\n}\n")
    assert "IFS007" in [d.rule_id for d in bf.diagnostics]


def test_unescaped_brace_closes_inline_early_IFS008_and_IFS001():
    bf = parse_text('/etc/profile = {\nexport A="${HOME}"\n}\n')
    rids = [d.rule_id for d in bf.diagnostics]
    assert "IFS008" in rids and "IFS001" in rids


def test_unterminated_inline_IFS001():
    bf = parse_text("/etc/a = {\nno end\n")
    d = [d for d in bf.diagnostics if d.rule_id == "IFS001"][0]
    assert "never closed" in d.message


def test_bootfile_must_be_first_IFS011():
    bf = parse_text("libc.so\n" + BOOT)
    assert "IFS011" in [d.rule_id for d in bf.diagnostics]


def test_multiple_bootfiles_IFS012_and_physical_IFS013():
    bf = parse_text(BOOT + BOOT)
    assert "IFS012" in [d.rule_id for d in bf.diagnostics]
    bf = parse_text("[physical=x86_64,bios] boot = {\nstartup-x86\nprocnto-smp-instr\n}\n")
    assert "IFS013" in [d.rule_id for d in bf.diagnostics]


def test_script_steps_kinds_background_env_modifiers():
    text = BOOT + """[+script] .script = {
    SYSNAME=nto
    [pri=20f] devc-con -n9 &
    waitfor /dev/con1 2.5
    [+session] PATH=/proc/boot esh &
    [cpu=1]
    display_msg "hello world"
}
"""
    bf = parse_text(text)
    k = [(s.kind, s.name) for s in bf.script_steps]
    assert k == [("env", ""), ("command", "devc-con"), ("internal", "waitfor"), ("command", "esh"),
                 ("modifiers", ""), ("internal", "display_msg")]
    st = bf.script_steps
    assert st[1].background and st[1].modifiers["pri"] == "20f"
    assert st[2].argv == ["waitfor", "/dev/con1", "2.5"]
    assert st[3].env == {"PATH": "/proc/boot"} and st[3].modifiers["session"] is True
    assert st[5].modifiers["cpu"] == "1"  # sticky modifier
    assert st[5].argv[1] == "hello world"
    assert st[1].loc.line == 7


def test_external_modifier_makes_internal_command_external():
    bf = parse_text(BOOT + "[+script] s = {\n[+external] waitfor /dev/x\n}\n")
    assert bf.script_steps[0].kind == "command"


def test_invalid_script_modifier_IFS206():
    bf = parse_text(BOOT + "[+script] s = {\n[pri=high] foo &\n[+bogus] bar\n}\n")
    assert [d.rule_id for d in bf.diagnostics].count("IFS206") == 2


def test_unsupported_shell_syntax_IFS205():
    bf = parse_text(BOOT + '[+script] s = {\nls | grep x\nfoo > /dev/null\nksh -c "a | b"\n}\n')
    assert [d.rule_id for d in bf.diagnostics].count("IFS205") == 2  # quoted pipe is fine


def test_pragmas(tmp_path):
    text = BOOT + "# ifscope: disable-file=IFS031\n[+script] s = {\nwaitfor /dev/nothing  # ifscope: disable=IFS041\nwaitfor /dev/custom\n}\n# ifscope: provides=/dev/custom\n"
    diags, _a = lint_text(text)
    assert "IFS041" not in ids(diags)
    assert "IFS031" not in ids(diags)


def test_include_in_place_and_errors(tmp_path):
    inc = tmp_path / "common.build"
    inc.write_text("[uid=7]\nlibc.so\n")
    main = tmp_path / "main.build"
    main.write_text(BOOT + "[+include] common.build\nafter\n[+include] missing.build\n")
    from ifscope.parser import parse_file
    bf = parse_file(str(main))
    t = {e.target: e for e in bf.entries}
    assert "/proc/boot/libc.so" in t
    assert t["/proc/boot/after"].attr("uid") == "7"  # attributes carry over from includes
    assert [d.rule_id for d in bf.diagnostics] == ["IFS063"]
    assert bf.included_files == [os.path.realpath(str(inc))]


def test_circular_include(tmp_path):
    a = tmp_path / "a.build"
    b = tmp_path / "b.build"
    a.write_text("[+include] b.build\n")
    b.write_text("[+include] a.build\n")
    from ifscope.parser import parse_file
    bf = parse_file(str(a))
    assert any("circular" in d.message for d in bf.diagnostics)


def test_variables_expand_and_unknown_recorded():
    bf = parse_text("/etc/x=${QNX_TARGET}/etc/x\n/etc/y=${NOPE_VAR}/y\n", env={"QNX_TARGET": "/opt/t"})
    assert bf.entries[0].spec_host == "/opt/t/etc/x"
    assert "NOPE_VAR" in bf.unknown_vars


def test_backslash_paths_IFS070():
    bf = parse_text("foo=C:\\qnx\\foo\n")
    assert "IFS070" in [d.rule_id for d in bf.diagnostics]


def test_parser_never_raises_on_garbage():
    junk = "[[[\n}}}\n{{{\n= = =\n[virtual=]\n\x00\n" * 3
    bf = parse_text(junk)
    assert bf.diagnostics
