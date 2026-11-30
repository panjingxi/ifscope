from conftest import BOOT, ids, lint_text

from ifscope.rules import RULES

GOOD_SCRIPT = BOOT + """[+script uid=0 gid=0 perms=0644] .script = {
    slogger2 &
    waitfor /dev/slog2
    devc-ser8250 -e -b115200 0x3f8,4 &
    waitfor /dev/ser1
    reopen /dev/ser1
    [+session] ksh &
}
[uid=0 gid=0]
slogger2
devc-ser8250
ksh
"""


def test_every_rule_has_metadata():
    for r in RULES.values():
        assert r.id.startswith("IFS") and r.severity in ("error", "warning", "info")
        assert r.title and r.category and r.doc.startswith("https://www.qnx.com/developers/docs/8.0/")


def test_good_script_is_clean():
    diags, _ = lint_text(GOOD_SCRIPT)
    assert diags == []


def test_missing_virtual_IFS010():
    diags, _ = lint_text("[+script] s = {\nfoo\n}\nfoo\n")
    d = [d for d in diags if d.rule_id == "IFS010"][0]
    assert d.severity == "error"
    diags, _ = lint_text("libc.so\n")
    assert [d.severity for d in diags if d.rule_id == "IFS010"] == ["info"]


def test_bootstrap_order_IFS014():
    diags, _ = lint_text("[virtual=x86_64,bios] boot = {\n procnto-smp-instr\n startup-x86\n}\n")
    assert [d.rule_id for d in diags].count("IFS014") == 2
    diags, _ = lint_text("[virtual=x86_64,bios] boot = {\n startup-x86\n procnto-smp\n}\n")
    assert any(d.rule_id == "IFS014" and d.severity == "warning" for d in diags)


def test_bootfile_and_cpu_IFS015():
    diags, _ = lint_text("[virtual=x86_64,raw] boot = {\nstartup-x86\nprocnto-smp-instr\n}\n")
    assert "IFS015" in ids(diags)
    diags, _ = lint_text("[virtual=ppcbe,raw] boot = {\nstartup-x86\nprocnto-smp-instr\n}\n")
    assert any("unknown CPU" in d.message for d in diags)
    diags, _ = lint_text("[virtual=aarch64le,raw] boot = {\nstartup-x\nprocnto-smp-instr\n}\n")
    assert "IFS015" not in ids(diags)


def test_no_script_IFS022():
    diags, _ = lint_text(BOOT)
    assert "IFS022" in ids(diags)


def test_duplicates_and_dupignore_IFS020():
    diags, _ = lint_text("a\n/a=b\n")
    assert [d.severity for d in diags if d.rule_id == "IFS020"] == ["error"]
    diags, _ = lint_text("a\n[+dupignore] /a=b\n")
    assert [d.severity for d in diags if d.rule_id == "IFS020"] == ["info"]


def test_world_writable_IFS030_and_symbolic():
    diags, _ = lint_text("[perms=0777] a\n[perms=o+w] b\n[perms=0755] c\n[dperms=0757 type=dir] /d\n")
    hits = [d for d in diags if d.rule_id == "IFS030"]
    assert len(hits) == 3


def test_inline_host_dependence_IFS031():
    diags, _ = lint_text(BOOT + "/etc/a = {\nx\n}\n")
    msgs = [d.message for d in diags if d.rule_id == "IFS031"]
    assert any("0666" in m for m in msgs) and any("uid/gid" in m for m in msgs)
    diags, _ = lint_text(BOOT + "[uid=0 gid=0 perms=0644] /etc/a = {\nx\n}\n")
    assert "IFS031" not in ids(diags)


def test_setuid_IFS032():
    diags, _ = lint_text("[perms=4755] /bin/su=su\n[uid=0 gid=0 perms=4755] /bin/login=login\n")
    msgs = [d.message for d in diags if d.rule_id == "IFS032"]
    assert len(msgs) == 2 and "isn't pinned" in msgs[0] and "isn't pinned" not in msgs[1]


def test_invalid_values_IFS033():
    diags, _ = lint_text("[perms=rwx] a\n[uid=root] b\n[mtime=yesterday] c\n[autoso=maybe] d\n[sha256=abc] e\n")
    assert [d.rule_id for d in diags].count("IFS033") == 5


