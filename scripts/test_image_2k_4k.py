"""Probe true 2K/4K still-image output on the A750.

Compares five routes from one 768x1360 anchor:
  lanczos_2k / lanczos_4k   current production path (interpolation only, CPU)
  esrgan_2k  / esrgan_4k    RealESRGAN x4 -> Z-Image Turbo refine (adds detail)
  native_2k                 direct 1152x2048 generation, no input image

Refine settings follow ComfyUI's official utility_z_image_turbo_2k_upscaler
template (cfg 1, denoise 0.33), rewired to our GGUF loaders, with one deliberate
deviation: the template's dpmpp_2m_sde sampler segfaults ComfyUI on Intel XPU
(BatchedBrownianTree.sort access violation), so this uses non-SDE dpmpp_2m/beta
at 8 steps instead of 5. Writes full images, timings, and a comparison board.

Run in background; a 4K refine may exceed VRAM and is expected to possibly fail.
"""

from __future__ import annotations

import json
import shutil
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from drama_studio.paths import output_location

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
import produce  # noqa: E402

ANCHOR = output_location("deliver", "douyin_remaster_z_image", "01_shanghai_autumn_candid.png")
SEED = 20268101
UPSCALER = "RealESRGAN_x4plus.safetensors"
FOCUS = (0.50, 0.28)
TILE = 360

# Caption and seed reused from scripts/rerun_douyin_master_suite.py.
PROMPT = (
    "Cinematic candid 35mm street photograph of a serene 20-year-old Chinese woman walking down "
    "Shanghai Julu Road in late golden autumn. Master environmental walking framing: Walking along "
    "a sidewalk covered in golden plane tree leaves, turning her body gently back over her shoulder "
    "at a 35-degree angle. Holding a takeaway paper cup of warm latte naturally with both hands. "
    "Pristine East Asian bone structure, quiet soulful dark almond eyes with gentle warmth, naturally "
    "blooming rose lips in soft calm breathing repose, authentic translucent porcelain skin with "
    "realistic fine micro-pores and zero fake makeup. Silky dark raven hair drifting gently across "
    "her cheek in the breeze, wearing an oversized cream-beige soft cashmere knit sweater. Historic "
    "brick villa facades and warm golden autumn afternoon sunlight filtering through tree canopy "
    "with creamy optical bokeh, Leica M11 50mm f/1.4 Summilux lens, timeless Wong Kar-wai documentary realism."
)


