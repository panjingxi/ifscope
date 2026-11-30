# ifscope rule reference

Generated with `ifscope rules -f markdown`. Every rule links back to the QNX 8.0 documentation it is derived from (see `ifscope rules -f json` for the URLs and [research-notes.md](research-notes.md) for the facts).

Suppress a finding on one line with `# ifscope: disable=IFS041`, for a whole buildfile with `# ifscope: disable-file=IFS031`, and declare a path your own resource manager registers with `# ifscope: provides=/dev/sensors`.

| ID | Severity | Category | Rule |
|---|---|---|---|
| `IFS001` | error | syntax | Unbalanced braces / unterminated inline file |
| `IFS002` | error | syntax | Unterminated attribute list |
| `IFS003` | warning | syntax | Unknown or misused mkifs attribute |
| `IFS004` | warning | syntax | Multiple attribute groups on one line |
| `IFS005` | error | syntax | Spaces around '=' in an attribute |
| `IFS006` | warning | syntax | Comment '#' not preceded by a space |
| `IFS007` | error | syntax | Inline content on the same line as '{' |
| `IFS008` | error | syntax | Inline file closed mid-line by an unescaped '}' |
| `IFS010` | error | boot | Missing [virtual=] bootfile |
| `IFS011` | error | boot | Bootfile is not the first file specification |
| `IFS012` | error | boot | More than one bootfile |
| `IFS013` | error | boot | 'physical=' is not implemented |
| `IFS014` | error | boot | Bootstrap must start with startup-* and end with procnto |
| `IFS015` | warning | boot | Unknown bootfile or CPU |
| `IFS020` | error | files | Duplicate target path |
| `IFS021` | info | script | Multiple +script files are merged |
| `IFS022` | warning | script | Bootable image without a startup script |
| `IFS030` | warning | security | World-writable file or directory |
| `IFS031` | info | reproducibility | Inline files without explicit perms/uid/gid depend on the build host |
| `IFS032` | info | security | setuid/setgid executables |
| `IFS033` | error | files | Invalid perms/uid/gid value |
| `IFS041` | warning | boot-order | waitfor/reopen on a path nothing creates |
| `IFS042` | error | boot-order | waitfor before the driver that creates the path |
| `IFS043` | warning | boot-order | Foreground shell blocks the rest of the script |
| `IFS044` | info | boot-order | Session shell without a controlling terminal |
| `IFS045` | info | boot-order | procmgr_symlink to a path that doesn't exist yet |
| `IFS046` | warning | boot-order | Invalid waitfor/reopen timeout |
| `IFS050` | error | libraries | Runtime linker missing or not at the expected path |
| `IFS051` | error | libraries | Dynamic program started before the runtime linker symlink |
| `IFS052` | error | libraries | Shared library needed (DT_NEEDED) but missing from the image |
| `IFS053` | error | libraries | Binary built for the wrong CPU |
| `IFS054` | warning | files | Host file not found |
| `IFS055` | warning | libraries | Needed library isn't on LD_LIBRARY_PATH |
| `IFS056` | info | size | Shared library that nothing in the image needs |
| `IFS061` | error | files | IFS symlink used as a path component |
| `IFS062` | info | performance | [type=link] on a frequently used path |
| `IFS063` | error | syntax | Included buildfile missing or circular |
| `IFS070` | warning | portability | Backslash used as a path separator |
| `IFS071` | info | portability | Undefined buildfile variable |
| `IFS201` | error | script | Script runs a program that isn't in the image |
| `IFS202` | warning | script | Program in image but not on PATH |
| `IFS203` | warning | script | Helper script runs a program that isn't in the image |
| `IFS205` | warning | script | Shell syntax not supported by startup scripts |
| `IFS206` | warning | script | Invalid startup-script modifier |
| `IFS401` | error | migration | Component discontinued in QNX 8.0 |
| `IFS402` | error | migration | io-pkt driver/module in a QNX 8.0 image |
| `IFS403` | warning | migration | AArch64 io-sock without FDT in startup (-u reg|arg) |
| `IFS404` | error | migration | Removed mount options (mntperms/mntuid/mntgid) |
| `IFS405` | warning | migration | chkqnx6fs run unconditionally at boot |
| `IFS406` | info | migration | procnto option ignored in QNX 8.0 |

Categories: **syntax** (the mkifs grammar), **boot** (bootstrap block), **script** and **boot-order** (the procnto startup script), **files**, **security**, **reproducibility**, **libraries** (ELF analysis with `--search`), **size**, **performance**, **portability**, **migration** (QNX 7.x → 8.0).
