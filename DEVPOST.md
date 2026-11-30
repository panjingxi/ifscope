# ifscope: a linter, analyzer and visualizer for QNX 8.0 IFS buildfiles

**Category:** Developer Tooling & Host Tools
**Built with:** Python 3.10+, pyelftools, Mermaid, SVG, Playwright (screenshots), ffmpeg (demo video), GitHub Actions / SARIF
**Targets:** QNX 8.0 (QNX Everywhere): QEMU x86_64, Raspberry Pi 4, Raspberry Pi 5
**Tagline:** Catch boot-time bugs in your QNX image before you flash the board.

---

## Inspiration

Every QNX system starts as a buildfile: the text file `mkifs` turns into the image filesystem
(IFS) that the board boots. It looks like a list of files, but it's really a small program. It picks
the startup code and kernel, sets the `PATH` and library path every process inherits, and runs a startup
script line by line inside procnto.

When that program is wrong, you find out late. You build with `mkifs`, which needs a licensed SDP host
and only checks syntax and missing files. Then you flash or boot it and read a serial console.
A `waitfor /dev/pci` placed one line above `pci-server &` costs a silent five-second stall on every
boot. A typo'd device path or a missing `libslog2.so.1` means a driver that never starts. A `${HOME}` in
an inline shell script closes the inline file early, and the rest of your script becomes garbage
"files". Porting a QNX 7.1 BSP to 8.0 adds more: io-pkt is gone, several utilities and mount options
were removed, and AArch64 boards pass the device tree differently.

We wanted the feedback loop a modern language gets from a linter, for the file that decides whether a
QNX system boots at all, and on any laptop or CI runner, without an SDP install.

## What it does

`ifscope` is a host-side command-line tool (Linux, macOS, Windows) that understands QNX 8.0 buildfiles.

* **Parses** the full mkifs buildfile grammar: global and per-file `[attributes]`, `?` conditionals,
  `virtual=cpu,bootfile`, `+script`, `uid/gid/perms`, `type=link`, `search=`, `prefix=`/`mount=`,
  nested `+include`, inline files `{ ... }` with escapes, quoted names, variables, line continuations
  and comments. It also parses the startup-script language: modifiers like `[pri=20f]` and
  `[+session]`, environment assignments, background `&`, and the procnto built-ins `waitfor`,
  `reopen`, `procmgr_symlink` and `display_msg`. It never crashes on bad input; problems become
  diagnostics.
* **Lints** with 50 rules, each with a stable ID, severity, fix hint and a link to the QNX 8.0 doc it
  comes from. Examples: bootfile missing or not first, `startup-*` not first or `procnto` not last,
  `waitfor` on a path nothing creates, `waitfor` *before* the driver that creates it, programs not in
  the image or not on `PATH`, interactive shells blocking the script, duplicate target paths,
  world-writable and setuid files, inline files whose permissions depend on the build host's OS,
  `[type=link]` on hot paths where QNX recommends `procmgr_symlink`, unsupported shell syntax in
  startup scripts, and a set of **QNX 7 → 8 migration** rules (io-pkt/`devnp-*`, removed utilities,
  `mntperms`, `chkqnx6fs` at boot, `startup -u reg` for FDT on AArch64).
* **Reads ELF** when you point it at the host binaries (`--search`, `--root` like `mkifs -r`, or
  `$QNX_TARGET`). It resolves files the way mkifs does, then checks every binary's `DT_NEEDED`
  against what's in the image (honouring SONAME autolink and `LD_LIBRARY_PATH`), verifies the runtime
  linker at `/usr/lib/ldqnx-64.so.2` (or that a `procmgr_symlink` creates it before dynamic programs
  start), catches `aarch64le` binaries in `x86_64` images, and lists libraries nothing uses. It's like
  mkifs `autoso=list`, without a licence.
* **Visualizes the boot.** It turns the startup script into an ordered timeline and a dependency
  graph: which service registers which path (`devc-serminiuart -u1` → `/dev/ser1`,
  `devb-sdmmc ... name=sd` → `/dev/sd0`, …) and which `waitfor`/`reopen` each one unblocks. It also
  follows the helper scripts BSPs launch with `ksh /proc/boot/x.sh` or `sh -c "..."`. Output is
  Mermaid, Graphviz, JSON, or an SVG timeline.
* **Inventories the image**: every target path, its source, effective attributes, SONAME and
  dependencies, and size, with an estimated total.
* **Fits CI**: SARIF for GitHub code scanning, `::error` annotations on pull requests, JSON,
  configurable `--fail-on`, a composite GitHub Action, and a self-contained HTML report (no external
  assets) to keep as a build artifact.

## How we built it

* **Research first.** We went through the QNX SDP 8.0 `mkifs` reference (grammar, every attribute,
  bootfile table, script modifiers and built-ins, search-path rules, inline-file permission
  defaults) and the *Migrating to QNX OS 8.0* guide. Each fact became a rule or a knowledge-table
  entry, recorded with its source in `docs/research-notes.md`. We also read QNX's public Raspberry Pi
  4/5 BSP buildfiles to learn real-world idioms, such as helper scripts and `sh -c` driver launches.
