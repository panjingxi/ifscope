#!/usr/bin/env python3
"""Render demo.mp4: a scripted terminal session of the real ifscope CLI.

Every command shown is executed for real when the video is rendered; its
actual (colored) output is drawn into frames with Pillow and encoded with
ffmpeg. No audio track (no music, no narration). Screenshots of the HTML
report come from docs/screenshots (see scripts/make_screenshots.sh).

usage:
  python scripts/make_demo_video.py --scene N     # render one scene to out/video/scene_NN.mp4
  python scripts/make_demo_video.py --concat      # join scenes into demo.mp4
  python scripts/make_demo_video.py --all         # everything (slow)
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "out", "video")
W, H = 1920, 1080
FPS = 25
FONT_DIR = "/usr/share/fonts/truetype/dejavu"
MONO = ImageFont.truetype(os.path.join(FONT_DIR, "DejaVuSansMono.ttf"), 21)
MONO_B = ImageFont.truetype(os.path.join(FONT_DIR, "DejaVuSansMono-Bold.ttf"), 21)
SANS = os.path.join(FONT_DIR, "DejaVuSans.ttf")
SANS_B = os.path.join(FONT_DIR, "DejaVuSans-Bold.ttf")

BG = (13, 17, 23)
FG = (220, 226, 234)
DIMC = (125, 135, 150)
ACCENT = (228, 87, 46)
ANSI = {31: (248, 81, 73), 32: (63, 185, 80), 33: (227, 179, 65), 36: (57, 197, 207), 34: (88, 166, 255), 35: (188, 140, 255)}

TERM_X, TERM_Y = 48, 92
CW = MONO.getlength("M")
LH = 28
COLS = int((W - 2 * TERM_X) // CW)
ROWS = (H - TERM_Y - 110) // LH


# ---------------------------------------------------------------------------
# running real commands
# ---------------------------------------------------------------------------
def _shim_dir():
    d = os.path.join(tempfile.gettempdir(), "ifscope-demo-shim")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, "ifscope")
    with open(p, "w") as fh:
        fh.write(f"#!/bin/sh\nexec {sys.executable} -m ifscope \"$@\"\n")
    os.chmod(p, os.stat(p).st_mode | stat.S_IEXEC)
    py = os.path.join(d, "python")
    if not os.path.exists(py):
        os.symlink(sys.executable, py)
    return d


def run(cmd: str) -> str:
    env = dict(os.environ)
    env["PATH"] = _shim_dir() + os.pathsep + env["PATH"]
    env["FORCE_COLOR"] = "1"
    env["COLUMNS"] = str(COLS)
    env["PYTHONPATH"] = ROOT
    r = subprocess.run(["bash", "-c", cmd], cwd=ROOT, env=env, capture_output=True, text=True)
    return (r.stdout + r.stderr).rstrip("\n")


# ---------------------------------------------------------------------------
# ANSI -> styled spans
# ---------------------------------------------------------------------------
SGR = re.compile(r"\033\[([0-9;]*)m")


def parse_ansi(line: str):
    spans, color, bold, dim = [], FG, False, False
    pos = 0
    for m in SGR.finditer(line):
        if m.start() > pos:
            spans.append((line[pos:m.start()], color, bold, dim))
        for code in (m.group(1) or "0").split(";"):
            c = int(code or 0)
            if c == 0:
                color, bold, dim = FG, False, False
            elif c == 1:
                bold = True
            elif c == 2:
                dim = True
            elif c in ANSI:
                color = ANSI[c]
        pos = m.end()
    if pos < len(line):
        spans.append((line[pos:], color, bold, dim))
    return spans


def wrap_spans(spans, cols=COLS):
    """Wrap a styled line to terminal width (hard wrap, like a real terminal)."""
    rows, cur, n = [], [], 0
    for text, color, bold, dim in spans:
        while text:
            room = cols - n
            part, text = text[:room], text[room:]
            cur.append((part, color, bold, dim))
            n += len(part)
            if n >= cols:
                rows.append(cur)
                cur, n = [], 0
    rows.append(cur)
    return rows


# ---------------------------------------------------------------------------
# frame drawing
# ---------------------------------------------------------------------------
def chrome(img, title, caption, step):
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 56], fill=(22, 27, 34))
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        d.ellipse([24 + i * 28, 20, 40 + i * 28, 36], fill=c)
    f = ImageFont.truetype(SANS, 20)
    d.text((W / 2, 28), title, font=f, fill=(170, 178, 190), anchor="mm")
    fb = ImageFont.truetype(SANS_B, 20)
    d.text((W - 28, 28), "ifscope · QNX 8.0", font=fb, fill=ACCENT, anchor="rm")
    if caption:
        d.rectangle([0, H - 84, W, H], fill=(22, 27, 34))
        d.rectangle([0, H - 84, 10, H], fill=ACCENT)
        d.text((40, H - 42), caption, font=ImageFont.truetype(SANS, 28), fill=(235, 238, 242), anchor="lm")
        if step:
            d.text((W - 36, H - 42), step, font=ImageFont.truetype(SANS, 20), fill=DIMC, anchor="rm")


def draw_terminal(rows, title, caption, step, cursor=False):
    img = Image.new("RGB", (W, H), BG)
    chrome(img, title, caption, step)
    d = ImageDraw.Draw(img)
    visible = rows[-ROWS:]
    for r, row in enumerate(visible):
        x = TERM_X
        y = TERM_Y + r * LH
        for text, color, bold, dim in row:
            col = tuple(int(c * 0.62) for c in color) if dim else color
            d.text((x, y), text, font=MONO_B if bold else MONO, fill=col)
            x += CW * len(text)
        if cursor and r == len(visible) - 1:
            d.rectangle([x + 2, y + 3, x + CW, y + LH - 4], fill=FG)
    return img


class Scene:
    def __init__(self, title="jingxi@host: ~/ifscope — bash"):
        self.frames = []  # (Image, seconds)
        self.rows = []
        self.title = title
        self.caption = ""
        self.step = ""

    def hold(self, seconds, cursor=True):
        self.frames.append((draw_terminal(self.rows, self.title, self.caption, self.step, cursor), seconds))

    def type_cmd(self, cmd, cps=28):
        prompt = [("$ ", ANSI[32], True, False)]
        if self.rows and self.rows[-1] == prompt:
            pass  # reuse the idle prompt left by the previous command
        else:
            self.rows.append(list(prompt))
        typed = ""
        step = max(1, len(cmd) // 60)  # long commands type a little faster
        for i in range(0, len(cmd), step):
            typed = cmd[: i + step]
            self.rows[-1] = prompt + [(typed, FG, False, False)]
            self.frames.append((draw_terminal(self.rows, self.title, self.caption, self.step, True), step / cps))
        self.hold(0.35)

    def output(self, text, lines_per_frame=1, frame_s=0.07, hold=1.5):
        for raw in text.split("\n"):
            for row in wrap_spans(parse_ansi(raw)):
                self.rows.append(row)
                if len(self.rows) % lines_per_frame == 0:
                    self.frames.append((draw_terminal(self.rows, self.title, self.caption, self.step), frame_s))
        self.rows.append([("$ ", ANSI[32], True, False)])
        self.hold(hold)

    def cmd(self, cmd, hold=2.0, lines_per_frame=1, shown=None):
        self.type_cmd(shown or cmd)
        self.output(run(cmd), lines_per_frame=lines_per_frame, hold=hold)

    def clear(self):
        self.rows = []

    def card(self, title, subtitle, lines, seconds):
        img = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(img)
        d.rectangle([0, 0, W, 8], fill=ACCENT)
        d.text((W / 2, 330), title, font=ImageFont.truetype(SANS_B, 96), fill=(255, 255, 255), anchor="mm")
        d.text((W / 2, 430), subtitle, font=ImageFont.truetype(SANS, 38), fill=ACCENT, anchor="mm")
        f = ImageFont.truetype(SANS, 30)
        for i, ln in enumerate(lines):
            d.text((W / 2, 540 + i * 52), ln, font=f, fill=(200, 208, 218), anchor="mm")
        self.frames.append((img, seconds))

    def image(self, path, caption, seconds, pan=False, step=""):
        shot = Image.open(path).convert("RGB")
        avail_w, avail_h = W - 120, H - 56 - 84 - 40
        scale = avail_w / shot.width
        shot = shot.resize((int(shot.width * scale), int(shot.height * scale)), Image.LANCZOS)
        positions = [0]
        if pan and shot.height > avail_h:
            n = int(seconds * 12)
            positions = [int((shot.height - avail_h) * i / max(1, n - 1)) for i in range(n)]
        hold_first = 1.2 if pan and len(positions) > 1 else seconds
        for i, y0 in enumerate(positions):
            img = Image.new("RGB", (W, H), (240, 243, 247))
            chrome(img, "ifscope report — Chromium", caption, step)
            crop = shot.crop((0, y0, shot.width, min(shot.height, y0 + avail_h)))
            img.paste(crop, ((W - crop.width) // 2, 56 + 20))
            dur = hold_first if i == 0 else (1 / 12 if i < len(positions) - 1 else 1.5)
            self.frames.append((img, dur))

    def render(self, path):
        tmp = tempfile.mkdtemp(prefix="ifscope-frames-")
        lst = os.path.join(tmp, "list.txt")
        with open(lst, "w") as fh:
            for i, (img, sec) in enumerate(self.frames):
                fp = os.path.join(tmp, f"f{i:05d}.png")
                img.save(fp, compress_level=1)
                fh.write(f"file '{fp}'\nduration {sec:.4f}\n")
            fh.write(f"file '{fp}'\n")  # concat needs the last image repeated
        os.makedirs(os.path.dirname(path), exist_ok=True)
        total = sum(sec for _, sec in self.frames)
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst, "-t", f"{total:.3f}",
                            "-vf", f"fps={FPS},format=yuv420p", "-c:v", "libx264", "-preset", "veryfast",
                            "-tune", "stillimage", "-crf", "20", "-an", "-movflags", "+faststart", path],
                           capture_output=True, text=True)
        shutil.rmtree(tmp, ignore_errors=True)
        if r.returncode:
            raise SystemExit(r.stderr)
        total = sum(s for _, s in self.frames)
        print(f"wrote {path}  ({total:.1f}s, {len(self.frames)} frames)")


# ---------------------------------------------------------------------------
# the storyboard (see DEMO_SCRIPT.md)
# ---------------------------------------------------------------------------
SHOTS = os.path.join(ROOT, "docs", "screenshots")


def scene1(s):
    s.card("ifscope", "Lint · analyze · visualize QNX 8.0 IFS buildfiles",
           ["A host tool for the files you feed to mkifs — Linux, macOS, Windows",
            "Python 3.10+  ·  no QNX SDP or licence needed to run",
            "Targets: QEMU x86_64, Raspberry Pi 4 and Pi 5 images"], 6.0)


def scene2(s):
    s.caption, s.step = "A QNX 7.1 → 8.0 port that 'almost' works. mkifs would only fail at boot.", "1 / 8"
    s.cmd("sed -n '14,42p' examples/broken-qemu.build", hold=4.5, lines_per_frame=2)


def scene3(s):
    s.caption, s.step = "One command, 50 QNX-specific rules: IDs, severities and fix hints", "2 / 8"
    s.cmd("ifscope lint examples/broken-qemu.build", hold=6.0)


def scene4(s):
    s.caption, s.step = "Give it host binaries and it reads ELF: DT_NEEDED, SONAME, PT_INTERP, CPU", "3 / 8"
    s.cmd("ifscope lint examples/broken-qemu.build --search examples/sysroot/x86_64 --only IFS050,IFS052,IFS053,IFS056",
          hold=6.0)


def scene5(s):
    s.caption, s.step = "The startup script becomes a dependency graph (Mermaid / Graphviz / JSON)", "4 / 8"
    s.cmd("ifscope graph examples/rpi5.build | head -n 30", hold=4.0, lines_per_frame=3)


def scene6(s):
    s.caption, s.step = "…and a self-contained HTML report you can attach to any CI run", "5 / 8"
    s.cmd("ifscope report examples/broken-qemu.build --search examples/sysroot/x86_64 -o out/broken-qemu.html", hold=1.5)
    s.image(os.path.join(SHOTS, "report-overview.png"), "Findings with fixes, image stats, estimated IFS size", 6.0, step="5 / 8")
    s.image(os.path.join(SHOTS, "boot-sequence-broken.png"),
            "Boot timeline: services, the paths they register, and the waits they unblock (red = too late)",
            9.0, pan=True, step="5 / 8")
    s.image(os.path.join(SHOTS, "boot-sequence-rpi5.png"),
            "Raspberry Pi 5: ifscope follows helper scripts and sh -c to find who creates /dev/sd0", 6.0, step="5 / 8")
    s.image(os.path.join(SHOTS, "inventory-qemu.png"), "Image inventory: target, source, attributes, size", 5.0, step="5 / 8")


def scene7(s):
    s.caption, s.step = "Clean QNX 8.0 images for QEMU x86_64, Raspberry Pi 4 and Pi 5", "6 / 8"
    s.cmd("./scripts/check_examples.sh", hold=3.0)
    s.cmd("ifscope inventory examples/rpi4.build --search examples/sysroot/aarch64le | head -n 22", hold=5.0, lines_per_frame=3)


def scene8(s):
    s.caption, s.step = "Built for CI: SARIF for code scanning, GitHub annotations, exit codes", "7 / 8"
    s.cmd("ifscope lint examples/broken-qemu.build -f github --fail-on never | head -n 6", hold=3.5)
    s.cmd("ifscope lint examples/broken-qemu.build -f sarif --fail-on never | jq '.runs[0].results | length'", hold=2.5)


def scene9(s):
    s.caption, s.step = "Tested: pytest suite with realistic QEMU / RPi4 / RPi5 buildfiles", "8 / 8"
    s.cmd("python -m pytest -q", hold=4.0)


def scene10(s):
    s.card("ifscope", "catch boot-time bugs before you flash the board",
           ["pip install .   ·   ifscope lint | inventory | graph | report",
            "MIT licensed  ·  QNX 8.0 / QNX Everywhere  ·  Developer Tooling & Host Tools"], 6.0)


SCENES = [scene1, scene2, scene3, scene4, scene5, scene6, scene7, scene8, scene9, scene10]


def render_scene(n):
    s = Scene()
    SCENES[n - 1](s)
    s.render(os.path.join(OUT, f"scene_{n:02d}.mp4"))


def concat():
    parts = [os.path.join(OUT, f"scene_{i:02d}.mp4") for i in range(1, len(SCENES) + 1)]
    lst = os.path.join(OUT, "concat.txt")
    with open(lst, "w") as fh:
        for p in parts:
            fh.write(f"file '{p}'\n")
    dest = os.path.join(ROOT, "demo.mp4")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
                    "-movflags", "+faststart", dest], check=True)
    print("wrote", dest)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--scene", type=int)
    ap.add_argument("--concat", action="store_true")
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args()
    if a.all:
        for i in range(1, len(SCENES) + 1):
            render_scene(i)
        concat()
    elif a.scene:
        render_scene(a.scene)
    elif a.concat:
        concat()
    else:
        ap.print_help()