def test_link_used_as_component_IFS061_and_hot_link_IFS062():
    diags, _ = lint_text("[type=link] /mylink=/mydir\n/mylink/file=host\n[type=link] /tmp=/dev/shmem\n")
    assert "IFS061" in ids(diags)
    d = [d for d in diags if d.rule_id == "IFS062"][0]
    assert "procmgr_symlink" in d.hint and "devb-ram" in d.hint


def test_missing_command_IFS201_offpath_IFS202_external():
    text = BOOT + """[+script] s = {
    missing-daemon &
    /usr/sbin/tool
    fs-nfs3 -t 10.0.0.1:/export /net &
    waitfor /net/bin/app
    /net/bin/app
}
/usr/sbin/tool=tool
/opt/x/helper=helper
"""
    diags, _ = lint_text(text)
    errs = [d for d in diags if d.rule_id == "IFS201" and d.severity == "error"]
    infos = [d for d in diags if d.rule_id == "IFS201" and d.severity == "info"]
    assert [d.message.split("'")[1] for d in errs] == ["missing-daemon", "fs-nfs3"]
    assert infos and "/net/bin/app" in infos[0].message
    assert "IFS041" not in ids(diags)  # /net is provided by fs-nfs3
    diags, _ = lint_text(BOOT + "[+script] s = {\nhelper\n}\n/opt/x/helper=helper\n")
    assert "IFS202" in ids(diags)


def test_path_env_changes_are_tracked():
    text = BOOT + "[+script] s = {\nPATH=/proc/boot:/opt\nhelper\n}\n/opt/helper=helper\n"
    diags, _ = lint_text(text)
    assert "IFS201" not in ids(diags) and "IFS202" not in ids(diags)


def test_helper_script_commands_IFS203_and_waitfor_utility():
    text = BOOT + """[+script] s = {
    ksh /proc/boot/net.sh
}
ksh
[perms=0755] net.sh = {
#!/bin/ksh
if [ -e /x ]; then
    echo hi
fi
io-sock -d em
waitfor /dev/socket
dhcpcd -b
}
io-sock
"""
    diags, a = lint_text(text)
    msgs = [d.message for d in diags if d.rule_id == "IFS203"]
    assert any("'waitfor'" in m for m in msgs)
    assert any("'dhcpcd'" in m for m in msgs)
    assert not any("echo" in m or "'if'" in m for m in msgs)
    step = a.bf.script_steps[0]
    assert step.helper_script == "/proc/boot/net.sh"
    assert any("socket" in p for p in step.provides)


def test_waitfor_nothing_creates_IFS041():
    diags, _ = lint_text(GOOD_SCRIPT.replace("waitfor /dev/ser1", "waitfor /dev/ser3"))
    assert "IFS041" in ids(diags)


def test_waitfor_unit_numbers_from_driver_args():
    s = BOOT + "[+script] s = {\ndevc-serminiuart -u2 0x1,1\nwaitfor /dev/ser2\ni2c-x --u1\nwaitfor /dev/i2c1\nwaitfor /dev/i2c2\n}\ndevc-serminiuart\ni2c-x\n"
    diags, _ = lint_text(s)
    w = [d for d in diags if d.rule_id == "IFS041"]
    assert len(w) == 1 and "/dev/i2c2" in w[0].message


def test_devb_name_option_and_mount_points():
    s = BOOT + "[+script] s = {\ndevb-sdmmc-x sdio disk name=sd\nwaitfor /dev/sd0\nwaitfor /dev/hd0\n}\ndevb-sdmmc-x\n"
    diags, _ = lint_text(s)
    w = [d.message for d in diags if d.rule_id == "IFS041"]
    assert len(w) == 1 and "/dev/hd0" in w[0]


def test_waitfor_before_provider_IFS042():
    s = BOOT + "[+script] s = {\nwaitfor /dev/pci\npci-server &\n}\npci-server\n"
    diags, a = lint_text(s)
    d = [d for d in diags if d.rule_id == "IFS042"][0]
    assert d.severity == "error" and "line" in d.message
    assert a.edges and a.edges[0].kind == "late"


