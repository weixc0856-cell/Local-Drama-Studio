"""Locate the real subject in a sweep frame so the detail crop can be re-aimed.

Two sweep arms (street_9x16, luxury_1x1) cropped into bokeh / empty background,
which says nothing about the refiner. This renders a labelled full-frame overview
with a fractional grid so a new focus point can be read off directly. CPU only.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw

from drama_studio.paths import output_location

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import test_image_2k_4k as probe  # noqa: E402

RUN = output_location("experiments", "upscale_2k_sweep", "20261121_144317")
TAGS = ["street_9x16", "luxury_1x1"]
TILE_W = 420
TILE = 300
FOV_FRAC = 0.18
# Read off recrop_overview.png: the original focus points hit trees / flat liquid.
NEW_FOCUS = {"street_9x16": (0.50, 0.36), "luxury_1x1": (0.50, 0.63)}
ARMS = ["base", "lanczos_2k", "esrgan_2k"]


def recrop_board() -> None:
    pad, label_h, head_h, left = 12, 26, 34, 170
    width = left + pad + len(ARMS) * (TILE + pad)
    height = head_h + pad + len(TAGS) * (label_h + TILE + pad)
    canvas = Image.new("RGB", (width, height), (16, 16, 18))
    d = ImageDraw.Draw(canvas)
    f, fs = probe.load_font(17), probe.load_font(13)
    d.text((pad, 6), "re-aimed detail crops (CPU only, same pixels as sheet_1/2)",
           font=f, fill=(240, 240, 240))
    for j, arm in enumerate(ARMS):
        d.text((left + pad + j * (TILE + pad), head_h - 18), arm,
               font=fs, fill=(200, 200, 120))
    for i, tag in enumerate(TAGS):
        y = head_h + pad + i * (label_h + TILE + pad)
        fx, fy = NEW_FOCUS.get(tag, (0.5, 0.5))
        d.text((pad, y), tag, font=f, fill=(240, 240, 240))
        d.text((pad, y + 20), f"focus {fx},{fy}", font=fs, fill=(150, 200, 150))
        for j, arm in enumerate(ARMS):
            p = RUN / tag / f"{arm}.png"
            x = left + pad + j * (TILE + pad)
            if not p.exists():
                d.text((x + 8, y + label_h + 8), "missing", font=fs, fill=(200, 120, 120))
                continue
            im = Image.open(p).convert("RGB")
            W, H = im.size
            cx, cy = fx * W, fy * H
            fov = FOV_FRAC * W
            box = (int(cx - fov / 2), int(cy - fov / 2), int(cx + fov / 2), int(cy + fov / 2))
            tile = im.crop(box).resize((TILE, TILE), Image.Resampling.LANCZOS)
            canvas.paste(tile, (x, y + label_h))
    out = RUN / "boards" / "recrop_detail.png"
    canvas.save(out, "PNG")
    print(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", help="sweep run directory; default is the 8-arm sweep")
    ap.add_argument("--tags", help="comma-separated combo tags")
    ap.add_argument("--focus", help="comma-separated x,y per tag, in --tags order")
    args = ap.parse_args()
    global RUN, TAGS, NEW_FOCUS
    if args.run:
        RUN = Path(args.run)
    if args.tags:
        TAGS = [t.strip() for t in args.tags.split(",")]
    if args.focus:
        pts = [tuple(float(v) for v in p.split(",")) for p in args.focus.split(";")]
        NEW_FOCUS = dict(zip(TAGS, pts))

    pad, label_h = 14, 30
    tiles = []
    for tag in TAGS:
        p = RUN / tag / "base.png"
        if not p.exists():
            continue
        im = Image.open(p).convert("RGB")
        th = int(TILE_W * im.height / im.width)
        t = im.resize((TILE_W, th), Image.Resampling.LANCZOS)
        d = ImageDraw.Draw(t)
        f = probe.load_font(13)
        for frac in (0.2, 0.4, 0.6, 0.8):
            x, y = int(frac * TILE_W), int(frac * th)
            d.line([(x, 0), (x, th)], fill=(255, 80, 80), width=1)
            d.line([(0, y), (TILE_W, y)], fill=(80, 200, 255), width=1)
            d.text((x + 2, 2), f"x{frac}", font=f, fill=(255, 120, 120))
            d.text((2, y + 2), f"y{frac}", font=f, fill=(120, 220, 255))
        tiles.append((tag, t))

    width = pad + len(tiles) * (TILE_W + pad)
    height = pad + label_h + max(t.height for _, t in tiles) + pad
    canvas = Image.new("RGB", (width, height), (16, 16, 18))
    d = ImageDraw.Draw(canvas)
    f = probe.load_font(17)
    for i, (tag, t) in enumerate(tiles):
        x = pad + i * (TILE_W + pad)
        d.text((x, pad), f"{tag}  base full frame", font=f, fill=(240, 240, 240))
        canvas.paste(t, (x, pad + label_h))
    out = RUN / "boards" / "recrop_overview.png"
    canvas.save(out, "PNG")
    print(out)
    recrop_board()


if __name__ == "__main__":
    main()