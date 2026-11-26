"""Board-first review sheets for the style-taxonomy benchmark runs.

One board per L2 style (its four Phase-1 variations side by side) and one overview
board per L1 medium (the A/variation of every style in that family). Boards are
derived artifacts: they live under <run>/boards/ and the audit never counts them as
manifest rows. Reviewing boards instead of full-res originals is the token-economy
rule in CLAUDE.md, and every claim in the delivery report cites a board.

  python scripts/build_style_boards.py --run phase1_zimage
  python scripts/build_style_boards.py --run phase1_zimage --only photoreal,traditional_media

Zero absolute paths: everything is resolved through produce.OUTPUT_ROOT.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import produce  # noqa: E402
from test_image_2k_4k import load_font  # noqa: E402

BG = (16, 16, 18)
VAR_ORDER = ["A", "B", "C", "D", "E", "F"]


def fit(im: Image.Image, box_w: int, box_h: int) -> Image.Image:
    """Letterbox into the box so mixed aspect ratios share one grid."""
    im = im.convert("RGB")
    scale = min(box_w / im.width, box_h / im.height)
    w, h = max(1, int(im.width * scale)), max(1, int(im.height * scale))
    im = im.resize((w, h), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (box_w, box_h), (28, 28, 32))
    canvas.paste(im, ((box_w - w) // 2, (box_h - h) // 2))
    return canvas


def style_board(recs: list[dict], run_dir: Path, dst: Path, tile: int = 420) -> None:
    recs = sorted(recs, key=lambda r: VAR_ORDER.index(r.get("variation") or "Z"))
    head, lab, pad = 46, 24, 10
    tw, th = tile, int(tile * 1.22)
    width = pad + len(recs) * (tw + pad)
    height = head + pad + lab + th + pad
    canvas = Image.new("RGB", (width, height), BG)
    d = ImageDraw.Draw(canvas)
    f, fs = load_font(17), load_font(13)
    r0 = recs[0]
    d.text((pad, 6), f"{r0['l2']}  [{r0['l1']}]  {len(recs)} variations", font=f,
           fill=(240, 240, 240))
    for j, r in enumerate(recs):
        x = pad + j * (tw + pad)
        d.text((x, head), f"{r.get('variation')} · {r.get('variation_type')}"
               f" · {r.get('seconds', 0):.0f}s", font=fs, fill=(200, 200, 120))
        p = run_dir / (r.get("rel_path") or "")
        y = head + lab
        if r.get("rel_path") and p.exists():
            canvas.paste(fit(Image.open(p), tw, th), (x, y))
        else:
            d.rectangle([x, y, x + tw, y + th], outline=(120, 70, 70))
            d.text((x + 8, y + 8), "missing", font=fs, fill=(220, 130, 130))
    dst.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(dst, "PNG")


def overview_board(l1: str, recs: list[dict], run_dir: Path, dst: Path,
                   cols: int = 8, tile: int = 340) -> None:
    """One tile per style (its A variation), labelled, in a fixed grid."""
    by_style = {}
    for r in recs:
        cur = by_style.get(r["l2"])
        if cur is None or (r.get("variation") == "A"):
            by_style[r["l2"]] = r
    rows = sorted(by_style.items())
    head, lab, pad = 46, 22, 10
    tw, th = tile, int(tile * 1.3)
    n_rows = (len(rows) + cols - 1) // cols
    width = pad + cols * (tw + pad)
    height = head + pad + n_rows * (lab + th + pad)
    canvas = Image.new("RGB", (width, height), BG)
    d = ImageDraw.Draw(canvas)
    f, fs = load_font(19), load_font(13)
    d.text((pad, 8), f"{l1} — {len(rows)} styles (A variation)", font=f, fill=(240, 240, 240))
    for i, (sid, r) in enumerate(rows):
        cx, cy = i % cols, i // cols
        x = pad + cx * (tw + pad)
        y = head + pad + cy * (lab + th + pad)
        d.text((x, y), f"{sid}", font=fs, fill=(200, 200, 120))
        p = run_dir / (r.get("rel_path") or "")
        if r.get("rel_path") and p.exists():
            canvas.paste(fit(Image.open(p), tw, th), (x, y + lab))
        else:
            d.rectangle([x, y + lab, x + tw, y + lab + th], outline=(120, 70, 70))
    dst.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(dst, "PNG")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="phase1_zimage")
    ap.add_argument("--only", default="", help="comma list of L1 ids (overview only)")
    ap.add_argument("--cols", type=int, default=8)
    ap.add_argument("--rows", type=int, default=4, help="max tile rows per overview board")
    args = ap.parse_args()

    run_dir = produce.OUTPUT_ROOT / "experiments" / "image_styles" / args.run
    recs = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    boards = run_dir / "boards"
    boards.mkdir(parents=True, exist_ok=True)

    by_style: dict[str, list[dict]] = defaultdict(list)
    by_l1: dict[str, list[dict]] = defaultdict(list)
    for r in recs:
        if r.get("rel_path"):
            by_style[r["l2"]].append(r)
            by_l1[r["l1"]].append(r)

    for sid, srecs in sorted(by_style.items()):
        style_board(srecs, run_dir, boards / "styles" / f"{sid}.png")
    print(f"style boards: {len(by_style)} -> {boards / 'styles'}")

    want = {x.strip() for x in args.only.split(",") if x.strip()}
    per_board = args.cols * args.rows
    for l1, lrecs in sorted(by_l1.items()):
        if want and l1 not in want:
            continue
        styles = sorted({r["l2"] for r in lrecs})
        for i in range(0, len(styles), per_board):
            chunk = set(styles[i:i + per_board])
            part = "" if len(styles) <= per_board else f"_{i // per_board + 1}"
            dst = boards / f"overview_{l1}{part}.png"
            overview_board(l1, [r for r in lrecs if r["l2"] in chunk], run_dir, dst,
                           cols=args.cols)
            print(f"{dst.name}  ({len(chunk)} styles)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
