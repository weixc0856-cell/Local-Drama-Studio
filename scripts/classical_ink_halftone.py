"""Photo -> ink + halftone + wash illustration WITHOUT a diffusion model. Zero GPU.

The reference look decomposes into operations classical NPR (non-photorealistic rendering)
has done for decades:

    flat washes    stylisation + bilateral filtering + k-means colour quantisation
    ink linework   XDoG (extended difference of Gaussians)
    screentone     AM halftone dot grid at a fixed angle and pitch
    muted palette  HSV saturation cut + warm paper lift
    paper dissolve edge feather with stochastic dot break-up

What this CANNOT do is redraw the face as anime: filters keep photographic proportions.
That is the one job a generative model is genuinely needed for. Everything else here is
deterministic, reproducible, free, and runs in seconds on CPU.

    runtime/ComfyUI/.venv/Scripts/python.exe scripts/classical_ink_halftone.py \
        --source <photo.png> --out-dir <dir> --stem classical --variants
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from drama_studio.domain.style.journal_split import (  # noqa: E402
    geometry, crop_source, compose_card,
)

PAPER = np.array([246, 240, 228], dtype=np.float32)
INK = np.array([45, 42, 40], dtype=np.float32)
DOT_INK = np.array([60, 55, 50], dtype=np.float32)


def flat_washes(bgr: np.ndarray, k: int = 14) -> np.ndarray:
    """Kill photographic micro-detail, then quantise into a limited pigment palette."""
    smooth = cv2.stylization(bgr, sigma_s=60, sigma_r=0.35)
    smooth = cv2.bilateralFilter(smooth, 9, 60, 60)
    z = smooth.reshape(-1, 3).astype(np.float32)
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 12, 1.0)
    _, labels, centres = cv2.kmeans(z, k, None, crit, 3, cv2.KMEANS_PP_CENTERS)
    return centres[labels.flatten()].reshape(bgr.shape).astype(np.uint8)


def xdog(gray: np.ndarray, sigma=0.9, k=1.6, p=22.0, eps=-0.06, phi=12.0) -> np.ndarray:
    """Extended difference of Gaussians. 1 = paper, 0 = ink."""
    g = gray.astype(np.float32) / 255.0
    a = cv2.GaussianBlur(g, (0, 0), sigma)
    b = cv2.GaussianBlur(g, (0, 0), sigma * k)
    d = (1 + p) * a - p * b
    out = np.where(d >= eps, 1.0, 1.0 + np.tanh(phi * (d - eps)))
    return np.clip(out, 0.0, 1.0)


def halftone(gray: np.ndarray, pitch=6.0, angle=45.0, gain=1.25) -> np.ndarray:
    """AM screening: dot radius follows darkness. 1 = paper, 0 = solid ink."""
    h, w = gray.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    th = math.radians(angle)
    u = (xx * math.cos(th) + yy * math.sin(th)) / pitch
    v = (-xx * math.sin(th) + yy * math.cos(th)) / pitch
    du = np.abs(u - np.round(u))
    dv = np.abs(v - np.round(v))
    dist = np.sqrt(du ** 2 + dv ** 2)
    darkness = np.clip((255.0 - gray.astype(np.float32)) / 255.0 * gain, 0, 1)
    radius = np.sqrt(darkness) * 0.72
    return np.clip((dist - radius) / 0.10 + 0.5, 0.0, 1.0)


def mute(bgr: np.ndarray, sat=0.55, lift=18.0) -> np.ndarray:
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV).astype(np.float32)
    hsv[..., 1] *= sat
    hsv[..., 2] = np.clip(hsv[..., 2] + lift, 0, 255)
    return cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR)


def paper_mask(shape, feather=0.22, seed=7) -> np.ndarray:
    """1 in the middle, 0 at the border, with a stochastic break-up band between."""
    h, w = shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = np.abs(xx / (w - 1) - 0.5) * 2
    ny = np.abs(yy / (h - 1) - 0.5) * 2
    edge = np.maximum(nx, ny)
    t = np.clip((edge - (1 - feather)) / feather, 0, 1)
    keep = 1.0 - t * t * (3 - 2 * t)
    rng = np.random.default_rng(seed)
    noise = cv2.GaussianBlur(rng.random((h, w)).astype(np.float32), (0, 0), 2.0)
    span = float(noise.max() - noise.min())
    noise = (noise - noise.min()) / max(1e-6, span)
    band = (t > 0.02) & (t < 0.98)
    keep[band] = (keep[band] > noise[band] * 0.9).astype(np.float32)
    return keep


def render(bgr: np.ndarray, *, k=14, sat=0.55, lift=18.0, ht_strength=0.55,
           pitch=6.0, ink_strength=0.85, feather=0.22, seed=7,
           protect=0.45) -> np.ndarray:
    wash = mute(flat_washes(bgr, k), sat, lift)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    gray_s = cv2.GaussianBlur(gray, (0, 0), 2.0)

    # Screen in LIGHTNESS only. Mixing RGB toward a gray dot collapses the palette to
    # monochrome; the reference keeps its colour and screens the tone.
    lab = cv2.cvtColor(wash, cv2.COLOR_BGR2LAB).astype(np.float32)
    dots = halftone(gray_s, pitch=pitch)
    h, w = gray.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r = np.sqrt(((xx / w - 0.5) * 2) ** 2 + ((yy / h - 0.52) * 2) ** 2)
    # the figure sits near the centre: screen the setting, leave the person in wash
    weight = np.clip((r - protect) / max(1e-6, 1.0 - protect), 0, 1) ** 0.7
    strength = ht_strength * weight
    lab[..., 0] = lab[..., 0] * (1 - strength) + (dots * 255.0) * strength
    wash = cv2.cvtColor(np.clip(lab, 0, 255).astype(np.uint8), cv2.COLOR_LAB2BGR).astype(np.float32)

    ink = xdog(gray)[..., None]
    a = ink_strength * (1 - ink)
    wash = wash * (1 - a) + INK * a

    keep = paper_mask(gray.shape, feather, seed)[..., None]
    out = wash * keep + PAPER * (1 - keep)
    return np.clip(out, 0, 255).astype(np.uint8)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--stem", default="classical")
    ap.add_argument("--aspect", default="3:2")
    ap.add_argument("--crop-top", type=float, default=0.04)
    ap.add_argument("--megapixels", type=float, default=1.2)
    ap.add_argument("--layout", default="stack")
    ap.add_argument("--target", default="3:4")
    ap.add_argument("--colors", type=int, default=14)
    ap.add_argument("--sat", type=float, default=0.55)
    ap.add_argument("--lift", type=float, default=18.0)
    ap.add_argument("--halftone", type=float, default=0.55)
    ap.add_argument("--pitch", type=float, default=6.0)
    ap.add_argument("--ink", type=float, default=0.85)
    ap.add_argument("--feather", type=float, default=0.22)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--protect", type=float, default=0.45,
                    help="central radius kept in flat wash instead of screentone")
    ap.add_argument("--title", default=None)
    ap.add_argument("--watermark", default=None)
    ap.add_argument("--title-pos", default="corner")
    ap.add_argument("--title-color", default="963c37")
    ap.add_argument("--variants", action="store_true", help="also emit a small parameter sweep")
    args = ap.parse_args()

    src = Image.open(args.source).convert("RGB")
    geo = geometry(src.size, args.aspect, args.megapixels, args.crop_top, 0.5,
                   args.layout, args.target)
    photo = crop_source(src, geo)
    bgr = cv2.cvtColor(np.array(photo), cv2.COLOR_RGB2BGR)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    settings = [{"tag": args.stem, "sat": args.sat, "halftone": args.halftone,
                 "ink": args.ink, "feather": args.feather, "colors": args.colors}]
    if args.variants:
        settings += [
            {"tag": args.stem + "_soft", "sat": 0.85, "halftone": 0.45, "ink": 0.55,
             "feather": 0.26, "colors": 12},
            {"tag": args.stem + "_screen", "sat": 0.80, "halftone": 0.85, "ink": 0.70,
             "feather": 0.20, "colors": 18},
        ]

    hexcol = args.title_color.lstrip("#")
    color = tuple(int(hexcol[i:i + 2], 16) for i in (0, 2, 4))
    title = args.title.replace("\\n", "\n") if args.title else None
    report = []
    for s in settings:
        t0 = time.time()
        styled_bgr = render(bgr, k=s["colors"], sat=s["sat"], lift=args.lift,
                            ht_strength=s["halftone"], pitch=args.pitch,
                            ink_strength=s["ink"], feather=s["feather"], seed=args.seed,
                            protect=args.protect)
        styled = Image.fromarray(cv2.cvtColor(styled_bgr, cv2.COLOR_BGR2RGB))
        elapsed = round(time.time() - t0, 2)
        styled.save(out / (s["tag"] + "_styled.png"))
        card = compose_card(photo, styled, geo, title=title, watermark=args.watermark,
                            title_pos=args.title_pos, title_color=color)
        card_path = out / (s["tag"] + "_split.jpg")
        card.save(card_path, quality=95, subsampling=0)
        report.append({**s, "seconds": elapsed, "geometry": geo})
        print("[+] %s in %ss -> %s" % (s["tag"], elapsed, card_path))

    photo.save(out / (args.stem + "_original.png"))
    (out / (args.stem + "_params.json")).write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())