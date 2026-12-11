"""Compose a labeled review board from images (POC only)."""
import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--tile", type=int, default=512)
    ap.add_argument("images", nargs="+")
    a = ap.parse_args()
    items = []
    for spec in a.images:
        label, path = spec.split("=", 1) if "=" in spec else (Path(spec).stem, spec)
        im = Image.open(path).convert("RGB")
        im.thumbnail((a.tile, a.tile), Image.LANCZOS)
        items.append((label, im))
    cols = min(3, len(items))
    rows = (len(items) + cols - 1) // cols
    W, H = cols * a.tile, rows * (a.tile + 28)
    board = Image.new("RGB", (W, H), (18, 18, 18))
    d = ImageDraw.Draw(board)
    try:
        font = ImageFont.truetype("arial.ttf", 18)
    except OSError:
        font = ImageFont.load_default()
    for i, (label, im) in enumerate(items):
        x = (i % cols) * a.tile + (a.tile - im.width) // 2
        y = (i // cols) * (a.tile + 28) + 28
        board.paste(im, (x, y))
        d.text(((i % cols) * a.tile + 6, (i // cols) * (a.tile + 28) + 4), label, fill=(230, 230, 230), font=font)
    board.save(a.out)
    print(json.dumps({"out": a.out, "tiles": len(items)}))


if __name__ == "__main__":
    main()
