#!/usr/bin/env python3
"""Batch 2K -> 4K upscale + Z-Image Turbo tiled refine via ComfyUI.

Uses RealESRGAN_x4plus.safetensors followed by Z-Image Turbo (Q4_K_M) +
Qwen3-4B-Q4_K_M + ae.safetensors with VAEEncodeTiled/VAEDecodeTiled
(dpmpp_2m/beta, 8 steps, CFG 1.0, denoise 0.33) for safe 8GB-VRAM 4K output.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
import produce  # noqa: E402

UPSCALER = "RealESRGAN_x4plus.safetensors"


def build_4k_refine_workflow(
    image_name: str,
    width: int,
    height: int,
    prompt: str,
    seed: int,
    denoise: float,
    prefix: str,
) -> dict:
    return {
        "1": {
            "class_type": "UnetLoaderGGUF",
            "inputs": {"unet_name": "z_image\\z-image-turbo-Q4_K_M.gguf"},
        },
        "2": {
            "class_type": "CLIPLoaderGGUF",
            "inputs": {"clip_name": "Qwen3-4B-Q4_K_M.gguf", "type": "lumina2"},
        },
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "ae.safetensors"}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["2", 0]}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": "", "clip": ["2", 0]}},
        "10": {"class_type": "LoadImage", "inputs": {"image": image_name}},
        "11": {"class_type": "UpscaleModelLoader", "inputs": {"model_name": UPSCALER}},
        "12": {
            "class_type": "ImageUpscaleWithModel",
            "inputs": {"upscale_model": ["11", 0], "image": ["10", 0]},
        },
        "13": {
            "class_type": "ImageScale",
            "inputs": {
                "image": ["12", 0],
                "width": width,
                "height": height,
                "upscale_method": "lanczos",
                "crop": "disabled",
            },
        },
        "14": {
            "class_type": "VAEEncodeTiled",
            "inputs": {
                "pixels": ["13", 0],
                "vae": ["3", 0],
                "tile_size": 512,
                "overlap": 64,
                "temporal_size": 64,
                "temporal_overlap": 8,
            },
        },
        "15": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["1", 0],
                "seed": seed,
                "steps": 8,
                "cfg": 1.0,
                "sampler_name": "dpmpp_2m",
                "scheduler": "beta",
                "positive": ["4", 0],
                "negative": ["5", 0],
                "latent_image": ["14", 0],
                "denoise": denoise,
            },
        },
        "16": {
            "class_type": "VAEDecodeTiled",
            "inputs": {
                "samples": ["15", 0],
                "vae": ["3", 0],
                "tile_size": 512,
                "overlap": 64,
                "temporal_size": 64,
                "temporal_overlap": 8,
            },
        },
        "17": {
            "class_type": "SaveImage",
            "inputs": {"images": ["16", 0], "filename_prefix": prefix},
        },
    }


def extract_prompt_and_seed(src: Path) -> tuple[str, int]:
    prompt_file = src.with_name(f"{src.stem}_prompt.txt")
    prompt = ""
    if prompt_file.is_file():
        prompt = " ".join(
            line.strip()
            for line in prompt_file.read_text(encoding="utf-8-sig").splitlines()
            if line.strip()
        )
    seed = 137
    with Image.open(src) as img:
        graph = json.loads(img.info.get("prompt", "{}"))
        for node in graph.values():
            if node.get("class_type") == "KSampler":
                inputs = node.get("inputs", {})
                if isinstance(inputs.get("seed"), int):
                    seed = inputs["seed"]
                if not prompt and isinstance(inputs.get("positive"), list):
                    pos_id = str(inputs["positive"][0])
                    prompt = graph.get(pos_id, {}).get("inputs", {}).get("text", "")
                break
    return prompt, seed


def collect_sources(input_dir: Path, groups: list[str]) -> list[Path]:
    files: list[Path] = []
    for p in sorted(input_dir.rglob("*.png")):
        if "_rejected" in p.parts or p.name.endswith("_4k.png"):
            continue
        rel_parts = p.relative_to(input_dir).parts
        if groups and (len(rel_parts) < 2 or rel_parts[0] not in groups):
            continue
        files.append(p)
    return files


def main() -> None:
    parser = argparse.ArgumentParser(description="Batch 2K -> 4K tiled refine via ComfyUI")
    parser.add_argument("--input-dir", required=True, type=Path, help="Source 2K images root")
    parser.add_argument("--output-dir", required=True, type=Path, help="Destination 4K images root")
    parser.add_argument("--groups", nargs="*", default=[], help="Optional group folder names")
    parser.add_argument("--denoise", type=float, default=0.33, help="Refine denoise strength")
    parser.add_argument("--limit", type=int, default=0, help="Max images to process (0 = all)")
    parser.add_argument("--force", action="store_true", help="Overwrite existing 4K outputs")
    parser.add_argument("--dry-run", action="store_true", help="Preview plan without calling ComfyUI")
    args = parser.parse_args()

    sources = collect_sources(args.input_dir, args.groups)
    if args.limit > 0:
        sources = sources[: args.limit]
    if not sources:
        print("No source PNGs found.")
        return

    print(f"Found {len(sources)} source images under {args.input_dir}")
    if not args.dry_run and not produce.check_comfy_live():
        raise RuntimeError(f"ComfyUI is offline at {produce.COMFY_URL}")

    produce.COMFY_INPUT.mkdir(parents=True, exist_ok=True)
    done = skipped = 0
    for src in sources:
        rel = src.relative_to(args.input_dir)
        dst = (args.output_dir / rel).with_name(f"{src.stem}_4k.png")
        if dst.exists() and not args.force:
            skipped += 1
            continue

        with Image.open(src) as img:
            w, h = img.size
        target_w, target_h = ((w * 2) // 64) * 64, ((h * 2) // 64) * 64
        prompt, seed = extract_prompt_and_seed(src)
        print(f"  [4K] {rel} ({w}x{h}) -> {dst.relative_to(args.output_dir)} ({target_w}x{target_h}, seed={seed})")
        if args.dry_run:
            continue

        staged = produce.COMFY_INPUT / f"upscale4k_{src.name}"
        shutil.copy2(src, staged)
        try:
            wf = build_4k_refine_workflow(
                staged.name,
                target_w,
                target_h,
                prompt,
                seed,
                args.denoise,
                f"upscale4k/{src.stem}",
            )
            t0 = time.monotonic()
            pid = produce.submit_workflow(wf)
            hist = produce.wait_for_completion(pid, timeout=3600)
            outs = produce.retrieve_output_images(hist)
            if not outs:
                raise RuntimeError(f"No 4K output returned for {src}")
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(outs[0], dst)
            print(f"    -> saved {dst.name} in {time.monotonic() - t0:.1f}s")
            done += 1
        finally:
            staged.unlink(missing_ok=True)

    print(f"Finished: generated={done}, skipped={skipped}, total={len(sources)}")


if __name__ == "__main__":
    main()