def refine_workflow(image_name: str, width: int, height: int, tiled: bool,
                    *, prompt: str | None = None, seed: int | None = None) -> dict:
    enc = "VAEEncodeTiled" if tiled else "VAEEncode"
    dec = "VAEDecodeTiled" if tiled else "VAEDecode"
    enc_in = {"pixels": ["13", 0], "vae": ["3", 0]}
    dec_in = {"samples": ["15", 0], "vae": ["3", 0]}
    if tiled:
        # temporal_* are inert for an image VAE but required by the node schema.
        enc_in.update(tile_size=512, overlap=64, temporal_size=64, temporal_overlap=8)
        dec_in.update(tile_size=512, overlap=64, temporal_size=64, temporal_overlap=8)
    return {
        "1": {"class_type": "UnetLoaderGGUF",
              "inputs": {"unet_name": "z_image\\z-image-turbo-Q4_K_M.gguf"}},
        "2": {"class_type": "CLIPLoaderGGUF",
              "inputs": {"clip_name": "Qwen3-4B-Q4_K_M.gguf", "type": "lumina2"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "ae.safetensors"}},
        "4": {"class_type": "CLIPTextEncode",
              "inputs": {"text": PROMPT if prompt is None else prompt, "clip": ["2", 0]}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": "", "clip": ["2", 0]}},
        "10": {"class_type": "LoadImage", "inputs": {"image": image_name}},
        "11": {"class_type": "UpscaleModelLoader", "inputs": {"model_name": UPSCALER}},
        "12": {"class_type": "ImageUpscaleWithModel",
               "inputs": {"upscale_model": ["11", 0], "image": ["10", 0]}},
        "13": {"class_type": "ImageScale",
               "inputs": {"image": ["12", 0], "width": width, "height": height,
                          "upscale_method": "lanczos", "crop": "disabled"}},
        "14": {"class_type": enc, "inputs": enc_in},
        "15": {"class_type": "KSampler",
               "inputs": {"model": ["1", 0], "seed": SEED if seed is None else seed,
                          "steps": 8, "cfg": 1.0,
                          "sampler_name": "dpmpp_2m", "scheduler": "beta",
                          "positive": ["4", 0], "negative": ["5", 0],
                          "latent_image": ["14", 0], "denoise": 0.33}},
        "16": {"class_type": dec, "inputs": dec_in},
        "17": {"class_type": "SaveImage",
               "inputs": {"images": ["16", 0], "filename_prefix": "tok2k4k"}},
    }


def lanczos(src: Path, dst: Path, width: int, height: int) -> None:
    """Mirror scripts/batch_upscale_to_2k.py: resample + USM + micro-contrast."""
    im = Image.open(src).convert("RGB")
    up = im.resize((width, height), Image.Resampling.LANCZOS)
    up = up.filter(ImageFilter.UnsharpMask(radius=1.2, percent=125, threshold=2))
    ImageEnhance.Contrast(up).enhance(1.03).save(dst, "PNG")


def run_arm(name: str, fn, images_dir: Path) -> dict:
    print(f"\n=== {name} ===", flush=True)
    t0 = time.time()
    rec = {"arm": name, "ok": False, "seconds": None, "path": None,
           "size": None, "bytes": None, "error": None}
    try:
        path = fn(images_dir)
        im = Image.open(path)
        rec.update(ok=True, path=str(path), size=list(im.size),
                   bytes=path.stat().st_size)
        print(f"  OK {im.size} {path.stat().st_size / 2**20:.1f}MB", flush=True)
    except Exception as exc:  # noqa: BLE001
        rec["error"] = f"{type(exc).__name__}: {exc}"
        print(f"  FAILED {rec['error']}", flush=True)
        traceback.print_exc()
    rec["seconds"] = round(time.time() - t0, 1)
    print(f"  elapsed {rec['seconds']}s", flush=True)
    return rec


def load_font(size: int):
    for cand in ("arial.ttf", "segoeui.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(cand, size)
        except OSError:
            continue
    return ImageFont.load_default()


def build_board(records: list[dict], anchor: Path, board_path: Path,
                *, focus: tuple[float, float] = FOCUS, fov_frac: float = 0.18,
                anchor_label: str = "anchor") -> None:
    entries = [(anchor_label, anchor)] + [
        (r["arm"], Path(r["path"])) for r in records if r["ok"] and r["path"]
    ]
    meta = {r["arm"]: r for r in records}
    n = len(entries)
    pad, label_h, thumb_w = 16, 54, 300
    cell_w = max(thumb_w, TILE)
    width = pad + n * (cell_w + pad)
    height = pad + label_h + 560 + pad + label_h + TILE + pad + label_h + TILE + pad
    canvas = Image.new("RGB", (width, height), (18, 18, 20))
    draw = ImageDraw.Draw(canvas)
    f_big, f_small = load_font(19), load_font(14)

    for i, (name, path) in enumerate(entries):
        im = Image.open(path).convert("RGB")
        W, H = im.size
        x = pad + i * (cell_w + pad)

        rec = meta.get(name)
        line1 = name
        line2 = f"{W}x{H}"
        if rec:
            line2 += f"  {rec['seconds']}s  {rec['bytes'] / 2**20:.1f}MB"
        draw.text((x, pad), line1, font=f_big, fill=(240, 240, 240))
        draw.text((x, pad + 24), line2, font=f_small, fill=(150, 200, 150))

        y = pad + label_h
        th = im.copy()
        th.thumbnail((thumb_w, 540), Image.Resampling.LANCZOS)
        canvas.paste(th, (x + (cell_w - th.width) // 2, y))

        cx, cy = focus[0] * W, focus[1] * H
        fov = fov_frac * W
        box = (int(cx - fov / 2), int(cy - fov / 2), int(cx + fov / 2), int(cy + fov / 2))
        crop = im.crop(box).resize((TILE, TILE), Image.Resampling.LANCZOS)
        y2 = y + 560 + pad
        draw.text((x, y2), "same field of view", font=f_small, fill=(200, 200, 120))
        canvas.paste(crop, (x + (cell_w - TILE) // 2, y2 + label_h - 14))

        half = TILE // 2
        box2 = (int(cx - half), int(cy - half), int(cx + half), int(cy + half))
        box2 = (max(0, box2[0]), max(0, box2[1]),
                min(W, box2[2]), min(H, box2[3]))
        native = im.crop(box2)
        if native.size != (TILE, TILE):
            native = native.resize((TILE, TILE), Image.Resampling.NEAREST)
        y3 = y2 + label_h + TILE + pad
        draw.text((x, y3), "native 1:1 pixels", font=f_small, fill=(120, 190, 220))
        canvas.paste(native, (x + (cell_w - TILE) // 2, y3 + label_h - 14))

    board_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(board_path, "PNG")
    print(f"\nboard: {board_path}", flush=True)


def main() -> None:
    run_dir = (produce.OUTPUT_ROOT / "experiments" / "image_2k_4k"
               / datetime.now().strftime("%Y%m%d_%H%M%S"))
    images_dir = run_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)

    produce.COMFY_INPUT.mkdir(parents=True, exist_ok=True)
    staged = produce.COMFY_INPUT / "tok2k4k_anchor.png"
    shutil.copy(ANCHOR, staged)
    print(f"run dir: {run_dir}\nanchor: {ANCHOR}", flush=True)

    def esrgan(width, height, tiled, tag):
        def _run(d: Path) -> Path:
            pid = produce.submit_workflow(refine_workflow(staged.name, width, height, tiled))
            hist = produce.wait_for_completion(pid, timeout=3600)
            outs = produce.retrieve_output_images(hist)
            if not outs:
                raise RuntimeError("no output image in history")
            dst = d / f"{tag}.png"
            shutil.copy(outs[0], dst)
            return dst
        return _run

    def native(width, height, tag):
        def _run(d: Path) -> Path:
            out = produce.produce_z_image_turbo(PROMPT, width, height, SEED, "tok2k4k_native")
            dst = d / f"{tag}.png"
            shutil.copy(out, dst)
            return dst
        return _run

    def lanz(width, height, tag):
        def _run(d: Path) -> Path:
            dst = d / f"{tag}.png"
            lanczos(ANCHOR, dst, width, height)
            return dst
        return _run

    # Cheap CPU baselines, then the proven native path, then the experimental
    # refines. A crash in an early arm must not cost us the later answers.
    plan = [
        ("lanczos_2k", lanz(1152, 2048, "lanczos_2k"), False),
        ("lanczos_4k", lanz(2304, 4096, "lanczos_4k"), False),
        ("native_2k", native(1152, 2048, "native_2k"), True),
        ("esrgan_2k", esrgan(1152, 2048, False, "esrgan_2k"), True),
        ("esrgan_4k", esrgan(2304, 4096, True, "esrgan_4k"), True),
    ]
    records = []
    for name, fn, needs_gpu in plan:
        # A segfault kills the worker but leaves the HTTP port answering for a
        # while, so a dead server otherwise costs a full client timeout per arm.
        if needs_gpu and not produce.check_comfy_live():
            rec = {"arm": name, "ok": False, "seconds": 0.0, "path": None,
                   "size": None, "bytes": None,
                   "error": "SKIPPED: ComfyUI unreachable, an earlier arm killed it"}
            print(f"\n=== {name} ===\n  {rec['error']}", flush=True)
            records.append(rec)
            continue
        records.append(run_arm(name, fn, images_dir))

    (run_dir / "results.json").write_text(
        json.dumps({"anchor": str(ANCHOR), "seed": SEED, "records": records},
                   ensure_ascii=False, indent=2), encoding="utf-8")

    lines = ["# 2K/4K still output probe", "",
             f"Anchor: `{ANCHOR.name}` 768x1360, seed {SEED}", "",
             "| arm | ok | resolution | seconds | MB | error |",
             "|---|---|---|---|---|---|"]
    for r in records:
        size = "x".join(map(str, r["size"])) if r["size"] else "-"
        mb = f"{r['bytes'] / 2**20:.1f}" if r["bytes"] else "-"
        lines.append(f"| {r['arm']} | {'yes' if r['ok'] else 'NO'} | {size} | "
                     f"{r['seconds']} | {mb} | {r['error'] or ''} |")
    (run_dir / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    build_board(records, ANCHOR, run_dir / "boards" / "comparison.png")
    print("\n" + "\n".join(lines), flush=True)


if __name__ == "__main__":
    main()