* **A tolerant hand-written parser** (`ifscope/parser.py`) that keeps exact line numbers through
  includes, inline files and continuations, and reports syntax problems as diagnostics instead of
  exceptions.
* **A semantic model** (`ifscope/analysis.py`): the IFS file table with `prefix`/`mount`, IFS
  symlinks and `procmgr_symlink` resolution, `_CS_PATH`/`_CS_LIBPATH` from the bootstrap, runtime
  mounts (`mount`, `fs-nfs3`, `devb-* mount=`), and a "who registers what" table for QNX resource
  managers (`ifscope/knowledge.py`) that parses driver arguments such as `-u10` and `name=sd`.
* **Rules** are small generator functions over that model (`ifscope/rules.py`) with a registry that
  powers `ifscope rules`, SARIF metadata and the docs.
* **ELF analysis** uses pyelftools. So the shared-library checks can be tested without proprietary
  binaries, we wrote a tiny ELF64 writer (`ifscope/fakeelf.py`) that emits valid,
  metadata-only files with chosen DT_NEEDED/SONAME/PT_INTERP/e_machine. The standard `file` utility
  identifies them as normal ELF binaries.
* **Renderers** for text, JSON, SARIF 2.1.0, GitHub annotations, Mermaid, DOT, and a single-file HTML
  report with a hand-drawn SVG boot timeline.
* **Tests**: 90 pytest tests covering the grammar, every rule's positive and negative cases, ELF
  checks, the example images and all CLI output formats. They pass on Python 3.10 and 3.12.
* **Demo assets**: screenshots are rendered from the real HTML reports with headless Chromium, and
  the demo video is rendered frame-by-frame from the real command output with Pillow + ffmpeg.

## Challenges we ran into

* **The grammar is subtle.** `[uid=0] [gid=0] file` is documented as wrong. `perms = 0755` with
  spaces silently becomes three attributes. A `#` glued to a filename isn't a comment. Inline files
  end at the first unescaped `}`, which is great for catching `${VAR}` bugs and terrible for naive
  parsers. Getting these right while keeping accurate line numbers took several iterations.
* **No false positives on real files.** A linter that cries wolf gets disabled. We tuned the rules
  until QNX's own RPi4 and RPi5 BSP buildfiles (829 and 935 lines) produce zero errors and zero
  warnings. Along the way we learned that in a `ksh` helper script, `waitfor` is the external
  `/bin/waitfor` utility, not the procnto built-in. That turned into a rule.
* **Knowing which driver creates which path** isn't written down in one place. Serial drivers number
  ports from `-u`, block drivers take `name=`, I²C uses `--u1`, and some drivers are launched
  through `sh -c` or helper scripts. We built a small, extensible provider table and an escape hatch
  (`# ifscope: provides=/dev/x`) for custom resource managers.
* **Testing ELF logic without QNX binaries**, solved by generating synthetic ELF stubs.

## Accomplishments that we're proud of

* 50 documented rules with fix hints, each traceable to QNX 8.0 documentation.
* Zero errors and warnings on QNX's real Raspberry Pi 4/5 BSP buildfiles, while the deliberately
  broken example triggers 19 distinct rules (27 findings with ELF analysis).
* A boot timeline that makes ordering bugs obvious: a red arrow pointing *up* means you wait for
  something that hasn't started yet.
* Runs anywhere Python runs, in milliseconds. No SDP, no licence server, no target.
* Ready for CI on day one: SARIF, PR annotations, a GitHub Action, and an HTML artifact.

## What we learned

* How a QNX system actually comes up: `startup-*` → `procnto-smp-instr` → a procnto-interpreted
  script where every `waitfor` is a synchronization point between resource managers.
* The differences between `[type=link]` symlinks in the IFS and `procmgr_symlink` in the path
  manager, and why the runtime linker conventionally ends up at `/usr/lib/ldqnx-64.so.2`.
* What changed from QNX 7.1 to 8.0 for buildfiles: io-sock, toybox, FDT via startup, removed options.
* Small details that cause non-reproducible images, such as inline files getting 0666 on Linux but
  0644 on Windows build hosts.

## What's next for ifscope

* A **VS Code extension** (QNX Toolkit users) with inline diagnostics and a live boot-graph panel,
  through a small language server.
* **Auto-fix** for mechanical findings (`--fix`): reorder `waitfor` below its provider, add missing
  libraries from `--search`, escape braces in inline files.
* **Boot-time budgeting**: combine the timeline with `waitfor` timeouts and image size to estimate
  worst-case boot latency, and compare two buildfiles (`ifscope diff`).
* A **bigger provider table** for the rest of the QNX 8.0 driver catalogue, shipped as data so
  BSP vendors can contribute entries.
* Checks against an extracted IFS (`dumpifs` output) to compare what was built with what was intended.

## Try it

```bash
pip install .
python scripts/make_sysroot.py
ifscope lint examples/broken-qemu.build --search examples/sysroot/x86_64
ifscope report examples/rpi5.build --search examples/sysroot/aarch64le -o rpi5.html
```

Built for QNX 8.0 / QNX Everywhere. Host tool for QEMU x86_64 and Raspberry Pi 4/5 images.
Toolchain: Python. MIT licensed.
