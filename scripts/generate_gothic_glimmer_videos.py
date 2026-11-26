"""Video batch for 《拾光》 (Gathering Light), 12 shots, Wan 2.2 14B i2v.

Storyboard: studio_data/experiments/gothic_glimmer/STORYBOARD.md (v2).
Anchors: experiments/gothic_glimmer/keyframes/Sxx.png (beauty-upgraded identity).
Each shot runs the standard produce.py video pipeline (832x480x49f -> 2K 32fps,
widescreen guard) under its own project id gothic_glimmer_Sxx, silent (film
score is muxed once at final assembly).

Motion prompts follow the cloud_palace validated pattern (slow push-in, local
micro motion, rigid background) plus the palm-width particle size anchor from
GOTHIC_AGING_TEST_FINDINGS. A 5-tile filmstrip per shot is written for
board-first QC. Serial GPU batch ~22min/shot; finished shots are skipped.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from argparse import Namespace
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import produce  # noqa: E402

RUN_DIR = produce.OUTPUT_ROOT / "experiments" / "gothic_glimmer"
KF_DIR = RUN_DIR / "keyframes"

LOCK = ("The glowing motes remain discrete pinpoints of warm-white light, never "
        "forming rings, symbols or geometric shapes, and never spread wider than "
        "her open palm. Her hands and fingers stay anatomically unchanged. The "
        "carved-wood bookshelves, candelabras and architecture stay perfectly "
        "rigid. Candle flames flicker gently. Cinematic shallow depth of field, "
        "creamy bokeh, waist-up medium close-up composition maintained.")

MOTION = {
    "S01": ("Extremely slow cinematic push-in along the library aisle axis. Candle "
            "flames flicker gently. Fine dust particles drift slowly through the "
            "candle glow. The bookshelves, candelabras and architecture stay "
            "perfectly rigid and unchanged. No people appear."),
    "S02": ("Extremely slow cinematic push-in toward her face. The small cluster of "
            "warm-white motes above her cupped palms pulses softly in place. Her "
            "long dark hair sways almost imperceptibly. " + LOCK),
    "S03": ("The motes drift slowly past her cheek at eye level. Her hair floats "
            "almost imperceptibly. Her gaze stays steady with minimal eye "
            "movement. " + LOCK.replace("waist-up medium close-up composition",
                                        "tight shoulder-up close-up composition")),
    "S04": ("The motes hover and swirl slowly above the illustrated page. Her hands "
            "and fingers stay perfectly still. The page stays rigid. " + LOCK),
    "S05": ("Her half-curled fingers continue closing very slowly into a loose "
            "fist, one single small continuous motion. The hand never opens and "
            "the palm never turns upward. The motes gather slightly closer above "
            "the closing fingers, becoming smaller and fewer, remaining separate "
            "discrete pinpoints of warm-white light, never merging into a solid "
            "flame or torch-like glow, never forming rings or symbols. Her finger "
            "anatomy stays correct throughout, five fingers, no extra digits. The "
            "bookshelves and candelabras stay perfectly rigid. Candle flames "
            "flicker gently in the background only. Cinematic shallow depth of "
            "field, creamy bokeh, waist-up medium close-up composition "
            "maintained."),
    "S06": ("Her hair sways gently and settles as she holds the over-the-shoulder "
            "glance. The motes hover beside her shoulder, pulsing softly. "
            "Everything below her shoulders stays rigid. " + LOCK),
    "S07": ("Breathing-level micro motion only. The motes drift slowly above the "
            "open book pages. The book, desk and her resting posture stay rigid. "
            + LOCK),
    "S08": ("Nearly static intimate close-up of her face. She blinks once, "
            "naturally. No candle, flame or object enters the foreground; the "
            "space between camera and her face stays clear. Background candles "
            "remain small distant out-of-focus bokeh highlights breathing slowly "
            "in brightness. Her facial features stay unchanged and fully visible. "
            "Warm mote bokeh stays soft and distant, never forming rings or "
            "symbols. Cinematic shallow depth of field, creamy bokeh, tight "
            "close-up composition maintained."),
    "S09": ("Her fingertips slide very slowly along the book spines, one small "
            "gentle motion. The motes follow near her hand. Her finger anatomy "
            "stays correct throughout. The books and shelves stay perfectly "
            "rigid. The glowing motes remain discrete pinpoints, never spread "
            "wider than her open palm. Candle flames flicker gently. Cinematic "
            "shallow depth of field, creamy bokeh, waist-up composition "
            "maintained."),
    "S10": ("The mote cluster pulses softly between her cupped palms, never "
            "spreading wider than the cupped hands. Her hands stay perfectly "
            "still. Breathing-level micro motion only. " + LOCK),
    "S11": ("The motes rise slowly from her opening palms toward her face, "
            "drifting upward as discrete pinpoints within a palm-width cluster. "
            "Her gaze follows them with quiet delight. " + LOCK),
    "S12": ("She holds a faint relaxed closed-lip smile. A few firefly-like motes "
            "drift slowly near her cheek within a small palm-width cluster. "
            "Breathing-level micro motion, a slow settled ending feel. " + LOCK),
}


def load_font(size):
    for cand in ("arial.ttf", "segoeui.ttf"):
        try:
            return ImageFont.truetype(cand, size)
        except OSError:
            continue
    return ImageFont.load_default()


def filmstrip(sid: str, project: str) -> Path | None:
    seq = produce.BUILD_DIR / project / "temp_seq"
    frames = sorted(seq.glob("frame_*.png"))
    if not frames:
        return None
    n = len(frames)
    idxs = [0, n // 4, n // 2, (3 * n) // 4, n - 1]
    tw, pad, lh, hh = 380, 8, 22, 30
    ims = [Image.open(frames[i]).convert("RGB") for i in idxs]
    th = int(tw * ims[0].height / ims[0].width)
    canvas = Image.new("RGB", (pad + len(idxs) * (tw + pad),
                               hh + pad + lh + th + pad), (16, 16, 18))
    d = ImageDraw.Draw(canvas)
    f, fs = load_font(15), load_font(12)
    d.text((pad, 6), f"{sid} filmstrip  {n} raw frames @16fps", font=f,
           fill=(240, 240, 240))
    for k, (i, im) in enumerate(zip(idxs, ims)):
        x = pad + k * (tw + pad)
        y = hh + pad
        d.text((x, y), f"f{i:02d} t={i / 16:.2f}s", font=fs, fill=(240, 240, 240))
        canvas.paste(im.resize((tw, th), Image.Resampling.LANCZOS), (x, y + lh))
    out = RUN_DIR / "filmstrips" / f"{sid}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out, "PNG")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", help="comma-separated shot ids; default all")
    args = ap.parse_args()
    ids = list(MOTION)
    if args.shots:
        want = {s.strip().upper() for s in args.shots.split(",")}
        ids = [s for s in ids if s in want]
        if not ids:
            raise SystemExit(f"no shot matches {sorted(want)}")

    manifest_path = RUN_DIR / "videos_manifest.json"
    records = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else []
    by_id = {r["id"]: r for r in records}

    print(f"video batch: {len(ids)} shots -> deliver/gothic_glimmer_Sxx/", flush=True)
    for sid in ids:
        project = f"gothic_glimmer_{sid}"
        anchor = KF_DIR / f"{sid}.png"
        post = produce.DELIVER_DIR / project / f"{project}_32fps_2k.mp4"
        rec = by_id.get(sid) or {"id": sid, "project": project, "path": None,
                                 "seconds": None, "error": None}
        by_id[sid] = rec
        if post.exists():
            rec.update(path=str(post), error=None)
            print(f"{sid} SKIP (exists)", flush=True)
            continue
        if not anchor.exists():
            rec["error"] = "keyframe missing"
            print(f"{sid} SKIP: keyframe missing ({anchor})", flush=True)
            continue
        if not produce.check_comfy_live():
            rec["error"] = "ComfyUI unreachable"
            print(f"{sid} ABORT: ComfyUI unreachable", flush=True)
            break
        print(f"\n=== {sid} video ===", flush=True)
        t0 = time.time()
        try:
            ns = Namespace(project=project, image=str(anchor), aspect="16:9",
                           prompt=MOTION[sid], bgm=None)
            produce._run_video_production(ns)
            rec.update(path=str(post), seconds=round(time.time() - t0, 1), error=None)
            strip = filmstrip(sid, project)
            rec["filmstrip"] = str(strip) if strip else None
            print(f"{sid} OK {rec['seconds']}s", flush=True)
        except Exception as exc:  # noqa: BLE001
            rec.update(error=f"{type(exc).__name__}: {exc}",
                       seconds=round(time.time() - t0, 1))
            print(f"{sid} FAILED: {rec['error']}", flush=True)
        ordered = [by_id[s] for s in MOTION if s in by_id]
        manifest_path.write_text(json.dumps(ordered, ensure_ascii=False, indent=2),
                                 encoding="utf-8")

    ordered = [by_id[s] for s in MOTION if s in by_id]
    manifest_path.write_text(json.dumps(ordered, ensure_ascii=False, indent=2),
                             encoding="utf-8")
    ok = sum(1 for r in ordered if r.get("path"))
    print(f"\ndone: {ok}/{len(MOTION)} videos on disk", flush=True)


if __name__ == "__main__":
    main()