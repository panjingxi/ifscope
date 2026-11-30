"""QNX 8.0 domain knowledge used by ifscope.

Everything here is derived from the QNX SDP 8.0 documentation (see
``docs/research-notes.md``) or from the behaviour of drivers shipped with the
public QNX BSPs. Paths that a resource manager registers are expressed as
regular expressions so that one rule can cover ``/dev/ser1`` .. ``/dev/serN``.
"""
from __future__ import annotations

import re

# --- mkifs attributes (QNX 8.0 Utilities Reference: mkifs "Attributes") ------
BOOLEAN_ATTRS = {
    "autolink", "big_pages", "bigendian", "compress", "dupignore", "followlink",
    "include", "keeplinked", "optional", "page_align", "raw", "script",
}
VALUE_ATTRS = {
    "autoso", "cd", "chain", "cksum", "compress", "dperms", "drop", "filter", "gid",
    "ifs_csa", "image", "keepsection", "linker", "module", "mount", "mtime",
    "pagesizes", "perms", "phys_align", "physical", "prefix", "ram", "search",
    "sha256", "sha512", "type", "uid", "virtual",
}
KNOWN_ATTRS = BOOLEAN_ATTRS | VALUE_ATTRS
FILE_TYPES = {"link", "fifo", "file", "dir"}

# --- bootfiles per CPU (mkifs "virtual attribute" table) ---------------------
BOOTFILES = {
    "x86_64": {"binary", "bios", "elf", "kpi", "multiboot", "srec", "uefi"},
    "aarch64le": {"binary", "elf", "raw", "srec"},
}
ELF_MACHINE = {"x86_64": "EM_X86_64", "aarch64le": "EM_AARCH64"}
ELF_MACHINE_PRETTY = {"EM_X86_64": "x86_64", "EM_AARCH64": "aarch64le"}

# --- startup script ----------------------------------------------------------
INTERNAL_COMMANDS = {"display_msg", "procmgr_symlink", "reopen", "waitfor"}
SCRIPT_MODIFIERS_BOOL = {"critical", "external", "session"}
SCRIPT_MODIFIERS_VALUE = {"argv0", "cpu", "pri"}
SHELLS = {"ksh", "sh", "esh", "fesh", "bash", "uesh"}
# Common shell builtins/keywords to ignore when scanning helper scripts.
SHELL_WORDS = {
    "if", "then", "else", "elif", "fi", "for", "while", "until", "do", "done", "case",
    "esac", "in", "function", "return", "exit", "export", "echo", "print", "printf",
    "set", "unset", "read", "test", "[", "[[", "]", "]]", "true", "false", "cd", "shift",
    "local", "typeset", "alias", "eval", "exec", "trap", "wait", "sleep", ".", ":",
    "break", "continue", "let", "{", "}", "source", "!", "readonly", "command",
}

# Paths procnto itself provides before the script runs.
PROCNTO_PATHS = [
    r"/proc(/.*)?", r"/dev/null", r"/dev/zero", r"/dev/shmem(/.*)?", r"/dev/mem",
    r"/dev/text", r"/dev/tymem", r"/dev/sem(/.*)?", r"/dev/tty", r"/dev/console",
]


def _unit_from_args(argv, flags=("-u", "--u")):
    """Return unit numbers given as ``-u1``, ``-u 1`` or ``--u1``."""
    units = []
    for i, a in enumerate(argv):
        for f in flags:
            if a == f and i + 1 < len(argv) and argv[i + 1].isdigit():
                units.append(argv[i + 1])
            elif a.startswith(f) and a[len(f):].isdigit():
                units.append(a[len(f):])
    return units


def _serial(argv):
    """devc-ser* registers /dev/serN for each port: N starts at -u (default 1)."""
    units = _unit_from_args(argv)
    ports = [a for a in argv[1:] if re.fullmatch(r"(0x)?[0-9a-fA-F]+(\^\d+)?(,\S+)?", a)
             and not a.isdigit()]
    if not ports and not units:
        return [r"/dev/ser\d+"]  # driver defaults: can't tell how many ports
    first = int(units[0]) if units else 1
    count = max(1, len(ports))
    return [re.escape(f"/dev/ser{first + i}") for i in range(count)]


