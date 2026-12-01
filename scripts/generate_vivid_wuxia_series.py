#!/usr/bin/env python3
"""
scripts/generate_vivid_wuxia_series.py

Generate a cohesive 4-pose x 6-seed (24 images) radiant wuxia archer portrait series
inspired by the reference chiaroscuro, warm golden-hour rim light, white silk robe,
vermilion agate earrings, coral-red lips, and flowing white ribbon aesthetic.

Outputs under studio_data/projects/vivid_wuxia_archer/:
  - images/<pose>_s<1..6>.png
  - boards/vivid_wuxia_board.png
  - series_log.csv
"""

import argparse
import csv
import shutil
import sys
import time
from pathlib import Path
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

import produce  # noqa: E402
from drama_studio.application.operations.gpu_guard import gpu_exclusive_lock  # noqa: E402

SEEDS_6 = [2026112801, 2026112802, 2026112803, 2026112804, 2026112805, 2026112806]

HERO_CORE = (
    "candid cinematic film still of a radiant young East Asian female wuxia archer in her early 20s, "
    "high sleek dark brown topknot bun with wind-blown wispy hair strands, long flowing white silk hair ribbons "
    "fluttering in the breeze, small round vivid vermilion-red agate drop earrings, "
    "vivid warm coral-vermilion satin lips, clean expressive arched brows, luminous porcelain-warm natural skin texture, "
    "wearing a crisp pure-white sheer silk stand-collar Ming-style wuxia robe with a delicate gold metal collar clasp, "
    "traditional wooden bow and feathered arrows in a quiver strapped across her back, "
    "strong warm golden-hour rim light from behind-upper-right illuminating hair strands and white silk, "
    "soft warm directional key light on her face, deep dark shadowed ancient palace courtyard background, "
    "high-contrast chiaroscuro lighting, rich filmic dynamic range, shallow depth of field, 85mm telephoto lens, "
    "no text, no watermark, no plastic skin"
)

POSES = {
    "S1_over_shoulder_gaze": (
        "three-quarter over-the-shoulder close-up portrait, turning her head to gaze directly into the camera "
        "with calm fierce confidence, white silk ribbons streaming horizontally across the dark background"
    ),
    "S2_profile_poised": (
        "dramatic side-profile close-up portrait looking slightly downward with poised determination, "
        "one hand holding a dark wooden bow grip in the foreground, golden sunlight outlining nose bridge and jawline"
    ),
    "S3_courtyard_half_body": (
        "medium half-body portrait standing under deep shadowed dark-timber eaves, upright poised posture, "
        "warm sunbeam cutting across her white silk collar and shoulders while the courtyard falls into deep shadow"
    ),
    "S4_archery_draw": (
        "dynamic medium close-up drawing a traditional wooden bow with sharp focused eyes aiming slightly off-camera, "
        "wind-swept white silk ribbons and stray hair backlit by golden sunlight"
    ),
}


def make_board(grid: list[list[Path]], labels: list[str], out_path: Path) -> None:
    """Assemble a 4x6 widescreen contact sheet for board-first visual review."""
    tile_w, tile_h = 336, 192
    label_w = 240
    cols = max(len(r) for r in grid)
    rows = len(grid)
    canvas = Image.new("RGB", (label_w + cols * tile_w, rows * tile_h), (16, 18, 22))
    draw = ImageDraw.Draw(canvas)

    for r_idx, row in enumerate(grid):
        y = r_idx * tile_h
        draw.text((16, y + tile_h // 2 - 10), labels[r_idx], fill=(235, 238, 242))
        for c_idx, img_path in enumerate(row):
            x = label_w + c_idx * tile_w
            if img_path.exists():
                with Image.open(img_path) as im:
                    im_resized = im.convert("RGB").resize((tile_w - 6, tile_h - 6), Image.Resampling.LANCZOS)
                    canvas.paste(im_resized, (x + 3, y + 3))
            draw.text((x + 8, y + 8), f"s{c_idx + 1}", fill=(255, 215, 100))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)
    print(f"[+] Saved contact sheet -> {out_path}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate radiant wuxia archer image series.")
    parser.add_argument("--force", action="store_true", help="Regenerate existing images.")
    parser.add_argument("--width", type=int, default=1344)
    parser.add_argument("--height", type=int, default=768)
    args = parser.parse_args()

    if not produce.check_comfy_live():
        print("[ERROR] ComfyUI server is offline at", produce.COMFY_URL, file=sys.stderr)
        return 1

    proj_dir = produce.OUTPUT_ROOT / "projects" / "vivid_wuxia_archer"
    img_dir = proj_dir / "images"
    board_path = proj_dir / "boards" / "vivid_wuxia_board.png"
    log_path = proj_dir / "series_log.csv"
    img_dir.mkdir(parents=True, exist_ok=True)

    records = []
    grid: list[list[Path]] = []
    labels: list[str] = []

    for pose_key, pose_desc in POSES.items():
        row_paths = []
        labels.append(pose_key)
        prompt = f"{HERO_CORE}, {pose_desc}"
        for idx, seed in enumerate(SEEDS_6, start=1):
            dest = img_dir / f"{pose_key}_s{idx}.png"
            row_paths.append(dest)
            if dest.exists() and not args.force:
                print(f"[Skip] {dest.name}", flush=True)
                records.append({"pose": pose_key, "seed_idx": idx, "seed": seed, "gen_s": 0.0, "path": str(dest)})
                continue
            t0 = time.time()
            with gpu_exclusive_lock(f"wuxia_{pose_key}_s{idx}"):
                out_img = produce.produce_z_image_turbo(
                    prompt, width=args.width, height=args.height, seed=seed, prefix=f"wuxia_{pose_key}_s{idx}"
                )
            shutil.copy2(out_img, dest)
            dt = round(time.time() - t0, 1)
            print(f"[+] {dest.name} generated in {dt}s", flush=True)
            records.append({"pose": pose_key, "seed_idx": idx, "seed": seed, "gen_s": dt, "path": str(dest)})
        grid.append(row_paths)

    make_board(grid, labels, board_path)
    with open(log_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(records[0].keys()))
        w.writeheader()
        w.writerows(records)

    print(f"[DONE] Generated {len(records)} images in {proj_dir}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
