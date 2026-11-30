# Research notes: QNX 8.0 buildfile semantics that ifscope encodes

Every rule in ifscope is traceable to one of the sources below. Quotes are
paraphrased; follow the links for the authoritative text.

## Sources

| # | Source | Used for |
|---|--------|----------|
| S1 | QNX SDP 8.0 Utilities Reference, `mkifs` — https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkifs.html | Grammar, attribute list, script syntax, bootfiles, search paths |
| S2 | Migrating to QNX OS 8.0 — Board Support Packages — https://www.qnx.com/developers/docs/8.0/com.qnx.doc.qnxsdp.migration/topic/bsps.html | io-pkt → io-sock, devnp-* → devs-*, discontinued network utilities, `-u reg` for AArch64 FDT |
| S3 | Migrating to QNX OS 8.0 — Filesystems — https://www.qnx.com/developers/docs/8.0/com.qnx.doc.qnxsdp.migration/topic/filesystems.html | removed `mntperms`/`mntuid`/`mntgid`, don't run `chkqnx6fs` unconditionally at boot |
| S4 | Migrating to QNX OS 8.0 — Kernel — https://www.qnx.com/developers/docs/8.0/com.qnx.doc.qnxsdp.migration/topic/kernel.html | procnto `-n` ignored in 8.0 |
| S5 | QNX public RPi4 BSP (Apache-2.0) — https://github.com/qnx/bsp_raspberrypi-bcm2711-rpi4/blob/main/images/rpi4.build | Real-world syntax used for parser robustness testing (not copied into this repo) |
| S6 | QNX public RPi5 BSP (Apache-2.0) — https://github.com/qnx/bsp_raspberrypi-bcm2712-rpi5/blob/main/images/rpi5.build | Same as S5 (helper scripts launched with `ksh /proc/boot/*.sh`, `sh -c "driver ..."`) |
| S7 | QNX Custom Target Image builds (RPi4, RPi5, QEMU x86_64) — https://gitlab.com/qnx/custom-target-image-builds/repo | Target matrix for the examples |
| S8 | "QNX From The Board Up #2" — https://qnx.software/en/blog/2026/qnxe-ftbu-2 | Minimal `[virtual=x86_64,multiboot]` + `startup-x86 -D 8250` QEMU buildfile shape |

## Grammar facts (S1)

* Line form: `[attributes] file_specification`, both optional.
* Attribute on a line by itself applies to all following files; on the same
  line as a file it applies only to that file.
* Combine attributes inside one bracket pair: `[uid=5 gid=5] f` is correct,
  `[uid=5] [gid=5] f` is documented as incorrect.
* Boolean attributes `+x`/`-x`; value attributes `x=value` with **no spaces
  around `=`**; `?` prefix makes an attribute conditional.
* `#` starts a comment; **there must be a space between a buildfile command and the `#`**.
* Backslash escapes outside inline files: `\\`, newline (line continuation), `$`, `"`, and `]` inside an attribute.
* File spec forms: `path`, `target=host`, `target={ inline }`. Inline contents
  can't be on the same line as the opening or closing brace; `}` and `\` inside
  inline files must be escaped.
* Bootfile (`virtual=` / `physical=`) must be the **first file specification**;
  `physical=` is documented as not implemented — use `virtual=`.
* Bootstrap block: first executable must be `startup-*`, last must be `procnto`.
  Its `PATH` / `LD_LIBRARY_PATH` initialise `_CS_PATH` / `_CS_LIBPATH`.
* Bootfiles: x86_64 — binary, bios, elf, kpi, multiboot, srec, uefi; aarch64le — binary, elf, raw, srec.
* Default CPU is x86_64 when neither `virtual=` nor `PROCESSOR` give one.
* Default `prefix` is `proc/boot` for bootable images, `mount` default `/`.
* Duplicate target paths are an error unless `+dupignore`.
* `+script` files are merged; the name of the first one wins.
* `[type=link]` symlinks are resolved with a full open; prefer
  `procmgr_symlink` for hot paths such as `/tmp`. Symlinks in the IFS must not
  be used as path components of other buildfile entries.
* Inline file permissions default to 0666 on non-Windows hosts and the uid/gid
  of the user running mkifs.
* ELF executables and shared objects are marked executable automatically (unless `+raw`).
* The runtime linker is expected at `/usr/lib/ldqnx-64.so.2`; when the IFS
  is not mounted at `/`, create a `procmgr_symlink` to it.
* Script internal commands: `display_msg`, `procmgr_symlink`, `reopen [dev [secs]]`,
  `waitfor path [secs]` (secs may have one decimal place, default 5.0).
* Script modifiers: `argv0=`, `cpu=`, `+/-critical`, `+/-external`, `pri=N[f|r|o]`, `+/-session`.
* A foreground program that doesn't exit blocks the rest of the script.
* Script files don't support branches, loops, redirection, pipes, subshells, wildcards.
* Search order: `search=` attribute (default `MKIFS_PATH`), `-r rootdir` defaults,
  then `${QNX_TARGET}/${PROCESSOR}/{sbin,usr/sbin,boot/sys,bin,usr/bin,lib,lib/dll,usr/lib}`.
* `autoso=list|add` exists in 8.0 to detect missing shared libs at build time —
  ifscope performs the same check **without** a QNX licence or SDP install.

## Migration facts (S2–S4)

* io-pkt replaced by io-sock; remove `devnp-*` (io-pkt) drivers, use `devs-*`.
* Discontinued: telnet, ftp, `/etc/ftpusers`, `/etc/ftpd.conf`, inetd, dhclient, autoipd, rtsold.
* io-sock `dtb=` option removed; AArch64 startups need `-u reg` or `-u arg` for FDT.
* devb-*/mount options `mntperms`, `mntuid`, `mntgid` removed.
* Don't run `chkqnx6fs` unconditionally at boot.
* procnto `-n` (lazy stack) is ignored.
