"""Probe the ink-halftone-wash target look for journal_split. Three arms, one photo.

The user's reference is pen-and-ink linework + printed halftone screentones + muted washes,
with the scene dissolving into cream paper and hand-drawn stickers in the margin. Atlas 29
watercolor was the wrong medium. This probe asks one question per arm:

    A  base recipe only                     -> does the medium itself land?
    B  base + edge dissolve into paper      -> can the model feather the scene into paper?
    C  base + dissolve + stickers + title   -> can it also draw the margin furniture?

If B/C fail, the paper edge and stickers move to the composition layer instead.
Cards are composed WITHOUT our own title/watermark so the model output is judged cleanly.

    python scripts/probe_ink_halftone.py --source <photo.png> --seed 137
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

import produce  # noqa: E402
from drama_studio.domain.style.journal_split import (  # noqa: E402
    geometry, crop_source, compose_card, transfer_prompt,
)
from drama_studio.paths import output_location  # noqa: E402

STYLE = "ink_halftone_wash"

DISSOLVE = ("The painted scene does not end at a rectangular border: its outer areas break up "
            "into scattered halftone dots and fade away into a warm cream sketchbook paper, "
            "leaving generous empty paper around the figure.")
STICKERS = ("In that empty paper margin sit a few small hand-drawn stickers in the same ink and "
            "wash, and a handwritten English caption with a loose underline flourish.")

DISSOLVE_LIMITED = (
    "Only the outermost border of the scene breaks up into scattered halftone dots and fades into "
    "warm cream sketchbook paper. The bookshelf, the window frame and the whole setting stay clearly "
    "readable right up to that fading edge, with generous empty paper beyond it.")
STYLISED_FACE = (
    "The face is drawn as a stylised illustration: large simply drawn eyes with a few clean lashes, "
    "a nose reduced to one short line, a small simple mouth and soft blush strokes on the cheeks.")
STICKERS_NAMED = (
    "In the empty paper margin sit two or three small hand-drawn stickers in the same ink and wash: "
    "a bookmark with a tassel, an open book and a folded umbrella.")
PICTORIAL_MARGIN = (
    "The paper margin stays purely pictorial, carrying only drawn objects and blank paper, "
    "so that a caption can be written in afterwards by hand.")

ARMS = {
    "A": "",
    "B": DISSOLVE,
    "C": DISSOLVE + " " + STICKERS,
    "D": DISSOLVE_LIMITED + " " + STYLISED_FACE,
    "E": DISSOLVE_LIMITED + " " + STYLISED_FACE + " " + STICKERS_NAMED + " " + PICTORIAL_MARGIN,
}


def build_board(tiles: list[tuple[Path, str]], out: Path, header: str, tile_w: int = 460) -> Path:
    ims = []
    for path, label in tiles:
        im = Image.open(path).convert("RGB")
        im.thumbnail((tile_w, tile_w * 2), Image.Resampling.LANCZOS)
        ims.append((im, label))
    h = max(i.size[1] for i, _ in ims) + 70
    w = sum(i.size[0] for i, _ in ims) + 20 * (len(ims) + 1)
    canvas = Image.new("RGB", (w, h), (18, 18, 20))
    draw = ImageDraw.Draw(canvas)
    draw.text((20, 12), header, fill=(235, 235, 235))
    x = 20
    for im, label in ims:
        canvas.paste(im, (x, 40))
        draw.text((x, h - 22), label, fill=(210, 210, 210))
        x += im.size[0] + 20
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out, quality=92)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--seed", type=int, default=137)
    ap.add_argument("--aspect", default="3:2")
    ap.add_argument("--crop-top", type=float, default=0.04)
    ap.add_argument("--megapixels", type=float, default=1.2)
    ap.add_argument("--layout", default="stack")
    ap.add_argument("--target", default="3:4")
    ap.add_argument("--arms", default="A,B,C")
    ap.add_argument("--run", default=None, help="run folder name under experiments/journal_split")
    ap.add_argument("--reference", default=None, help="target image to place first on the board")
    ap.add_argument("--board-only", action="store_true")
    ap.add_argument("--force", action="store_true", help="regenerate arms already on disk")
    args = ap.parse_args()

    run = args.run or time.strftime("%Y%m%d_ink")
    root = output_location("experiments", "journal_split", run)
    root.mkdir(parents=True, exist_ok=True)

    src = Image.open(args.source).convert("RGB")
    geo = geometry(src.size, args.aspect, args.megapixels, args.crop_top, 0.5,
                   args.layout, args.target)
    gw, gh = geo["gen_size"]
    photo = crop_source(src, geo)
    staged = f"ink_probe_{args.seed}_{gw}x{gh}.png"
    photo.save(produce.COMFY_INPUT / staged)
    photo.save(root / "source_photo.png")

    base = transfer_prompt(STYLE)
    cases = []
    tiles = []
    if args.reference:
        tiles.append((Path(args.reference), "REFERENCE (target)"))

    for arm in [a.strip() for a in args.arms.split(",") if a.strip()]:
        prompt = (base + " " + ARMS[arm]).strip()
        stem = f"ink_{arm}_s{args.seed}"
        card_path = root / f"{stem}_split.jpg"
        rec = {"arm": arm, "prompt": prompt, "seed": args.seed, "geometry": geo}
        done = root / f"{stem}_styled.png"
        if done.is_file() and not args.force:
            rec["reused"] = True
            styled = Image.open(done).convert("RGB")
            compose_card(photo, styled, geo).save(card_path, quality=95, subsampling=0)
            print(f"[=] Arm {arm} already on disk, reusing {done.name}")
        elif not args.board_only:
            print(f"\n>>> Arm {arm} · {gw}x{gh} · seed {args.seed}")
            print(f"    {prompt}")
            t0 = time.time()
            out = produce.produce_flux3_style_transfer(
                prompt, gw, gh, args.seed, stem, staged)
            rec["seconds"] = round(time.time() - t0, 1)
            styled = Image.open(out).convert("RGB")
            styled.save(root / f"{stem}_styled.png")
            card = compose_card(photo, styled, geo)
            card.save(card_path, quality=95, subsampling=0)
            print(f"[+] Arm {arm} done in {rec['seconds']}s -> {card_path}")
        cases.append(rec)
        tiles.append((card_path, f"ARM {arm}"))

    (root / "cases.json").write_text(json.dumps(cases, ensure_ascii=False, indent=2),
                                     encoding="utf-8")
    board = build_board(tiles, root / "boards" / "ink_arms.jpg",
                        f"INK HALFTONE WASH probe - seed {args.seed} - {gw}x{gh} halves")
    print(f"\n[Board] {board}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())