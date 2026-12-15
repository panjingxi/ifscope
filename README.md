# ifscope

**Lint, analyze and visualize QNX 8.0 IFS buildfiles on your host. No QNX SDP or licence needed.**

▶ **[2-minute demo video](https://youtu.be/B9b25VjtP60)** · **[Devpost submission (QNX Global Hackathon)](https://devpost.com/software/ifscope)**

`ifscope` reads the buildfiles you feed to `mkifs` (`*.build`, `*.bld`) and tells you, before you
build, flash and wait for a serial console, that:

* your startup script `waitfor`s `/dev/pci` **before** `pci-server` is started (boot stalls 5 s),
* a program the script launches isn't in the image, or isn't on `PATH`,
* `devb-eide` registers `/dev/hd0` but the script waits for `/dev/sd0`,
* `/sbin/slogger2` needs `libslog2.so.1` (DT_NEEDED) and nothing in the image provides it,
* there's no runtime linker at `/usr/lib/ldqnx-64.so.2`,
* an `aarch64le` binary slipped into an `x86_64` image,
* `${VAR}` in an inline shell script silently closed the inline file early,
* you're still shipping `io-pkt-v6-hc`, `devnp-*.so` or `mntperms=`, which are gone in QNX 8.0,

and then draws the boot sequence as a timeline and dependency graph, and lists everything that goes
into the IFS.

It is a **host tool** (Linux, macOS, Windows, Python ≥ 3.10) for software that **targets QNX 8.0**:
QEMU x86_64 images and Raspberry Pi 4 / Pi 5 images (QNX Everywhere).

![HTML report overview](docs/screenshots/report-overview.png)

---

## Why this matters for QNX 8.0 developers

An IFS buildfile is a small program. It sets the bootstrap (`startup-*` → `procnto-smp-instr`), the
`_CS_PATH` / `_CS_LIBPATH` every process inherits, and a startup script that procnto runs line by line.
Today the only way to find out it's wrong is to run `mkifs`, which needs a licensed SDP host and
catches only syntax and missing host files. Then you boot the board and read the console. Ordering
bugs, missing shared libraries and wrong device paths turn into silent five-second `waitfor`
timeouts, or a shell that never appears.

QNX 8.0 also changed things that old buildfiles still reference: io-pkt → io-sock, removed
utilities, removed mount options, and FDT through `startup -u reg` on AArch64. Every team porting a 7.1
BSP hits these.

`ifscope` encodes the mkifs reference and the QNX 8.0 migration guide as **50 rules with stable IDs,
severities and fix hints**. It runs in milliseconds and needs no SDP, so it fits in a pre-commit hook
or on every pull request.

## Features

| | |
|---|---|
| **Parser** | `[attribute]` lines, global and per-file scope, `?` conditional attributes, `+bool`/`-bool`/`name=value`, `virtual=cpu,bootfile [filter args]`, `+script`, `uid/gid/perms/dperms`, `type=link/dir/fifo`, `search=`, `prefix=`/`mount=`, `+include` (nested, cycle-checked), `target=host`, inline files `{ ... }` with `\}` escapes, quoted names, `${VAR}` expansion, `\` line continuations, `#` comments. Startup-script lines: modifiers (`pri=`, `cpu=`, `argv0=`, `+session`, `+critical`, `+external`), env assignments, `&`, and the internal commands `display_msg`, `procmgr_symlink`, `reopen`, `waitfor`. It never raises: every syntax problem becomes a diagnostic. |
| **Linter** | 50 rules (`ifscope rules`), in [docs/rules.md](docs/rules.md): syntax, bootstrap, boot order, script, files, security, reproducibility, shared libraries, size, performance, portability, and QNX 7 → 8 migration. Per-line and per-file suppression pragmas. |
| **ELF analysis** | With `--search DIR` / `--root DIR` (works like `mkifs -r`) / `--qnx-target`, it resolves host files the way mkifs does and reads them with pyelftools: DT_NEEDED, DT_SONAME (autolink), PT_INTERP (runtime linker) and e_machine (wrong CPU). It also flags libraries nothing needs. Works like mkifs `autoso=list`, without a licence. |
| **Boot visualizer** | Follows the startup script and the helper scripts it launches (`ksh /proc/boot/x.sh`, `sh -c "..."`). It knows which resource manager registers which path (`devc-ser* -u N` → `/dev/serN`, `devb-* name=sd` → `/dev/sd0`, `pci-server` → `/dev/pci`, …) and links every `waitfor`/`reopen` to its provider. Output: Mermaid, Graphviz DOT, JSON, or an SVG timeline in the HTML report. |
| **Image inventory** | Every item in the IFS: target path (with `prefix`/`mount`), kind, source, effective attributes, SONAME / NEEDED, size, and the estimated image size. Table, CSV or JSON. |
| **CI** | `--format sarif` (GitHub code scanning), `--format github` (inline PR annotations), `--format json`, `--fail-on error|warning|info|never`, a composite GitHub Action (`action.yml`) and a self-contained HTML report you can keep as a build artifact. |

## Install

```bash
git clone <this repo> ifscope && cd ifscope
python -m pip install .            # installs the `ifscope` command (needs Python 3.10+)
# or, for development:
python -m pip install -e ".[dev]" && pytest -q
```

The only runtime dependency is `pyelftools`. Without it, everything except ELF analysis still works.

## Usage

```bash
ifscope lint      images/rpi4.build                       # human-readable findings + hints
ifscope lint      images/rpi4.build --search prebuilt/aarch64le   # + DT_NEEDED / SONAME / CPU checks
ifscope lint      images/rpi4.build --root ~/my-sysroot   # like mkifs -r: <root>/${PROCESSOR}/{bin,sbin,lib,...}
ifscope lint      images/rpi4.build --use-env-qnx-target  # resolve under $QNX_TARGET if you have an SDP
ifscope lint      images/rpi4.build -f sarif -o ifscope.sarif
ifscope lint      images/rpi4.build -f github             # ::error file=...,line=... annotations
ifscope inventory images/rpi4.build -f csv -o inventory.csv
ifscope graph     images/rpi4.build --markdown            # ```mermaid block for your README / PR
ifscope graph     images/rpi4.build -f dot | dot -Tsvg > boot.svg
ifscope report    images/rpi4.build -o rpi4.html          # self-contained HTML (no external assets)
ifscope rules                                             # list every rule
```

Useful options: `--disable IFS031,IFS056`, `--only IFS041`, `--min-severity warning`,
`-D QNX_TARGET=/opt/qnx800/target/qnx` (define buildfile variables), `--color always|never`.
Exit status: `0` clean, `1` a finding at or above `--fail-on` (default `error`), `2` usage error.

**Pragmas** inside a buildfile:

```text
waitfor /dev/sensors  # ifscope: provides=/dev/sensors    <- your own resource manager registers this
waitfor /dev/odd      # ifscope: disable=IFS041            <- silence one finding on this line
# ifscope: disable-file=IFS031                              <- silence a rule for the whole file
```

### Try it on the examples

```bash
python scripts/make_sysroot.py                 # synthetic ELF stubs so the library checks have input
ifscope lint examples/broken-qemu.build        # 12 errors, 5 warnings: every planted bug
ifscope lint examples/broken-qemu.build --search examples/sysroot/x86_64   # 19 errors: + DT_NEEDED, PT_INTERP, CPU checks
./scripts/check_examples.sh                    # QEMU, RPi4, RPi5 images: all clean
ifscope report examples/rpi5.build --search examples/sysroot/aarch64le -o rpi5.html
```

| Example | Target | What it shows |
|---|---|---|
| `examples/qemu-x86_64.build` | QEMU x86_64, `[virtual=x86_64,multiboot]`, `startup-x86 -D 8250` | serial, PCI, `devb-eide` + qnx6 mount, io-sock with `devs-em`, DHCP |
| `examples/rpi4.build` | Raspberry Pi 4, `[virtual=aarch64le,raw]`, `startup-bcm2711-rpi4 -u reg` | mini-UART console, SD card, I²C, io-sock `genet`, an app with a `provides=` pragma |
| `examples/rpi5.build` | Raspberry Pi 5, `startup-bcm2712-rpi5 -u reg` | the BSP's helper-script pattern (`ksh /proc/boot/pci_start.sh`, `sh -c "devb-sdmmc-bcm2712 ..."`) |
| `examples/broken-qemu.build` | QEMU x86_64 | a "QNX 7.1 port" with planted bugs (27 findings with `--search`) |

All example buildfiles were written for this project from the documented mkifs syntax. They aren't
copies of BSP files.

## Screenshots

**Terminal: `ifscope lint`**
![ifscope lint output](docs/screenshots/terminal-lint.png)

**ELF checks with `--search` (DT_NEEDED, PT_INTERP, CPU, unused libraries)**
![ELF findings](docs/screenshots/terminal-elf.png)

**Boot sequence: providers, registered paths, and the waits they unblock (red = waits before its provider starts)**
![boot timeline with bugs](docs/screenshots/boot-sequence-broken.png)

**Raspberry Pi 5: helper scripts and `sh -c` are followed to find who creates `/dev/sd0`**
![rpi5 boot timeline](docs/screenshots/boot-sequence-rpi5.png)

**Image inventory**
![inventory](docs/screenshots/inventory-qemu.png)

**`ifscope graph examples/rpi5.build`, rendered by Mermaid**

<img src="docs/screenshots/mermaid-rpi5.png" width="360" alt="mermaid graph">

All screenshots are generated: `scripts/make_screenshots.sh` renders the HTML reports with headless
Chromium (Playwright), and the terminal images are frames from `demo.mp4`.

## CI: GitHub Action

```yaml
- uses: actions/checkout@v4
- uses: panjingxi/ifscope@v0.3.0
  with:
    buildfiles: images/rpi4.build images/qemu.build
    search: prebuilt/aarch64le        # optional
    fail-on: error
- uses: github/codeql-action/upload-sarif@v3
  if: always()
  with: { sarif_file: ifscope.sarif, category: ifscope }
```

The full workflow is in [`docs/github-action-example.yml`](docs/github-action-example.yml). It adds PR
annotations, SARIF upload to code scanning, and the HTML boot report as an artifact. This repository's
own CI workflow (`.github/workflows/ci.yml`) is set up to run the tests on Ubuntu, macOS and Windows
with Python 3.10, 3.12 and 3.13. Locally, the suite has been run on Linux with Python 3.10 and 3.12.

## Build and run

| | |
|---|---|
| **QNX version** | QNX SDP 8.0 / QNX OS 8.0 (QNX Everywhere). Rules follow the 8.0 mkifs reference and *Migrating to QNX OS 8.0*. |
| **Target** | Host tool. It analyzes images for **QEMU x86_64** (`x86_64`: multiboot/bios/uefi/elf/…) and **Raspberry Pi 4 / Pi 5** (`aarch64le`: raw/binary/elf/srec). Any other QNX 8.0 board's buildfile works too. |
| **Toolchain** | Python ≥ 3.10 + `pyelftools`. No QNX SDP, `qcc` or `mkifs` is needed to run. Optional: Playwright/Chromium to regenerate screenshots, ffmpeg + Pillow to regenerate the demo video. |
| **Host OS** | Linux, macOS, Windows (pure Python; paths are handled the way mkifs does on each host). |

```bash
python -m pip install -e ".[dev]"
pytest -q                                   # 90 tests, plus 1 optional real-BSP test
python scripts/make_sysroot.py && ./scripts/check_examples.sh
bash scripts/make_screenshots.sh            # needs: pip install playwright && playwright install chromium
python scripts/make_demo_video.py --all     # renders demo.mp4 from real command output
```

## QNX-specific evidence (where the QNX knowledge lives in the code)

| File / function | QNX 8.0 behaviour it encodes |
|---|---|
| `ifscope/parser.py` · `Parser._parse_text`, `parse_attr_body` | mkifs grammar: attribute scope (line vs. global), `?` conditionals, no spaces around `=` (IFS005), one bracket pair per line (IFS004), space before `#` (IFS006), `\` continuations, `\]` escapes |
| `ifscope/parser.py` · `Parser._read_inline` | inline files end at the first unescaped `}`, so `${VAR}` in a shell script closes them early (IFS008/IFS001). Content can't share the `{`/`}` lines (IFS007). |
| `ifscope/parser.py` · `Parser._bootstrap` | `virtual=[cpu,]bootfile [filter args]`, default CPU, the bootstrap's `PATH`/`LD_LIBRARY_PATH` → `_CS_PATH`/`_CS_LIBPATH`; `physical=` not implemented (IFS013) |
| `ifscope/parser.py` · `Parser._parse_script` | procnto script semantics: modifiers `argv0= cpu= pri=N[f|r|o] ±critical ±external ±session`; internal commands vs `+external`; no pipes, redirection or loops (IFS205) |
| `ifscope/knowledge.py` · `BOOTFILES`, `KNOWN_ATTRS`, `INTERNAL_COMMANDS` | the attribute list, the x86_64/aarch64le bootfile table, the script built-ins from the 8.0 mkifs reference |
| `ifscope/knowledge.py` · `PROVIDERS`, `_serial`, `_devb`, `_i2c`, `_fs_nfs`, `_mount` | which QNX resource manager registers which path: `devc-ser* -uN` → `/dev/serN`, `devb-* name=sd` → `/dev/sd0`, `i2c-* --u1` → `/dev/i2c1`, `pci-server` → `/dev/pci`, `io-sock` → `/dev/socket`, `slogger2` → `/dev/slog2`, … |
| `ifscope/knowledge.py` · `REMOVED_COMMANDS`, `REMOVED_LIB_PATTERNS`, `REMOVED_MOUNT_OPTIONS` | QNX 8.0 migration: io-pkt → io-sock, `devnp-*` → `devs-*`, telnet/ftp/inetd/dhclient/autoipd/rtsold removed, `mntperms/mntuid/mntgid` removed |
| `ifscope/analysis.py` · `analyze`, `Analysis.path_fact`, `find_command` | boot-order model: procnto-provided paths, IFS paths, `[type=link]` and `procmgr_symlink` resolution, runtime-mounted filesystems, command lookup through the bootstrap `PATH` |
| `ifscope/resolver.py` · `Resolver` | mkifs host search order: `search=` attribute, `cd=`, `-r rootdir` → `${PROCESSOR}/{sbin,usr/sbin,boot/sys,bin,usr/bin,lib,lib/dll,usr/lib}`, `${QNX_TARGET}`, `${PFS}` |
| `ifscope/rules.py` · `r_runtime_linker`, `r_needed`, `r_arch` | `/usr/lib/ldqnx-64.so.2` expectation and the `procmgr_symlink` idiom, autolink/SONAME (`libc.so` → `libc.so.6`), `LD_LIBRARY_PATH` reachability, `EM_X86_64` vs `EM_AARCH64` |
| `ifscope/rules.py` · `r_hot_links`, `r_inline_host_dependent`, `r_link_component` | `[type=link]` vs `procmgr_symlink` performance note and the `/tmp` → `/dev/shmem` caution; inline files get 0666 on Linux/macOS hosts but 0644 on Windows hosts; IFS symlinks can't be used as path components |
| `ifscope/rules.py` · `r_fdt`, `r_chkqnx6fs`, `r_procnto_opts` | AArch64 FDT through `startup -u reg|arg` (io-sock `dtb=` removed), don't run `chkqnx6fs` on every boot, procnto `-n` ignored |
| `ifscope/rules.py` · `r_helper_missing` | inside a ksh helper script, `waitfor` is the external `/bin/waitfor` utility, not the procnto built-in |

Sources for each fact are in [`docs/research-notes.md`](docs/research-notes.md).

### Validated on real BSP buildfiles

QNX's public Raspberry Pi 4 and Pi 5 BSP buildfiles (`github.com/qnx/bsp_raspberrypi-bcm2711-rpi4` and
`-bcm2712-rpi5`, 829 and 935 lines) parse with **0 syntax diagnostics and 0 errors or warnings**.
Only informational notes remain (setuid binaries, host-dependent inline-file permissions, `[type=link] /tmp`).
Those files aren't redistributed here. To check them yourself:
`IFSCOPE_REAL_BUILDFILES=rpi4.build:rpi5.build pytest tests/test_realworld.py`.

