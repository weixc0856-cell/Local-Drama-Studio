#!/usr/bin/env python3
"""How close can the local engines get to a dense reference still?

Decomposes a reference frame into the parts a distilled 8-step 6B DiT is likely to
fail on, then renders the same scene four ways so the answer is measured, not guessed:

  v1_full      Z-Image Turbo, every reference element stated literally
  v2_staged    Z-Image Turbo, same scene with depth order made explicit and the
               prompt trimmed (fewer competing textures per token)
  v3_calm      Z-Image Turbo control: backlit portrait, no particle burst (ceiling of polish)
  v4_flux      FLUX.3 Klein on the v1 prompt (does the 16-step secondary engine hold density?)

All four at 1360x768 (16:9), same seed, so differences come from prompt/engine only.

  python scripts/benchmark_reference_match.py            # renders + board
  python scripts/benchmark_reference_match.py --dry-run  # compile only
"""

from __future__ import annotations

import argparse
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
import produce  # noqa: E402

from drama_studio.paths import dated_output  # noqa: E402

WIDTH, HEIGHT = 1360, 768
SEED = 20261204

V1_FULL = (
    "Anamorphic cinematic film still. A young East Asian woman seen in near profile, eyes gently "
    "closed, chin lifted into the warm wind, long black hair streaming sideways. She wears layered "
    "vermilion silk with a translucent gold-foil over-dress that billows into long luminous folds "
    "across the foreground. She sits amid a hillside meadow of small yellow wildflowers, deep teal "
    "grass sinking into shadow. Directly behind her a vast burst of crimson pigment powder and "
    "suspended golden embers expands across a clear deep-blue evening sky, backlit by the low sun. "
    "Strong warm rim light traces her face, hair and fabric edges, anamorphic flare and floating dust "
    "motes, shallow depth of field, foreground flowers melting into soft bokeh, fine 35mm film grain."
)

V2_STAGED = (
    "Cinematic film still, wide anamorphic composition. Foreground: a young East Asian woman in near "
    "profile, eyes closed, chin lifted into the wind, long black hair streaming sideways, wearing "
    "vermilion silk with a translucent gold-foil over-dress that spills in long folds across the "
    "lower frame. Middle ground: a hillside meadow of small yellow wildflowers in deep teal shadow. "
    "Background: a clear deep-blue evening sky filled with one large cloud of crimson pigment powder "
    "and golden sparks, lit from behind by the low sun. Warm rim light on her face and hair, strong "
    "figure-ground separation, soft bokeh in the nearest flowers."
)

V3_CALM = (
    "Cinematic backlit portrait still. A young East Asian woman in near profile, eyes closed, chin "
    "lifted, long black hair lifting in the wind, wearing vermilion silk with a gold-foil over-dress. "
    "She sits in a hillside meadow of small yellow wildflowers under a deep-blue evening sky. Low sun "
    "behind her rims her hair and the fabric edges in warm gold while her face stays softly lit by "
    "sky bounce. Shallow depth of field, nearest flowers melting into creamy bokeh, fine film grain."
)

V5_BACKLIT_BURST = (
    "Wide anamorphic cinematic film still, low camera. A small figure sits at the center of a hillside "
    "meadow of yellow wildflowers under a deep-blue evening sky, seen in near profile with eyes closed, "
    "long black hair streaming sideways in the wind. She wears vermilion silk with a translucent "
    "gold-foil over-dress that spreads in long luminous folds across the whole bottom third of the "
    "frame. Low sun sits directly inside a huge burst of crimson pigment powder and golden sparks, so "
    "the burst glows from within and streams light outward across the sky, rimming her hair and "
    "shoulders in warm gold. Fine atmospheric haze, environmental wide shot with the figure small "
    "against the landscape, soft foreground bokeh, 35mm film grain."
)

CASES = [
    {"id": "v1_full", "engine": "z_image_turbo", "prompt": V1_FULL,
     "note": "every reference element stated literally"},
    {"id": "v2_staged", "engine": "z_image_turbo", "prompt": V2_STAGED,
     "note": "depth order explicit, competing textures trimmed"},
    {"id": "v3_calm", "engine": "z_image_turbo", "prompt": V3_CALM,
     "note": "control: no particle burst, polish ceiling"},
    {"id": "v4_flux", "engine": "flux_3_klein", "prompt": V1_FULL,
     "note": "16-step secondary engine on the full prompt"},
    {"id": "v5_burstlight", "engine": "flux_3_klein", "prompt": V5_BACKLIT_BURST,
     "note": "sun inside the burst, figure small, fabric fills the bottom third"},
]


