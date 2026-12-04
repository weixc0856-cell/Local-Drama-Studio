"""Compose journal_split deliverables from an existing photo + repaint. Zero GPU.

Use this to re-layout a case (cover 3:4 top/bottom vs rotation 1:1 left/right), change the
handwritten title, or add film grain to the photographic half without regenerating anything.

    python scripts/build_journal_split.py --photo <photo.png> --styled <repaint.png> \
        --out-dir <dir> --stem case01 --aspect auto --layout side --target 1:1 \
        --title "One More Chapter" --watermark "by ..." --film

Aspect candidates for a source image: `probe_journal_split.py --recommend` (also zero GPU).
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from drama_studio.domain.style.journal_split import (  # noqa: E402
    geometry, production_geometry, crop_source, compose_card, save_triplet, platform_note,
)
from generate_editorial_series import apply_film_finish  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--photo", required=True)
    ap.add_argument("--styled", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--stem", default="case")
    ap.add_argument("--aspect", default="auto")
    ap.add_argument("--megapixels", type=float, default=1.2)
    ap.add_argument("--crop-top", type=float, default=0.5)
    ap.add_argument("--crop-left", type=float, default=0.5)
    ap.add_argument("--layout", default="auto", choices=["auto", "stack", "side"])
    ap.add_argument("--target", default="3:4")
    ap.add_argument("--title", default=None)
    ap.add_argument("--watermark", default=None)
    ap.add_argument("--title-pos", default="paper", choices=["paper", "band", "corner"],
                    help="corner writes on the repaint's own cream paper")
    ap.add_argument("--title-color", default="483e36", help="hex RGB, e.g. 963c37 for red ink")
    ap.add_argument("--sticker", type=Path, help="Transparent PNG on the paper margin")
    ap.add_argument("--film", action="store_true",
                    help="ISO 800 grain + black lift on the photographic half only")
    ap.add_argument("--no-resize-styled", action="store_true",
                    help="keep the repaint at its own size instead of matching the photo half")
    args = ap.parse_args()

    photo_src = Image.open(args.photo).convert("RGB")
    styled = Image.open(args.styled).convert("RGB")
    resolve = production_geometry if args.title_pos == "paper" else geometry
    geo = resolve(photo_src.size, args.aspect, args.megapixels,
                   args.crop_top, args.crop_left, args.layout, args.target)
    photo = crop_source(photo_src, geo)

    if args.film:
        with tempfile.TemporaryDirectory() as td:
            a, b = Path(td) / "a.png", Path(td) / "b.png"
            photo.save(a)
            apply_film_finish(a, b)
            photo = Image.open(b).convert("RGB")

    if args.no_resize_styled:
        geo = dict(geo, gen_size=styled.size,
                   composite_size=(styled.size[0], styled.size[1] * 2) if geo["layout"] == "stack"
                   else (styled.size[0] * 2, styled.size[1]))

    hexcol = args.title_color.lstrip("#")
    color = tuple(int(hexcol[i:i + 2], 16) for i in (0, 2, 4))
    title = args.title.replace(chr(92) + "n", chr(10)) if args.title else None
    card = compose_card(photo, styled, geo, title=title, watermark=args.watermark,
                        title_pos=args.title_pos, title_color=color, sticker=args.sticker)
    out = Path(args.out_dir)
    paths = save_triplet(photo, styled, card, out, args.stem)
    (out / f"{args.stem}_layout.json").write_text(
        json.dumps(geo, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[Layout]   {platform_note(geo)}")
    print(f"[Platform] feed screen area {geo['feed_area']:.0%} of a 3:4 vertical card")
    for kind, path in paths.items():
        print(f"  {kind:9s} {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())