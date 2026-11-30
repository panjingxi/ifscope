# ifscope demo video script (1:57, under the 3-minute limit)

`demo.mp4` is rendered from this storyboard by `scripts/make_demo_video.py`. Every command on
screen is executed for real at render time, and its actual colored output is drawn into the frames.
The video has **no audio and no music**: on-screen captions carry the story. If you want to record a
voice-over, the narration below matches the timings. 1920×1080, 25 fps, H.264.

| Time | Scene | On screen | Caption (burned in) | Optional narration |
|---|---|---|---|---|
| 0:00–0:06 | 1 · Title | "ifscope — Lint · analyze · visualize QNX 8.0 IFS buildfiles"; host tool, Python 3.10+, no SDP; targets QEMU x86_64, RPi 4, RPi 5 | — | "Every QNX system boots from a buildfile. ifscope checks it on your laptop, before you flash anything." |
| 0:06–0:13 | 2 · The problem | `sed -n '14,42p' examples/broken-qemu.build`: the startup script of a QNX 7.1 port with commented bugs | A QNX 7.1 → 8.0 port that 'almost' works. mkifs would only fail at boot. | "Here's a port from QNX 7.1. It looks fine, and most of these bugs only show up as boot stalls on the target." |
| 0:13–0:26 | 3 · Lint | `ifscope lint examples/broken-qemu.build` scrolls: waitfor before pci-server (IFS042), /dev/sd0 never created (IFS041), io-pkt gone in 8.0 (IFS401), mntperms removed (IFS404), pipe in a startup script (IFS205), foreground ksh (IFS043), missing programs (IFS201), runtime linker (IFS050), `${HOSTNAME}` closing an inline file (IFS008) → "12 errors, 5 warnings, 2 info" | One command, 50 QNX-specific rules: IDs, severities and fix hints | "One command. Each finding has a rule ID, the exact line, and a concrete fix." |
| 0:26–0:38 | 4 · ELF | `ifscope lint … --search examples/sysroot/x86_64 --only IFS050,IFS052,IFS053,IFS056`: missing DT_NEEDED libraries, PT_INTERP `/usr/lib/ldqnx-64.so.2` not provided, an aarch64 binary in an x86_64 image, an unused library | Give it host binaries and it reads ELF: DT_NEEDED, SONAME, PT_INTERP, CPU | "Point it at your binaries and it reads the ELF headers, like mkifs autoso, without needing a licence." |
| 0:38–0:45 | 5 · Graph | `ifscope graph examples/rpi5.build \| head -n 30`: Mermaid flowchart with `registers` / `unblocks` edges | The startup script becomes a dependency graph (Mermaid / Graphviz / JSON) | "The startup script becomes a dependency graph you can paste into any PR." |
| 0:45–1:19 | 6 · HTML report | `ifscope report … -o out/broken-qemu.html`, then the report: summary cards and findings; boot timeline (pan) with a red arrow for the too-early waitfor; the Raspberry Pi 5 timeline where ifscope follows helper scripts and `sh -c` to find who creates `/dev/sd0`; the image inventory with sizes | Findings… / Boot timeline… (red = too late) / Raspberry Pi 5: ifscope follows helper scripts… / Image inventory… | "The HTML report is one self-contained file. Services keep running on the teal lifelines. Amber nodes are the paths they register, and a red arrow means you're waiting for something that hasn't started yet." |
| 1:19–1:33 | 7 · Clean images | `./scripts/check_examples.sh`: QEMU x86_64, RPi4, RPi5 all "0 error(s), 0 warning(s), 0 info"; `ifscope inventory examples/rpi4.build …` table | Clean QNX 8.0 images for QEMU x86_64, Raspberry Pi 4 and Pi 5 | "The fixed images for QEMU, Pi 4 and Pi 5 come back clean, with a full inventory and size estimate." |
| 1:33–1:46 | 8 · CI | `ifscope lint … -f github` (`::error file=…,line=…`), `ifscope lint … -f sarif \| jq '.runs[0].results \| length'` → 19 | Built for CI: SARIF for code scanning, GitHub annotations, exit codes | "It's built for CI: pull-request annotations, SARIF for code scanning, and a ready-made GitHub Action." |
| 1:46–1:51 | 9 · Tests | `python -m pytest -q` → 90 passed, 1 skipped (optional real-BSP test) | Tested: pytest suite with realistic QEMU / RPi4 / RPi5 buildfiles | "Ninety tests cover the grammar, every rule and every output format." |
| 1:51–1:57 | 10 · End card | "ifscope — catch boot-time bugs before you flash the board"; `pip install .`; MIT; QNX 8.0 / QNX Everywhere; Developer Tooling & Host Tools | — | "ifscope. Catch boot-time bugs before you flash the board." |

## Re-rendering

```bash
python scripts/make_sysroot.py
bash scripts/make_screenshots.sh              # report screenshots used in scene 6
for i in $(seq 1 10); do python scripts/make_demo_video.py --scene $i; done
python scripts/make_demo_video.py --concat    # -> demo.mp4
```
