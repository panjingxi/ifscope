"""Render ifscope HTML reports to PNG with headless Chromium (Playwright).

usage: python scripts/screenshot.py report.html out.png [--full] [--width 1280] [--clip-selector CSS]
"""
import argparse
import os
import pathlib

from playwright.sync_api import sync_playwright


def shoot(html, png, width=1280, height=900, full=False, selector=None, scale=2):
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": width, "height": height}, device_scale_factor=scale)
        pg.goto(pathlib.Path(os.path.abspath(html)).as_uri())
        pg.wait_for_timeout(200)
        if selector:
            pg.locator(selector).first.screenshot(path=png)
        else:
            pg.screenshot(path=png, full_page=full)
        b.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("html")
    ap.add_argument("png")
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=900)
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--selector")
    ap.add_argument("--scale", type=int, default=2)
    a = ap.parse_args()
    shoot(a.html, a.png, a.width, a.height, a.full, a.selector, a.scale)
    print("wrote", a.png)