def _i2c(argv):
    units = _unit_from_args(argv)
    if units:
        return [re.escape(f"/dev/i2c{u}") for u in units]
    return [r"/dev/i2c\d+"]


def _devb(argv):
    names = []
    for a in argv:
        for m in re.finditer(r"(?:^|,)name=([A-Za-z_][\w]*)", a):
            names.append(m.group(1))
    prefixes = names or ["hd"]
    pats = []
    for p in prefixes:
        pats.append(re.escape(f"/dev/{p}") + r"\d+(t\d+)?(\.\d+)?")
    # A devb driver given a mount option (e.g. qnx6 mount=/data) provides the mountpoint too
    for a in argv:
        for m in re.finditer(r"mount=([^ ,:]+)(?::([^ ,]+))?", a):
            mp = m.group(2) or m.group(1)
            if mp.startswith("/"):
                pats.append(re.escape(mp.rstrip("/")) + r"(/.*)?")
    return pats


def _fs_nfs(argv):
    # fs-nfs3 [opts] server:/export /mountpoint ...
    pats = []
    args = [a for a in argv[1:] if not a.startswith("-")]
    for i, a in enumerate(args):
        if ":" in a and i + 1 < len(args) and args[i + 1].startswith("/"):
            pats.append(re.escape(args[i + 1].rstrip("/")) + r"(/.*)?")
    return pats


def _mount(argv):
    # mount [-t type] [-o opts] special mountpoint
    args = []
    skip = False
    for a in argv[1:]:
        if skip:
            skip = False
            continue
        if a in ("-t", "-o", "-T"):
            skip = True
            continue
        if a.startswith("-"):
            continue
        args.append(a)
    if len(args) >= 2 and args[-1].startswith("/"):
        return [re.escape(args[-1].rstrip("/")) + r"(/.*)?"]
    return []


def _devf(argv):
    return [r"/dev/fs\d+(p\d+)?"]


# (command-name regex, provider function or static list, human description)
PROVIDERS = [
    (r"pci-server", [r"/dev/pci"], "PCI server"),
    (r"slogger2", [r"/dev/slog2?(/.*)?"], "system logger"),
    (r"pipe", [r"/dev/pipe"], "pipe manager"),
    (r"mqueue", [r"/dev/mqueue(/.*)?"], "POSIX message queues"),
    (r"random", [r"/dev/u?random"], "entropy service"),
    (r"devc-pty", [r"/dev/(pty|tty)[p-z][0-9a-f]"], "pseudo-terminals"),
    (r"devc-con(-hid)?", [r"/dev/con\d+"], "console driver"),
    (r"devc-(ser\w*|virtio\w*)(-\w+)?", _serial, "serial driver"),
    (r"devb-[\w-]+", _devb, "block driver"),
    (r"devf-[\w-]+", _devf, "flash filesystem driver"),
    (r"io-sock", [r"/dev/socket(/.*)?", r"/dev/io-sock"], "io-sock network stack"),
    (r"io-usb-otg", [r"/dev/usb(/.*)?"], "USB stack"),
    (r"io-hid|devh-[\w-]+", [r"/dev/io-hid(/.*)?"], "HID stack"),
    (r"devi-[\w-]+", [r"/dev/devi(/.*)?"], "input driver"),
    (r"spi-[\w-]+", [r"/dev/io-spi(/.*)?", r"/dev/spi\d*"], "SPI master driver"),
    (r"i2c-[\w-]+", _i2c, "I2C driver"),
    (r"dumper", [r"/proc/dumper"], "core dumper"),
    (r"screen", [r"/dev/screen(/.*)?"], "Screen graphics"),
    (r"io-audio", [r"/dev/snd(/.*)?"], "audio"),
    (r"fs-nfs3", _fs_nfs, "NFS client"),
    (r"mount", _mount, "mount"),
    (r"mount_ifs", _mount, "IFS mount"),
    (r"devc-virtio", _serial, "virtio console"),
    (r"devr-[\w-]+", [r"/dev/random"], "random source"),
    (r"devu-[\w-]+", [r"/dev/usb(/.*)?"], "USB driver"),
]


