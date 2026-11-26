"""Keyframe batch for 《拾光》 (Gathering Light) live-action gothic short.

Storyboard: studio_data/experiments/gothic_glimmer/STORYBOARD.md (v2).
v2: beauty-upgraded identity lock (PORTRAIT_SOP golden-expression grammar),
theme changed from aging to gathering light; S02 is regenerated, not reused.

Identity/scene/medium blocks are reused verbatim across shots (Turbo's low
diversity gives cross-shot character consistency). Particle constraints use a
relative size anchor ("never spread wider than her open palm") because the
test shot showed abstract "never expanding" only locks shape, not size.

Serial GPU batch, ~200s/image. Run in background; finished PNGs are skipped.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import produce  # noqa: E402

from drama_studio.domain.style.z_image_atlas import (  # noqa: E402
    ZImageStyleAtlas, ZImagePromptCompiler, ZImageVocabulary,
)

SIZE = (1360, 768)
RUN_DIR = produce.OUTPUT_ROOT / "experiments" / "gothic_glimmer"

SUBJECT_LOCK = ("a stunningly beautiful young East Asian woman in her early twenties, "
                "delicate feminine facial symmetry, smooth elegant brows, clear bright "
                "dark almond eyes filled with quiet luminous warmth and intelligent "
                "poise, naturally plump hydrated rose lips slightly parted in soft "
                "calm breathing repose with relaxed natural mouth corners, full "
                "youthful collagen cheeks, fair radiant skin with realistic fine "
                "pores and natural warmth, long straight silky dark hair, wearing a "
                "high-collared black velvet gothic dress with delicate lace trim at "
                "the cuffs")
SCENE_LOCK = ("a vast candlelit baroque library hall with towering dark carved-wood "
              "bookshelves fading into shadow, tall white candles burning on iron "
              "candelabras")
MEDIUM_LOCK = ("cinematic gothic fantasy film still with candid photographic realism, "
               "natural unposed portraiture")
MOTES = ("a small cluster of soft warm-white glowing light motes, discrete pinpoints "
         "of light")
PERSON_CONSTRAINTS = ("the glowing motes remain discrete pinpoints, never forming "
                      "rings, symbols or geometric shapes, and never spread wider "
                      "than her open palm, natural East Asian bone structure, "
                      "a clean frame without lettering or graphic overlays")
WAIST_UP = ("cinematic medium close-up, waist-up framing, shallow depth of field "
            "with the background bookshelves melting into soft creamy bokeh")
# v1 QC: profile/side angles drifted to a lace choker + open neckline; reinforce
# the S02 baseline collar in positive language for the rerun shots.
COLLAR_LOCK = (", her high standing velvet collar fully closed at the throat "
               "with a ruffled lace edge, a row of small fabric-covered buttons "
               "down the bodice front")

SHOTS = [
    dict(id="S01", title="The Candle Aisle",
         subject=("a long empty aisle between towering bookshelves receding into "
                  "darkness, two rows of iron candelabras lining the way"),
         scene=("the same candlelit baroque library hall, no people anywhere "
                "in the frame"),
         medium=("cinematic gothic fantasy film still, realistic production "
                 "design"),
         composition=("symmetrical one-point perspective down the aisle, strong "
                      "foreground middle-ground separation, extensive negative "
                      "space in the dark far end"),
         constraints=("warm candle flames as the only light sources, fine dust "
                      "particles floating in the candle glow, a clean frame "
                      "without lettering or graphic overlays, no people"),
         use_lock=False),
    dict(id="S02", title="The Meeting",
         pose=(", a serene wistful expression, one hand raised palm-up in front "
               "of her chest, " + MOTES + " drifting just above her open palm"),
         composition=("cinematic medium close-up, waist-up framing, three-quarter "
                      "angle, shallow depth of field with the background "
                      "bookshelves melting into soft creamy bokeh")),
    dict(id="S03", title="The Gaze",
         pose=(", her face in pure side profile, chin level, eyes following the "
               "drifting motes, her high standing velvet collar fully closed "
               "at the throat with a ruffled lace edge"),
         composition=("tight close-up cropped at the shoulders, her face in "
                      "pure side profile filling about half the frame height, "
                      + MOTES + " drifting past her cheek at eye level, "
                      "shallow depth of field with candles melting into "
                      "creamy bokeh")),
    dict(id="S04", title="The Illustrated Page",
         pose=(", her hands holding a yellowed illustrated page from an ancient "
               "book above a dark wood desk, her chin and lips just entering the "
               "top of the frame, " + MOTES + " hovering over the page"),
         composition=("close-up on her hands and the illustrated page, tightened "
                      "waist-up crop, shallow depth of field with creamy "
                      "candle bokeh")),
    dict(id="S05", title="The Closing Hand",
         pose=(", one hand raised in front of her chest, fingers half-curled as "
               "if slowly closing into a loose fist, her other arm relaxed down "
               "out of frame, her gaze resting on the raised hand, " + MOTES +
               " gathering above the closing fingers"),
         composition=WAIST_UP + ", three-quarter angle turned slightly frontal"),
    dict(id="S06", title="The Glance Back",
         pose=(", turning her head over her shoulder toward the camera, hair "
               "caught mid-sway, " + MOTES + " hovering beside her shoulder"),
         composition=("three-quarter back view over-the-shoulder glance, "
                      "waist-up framing, shallow depth of field with creamy "
                      "candle bokeh")),
    dict(id="S07", title="At the Desk",
         pose=(", seated at a dark wood desk, elbow on the desk, chin resting "
               "lightly on her hand, an open leather-bound book before her, "
               + MOTES + " drifting above the open pages"),
         composition=("seated medium close-up, waist-up framing, shallow depth "
                      "of field with creamy candle bokeh")),
    dict(id="S08", title="Catchlights",
         pose=", calm luminous gaze toward the drifting motes",
         composition=("intimate close-up, her face filling more than half the "
                      "frame height, warm out-of-focus mote bokeh reflected as "
                      "soft catchlights in her dark almond eyes, creamy "
                      "candle bokeh behind")),
    dict(id="S09", title="The Book Spines",
         pose=(", standing beside a shelf, fingertips resting on aged book "
               "spines, " + MOTES + " hovering near her hand" + COLLAR_LOCK),
         composition=("side-angle medium close-up, waist-up framing, shallow "
                      "depth of field with creamy candle bokeh")),
    dict(id="S10", title="The Cupped Hands",
         pose=(", both hands cupped gently together in front of her chest, "
               "the mote cluster resting between her palms"),
         composition=WAIST_UP + ", near-frontal angle"),
    dict(id="S11", title="Rising Light",
         pose=(", her cupped hands opening upward, the motes rising above her "
               "palms toward her face, her gaze following them with quiet "
               "delight"),
         composition=("three-quarter angle medium close-up, waist-up framing, "
                      "slight low angle, shallow depth of field with creamy "
                      "candle bokeh")),
    dict(id="S12", title="Gathering Light",
         pose=(", a faint relaxed closed-lip smile with relaxed natural mouth "
               "corners, calm luminous joyful eyes, a few mote specks drifting "
               "near her cheek like fireflies"),
         composition=WAIST_UP + ", frontal angle"),
]


def build_prompt(atlas, compiler, vocab, shot: dict) -> str:
    if not shot.get("use_lock", True):
        return compiler.compile(
            style=atlas.get_style("street_documentary"),
            subject=shot["subject"], scene=shot["scene"],
            composition=shot["composition"], medium_style=shot["medium"],
            lighting=vocab["lighting"], color_texture=vocab["color_texture"],
            constraints=shot["constraints"],
        )
    return compiler.compile(
        style=atlas.get_style("street_documentary"),
        subject=SUBJECT_LOCK + shot["pose"],
        scene=SCENE_LOCK,
        composition=shot["composition"],
        medium_style=MEDIUM_LOCK,
        lighting=vocab["lighting"], color_texture=vocab["color_texture"],
        constraints=PERSON_CONSTRAINTS,
    )


def load_font(size):
    for cand in ("arial.ttf", "segoeui.ttf"):
        try:
            return ImageFont.truetype(cand, size)
        except OSError:
            continue
    return ImageFont.load_default()


def board(records: list[dict], path: Path) -> None:
    tiles = [r for r in records if r.get("path")]
    if not tiles:
        return
    tw, cols, pad, lh, hh = 420, 3, 10, 26, 34
    th = int(tw * SIZE[1] / SIZE[0])
    rows = (len(tiles) + cols - 1) // cols
    canvas = Image.new("RGB", (pad + cols * (tw + pad),
                               hh + pad + rows * (lh + th + pad)), (16, 16, 18))
    d = ImageDraw.Draw(canvas)
    f, fs = load_font(16), load_font(13)
    d.text((pad, 8), "gothic_glimmer keyframes (v2 beauty-upgraded identity)",
           font=f, fill=(240, 240, 240))
    for i, r in enumerate(tiles):
        x = pad + (i % cols) * (tw + pad)
        y = hh + pad + (i // cols) * (lh + th + pad)
        d.text((x, y), f"{r['id']} {r['title']}  seed {r['seed']}  {r['seconds']}s",
               font=fs, fill=(240, 240, 240))
        im = Image.open(r["path"]).convert("RGB").resize((tw, th), Image.Resampling.LANCZOS)
        canvas.paste(im, (x, y + lh))
    path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(path, "PNG")
    print(f"board: {path}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", help="comma-separated shot ids; default all")
    args = ap.parse_args()
    shots = SHOTS
    if args.shots:
        want = {s.strip().upper() for s in args.shots.split(",")}
        shots = [s for s in SHOTS if s["id"] in want]
        if not shots:
            raise SystemExit(f"no shot matches {sorted(want)}")

    kf_dir = RUN_DIR / "keyframes"
    kf_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = RUN_DIR / "keyframes_manifest.json"
    records = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else []
    by_id = {r["id"]: r for r in records}

    atlas = ZImageStyleAtlas()
    compiler = ZImagePromptCompiler()
    vocab = ZImageVocabulary().resolve(
        "lighting:candle_warm_practical,color_texture:teal_orange_restrained")

    print(f"keyframe batch: {len(shots)} shots at {SIZE[0]}x{SIZE[1]} -> {kf_dir}", flush=True)
    for shot in shots:
        sid = shot["id"]
        seed = 4200 + int(sid[1:])
        dst = kf_dir / f"{sid}.png"
        rec = by_id.get(sid) or {"id": sid, "title": shot["title"], "seed": seed,
                                 "path": None, "seconds": None, "error": None}
        by_id[sid] = rec
        if dst.exists():
            rec.update(path=str(dst), error=None)
            print(f"{sid} SKIP (exists)", flush=True)
            continue
        prompt = build_prompt(atlas, compiler, vocab, shot)
        (kf_dir / f"{sid}_prompt.txt").write_text(prompt, encoding="utf-8")
        rec["prompt"] = prompt
        if not produce.check_comfy_live():
            rec["error"] = "ComfyUI unreachable"
            print(f"{sid} ABORT: ComfyUI unreachable", flush=True)
            break
        print(f"\n=== {sid} {shot['title']}  seed {seed} ===", flush=True)
        t0 = time.time()
        try:
            out = produce.produce_z_image_turbo(prompt, SIZE[0], SIZE[1], seed,
                                                f"gothic_glimmer_{sid}")
            shutil.copy(out, dst)
            rec.update(path=str(dst), seconds=round(time.time() - t0, 1), error=None)
            print(f"{sid} OK {rec['seconds']}s", flush=True)
        except Exception as exc:  # noqa: BLE001
            rec.update(error=f"{type(exc).__name__}: {exc}",
                       seconds=round(time.time() - t0, 1))
            print(f"{sid} FAILED: {rec['error']}", flush=True)
        ordered = [by_id[s["id"]] for s in SHOTS if s["id"] in by_id]
        manifest_path.write_text(json.dumps(ordered, ensure_ascii=False, indent=2),
                                 encoding="utf-8")

    ordered = [by_id[s["id"]] for s in SHOTS if s["id"] in by_id]
    manifest_path.write_text(json.dumps(ordered, ensure_ascii=False, indent=2),
                             encoding="utf-8")
    board(ordered, RUN_DIR / "boards" / "keyframes_board.png")
    ok = sum(1 for r in ordered if r.get("path"))
    print(f"\ndone: {ok}/{len(SHOTS)} keyframes on disk", flush=True)


if __name__ == "__main__":
    main()