## Limitations (honest)

* ifscope doesn't build images and doesn't replace `mkifs`. It never reads bootfile (`.boot`) contents, `filter=` programs, `cksum`/`sha256` values or patch files.
* The "who registers which path" table covers the common QNX 8.0 drivers and services. For your own resource managers, add `# ifscope: provides=...`. Unknown paths are warnings, not errors.
* Helper shell scripts are scanned heuristically (commands, `waitfor`); ksh control flow isn't executed.
* ELF checks need the host binaries (`--search`/`--root`/`$QNX_TARGET`). The demo uses **synthetic, metadata-only ELF stubs** (`scripts/make_sysroot.py`), not QNX binaries.
* We didn't boot the example images on hardware or QEMU while writing this; they're analysis fixtures written from the documented syntax.

## Project layout

```
ifscope/            parser.py  analysis.py  rules.py  knowledge.py  resolver.py  elfinfo.py
                    bootgraph.py  inventory.py  report.py  html.py  cli.py  fakeelf.py
examples/           qemu-x86_64.build  rpi4.build  rpi5.build  broken-qemu.build
tests/              90 pytest tests (parser, rules, ELF, examples, CLI/outputs) + optional real-BSP test
scripts/            make_sysroot.py  check_examples.sh  screenshot.py  make_screenshots.sh  make_demo_video.py
docs/               rules.md  research-notes.md  github-action-example.yml  screenshots/
action.yml          composite GitHub Action
demo.mp4            2-minute terminal demo (no audio)   ·   DEMO_SCRIPT.md   ·   DEVPOST.md
```

## License

MIT. See [LICENSE](LICENSE). QNX is a trademark of BlackBerry Limited. This project is independent
and not affiliated with or endorsed by BlackBerry/QNX.
