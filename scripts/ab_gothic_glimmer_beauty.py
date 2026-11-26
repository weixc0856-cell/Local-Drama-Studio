"""Beauty-lane AB for 《拾光》 S12: candid photoreal vs glamour photoreal vs 2.5D.

User question (2026-11-22): the delivered heroine reads "not stunning enough" —
would 2.5D be better? Prior measured evidence (docs/HEALING_STYLE_LANES_FINDINGS.md)
says photoreal skin was strongest and the hybrid25d (semi-realistic Japanese
illustration) lane came out fully smoothed/waxy ("好看但不耐看"). This AB tests
that claim on OUR actual character/scene instead of the healing test's kitchen
subject, before committing to any re-shoot.

Design: subject/scene/pose/composition/seed are held VERBATIM identical to the
approved S12 keyframe (imported from generate_gothic_glimmer_keyframes, not
retyped) so the only variables are medium_style / lighting / color_texture.
The identity lock's "realistic fine pores" anchor is deliberately kept in all
three lanes — that is the real constraint a re-shoot would face, since the
user's red line is character consistency, not a fresh neutral subject.

  A  candid photoreal   — the existing delivered keyframes/S12.png, reused as-is
                          (no GPU cost), the true baseline the user already saw.
  B  glamour photoreal  — same real-skin anchor, medium_style borrowed from
                          editorial_fashion's magazine-editorial register,
                          lighting upgraded to candle-motivated hard side
                          chiaroscuro + rim halo (dramatic sculpting instead of
                          flat ambient candle glow). Tests whether "not stunning"
                          is a lighting/register problem, not a photoreal ceiling.
  C  2.5D illustration  — hybrid25d's medium_style + color_texture verbatim from
                          scripts/test_healing_styles.py (painterly skin,
                          illustrated hair, milky lifted blacks, round bokeh
                          orbs); its window-backlight lighting adapted to candle
                          backlight since our scene is fixed as a candlelit
                          library, not a sunlit kitchen. Tests the actual waxy-
                          skin tradeoff against our fixed real-pore identity lock.

Serial GPU batch, 2 new images (B, C) at ~270-380s each. Run in background;
finished PNGs are skipped on resume. Writes a 3-tile board and a face-crop board
for board-first QC (skin detail is the specific doubt this AB exists to resolve).
"""

from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import produce  # noqa: E402
from generate_gothic_glimmer_keyframes import (  # noqa: E402
    SUBJECT_LOCK, SCENE_LOCK, MEDIUM_LOCK, PERSON_CONSTRAINTS, SHOTS, SIZE, RUN_DIR,
    load_font,
)
from drama_studio.domain.style.z_image_atlas import (  # noqa: E402
    ZImageStyleAtlas, ZImagePromptCompiler, ZImageVocabulary,
)

AB_DIR = RUN_DIR / "beauty_ab"
S12 = next(s for s in SHOTS if s["id"] == "S12")
SEED = 4200 + 12

atlas = ZImageStyleAtlas()
compiler = ZImagePromptCompiler()
vocab = ZImageVocabulary()
BASE_STYLE = atlas.get_style("street_documentary")

LANES = [
    dict(tag="A_candid_photoreal", reuse=RUN_DIR / "keyframes" / "S12.png",
         medium_style=MEDIUM_LOCK,
         lighting=vocab.get("lighting", "candle_warm_practical"),
         color_texture=vocab.get("color_texture", "teal_orange_restrained"),
         constraints=PERSON_CONSTRAINTS,
         note="existing delivered keyframe, reused as-is (no regeneration)"),
    dict(tag="B_glamour_photoreal", reuse=None,
         medium_style=("cinematic gothic fantasy film still with refined magazine "
                       "editorial aesthetic, medium-format fashion photography"),
         lighting=("warm practical candlelight as the key source, "
                   + vocab.get("lighting", "hard_side_chiaroscuro")
                   + ", a bright rim halo from candles behind her outlining hair "
                     "and shoulders with gentle halation"),
         color_texture=vocab.get("color_texture", "teal_orange_restrained"),
         constraints=PERSON_CONSTRAINTS,
         note="medium_style borrowed from editorial_fashion; lighting upgraded to "
              "candle-motivated chiaroscuro + rim halo; real-pore anchor unchanged"),
    dict(tag="C_25d_illustration", reuse=None,
         medium_style="semi-realistic Japanese illustration",
         lighting=("strong warm candle backlight blooming around her hair, halation "
                   "wrapping the silhouette, luminous airy haze"),
         color_texture=("photographic lens rendering, painterly skin and illustrated "
                        "hair, milky lifted blacks, low-contrast luminous highlights, "
                        "round bokeh orbs in the out-of-focus background, fine "
                        "tape-like grain"),
         constraints=(PERSON_CONSTRAINTS + ", a single coherent illustration medium, "
                      "extreme shallow depth of field"),
         note="hybrid25d medium_style + color_texture verbatim from "
              "test_healing_styles.py; window backlight adapted to candle backlight "
              "to fit the fixed candlelit-library scene"),
]


def build_prompt(lane: dict) -> str:
    return compiler.compile(
        style=BASE_STYLE,
        subject=SUBJECT_LOCK + S12["pose"],
        scene=SCENE_LOCK,
        composition=S12["composition"],
        medium_style=lane["medium_style"],
        lighting=lane["lighting"],
        color_texture=lane["color_texture"],
        constraints=lane["constraints"],
    )


def face_crop(im: Image.Image) -> Image.Image:
    w, h = im.size
    return im.crop((int(w * 0.25), int(h * 0.02), int(w * 0.75), int(h * 0.60)))


