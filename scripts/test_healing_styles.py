"""Three healing-genre style lanes, judged on identical content.

The reference films' look is one lane, not the only lane. This compares:
  photoreal   full photographic realism (our measured Z-Image strength)
  anime2d     flat cel-shaded theatrical anime (highest motion tolerance)
  hybrid25d   the reference films' semi-illustrated + photographic-bokeh skin

Subject and scene are held identical across all lanes and framings, so the
comparison isolates medium / lighting / colour rather than content. Framing is
the second axis because it decides video feasibility: back view and profile sit
in our comfortable tier, frontal eye-contact is the risky one.

Two seeds per cell. A cell's seed is shared across lanes, so a row difference is
style and a column difference is seed stability.

Native 720x1280 only, no refine: style selection does not need 2K, and skipping
it keeps the sweep to roughly a third of the time. Run in background.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import produce  # noqa: E402
import test_image_2k_4k as probe  # noqa: E402

from drama_studio.domain.style.z_image_atlas import (  # noqa: E402
    ZImageStyleAtlas, ZImagePromptCompiler,
)

SIZE = (720, 1280)
SEED_BASE = 20261201
TILE = 260
FOV_FRAC = 0.16

SUBJECT = ("a 22-year-old East Asian woman with a short black bob, wearing an "
           "oversized cream knit sweater and wide-leg linen trousers")
SCENE = ("a quiet sunlit kitchen beside a large window, a linen curtain lifting in the "
         "breeze, a ceramic mug and a loaf of bread on the wooden counter")

FRAMINGS = [
    dict(tag="back", focus=(0.50, 0.30),
         composition="full-figure back view seen from behind, she faces away from the camera "
                     "toward the window, generous negative space above and around her",
         pose="her back to the camera, weight on one leg, one hand resting on the counter"),
    dict(tag="profile", focus=(0.50, 0.30),
         composition="medium close-up in strict side profile, she looks off-frame toward the "
                     "window, shallow depth of field letting the background fall soft",
         pose="her face in pure side profile, chin level, eyes toward the window"),
    dict(tag="frontal", focus=(0.50, 0.28),
         composition="medium close-up framed waist-up, her face square to the lens, shallow "
                     "depth of field isolating her from the room",
         pose="she turns her face squarely to the lens with a calm closed-lip half smile"),
]

LANES = [
    dict(tag="photoreal", base="street_documentary",
         medium_style="candid environmental portrait photograph",
         lighting="soft diffused morning window light wrapping her cheekbone and collarbone, "
                  "gentle falloff into the room",
         color_texture="authentic translucent skin with fine visible micro-pores, natural uneven "
                       "skin tone, subtle 35mm film grain, warm neutral domestic palette",
         constraints="natural East Asian bone structure, relaxed unposed posture, "
                     "a clean frame without graphic overlays"),
    dict(tag="anime2d", base="modern_anime",
         medium_style="modern theatrical Japanese anime still",
         lighting="soft morning window light with a gentle painted rim along her hair",
         color_texture="crisp flat cel shading, clean line contours, warm pastel domestic palette, "
                       "hand-painted background",
         constraints="expressive restrained character posture, precise clean lines, "
                     "a clean frame without graphic overlays"),
    dict(tag="hybrid25d", base="modern_anime",
         medium_style="semi-realistic Japanese illustration",
         lighting="strong warm backlight through the window blooming around her hair, halation "
                  "wrapping the silhouette, luminous airy haze",
         color_texture="photographic lens rendering, painterly skin and illustrated hair, "
                       "milky lifted blacks, low-contrast luminous highlights, round bokeh orbs in "
                       "the out-of-focus background, fine tape-like grain",
         constraints="extreme shallow depth of field, a single coherent illustration medium, "
                     "a clean frame without graphic overlays"),
]


def build_prompt(atlas, lane: dict, framing: dict) -> str:
    return ZImagePromptCompiler().compile(
        style=atlas.get_style(lane["base"]),
        subject=f"{SUBJECT}, {framing['pose']}",
        scene=SCENE,
        composition=framing["composition"],
        lighting=lane["lighting"],
        medium_style=lane["medium_style"],
        color_texture=lane["color_texture"],
        constraints=lane["constraints"],
    )


def framing_sheet(cells: list[dict], framing: dict, path: Path) -> None:
    """Rows = lanes, cols = seed A full / seed B full / seed A tight crop."""
    lanes = [ln["tag"] for ln in LANES]
    by = {(c["lane"], c["seed_idx"]): c for c in cells}
    pad, label_h, head_h, left = 12, 30, 34, 190
    th = int(TILE * SIZE[1] / SIZE[0])
    width = left + pad + 3 * (TILE + pad)
    height = head_h + pad + len(lanes) * (label_h + th + pad)
    canvas = Image.new("RGB", (width, height), (16, 16, 18))
    d = ImageDraw.Draw(canvas)
    f, fs = probe.load_font(17), probe.load_font(13)
    d.text((pad, 6), f"framing: {framing['tag']}   {SIZE[0]}x{SIZE[1]}   "
           f"same subject and scene in every cell", font=f, fill=(240, 240, 240))
    for j, name in enumerate(("seed A", "seed B", "seed A detail")):
        d.text((left + pad + j * (TILE + pad), head_h - 20), name,
               font=fs, fill=(200, 200, 120))

    for i, lane in enumerate(lanes):
        y = head_h + pad + i * (label_h + th + pad)
        d.text((pad, y), lane, font=f, fill=(240, 240, 240))
        a = by.get((lane, 0))
        if a and a.get("seconds"):
            d.text((pad, y + 22), f"{a['seconds']}s", font=fs, fill=(150, 200, 150))
        for j, (si, crop) in enumerate(((0, False), (1, False), (0, True))):
            c = by.get((lane, si))
            x = left + pad + j * (TILE + pad)
            if not c or not c.get("path"):
                d.rectangle([x, y + label_h, x + TILE, y + label_h + th], outline=(90, 60, 60))
                d.text((x + 8, y + label_h + 8), "missing", font=fs, fill=(200, 120, 120))
                continue
            im = Image.open(c["path"]).convert("RGB")
            if crop:
                W, H = im.size
                cx, cy = framing["focus"][0] * W, framing["focus"][1] * H
                fov = FOV_FRAC * W
                box = (int(cx - fov / 2), int(cy - fov / 2), int(cx + fov / 2), int(cy + fov / 2))
                tile = im.crop(box).resize((TILE, TILE), Image.Resampling.LANCZOS)
                canvas.paste(tile, (x, y + label_h))
            else:
                canvas.paste(im.resize((TILE, th), Image.Resampling.LANCZOS), (x, y + label_h))
    path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(path, "PNG")
    print(f"sheet: {path}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--framings", help="comma-separated framing tags; default is all")
    args = ap.parse_args()
    framings = FRAMINGS
    if args.framings:
        want = {t.strip() for t in args.framings.split(",")}
        framings = [f for f in FRAMINGS if f["tag"] in want]
        if not framings:
            raise SystemExit(f"no framing matches {sorted(want)}")

    run_dir = (produce.OUTPUT_ROOT / "experiments" / "healing_styles"
               / datetime.now().strftime("%Y%m%d_%H%M%S"))
    run_dir.mkdir(parents=True, exist_ok=True)
    atlas = ZImageStyleAtlas()
    print(f"run dir: {run_dir}\n{len(LANES)} lanes x {len(framings)} framings x 2 seeds "
          f"= {len(LANES) * len(framings) * 2} images at {SIZE}", flush=True)

    all_cells = []
    for fi, framing in enumerate(framings):
        cells = []
        for lane in LANES:
            prompt = build_prompt(atlas, lane, framing)
            ldir = run_dir / framing["tag"] / lane["tag"]
            ldir.mkdir(parents=True, exist_ok=True)
            (ldir / "prompt.txt").write_text(prompt, encoding="utf-8")
            for si in (0, 1):
                seed = SEED_BASE + fi * 2 + si
                tag = f"{framing['tag']}_{lane['tag']}_s{si}"
                cell = {"framing": framing["tag"], "lane": lane["tag"],
                        "seed_idx": si, "seed": seed, "path": None,
                        "seconds": None, "error": None}
                if not produce.check_comfy_live():
                    cell["error"] = "SKIPPED: ComfyUI unreachable"
                    print(f"  {tag} SKIPPED: ComfyUI unreachable", flush=True)
                    cells.append(cell)
                    continue
                print(f"\n=== {tag}  seed {seed} ===", flush=True)

                def gen(d: Path, p=prompt, s=seed, t=tag) -> Path:
                    out = produce.produce_z_image_turbo(p, SIZE[0], SIZE[1], s, f"heal_{t}")
                    dst = ldir / f"seed{si}.png"
                    shutil.copy(out, dst)
                    return dst

                rec = probe.run_arm(tag, gen, ldir)
                cell.update(path=rec["path"], seconds=rec["seconds"], error=rec["error"])
                cells.append(cell)
        all_cells.extend(cells)
        (run_dir / "results.json").write_text(
            json.dumps(all_cells, ensure_ascii=False, indent=2), encoding="utf-8")
        framing_sheet(cells, framing, run_dir / "boards" / f"{framing['tag']}.png")

    ok = sum(1 for c in all_cells if c["path"])
    times = [c["seconds"] for c in all_cells if c["seconds"]]
    lines = ["# Healing-genre style lanes", "",
             f"{ok}/{len(all_cells)} images succeeded at {SIZE[0]}x{SIZE[1]}",
             f"mean {round(sum(times) / len(times), 1)}s" if times else "", "",
             "| framing | lane | seed | ok | seconds | error |", "|---|---|---|---|---|---|"]
    for c in all_cells:
        lines.append(f"| {c['framing']} | {c['lane']} | {c['seed']} | "
                     f"{'yes' if c['path'] else 'NO'} | {c['seconds']} | {c['error'] or ''} |")
    (run_dir / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n" + "\n".join(lines), flush=True)


if __name__ == "__main__":
    main()