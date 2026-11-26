"""Compose per-theme boards into compact review pages for board-first review.

Reuses the boards already written by benchmark_visual_style_range.py, so no original
image is re-read at full resolution. Each page holds N theme boards in a grid, scaled
down; labels and per-image timings stay legible.

Usage: python scripts/build_style_review_pages.py --run full_v1 [--per-page 4] [--scale 0.64]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import produce  # noqa: E402
import test_image_2k_4k as probe  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="full_v1")
    ap.add_argument("--per-page", type=int, default=4)
    ap.add_argument("--scale", type=float, default=0.64)
    ap.add_argument("--cols", type=int, default=2)
    args = ap.parse_args()

    run_dir = produce.OUTPUT_ROOT / "experiments" / "style_range" / args.run
    boards = sorted(p for p in (run_dir / "boards").glob("*.png") if p.stem != "overview")
    if not boards:
        raise SystemExit(f"no theme boards under {run_dir / 'boards'}")

    out_dir = run_dir / "boards" / "review_pages"
    out_dir.mkdir(parents=True, exist_ok=True)
    pad, head = 10, 30
    f = probe.load_font(19)
    pages = [boards[i:i + args.per_page] for i in range(0, len(boards), args.per_page)]
    for pi, group in enumerate(pages, 1):
        tiles = []
        for b in group:
            im = Image.open(b).convert("RGB")
            tiles.append((b.stem, im.resize(
                (int(im.width * args.scale), int(im.height * args.scale)),
                Image.Resampling.LANCZOS)))
        tw = max(t.width for _, t in tiles)
        th = max(t.height for _, t in tiles)
        rows = (len(tiles) + args.cols - 1) // args.cols
        canvas = Image.new("RGB", (pad + args.cols * (tw + pad),
                                   head + pad + rows * (th + pad)), (16, 16, 18))
        d = ImageDraw.Draw(canvas)
        ids = " ".join(name for name, _ in tiles)
        d.text((pad, 6), f"review page {pi}/{len(pages)}  ·  {ids}", font=f, fill=(240, 240, 240))
        for i, (_, t) in enumerate(tiles):
            x = pad + (i % args.cols) * (tw + pad)
            y = head + pad + (i // args.cols) * (th + pad)
            canvas.paste(t, (x, y))
        out = out_dir / f"page{pi:02d}.png"
        canvas.save(out, "PNG")
        print(f"{out}  {canvas.width}x{canvas.height}  [{ids}]", flush=True)


if __name__ == "__main__":
    main()