def boards(records: list[dict]) -> None:
    tiles = [r for r in records if r.get("path")]
    if not tiles:
        return
    tw, pad, lh, hh = 420, 10, 40, 34
    th = int(tw * SIZE[1] / SIZE[0])
    f, fs = load_font(16), load_font(12)

    canvas = Image.new("RGB", (pad + len(tiles) * (tw + pad), hh + pad + lh + th + pad),
                       (16, 16, 18))
    d = ImageDraw.Draw(canvas)
    d.text((pad, 8), "S12 beauty-lane AB  |  same subject/scene/pose/seed 4212  |  "
           "identity lock (incl. real-pore anchor) held verbatim in all lanes",
           font=f, fill=(240, 240, 240))
    for i, r in enumerate(tiles):
        x = pad + i * (tw + pad)
        y = hh + pad
        d.text((x, y), f"{r['tag']}  {r.get('seconds') or 0}s", font=fs, fill=(240, 240, 240))
        d.text((x, y + 16), r["note"][:60], font=fs, fill=(170, 170, 170))
        im = Image.open(r["path"]).convert("RGB").resize((tw, th), Image.Resampling.LANCZOS)
        canvas.paste(im, (x, y + lh))
    out = RUN_DIR / "boards" / "beauty_ab_board.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out, "PNG")
    print(f"board: {out}", flush=True)

    crops = [face_crop(Image.open(r["path"]).convert("RGB")) for r in tiles]
    cw = crops[0].width
    ch = crops[0].height
    ctw = 420
    cth = int(ctw * ch / cw)
    canvas2 = Image.new("RGB", (pad + len(tiles) * (ctw + pad), hh + pad + lh + cth + pad),
                        (16, 16, 18))
    d2 = ImageDraw.Draw(canvas2)
    d2.text((pad, 8), "S12 beauty-lane AB — face crop (skin detail / glamour judgment)",
            font=f, fill=(240, 240, 240))
    for i, (r, im) in enumerate(zip(tiles, crops)):
        x = pad + i * (ctw + pad)
        y = hh + pad
        d2.text((x, y), r["tag"], font=fs, fill=(240, 240, 240))
        canvas2.paste(im.resize((ctw, cth), Image.Resampling.LANCZOS), (x, y + lh))
    out2 = RUN_DIR / "boards" / "crop_beauty_ab_faces.png"
    canvas2.save(out2, "PNG")
    print(f"board: {out2}", flush=True)


def main() -> None:
    AB_DIR.mkdir(parents=True, exist_ok=True)
    manifest_path = AB_DIR / "manifest.json"
    records = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else []
    by_tag = {r["tag"]: r for r in records}

    print(f"beauty AB: {len(LANES)} lanes (A reused, B/C generated) at {SIZE[0]}x{SIZE[1]} "
          f"-> {AB_DIR}", flush=True)
    for lane in LANES:
        tag = lane["tag"]
        dst = AB_DIR / f"{tag}.png"
        rec = by_tag.get(tag) or {"tag": tag, "seed": SEED, "note": lane["note"],
                                  "path": None, "seconds": None, "error": None}
        by_tag[tag] = rec
        if dst.exists():
            rec.update(path=str(dst), error=None)
            print(f"{tag} SKIP (exists)", flush=True)
            continue
        if lane["reuse"]:
            shutil.copy(lane["reuse"], dst)
            prompt_src = RUN_DIR / "keyframes" / "S12_prompt.txt"
            if prompt_src.exists():
                shutil.copy(prompt_src, AB_DIR / f"{tag}_prompt.txt")
            rec.update(path=str(dst), seconds=0, error=None,
                       prompt=prompt_src.read_text(encoding="utf-8") if prompt_src.exists() else None)
            print(f"{tag} REUSED {lane['reuse']}", flush=True)
            continue
        prompt = build_prompt(lane)
        (AB_DIR / f"{tag}_prompt.txt").write_text(prompt, encoding="utf-8")
        rec["prompt"] = prompt
        if not produce.check_comfy_live():
            rec["error"] = "ComfyUI unreachable"
            print(f"{tag} ABORT: ComfyUI unreachable", flush=True)
            break
        print(f"\n=== {tag}  seed {SEED} ===", flush=True)
        t0 = time.time()
        try:
            out = produce.produce_z_image_turbo(prompt, SIZE[0], SIZE[1], SEED,
                                                f"gothic_glimmer_ab_{tag}")
            shutil.copy(out, dst)
            rec.update(path=str(dst), seconds=round(time.time() - t0, 1), error=None)
            print(f"{tag} OK {rec['seconds']}s", flush=True)
        except Exception as exc:  # noqa: BLE001
            rec.update(error=f"{type(exc).__name__}: {exc}",
                       seconds=round(time.time() - t0, 1))
            print(f"{tag} FAILED: {rec['error']}", flush=True)
        ordered = [by_tag[l["tag"]] for l in LANES if l["tag"] in by_tag]
        manifest_path.write_text(json.dumps(ordered, ensure_ascii=False, indent=2),
                                 encoding="utf-8")

    ordered = [by_tag[l["tag"]] for l in LANES if l["tag"] in by_tag]
    manifest_path.write_text(json.dumps(ordered, ensure_ascii=False, indent=2),
                             encoding="utf-8")
    boards(ordered)
    ok = sum(1 for r in ordered if r.get("path"))
    print(f"\ndone: {ok}/{len(LANES)} lanes on disk", flush=True)


if __name__ == "__main__":
    main()