def provides_for(command: str, argv: list) -> list:
    """Return path regexes a command is known to register."""
    base = command.rsplit("/", 1)[-1]
    out = []
    for pat, prov, _desc in PROVIDERS:
        if re.fullmatch(pat, base):
            out.extend(prov(argv) if callable(prov) else prov)
    return out


def describe_provider(command: str) -> str:
    base = command.rsplit("/", 1)[-1]
    for pat, _prov, desc in PROVIDERS:
        if re.fullmatch(pat, base):
            return desc
    return ""


# --- QNX 7.x -> 8.0 migration knowledge (Migrating to QNX OS 8.0) -----------
REMOVED_COMMANDS = {
    "io-pkt-v4": "io-pkt was replaced by io-sock in QNX 8.0; use io-sock with devs-* drivers",
    "io-pkt-v4-hc": "io-pkt was replaced by io-sock in QNX 8.0; use io-sock with devs-* drivers",
    "io-pkt-v6-hc": "io-pkt was replaced by io-sock in QNX 8.0; use io-sock with devs-* drivers",
    "telnetd": "telnet was discontinued in QNX 8.0; use sshd",
    "telnet": "telnet was discontinued in QNX 8.0; use ssh",
    "ftp": "ftp was discontinued in QNX 8.0; use scp/sftp",
    "ftpd": "ftpd was discontinued in QNX 8.0; use sftp-server",
    "inetd": "inetd was discontinued in QNX 8.0; start daemons directly",
    "dhclient": "dhclient was discontinued in QNX 8.0; use dhcpcd",
    "autoipd": "autoipd was discontinued in QNX 8.0",
    "rtsold": "rtsold was discontinued in QNX 8.0",
}
REMOVED_FILES = {
    "/etc/ftpusers": "ftp configuration was discontinued in QNX 8.0",
    "/etc/ftpd.conf": "ftp configuration was discontinued in QNX 8.0",
    "/etc/inetd.conf": "inetd was discontinued in QNX 8.0",
}
REMOVED_LIB_PATTERNS = [
    (r"devnp-[\w.-]+\.so(\.\d+)*", "devnp-* are io-pkt drivers; QNX 8.0 uses io-sock devs-* drivers"),
    (r"lsm-[\w.-]+\.so(\.\d+)*", "io-pkt lsm-* modules don't exist with io-sock in QNX 8.0"),
]
REMOVED_MOUNT_OPTIONS = ("mntperms", "mntuid", "mntgid")

DOC_MKIFS = "https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkifs.html"
DOC_MIGRATION_BSP = "https://www.qnx.com/developers/docs/8.0/com.qnx.doc.qnxsdp.migration/topic/bsps.html"
DOC_MIGRATION_FS = "https://www.qnx.com/developers/docs/8.0/com.qnx.doc.qnxsdp.migration/topic/filesystems.html"
DOC_MIGRATION_KERNEL = "https://www.qnx.com/developers/docs/8.0/com.qnx.doc.qnxsdp.migration/topic/kernel.html"

DEFAULT_LIBPATH = ["/proc/boot", "/lib", "/usr/lib", "/lib/dll"]
DEFAULT_PATH = ["/proc/boot"]
RUNTIME_LINKER = "/usr/lib/ldqnx-64.so.2"

# Default host search sub-directories under a root (mkifs -r / QNX_TARGET)
ROOT_SUBDIRS = ["sbin", "usr/sbin", "boot/sys", "bin", "usr/bin", "lib", "lib/dll", "usr/lib"]


def processor_base(cpu: str) -> str:
    base = cpu.split("-", 1)[0]
    for suf in ("le", "be"):
        if base.endswith(suf):
            return base[: -len(suf)]
    return base