def test_waitfor_through_symlink_and_ifs_paths():
    s = BOOT + "[+script] s = {\nprocmgr_symlink /proc/boot /x\nwaitfor /x/foo\nwaitfor /dev/shmem\nwaitfor /proc/boot/foo\n}\nfoo\n"
    diags, _ = lint_text(s)
    assert "IFS041" not in ids(diags)


def test_invalid_timeout_IFS046():
    s = BOOT + "[+script] s = {\nwaitfor /dev/null 2.55\nwaitfor /dev/null soon\nwaitfor /dev/null 10\n}\n"
    diags, _ = lint_text(s)
    assert [d.rule_id for d in diags].count("IFS046") == 2


def test_foreground_shell_IFS043():
    s = BOOT + "[+script] s = {\nksh\npipe &\n}\nksh\npipe\n"
    diags, _ = lint_text(s)
    assert "IFS043" in ids(diags)
    s2 = BOOT + "[+script] s = {\nksh -c \"echo hi\"\nksh /proc/boot/x.sh\npipe &\n[+session] ksh\n}\nksh\npipe\nx.sh={\n}\n"
    diags, _ = lint_text(s2)
    assert "IFS043" not in ids(diags)  # last line / non-interactive invocations are fine


def test_session_without_reopen_IFS044():
    diags, _ = lint_text(BOOT + "[+script] s = {\n[+session] ksh &\n}\nksh\n")
    assert "IFS044" in ids(diags)
    diags, _ = lint_text(GOOD_SCRIPT)
    assert "IFS044" not in ids(diags)


def test_procmgr_symlink_IFS045():
    diags, _ = lint_text(BOOT + "[+script] s = {\nprocmgr_symlink /nowhere /x\nprocmgr_symlink onlyone\n}\n")
    sev = sorted(d.severity for d in diags if d.rule_id == "IFS045")
    assert sev == ["error", "info"]


def test_runtime_linker_heuristic_IFS050():
    diags, _ = lint_text(BOOT + "libc.so\n")
    assert "IFS050" in ids(diags)
    diags, _ = lint_text(BOOT + "libc.so\n/usr/lib/ldqnx-64.so.2=ldqnx-64.so.2\n")
    assert "IFS050" not in ids(diags)


def test_migration_rules_IFS401_IFS402_IFS404_IFS405_IFS406():
    text = """[virtual=x86_64,bios] boot = {
    startup-x86
    procnto-smp-instr -n
}
[+script] s = {
    io-pkt-v6-hc -d e1000
    inetd &
    devb-eide blk mntperms=0777 &
    chkqnx6fs /dev/hd0t179
    ksh -c "dhclient en0"
}
io-pkt-v6-hc
devnp-e1000.so
/etc/ftpusers = {
x
}
"""
    diags, _ = lint_text(text)
    got = ids(diags)
    for rid in ("IFS401", "IFS402", "IFS404", "IFS405", "IFS406"):
        assert rid in got, rid
    m401 = [d.message for d in diags if d.rule_id == "IFS401"]
    assert any("dhclient" in m for m in m401) and any("ftpusers" in m for m in m401)


def test_fdt_startup_IFS403():
    text = """[virtual=aarch64le,raw] boot = {
    startup-bcm2711-rpi4 -v
    procnto-smp-instr
}
[+script] s = {
    io-sock -m fdt -d genet dtb=/x.dtb
}
io-sock
"""
    diags, _ = lint_text(text)
    sev = sorted(d.severity for d in diags if d.rule_id == "IFS403")
    assert sev == ["error", "warning"]
    diags, _ = lint_text(text.replace("-v\n", "-v -u reg\n").replace(" dtb=/x.dtb", ""))
    assert "IFS403" not in ids(diags)


def test_disable_and_only_filters():
    from ifscope.analysis import analyze
    from ifscope.parser import parse_text
    from ifscope.rules import run_rules
    a = analyze(parse_text("[perms=0777] a\n[perms=rwx] b\n"))
    assert "IFS030" not in ids(run_rules(a, disabled={"IFS030"}))
    assert ids(run_rules(a, only={"IFS033"})) == ["IFS033"]


def test_unknown_variable_IFS071():
    diags, _ = lint_text("/etc/x=${SOME_UNSET_VAR_XYZ}/x\n")
    assert "IFS071" in ids(diags)