def font(size: int):
    for name in ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def render(case: dict, out_dir: Path) -> dict:
    stem = f"refmatch_{case['id']}"
    started = time.time()
    if case["engine"] == "z_image_turbo":
        path = produce.produce_z_image_turbo(
            case["prompt"], WIDTH, HEIGHT, SEED, stem,
            workflow_path=out_dir / f"{stem}_workflow.json")
        label = "Z-Image Turbo · 8 steps · cfg 1.0"
    else:
        path = produce.produce_flux3_klein(
            case["prompt"], WIDTH, HEIGHT, SEED, stem,
            workflow_path=out_dir / f"{stem}_workflow.json")
        label = "FLUX.3 Klein · 16 steps · cfg 1.0"
    dest = out_dir / f"{stem}.png"
    shutil.copyfile(path, dest)
    (out_dir / f"{stem}_prompt.txt").write_text(case["prompt"] + "\n", encoding="utf-8")
    elapsed = round(time.time() - started, 1)
    print(f"[done] {case['id']:10s} {elapsed:6.1f}s -> {dest}")
    return {"case": case, "path": dest, "label": label, "seconds": elapsed}


def board(rows: list[dict], out_path: Path, columns: int = 2, tile_w: int = 660) -> Path:
    if not rows:
        raise SystemExit("nothing to board")
    tile_h = round(tile_w * HEIGHT / WIDTH)
    pad, head, foot = 14, 46, 22
    per_row = min(columns, len(rows))
    n_rows = (len(rows) + per_row - 1) // per_row
    W = per_row * tile_w + (per_row + 1) * pad
    H = n_rows * (tile_h + head + foot) + (n_rows + 1) * pad
    canvas = Image.new("RGB", (W, H), (18, 20, 24))
    draw = ImageDraw.Draw(canvas)
    title_f, meta_f = font(20), font(15)
    for i, row in enumerate(rows):
        r, c = divmod(i, per_row)
        x = pad + c * (tile_w + pad)
        y = pad + r * (tile_h + head + foot + pad)
        draw.text((x, y + 6), f"{row['case']['id']}  ·  {row['label']}", fill=(235, 235, 238), font=title_f)
        draw.text((x, y + 30), f"seed {SEED} · {WIDTH}x{HEIGHT} · {row['seconds']}s · {row['case']['note']}",
                  fill=(150, 158, 172), font=meta_f)
        with Image.open(row["path"]) as im:
            canvas.paste(im.convert("RGB").resize((tile_w, tile_h), Image.LANCZOS), (x, y + head))
    canvas.save(out_path)
    print(f"[board] {out_path} ({W}x{H})")
    return out_path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only", default="", help="Comma-separated case ids to render (default: all)")
    args = ap.parse_args()

    cases = CASES
    if args.only:
        wanted = {item.strip() for item in args.only.split(",") if item.strip()}
        cases = [c for c in CASES if c["id"] in wanted]
        if not cases:
            raise SystemExit(f"no case matches --only {args.only}")

    out_dir = dated_output("experiments", "reference-match")
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"[out] {out_dir}")
    if args.dry_run:
        for case in cases:
            print(f"  {case['id']:12s} {case['engine']:14s} {len(case['prompt'].split()):3d} words")
        return 0
    if not produce.check_comfy_live():
        raise SystemExit("ComfyUI is offline at " + produce.COMFY_URL)

    (out_dir / "README.md").write_text(
        "# Reference-match probe\n\nReference: backlit red-silk portrait with crimson pigment burst "
        "and golden embers, 16:9.\n\n"
        "Four renders isolate prompt density and engine choice. Compare v1 vs v2 (prompt staging), "
        "v3 (polish ceiling without FX), v4 (secondary engine on the same dense prompt).\n\n"
        f"Run {datetime.now():%Y-%m-%d %H:%M}\n", encoding="utf-8")

    rows = []
    for case in cases:
        try:
            rows.append(render(case, out_dir))
        except Exception as exc:  # one engine failing must not kill the probe
            print(f"[fail] {case['id']}: {exc}")
    board_name = "board_01_engines.png" if not args.only else f"board_{'_'.join(c['id'] for c in cases)}.png"
    board(rows, out_dir / board_name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
