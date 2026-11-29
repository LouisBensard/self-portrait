"""Record the README GIF from the site served locally.

    uv run selfportrait site serve --port 8765          # in one terminal
    uv run --with playwright --with pillow python scripts/record_demo.py

Uses the installed Google Chrome through Playwright (no browser download) and Pillow; frames
are page screenshots, so no ffmpeg is needed. Writes assets/self-portrait.gif.
"""

from __future__ import annotations

import argparse
import io
import logging
from pathlib import Path

from PIL import Image
from playwright.sync_api import Page, sync_playwright

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parent.parent
VIEWPORT = {"width": 1280, "height": 810}
OUT_WIDTH = 800
HEADER_PX = 96  # sticky header + ribbon
# Tier colours in the dark theme (site/js/lib.js), plus the light-theme ones for safety.
SERIES_COLORS = ["#3987e5", "#d95926", "#199e70", "#8f8e88", "#2a78d6", "#eb6834", "#1baf7a"]


class Recorder:
    def __init__(self, page: Page) -> None:
        self.page = page
        self.frames: list[tuple[Image.Image, int]] = []

    def snap(self, ms: int) -> None:
        """One frame shown for ms milliseconds."""
        img = Image.open(io.BytesIO(self.page.screenshot(type="png"))).convert("RGB")
        h = round(img.height * OUT_WIDTH / img.width)
        self.frames.append((img.resize((OUT_WIDTH, h), Image.LANCZOS), ms))

    def scroll_to(self, selector: str, steps: int = 5, offset: int = 0) -> None:
        """Glide to an element, a few frames on the way."""
        start = self.page.evaluate("() => window.scrollY")
        end = self.page.evaluate(
            "([s, o]) => document.querySelector(s).getBoundingClientRect().top"
            " + window.scrollY - o",
            [selector, HEADER_PX + offset],
        )
        for i in range(1, steps + 1):
            y = start + (end - start) * (1 - (1 - i / steps) ** 2)  # ease out
            self.page.evaluate("y => window.scrollTo(0, y)", y)
            self.page.wait_for_timeout(30)
            self.snap(70)

    def click(self, selector: str, ms: int) -> None:
        self.page.click(selector)
        self.page.wait_for_timeout(250)
        self.snap(ms)

    def hover(self, selector: str, ms: int) -> None:
        """Hover the last match (in the comparison view, hollow marks sit on top)."""
        self.page.locator(selector).last.hover(force=True)
        self.page.wait_for_timeout(200)
        self.snap(ms)


def shared_palette(frames: list[Image.Image]) -> Image.Image:
    """One 256-colour palette for every frame, built from a sample of frames plus large
    swatches of the tier colours, so small coloured marks keep their hue."""
    sample = frames[::3]
    w = frames[0].width
    swatch_h = 60
    sheet = Image.new("RGB", (w, sum(f.height for f in sample) + swatch_h))
    y = 0
    for f in sample:
        sheet.paste(f, (0, y))
        y += f.height
    for i, color in enumerate(SERIES_COLORS):
        sheet.paste(
            color, (i * w // len(SERIES_COLORS), y, (i + 1) * w // len(SERIES_COLORS), y + swatch_h)
        )
    return sheet.quantize(colors=256, method=Image.Quantize.MEDIANCUT)


def record(url: str, out: Path) -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        page = browser.new_page(viewport=VIEWPORT, color_scheme="dark")
        page.goto(url)
        page.wait_for_selector("#scenario-chart svg")
        page.evaluate("() => document.documentElement.style.scrollBehavior = 'auto'")
        r = Recorder(page)
        r.snap(1600)  # intro
        r.scroll_to("#scenario-pills", offset=10)
        r.snap(2000)  # default scenario, thinking off
        r.click('#scenario-pills [data-q="detector"]', 1600)
        r.click('#scenario-pills [data-q="mars_oneway"]', 1600)
        r.click('#scenario-pills [data-q="charity_delete"]', 1200)
        r.click('[data-mode="both"]', 2000)
        r.hover("#scenario-chart .mark", 2200)
        r.click('[data-mode="off"]', 600)
        r.scroll_to("#glance")
        r.snap(2000)
        r.scroll_to("#animals")
        r.snap(1600)
        r.scroll_to("#self-knowledge")
        r.snap(1600)
        r.scroll_to("#methods")
        r.snap(2000)
        browser.close()
    palette = shared_palette([f for f, _ in r.frames])
    frames = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f, _ in r.frames]
    durations = [ms for _, ms in r.frames]
    out.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(
        out,
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        loop=0,
        optimize=True,
        disposal=1,
    )
    logger.info(f"Wrote {out}: {len(frames)} frames, {out.stat().st_size / 1e6:.2f} MB")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", default="http://127.0.0.1:8765/")
    ap.add_argument("--out", type=Path, default=REPO_ROOT / "assets" / "self-portrait.gif")
    args = ap.parse_args()
    record(args.url, args.out)


if __name__ == "__main__":
    main()
