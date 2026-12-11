"""Production 2K/4K Landscape & Portrait Wallpaper Pipeline (Tiers A / B / C).

Standardizes the verified A750 8GB workflows:
  - Tier A: Z-Image Turbo (8 steps, CFG 1.0, euler/simple)
  - Tier B: Qwen-Image-2.1 (20 steps + EasyCache + lenovo_qwen21 0.85, CFG 3.5)
  - Tier C: FLUX.3 Klein (16 steps, CFG 1.0, euler/simple — ADR-033)
  - 2K Upscale: RealESRGAN_x4plus.safetensors + Lanczos
  - Face Detailer: FD-Q (same-source Qwen 12 steps, 640x640, denoise 0.35) or
                   FD-Z (Z-Image Turbo 8 steps, 768x768, denoise 0.28)
  - Auto Face Crop: OpenCV Haar cascade (1.5x expansion) via ComfyUI venv with
                    manual --crop-box / per-job crop_box override
  - 4K Export (4K-S1): 4x-UltraSharp.pth + Lanczos -> PNG + WebP (q=95)
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import yaml
from PIL import Image, ImageDraw, ImageFilter, ImageStat

REPO_ROOT = Path(__file__).resolve().parent.parent
COMFY_VENV_PY = REPO_ROOT / "runtime" / "ComfyUI" / ".venv" / "Scripts" / "python.exe"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

ORIENTATIONS: dict[str, dict[str, tuple[int, int]]] = {
    "landscape": {
        "1m": (1360, 768),
        "2k": (2688, 1536),
        "4k": (3840, 2160),
    },
    "portrait": {
        "1m": (768, 1344),
        "2k": (1536, 2688),
        "4k": (2160, 3840),
    },
}

PURE_OPTICAL_PROMPT = (
    "crisp optical photography, authentic natural tonal transitions, "
    "sharp focus, balanced dynamic range, delicate micro-contrast, fine organic texture"
)
DEFAULT_FDQ_MACRO_PROMPT = (
    "extreme close-up portrait of a young Chinese woman in side profile looking up, "
    "razor-sharp eyelashes, detailed iris catchlight, natural skin pores and subtle peach fuzz, "
    "delicate golden sunset rim light along nose bridge and lips, fine stray hair strands, "
    "Shot on Arri Alexa LF, 85mm f/1.2 lens macro detail"
)
DEFAULT_NEG = (
    "blurry, plastic skin, waxy, airbrushed, oversaturated, blown highlights, "
    "color banding, jpeg artifacts, film grain, noise, speckle, blotchy texture, watermark, text, deformed, extra limbs"
)


def load_local_paths() -> tuple[Path, str, Path | None]:
    """Resolve output_root, ComfyUI URL, and models_root via drama_studio.paths."""
    if str(REPO_ROOT / "src") not in sys.path:
        sys.path.insert(0, str(REPO_ROOT / "src"))
    from drama_studio.paths import output_root as resolve_output_root

    comfy_url = "http://127.0.0.1:8188"
    models_root: Path | None = None
    cfg_path = REPO_ROOT / "config" / "local-paths.yaml"
    if cfg_path.exists():
        data = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
        comfy_url = data.get("endpoints", {}).get("comfyui", comfy_url)
        diff_dir = data.get("models", {}).get("diffusion_models")
        if diff_dir:
            models_root = Path(diff_dir).expanduser().parent
    return resolve_output_root(), comfy_url.rstrip("/"), models_root


def api_json(comfy_url: str, path: str, payload: dict | None = None, timeout: int = 30) -> dict:
    url = f"{comfy_url}{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if payload is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers)
    try:
        with OPENER.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code} on {path}: {e.read().decode('utf-8', errors='replace')}") from e


def free_vram(comfy_url: str) -> None:
    try:
        api_json(comfy_url, "/free", {"unload_models": True, "free_memory": True})
    except Exception as exc:
        print(f"[warn] /free failed: {exc}", flush=True)
    time.sleep(2)


def run_workflow(comfy_url: str, comfy_output: Path, workflow: dict, tag: str, timeout_s: int = 5400) -> tuple[list[Path], float]:
    t0 = time.time()
    prompt_id = api_json(comfy_url, "/prompt", {"prompt": workflow})["prompt_id"]
    print(f"[{tag}] queued prompt_id={prompt_id}", flush=True)
    while True:
        if time.time() - t0 > timeout_s:
            raise TimeoutError(f"[{tag}] timed out after {timeout_s}s")
        hist = api_json(comfy_url, f"/history/{prompt_id}")
        if prompt_id in hist:
            entry = hist[prompt_id]
            status = entry.get("status", {})
            if status.get("status_str") == "error":
                raise RuntimeError(f"[{tag}] ComfyUI error: {json.dumps(status, ensure_ascii=False)}")
            if status.get("completed", False) or entry.get("outputs"):
                elapsed = time.time() - t0
                files: list[Path] = []
                for node_out in entry.get("outputs", {}).values():
                    for item in node_out.get("images", []):
                        sub = item.get("subfolder", "")
                        p = comfy_output / sub / item["filename"] if sub else comfy_output / item["filename"]
                        if p.exists():
                            files.append(p)
                print(f"[{tag}] done in {elapsed:.1f}s -> {[f.name for f in files]}", flush=True)
                return files, elapsed
        time.sleep(3)


def stage_to_input(comfy_input: Path, src: Path, name: str) -> str:
    comfy_input.mkdir(parents=True, exist_ok=True)
    dst = comfy_input / name
    tmp = comfy_input / f".{name}.tmp"
    shutil.copy2(src, tmp)
    tmp.replace(dst)
    return name


def load_pipeline_defaults() -> dict[str, Any]:
    """Load baseline model & pipeline defaults from config/models.yaml."""
    cfg_path = REPO_ROOT / "config" / "models.yaml"
    if not cfg_path.exists():
        return {}
    return yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}


def wf_zimage_t2i(prompt: str, neg: str, seed: int, width: int, height: int, prefix: str, steps: int = 8, cfg: float = 1.0, sampler: str = "euler", scheduler: str = "simple") -> dict:
    return {
        "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "z_image\\z-image-turbo-Q4_K_M.gguf"}},
        "2": {"class_type": "CLIPLoaderGGUF", "inputs": {"clip_name": "Qwen3-4B-Q4_K_M.gguf", "type": "lumina2"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "ae.safetensors"}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["2", 0]}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": neg, "clip": ["2", 0]}},
        "6": {"class_type": "EmptySD3LatentImage", "inputs": {"width": width, "height": height, "batch_size": 1}},
        "7": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["1", 0], "seed": seed, "steps": steps, "cfg": cfg,
                "sampler_name": sampler, "scheduler": scheduler,
                "positive": ["4", 0], "negative": ["5", 0], "latent_image": ["6", 0], "denoise": 1.0,
            },
        },
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["7", 0], "vae": ["3", 0]}},
        "9": {"class_type": "SaveImage", "inputs": {"images": ["8", 0], "filename_prefix": prefix}},
    }


def wf_qwen_dual_ref_i2i(crop_name: str, char_ref_name: str, prompt: str, neg: str, seed: int, prefix: str, denoise: float = 0.68, steps: int = 14, cfg: float = 3.8, ref_resolution: int = 768) -> dict:
    """Qwen-Image-2.1 dual-image face rebuild: image_1=4K crop (pose/lighting), image_2=char_ref (identity)."""
    return {
        "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "qwen_image_2.1\\qwen_image_2.1_Q4_K_M.gguf"}},
        "10": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": "Qwen\\lenovo_qwen21.safetensors", "strength_model": 0.85}},
        "11": {"class_type": "EasyCache", "inputs": {"model": ["10", 0], "reuse_threshold": 0.2, "start_percent": 0.15, "end_percent": 0.95, "verbose": False}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen3vl_8b_w4a8.safetensors", "type": "qwen_image", "device": "cpu"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "qwen_image_2.1_vae_bf16.safetensors"}},
        "12": {"class_type": "LoadImage", "inputs": {"image": crop_name}},
        "14": {"class_type": "LoadImage", "inputs": {"image": char_ref_name}},
        "13": {"class_type": "VAEEncode", "inputs": {"pixels": ["12", 0], "vae": ["3", 0]}},
        "4": {"class_type": "TextEncodeQwenImage21", "inputs": {
            "clip": ["2", 0], "vae": ["3", 0], "prompt": prompt, "negative_prompt": neg,
            "resolution": ref_resolution, "images.image_1": ["12", 0], "images.image_2": ["14", 0],
        }},
        "7": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["11", 0], "seed": seed, "steps": steps, "cfg": cfg,
                "sampler_name": "euler", "scheduler": "beta",
                "positive": ["4", 0], "negative": ["4", 1], "latent_image": ["13", 0], "denoise": denoise,
            },
        },
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["7", 0], "vae": ["3", 0]}},
        "9": {"class_type": "SaveImage", "inputs": {"images": ["8", 0], "filename_prefix": prefix}},
    }


def wf_qwen_t2i(prompt: str, neg: str, seed: int, width: int, height: int, prefix: str, cfg: float = 3.5, steps: int = 24, sampler: str = "euler", scheduler: str = "simple", lora_name: str | None = None, lora_strength: float = 0.85, ref_input_name: str | None = None, ref_resolution: int = 768, use_easycache: bool = False) -> dict:
    wf: dict[str, Any] = {
        "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "qwen_image_2.1\\qwen_image_2.1_Q4_K_M.gguf"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen3vl_8b_w4a8.safetensors", "type": "qwen_image", "device": "cpu"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "qwen_image_2.1_vae_bf16.safetensors"}},
        "6": {"class_type": "EmptySD3LatentImage", "inputs": {"width": width, "height": height, "batch_size": 1}},
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["7", 0], "vae": ["3", 0]}},
        "9": {"class_type": "SaveImage", "inputs": {"images": ["8", 0], "filename_prefix": prefix}},
    }
    if ref_input_name:
        wf["12"] = {"class_type": "LoadImage", "inputs": {"image": ref_input_name}}
        wf["13"] = {
            "class_type": "TextEncodeQwenImage21",
            "inputs": {
                "clip": ["2", 0], "vae": ["3", 0], "prompt": prompt, "negative_prompt": neg,
                "resolution": ref_resolution, "images.image_1": ["12", 0],
            },
        }
        pos_ref, neg_ref = ["13", 0], ["13", 1]
    else:
        wf["4"] = {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["2", 0]}}
        wf["5"] = {"class_type": "CLIPTextEncode", "inputs": {"text": neg, "clip": ["2", 0]}}
        pos_ref, neg_ref = ["4", 0], ["5", 0]
    model_ref: list[Any] = ["1", 0]
    if lora_name:
        wf["10"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": model_ref, "lora_name": lora_name, "strength_model": lora_strength}}
        model_ref = ["10", 0]
    if use_easycache:
        wf["11"] = {"class_type": "EasyCache", "inputs": {"model": model_ref, "reuse_threshold": 0.2, "start_percent": 0.15, "end_percent": 0.95, "verbose": False}}
        model_ref = ["11", 0]
    wf["7"] = {
        "class_type": "KSampler",
        "inputs": {
            "model": model_ref, "seed": seed, "steps": steps, "cfg": cfg,
            "sampler_name": sampler, "scheduler": scheduler,
            "positive": pos_ref, "negative": neg_ref, "latent_image": ["6", 0], "denoise": 1.0,
        },
    }
    return wf


def wf_flux3_t2i(prompt: str, neg: str, seed: int, width: int, height: int, prefix: str, steps: int = 16, cfg: float = 1.0, sampler: str = "euler", scheduler: str = "simple") -> dict:
    return {
        "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "flux3\\flux-3-image-klein-Q4_K_M.gguf"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen3vl_4b_int8_convrot.safetensors", "type": "flux3", "device": "cpu"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "flux2-vae.safetensors"}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["2", 0]}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": neg, "clip": ["2", 0]}},
        "6": {"class_type": "EmptyFlux2LatentImage", "inputs": {"width": width, "height": height, "batch_size": 1}},
        "7": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["1", 0], "seed": seed, "steps": steps, "cfg": cfg,
                "sampler_name": sampler, "scheduler": scheduler,
                "positive": ["4", 0], "negative": ["5", 0], "latent_image": ["6", 0], "denoise": 1.0,
            },
        },
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["7", 0], "vae": ["3", 0]}},
        "9": {"class_type": "SaveImage", "inputs": {"images": ["8", 0], "filename_prefix": prefix}},
    }


def wf_qwen_dual_ref_i2i(crop_name: str, char_ref_name: str, prompt: str, neg: str, seed: int, prefix: str, denoise: float = 0.68, steps: int = 14, cfg: float = 3.8, ref_resolution: int = 768) -> dict:
    """Qwen-Image-2.1 dual-image face rebuild: image_1=4K crop (pose/lighting), image_2=char_ref (identity)."""
    return {
        "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "qwen_image_2.1\\qwen_image_2.1_Q4_K_M.gguf"}},
        "10": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": "Qwen\\lenovo_qwen21.safetensors", "strength_model": 0.85}},
        "11": {"class_type": "EasyCache", "inputs": {"model": ["10", 0], "reuse_threshold": 0.2, "start_percent": 0.15, "end_percent": 0.95, "verbose": False}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen3vl_8b_w4a8.safetensors", "type": "qwen_image", "device": "cpu"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "qwen_image_2.1_vae_bf16.safetensors"}},
        "12": {"class_type": "LoadImage", "inputs": {"image": crop_name}},
        "14": {"class_type": "LoadImage", "inputs": {"image": char_ref_name}},
        "13": {"class_type": "VAEEncode", "inputs": {"pixels": ["12", 0], "vae": ["3", 0]}},
        "4": {"class_type": "TextEncodeQwenImage21", "inputs": {
            "clip": ["2", 0], "vae": ["3", 0], "prompt": prompt, "negative_prompt": neg,
            "resolution": ref_resolution, "images.image_1": ["12", 0], "images.image_2": ["14", 0],
        }},
        "7": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["11", 0], "seed": seed, "steps": steps, "cfg": cfg,
                "sampler_name": "euler", "scheduler": "beta",
                "positive": ["4", 0], "negative": ["4", 1], "latent_image": ["13", 0], "denoise": denoise,
            },
        },
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["7", 0], "vae": ["3", 0]}},
        "9": {"class_type": "SaveImage", "inputs": {"images": ["8", 0], "filename_prefix": prefix}},
    }


def wf_upscale_scale(input_name: str, model_name: str, target_w: int, target_h: int, prefix: str) -> dict:
    return {
        "1": {"class_type": "LoadImage", "inputs": {"image": input_name}},
        "2": {"class_type": "UpscaleModelLoader", "inputs": {"model_name": model_name}},
        "3": {"class_type": "ImageUpscaleWithModel", "inputs": {"upscale_model": ["2", 0], "image": ["1", 0]}},
        "4": {"class_type": "ImageScale", "inputs": {"image": ["3", 0], "upscale_method": "lanczos", "width": target_w, "height": target_h, "crop": "disabled"}},
        "5": {"class_type": "SaveImage", "inputs": {"images": ["4", 0], "filename_prefix": prefix}},
    }


def wf_qwen_i2i(input_name: str, prompt: str, neg: str, seed: int, prefix: str, denoise: float = 0.46) -> dict:
    return {
        "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "qwen_image_2.1\\qwen_image_2.1_Q4_K_M.gguf"}},
        "10": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": "Qwen\\lenovo_qwen21.safetensors", "strength_model": 0.85}},
        "11": {"class_type": "EasyCache", "inputs": {"model": ["10", 0], "reuse_threshold": 0.2, "start_percent": 0.15, "end_percent": 0.95, "verbose": False}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen3vl_8b_w4a8.safetensors", "type": "qwen_image", "device": "cpu"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "qwen_image_2.1_vae_bf16.safetensors"}},
        "12": {"class_type": "LoadImage", "inputs": {"image": input_name}},
        "13": {"class_type": "VAEEncode", "inputs": {"pixels": ["12", 0], "vae": ["3", 0]}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["2", 0]}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": neg, "clip": ["2", 0]}},
        "7": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["11", 0], "seed": seed, "steps": 12, "cfg": 4.5,
                "sampler_name": "euler", "scheduler": "beta",
                "positive": ["4", 0], "negative": ["5", 0], "latent_image": ["13", 0], "denoise": denoise,
            },
        },
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["7", 0], "vae": ["3", 0]}},
        "9": {"class_type": "SaveImage", "inputs": {"images": ["8", 0], "filename_prefix": prefix}},
    }


def wf_qwen_dual_ref_i2i(crop_name: str, char_ref_name: str, prompt: str, neg: str, seed: int, prefix: str, denoise: float = 0.68, steps: int = 14, cfg: float = 3.8, ref_resolution: int = 768) -> dict:
    """Qwen-Image-2.1 dual-image face rebuild: image_1=4K crop (pose/lighting), image_2=char_ref (identity)."""
    return {
        "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "qwen_image_2.1\\qwen_image_2.1_Q4_K_M.gguf"}},
        "10": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": "Qwen\\lenovo_qwen21.safetensors", "strength_model": 0.85}},
        "11": {"class_type": "EasyCache", "inputs": {"model": ["10", 0], "reuse_threshold": 0.2, "start_percent": 0.15, "end_percent": 0.95, "verbose": False}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen3vl_8b_w4a8.safetensors", "type": "qwen_image", "device": "cpu"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "qwen_image_2.1_vae_bf16.safetensors"}},
        "12": {"class_type": "LoadImage", "inputs": {"image": crop_name}},
        "14": {"class_type": "LoadImage", "inputs": {"image": char_ref_name}},
        "13": {"class_type": "VAEEncode", "inputs": {"pixels": ["12", 0], "vae": ["3", 0]}},
        "4": {"class_type": "TextEncodeQwenImage21", "inputs": {
            "clip": ["2", 0], "vae": ["3", 0], "prompt": prompt, "negative_prompt": neg,
            "resolution": ref_resolution, "images.image_1": ["12", 0], "images.image_2": ["14", 0],
        }},
        "7": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["11", 0], "seed": seed, "steps": steps, "cfg": cfg,
                "sampler_name": "euler", "scheduler": "beta",
                "positive": ["4", 0], "negative": ["4", 1], "latent_image": ["13", 0], "denoise": denoise,
            },
        },
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["7", 0], "vae": ["3", 0]}},
        "9": {"class_type": "SaveImage", "inputs": {"images": ["8", 0], "filename_prefix": prefix}},
    }


def wf_zimage_i2i(input_name: str, prompt: str, neg: str, seed: int, prefix: str, denoise: float = 0.28, tiled_vae: bool = False) -> dict:
    vae_decode = (
        {"class_type": "VAEDecodeTiled", "inputs": {"samples": ["7", 0], "vae": ["3", 0], "tile_size": 512, "overlap": 64, "temporal_size": 64, "temporal_overlap": 8}}
        if tiled_vae
        else {"class_type": "VAEDecode", "inputs": {"samples": ["7", 0], "vae": ["3", 0]}}
    )
    return {
        "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "z_image\\z-image-turbo-Q4_K_M.gguf"}},
        "2": {"class_type": "CLIPLoaderGGUF", "inputs": {"clip_name": "Qwen3-4B-Q4_K_M.gguf", "type": "lumina2"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "ae.safetensors"}},
        "10": {"class_type": "LoadImage", "inputs": {"image": input_name}},
        "11": {"class_type": "VAEEncode", "inputs": {"pixels": ["10", 0], "vae": ["3", 0]}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["2", 0]}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": neg, "clip": ["2", 0]}},
        "7": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["1", 0], "seed": seed, "steps": 8, "cfg": 1.0,
                "sampler_name": "euler", "scheduler": "simple",
                "positive": ["4", 0], "negative": ["5", 0], "latent_image": ["11", 0], "denoise": denoise,
            },
        },
        "8": vae_decode,
        "9": {"class_type": "SaveImage", "inputs": {"images": ["8", 0], "filename_prefix": prefix}},
    }


def _expand_square_box(cx: float, cy: float, side: float, img_w: int, img_h: int, min_crop: int) -> tuple[int, int, int, int]:
    s = int(round(max(min_crop, side)))
    s = min(s, img_w, img_h)
    x0 = int(round(cx - s / 2))
    y0 = int(round(cy - s / 2))
    x0 = max(0, min(x0, img_w - s))
    y0 = max(0, min(y0, img_h - s))
    return (x0, y0, x0 + s, y0 + s)


def detect_face_crop_box(img_path: Path, min_crop: int = 320, models_root: Path | None = None) -> tuple[tuple[int, int, int, int], str]:
    """Detect head/face via MediaPipe FaceDetector (1.5x expanded square), with fallback."""
    im = Image.open(img_path).convert("RGB")
    img_w, img_h = im.size

    tflite_path = (models_root / "annotators" / "mediapipe" / "blaze_face_short_range.tflite") if models_root else None
    mp_script = (
        "import json, sys, cv2, mediapipe as mp\n"
        "from mediapipe.tasks import python\n"
        "from mediapipe.tasks.python import vision\n"
        "opts = vision.FaceDetectorOptions(\n"
        "    base_options=python.BaseOptions(model_asset_path=sys.argv[2]),\n"
        "    min_detection_confidence=0.55\n"
        ")\n"
        "det = vision.FaceDetector.create_from_options(opts)\n"
        "rgb = cv2.cvtColor(cv2.imread(sys.argv[1]), cv2.COLOR_BGR2RGB)\n"
        "h, w, _ = rgb.shape\n"
        "cands = []\n"
        "res = det.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))\n"
        "for d in res.detections:\n"
        "    b = d.bounding_box\n"
        "    cands.append((int(b.origin_x), int(b.origin_y), int(b.width), int(b.height), float(d.categories[0].score)))\n"
        "if not cands:\n"
        "    for y0 in (0, h // 3, h // 2):\n"
        "        for x0 in (0, w // 3, w // 2):\n"
        "            crop = rgb[y0:min(h, y0 + h // 2), x0:min(w, x0 + w // 2)]\n"
        "            r2 = det.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=crop))\n"
        "            for d in r2.detections:\n"
        "                b = d.bounding_box\n"
        "                cands.append((int(x0 + b.origin_x), int(y0 + b.origin_y), int(b.width), int(b.height), float(d.categories[0].score)))\n"
        "print(json.dumps(cands))\n"
    )
    py_exe = str(COMFY_VENV_PY) if COMFY_VENV_PY.exists() else sys.executable
    if tflite_path and tflite_path.exists():
        try:
            res = subprocess.run([py_exe, "-c", mp_script, str(img_path), str(tflite_path)], capture_output=True, text=True, timeout=30, check=True)
            cands = json.loads(res.stdout.strip() or "[]")
            if cands:
                cands.sort(key=lambda c: c[4], reverse=True)
                fx, fy, fw, fh, score = cands[0]
                side = max(fw, fh) * 1.5
                box = _expand_square_box(fx + fw / 2, fy + fh / 2, side, img_w, img_h, min_crop)
                return box, f"AUTO-MP({score:.2f})"
        except Exception as exc:
            print(f"[warn] MediaPipe face detect failed ({exc}); using fallback", flush=True)

    cy = img_h * (0.55 if img_h > img_w else 0.35)
    cx = img_w * 0.50
    return _expand_square_box(cx, cy, min_crop, img_w, img_h, min_crop), "AUTO-FALLBACK"


def composite_crop_feathered(base_path: Path, patch_path: Path, box: tuple[int, int, int, int], out_path: Path) -> None:
    base = Image.open(base_path).convert("RGB")
    patch = Image.open(patch_path).convert("RGB")
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    patch_resized = patch.resize((w, h), Image.Resampling.LANCZOS)
    mask = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(mask)
    margin = max(32, min(w, h) // 6)
    draw.rectangle([margin, margin, w - margin, h - margin], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(radius=max(32, min(48, margin // 2))))
    out = base.copy()
    out.paste(patch_resized, (x0, y0), mask)
    out.save(out_path)


def run_tiled_2k(comfy_url: str, comfy_input: Path, comfy_output: Path, src_path: Path, out_path: Path, seed_base: int, tag_prefix: str, prompt: str = PURE_OPTICAL_PROMPT, denoise: float = 0.28) -> dict:
    """Run feathered 1024x1024 Z-Image Turbo tiled refinement on 2K (6 tiles) or 4K (12 tiles)."""
    import math
    src = Image.open(src_path).convert("RGB")
    w, h = src.size
    tile_size = 1024

    def _starts(dim: int, max_step: int = 940) -> list[int]:
        if dim <= tile_size:
            return [0]
        n = math.ceil((dim - tile_size) / max_step) + 1
        return [round(i * (dim - tile_size) / (n - 1)) for i in range(n)]

    x_starts = _starts(w)
    y_starts = _starts(h)

    acc = [[0.0, 0.0, 0.0] for _ in range(w * h)]
    w_acc = [0.0] * (w * h)
    edge = 96
    wt_1d = [1.0] * tile_size
    for i in range(edge):
        wt_1d[i] = (i + 1) / (edge + 1)
        wt_1d[tile_size - 1 - i] = wt_1d[i]

    tmp_dir = out_path.parent / "_tmp_tiles"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tile_times = []
    idx = 0
    total = len(x_starts) * len(y_starts)
    for y0 in y_starts:
        for x0 in x_starts:
            idx += 1
            t_in = tmp_dir / f"{tag_prefix}_{idx}.png"
            src.crop((x0, y0, x0 + tile_size, y0 + tile_size)).save(t_in)
            st = stage_to_input(comfy_input, t_in, f"{tag_prefix}_in_{idx}.png")
            files, dt = run_workflow(
                comfy_url, comfy_output,
                wf_zimage_i2i(st, prompt, DEFAULT_NEG, seed_base + idx, f"{tag_prefix}_t{idx}", denoise=denoise, tiled_vae=True),
                f"{tag_prefix}_tile_{idx}/{total}",
            )
            tile_times.append(round(dt, 2))
            px = Image.open(files[0]).convert("RGB").load()
            for ty in range(tile_size):
                gy = y0 + ty
                wy = 1.0 if (y0 == 0 and ty < edge) or (y0 + tile_size == h and ty >= tile_size - edge) else wt_1d[ty]
                row_off = gy * w
                for tx in range(tile_size):
                    gx = x0 + tx
                    wx = 1.0 if (x0 == 0 and tx < edge) or (x0 + tile_size == w and tx >= tile_size - edge) else wt_1d[tx]
                    wt = wx * wy
                    r, g, b = px[tx, ty]
                    pidx = row_off + gx
                    acc[pidx][0] += r * wt
                    acc[pidx][1] += g * wt
                    acc[pidx][2] += b * wt
                    w_acc[pidx] += wt

    out = Image.new("RGB", (w, h))
    opx = out.load()
    for gy in range(h):
        row_off = gy * w
        for gx in range(w):
            pidx = row_off + gx
            wt = w_acc[pidx] or 1.0
            opx[gx, gy] = (int(round(acc[pidx][0] / wt)), int(round(acc[pidx][1] / wt)), int(round(acc[pidx][2] / wt)))
    out.save(out_path)
    return {"tiles": total, "total_s": round(sum(tile_times), 2), "tile_times": tile_times}


def make_board(items: list[tuple[str, Path, tuple[int, int, int, int] | None]], cols: int, cell_w: int, cell_h: int, out_path: Path) -> None:
    if not items:
        return
    rows = (len(items) + cols - 1) // cols
    pad, hdr = 16, 34
    canvas = Image.new("RGB", (cols * cell_w + (cols + 1) * pad, rows * (cell_h + hdr) + (rows + 1) * pad), (18, 20, 24))
    draw = ImageDraw.Draw(canvas)
    for i, (label, path, box) in enumerate(items):
        r, c = divmod(i, cols)
        x = pad + c * (cell_w + pad)
        y = pad + r * (cell_h + hdr + pad)
        draw.text((x + 4, y + 6), label, fill=(235, 240, 248))
        im = Image.open(path).convert("RGB")
        ow, oh = im.size
        im_r = im.resize((cell_w, cell_h), Image.Resampling.LANCZOS)
        if box is not None:
            bd = ImageDraw.Draw(im_r)
            sx, sy = cell_w / ow, cell_h / oh
            rx0, ry0, rx1, ry1 = int(box[0] * sx), int(box[1] * sy), int(box[2] * sx), int(box[3] * sy)
            bd.rectangle([rx0, ry0, rx1, ry1], outline=(0, 255, 160), width=3)
        canvas.paste(im_r, (x, y + hdr))
    canvas.save(out_path)


def parse_crop_box(raw: str | None) -> tuple[int, int, int, int] | None:
    if not raw:
        return None
    parts = [int(p.strip()) for p in raw.split(",")]
    if len(parts) != 4:
        raise ValueError("--crop-box must be x0,y0,x1,y1")
    return (parts[0], parts[1], parts[2], parts[3])


def main() -> None:
    ap = argparse.ArgumentParser(description="2K/4K Landscape & Portrait Wallpaper Pipeline")
    ap.add_argument("--jobs", required=True, help="Path to JSON file containing list of job dicts")
    ap.add_argument("--orientation", choices=["landscape", "portrait"], default="landscape")
    ap.add_argument("--phase", choices=["draft", "refine", "all"], default="draft", help="Default 'draft' enforces 1.0MP review before refine")
    ap.add_argument("--run-dir", default="", help="Output experiment directory")
    ap.add_argument("--crop-box", default="", help="Optional manual override x0,y0,x1,y1 (2K coords for normal, 4K coords for tiny)")
    ap.add_argument("--face-scale", choices=["normal", "tiny"], default="normal", help="Use 'tiny' for <5%% extreme-wide faces (4K-first tight crop + d0.52 rescue)")
    ap.add_argument("--min-crop", type=int, default=320, help="Minimum square crop size for auto face detect")
    args = ap.parse_args()

    output_root, comfy_url, models_root = load_local_paths()
    reg = load_pipeline_defaults()
    reg_models = reg.get("models", {})
    z_def = reg_models.get("z_image_turbo", {}).get("defaults", {})
    q_def = reg_models.get("qwen_image_2_1", {}).get("defaults", {})
    f_def = reg_models.get("flux_3_klein", {}).get("defaults", {})
    wp_def = reg.get("wallpaper_pipeline", {})
    up_2k = wp_def.get("upscaler_2k", "RealESRGAN_x4plus.safetensors")
    up_4k = wp_def.get("upscaler_4k", "4x-UltraSharp.pth")
    comfy_input = output_root / "comfyui" / "input"
    comfy_output = output_root / "comfyui" / "output"

    run_dir = Path(args.run_dir) if args.run_dir else (output_root / "experiments" / f"{time.strftime('%Y%m%d')}-wallpaper-{args.orientation}")
    for sub in ["stage1_1mp", "stage2_2k", "stage2b_facedetail", "stage3_4k", "boards"]:
        (run_dir / sub).mkdir(parents=True, exist_ok=True)

    jobs: list[dict[str, Any]] = json.loads(Path(args.jobs).read_text(encoding="utf-8"))
    dims = ORIENTATIONS[args.orientation]
    manual_cli_box = parse_crop_box(args.crop_box)
    metrics: dict[str, Any] = {"orientation": args.orientation, "phase": args.phase, "started_at": time.strftime("%Y-%m-%d %H:%M:%S"), "jobs": {}}

    # -------------------- PHASE 1: DRAFT (1.0MP) --------------------
    if args.phase in ("draft", "all"):
        w1, h1 = dims["1m"]
        draft_board_items = []
        for tier_code in ("A", "B", "C"):
            tier_jobs = [j for j in jobs if j["tier"].upper() == tier_code]
            if not tier_jobs:
                continue
            free_vram(comfy_url)
            for j in tier_jobs:
                jid = j["id"]
                neg = j.get("neg", DEFAULT_NEG)
                seed = int(j.get("seed", 20261207))
                if tier_code == "A":
                    wf = wf_zimage_t2i(
                        j["prompt"], neg, seed, w1, h1, f"wp_{jid}",
                        steps=int(j.get("steps", z_def.get("steps", 8))),
                        cfg=float(j.get("cfg", z_def.get("cfg", 1.0))),
                        sampler=j.get("sampler", z_def.get("sampler", "euler")),
                        scheduler=j.get("scheduler", z_def.get("scheduler", "simple")),
                    )
                elif tier_code == "B":
                    ref_in = None
                    if j.get("ref_image"):
                        ref_in = stage_to_input(comfy_input, Path(j["ref_image"]), f"wp_ref_{jid}.png")
                    wf = wf_qwen_t2i(
                        j["prompt"], neg, seed, w1, h1, f"wp_{jid}",
                        cfg=float(j.get("cfg", q_def.get("cfg", 3.5))),
                        steps=int(j.get("steps", q_def.get("steps", 20))),
                        sampler=j.get("sampler", q_def.get("sampler", "euler")),
                        scheduler=j.get("scheduler", q_def.get("scheduler", "beta")),
                        lora_name=j.get("lora_name", q_def.get("lora_name", "Qwen\\lenovo_qwen21.safetensors")),
                        lora_strength=float(j.get("lora_strength", q_def.get("lora_strength", 0.85))),
                        ref_input_name=ref_in,
                        ref_resolution=int(j.get("ref_resolution", 768)),
                    )
                else:
                    wf = wf_flux3_t2i(
                        j["prompt"], neg, seed, w1, h1, f"wp_{jid}",
                        steps=int(j.get("steps", f_def.get("steps", 16))),
                        cfg=float(j.get("cfg", f_def.get("cfg", 1.0))),
                        sampler=j.get("sampler", f_def.get("sampler", "euler")),
                        scheduler=j.get("scheduler", f_def.get("scheduler", "simple")),
                    )
                files, dt = run_workflow(comfy_url, comfy_output, wf, f"DRAFT_{tier_code}_{jid}")
                dst = run_dir / "stage1_1mp" / f"{jid}.png"
                shutil.copy2(files[0], dst)
                metrics["jobs"].setdefault(jid, {})["draft"] = {"tier": tier_code, "elapsed_s": round(dt, 2), "path": str(dst)}
                draft_board_items.append((f"[{tier_code}] {jid} ({dt:.0f}s)", dst, None))
        cw, ch = (680, 384) if args.orientation == "landscape" else (432, 756)
        make_board(draft_board_items, cols=min(2, max(1, len(draft_board_items))), cell_w=cw, cell_h=ch, out_path=run_dir / "boards" / "board_stage1_drafts.png")

    # -------------------- PHASE 2: REFINE (True-2K 6-tile -> 4K-S1 -> Face Detail) --------------------
    if args.phase in ("refine", "all"):
        w2, h2 = dims["2k"]
        w4, h4 = dims["4k"]
        cw, ch = (680, 384) if args.orientation == "landscape" else (432, 756)

        # 2a. RealESRGAN 2K for ALL jobs (never skip 2K + 6-tile texture synthesis)
        free_vram(comfy_url)
        latest_2k: dict[str, Path] = {}
        for j in jobs:
            jid = j["id"]
            src1m = run_dir / "stage1_1mp" / f"{jid}.png"
            if not src1m.exists():
                raise FileNotFoundError(f"Missing 1.0MP draft for '{jid}': {src1m}")
            st = stage_to_input(comfy_input, src1m, f"wp_s1_{jid}.png")
            u2k, t2k = run_workflow(comfy_url, comfy_output, wf_upscale_scale(st, up_2k, w2, h2, f"wp_2k_{jid}"), f"2K_{jid}")
            p2k = run_dir / "stage2_2k" / f"{jid}_2k.png"
            shutil.copy2(u2k[0], p2k)
            latest_2k[jid] = p2k
            metrics["jobs"].setdefault(jid, {})["upscale_2k"] = {"elapsed_s": round(t2k, 2), "path": str(p2k)}

        # 2b. Mandatory 6-tile 1024x1024 Z-Image texture pass (opt-out only via tile_2k=false)
        tiled_jobs = [j for j in jobs if j.get("tile_2k", True)]
        if tiled_jobs:
            free_vram(comfy_url)
            for j in tiled_jobs:
                jid = j["id"]
                out_t = run_dir / "stage2_2k" / f"{jid}_2k_6tile.png"
                t_res = run_tiled_2k(
                    comfy_url, comfy_input, comfy_output, latest_2k[jid], out_t,
                    int(j.get("seed", 20261207)) + 100, f"wp_t2k_{jid}",
                    prompt=j.get("tile_prompt", PURE_OPTICAL_PROMPT),
                    denoise=float(j.get("tile_2k_denoise", 0.28)),
                )
                shutil.copy2(out_t, run_dir / "stage2_2k" / f"{jid}_2k.png")
                latest_2k[jid] = out_t
                metrics["jobs"][jid]["tile_2k"] = {**t_res, "path": str(out_t)}

        # Split face detail stage:
        #   - 'normal' runs on True-2K before 4K-S1
        #   - 'tiny' (or qdual/fd-z-tiny/fd-q-4k) runs on textured 4K-S1 after 6-tile
        tiny_jobs = [
            j for j in jobs
            if j.get("face_scale", args.face_scale) == "tiny"
            or j.get("face_detail", "").lower() in ("qdual", "fd-z-tiny", "fd-q-4k")
        ]
        norm_jobs = [j for j in jobs if j not in tiny_jobs]

        crop_verify_items = []
        fdq_2k_queue = []
        fdz_2k_queue = []
        fd_crop_board_items = []

        for j in norm_jobs:
            jid = j["id"]
            p2k = latest_2k[jid]
            fd_mode = j.get("face_detail", "fd-q" if j.get("tier", "B").upper() == "B" else "none").lower()
            if fd_mode in ("fd-q", "fd-z", "auto"):
                if fd_mode == "auto":
                    fd_mode = "fd-q" if j.get("tier", "B").upper() == "B" else "fd-z"
                if manual_cli_box:
                    box, src_tag = manual_cli_box, "MANUAL-CLI"
                elif j.get("crop_box"):
                    cb = j["crop_box"]
                    box, src_tag = (int(cb[0]), int(cb[1]), int(cb[2]), int(cb[3])), "MANUAL-JOB"
                else:
                    box, src_tag = detect_face_crop_box(p2k, min_crop=args.min_crop, models_root=models_root)
                print(f"[{jid}] 2K face crop box={box} ({src_tag})", flush=True)
                metrics["jobs"][jid]["face_crop"] = {"box": list(box), "source": src_tag, "mode": fd_mode}
                crop_verify_items.append((f"{jid}: {src_tag} {box}", p2k, box))
                if fd_mode == "fd-q":
                    fdq_2k_queue.append((j, p2k, box))
                else:
                    fdz_2k_queue.append((j, p2k, box))

        if crop_verify_items:
            make_board(crop_verify_items, cols=min(2, max(1, len(crop_verify_items))), cell_w=cw, cell_h=ch, out_path=run_dir / "boards" / "board_stage2_crop_verify.png")

        if fdz_2k_queue:
            free_vram(comfy_url)
            for j, p2k, box in fdz_2k_queue:
                jid = j["id"]
                crop_p = run_dir / "stage2b_facedetail" / f"{jid}_crop_768.png"
                Image.open(p2k).convert("RGB").crop(box).resize((768, 768), Image.Resampling.LANCZOS).save(crop_p)
                st_c = stage_to_input(comfy_input, crop_p, f"wp_fdz_{jid}.png")
                f_prompt = j.get("face_prompt", "young Chinese woman face, warm natural rim light, delicate eyelashes, subtle film grain")
                fz_files, fz_t = run_workflow(comfy_url, comfy_output, wf_zimage_i2i(st_c, f_prompt, DEFAULT_NEG, int(j.get("seed", 20261207)) + 30, f"wp_fdz_{jid}", denoise=0.28), f"FD-Z_{jid}")
                out_fd = run_dir / "stage2b_facedetail" / f"{jid}_2k_fd_zimage.png"
                composite_crop_feathered(p2k, fz_files[0], box, out_fd)
                latest_2k[jid] = out_fd
                metrics["jobs"][jid]["fd_z"] = {"elapsed_s": round(fz_t, 2), "path": str(out_fd)}
                fd_crop_board_items.append((f"{jid} 2K Before", p2k, box))
                fd_crop_board_items.append((f"{jid} FD-Z ({fz_t:.0f}s)", out_fd, box))

        if fdq_2k_queue:
            free_vram(comfy_url)
            for j, p2k, box in fdq_2k_queue:
                jid = j["id"]
                crop_p = run_dir / "stage2b_facedetail" / f"{jid}_crop_768.png"
                Image.open(p2k).convert("RGB").crop(box).resize((768, 768), Image.Resampling.LANCZOS).save(crop_p)
                st_c = stage_to_input(comfy_input, crop_p, f"wp_fdq_{jid}.png")
                f_prompt = j.get("face_prompt", DEFAULT_FDQ_MACRO_PROMPT)
                fq_files, fq_t = run_workflow(comfy_url, comfy_output, wf_qwen_i2i(st_c, f_prompt, DEFAULT_NEG, int(j.get("seed", 20261207)) + 20, f"wp_fdq_{jid}", denoise=float(j.get("face_denoise", 0.46))), f"FD-Q_{jid}")
                out_fd = run_dir / "stage2b_facedetail" / f"{jid}_2k_fd_qwen.png"
                composite_crop_feathered(p2k, fq_files[0], box, out_fd)
                latest_2k[jid] = out_fd
                metrics["jobs"][jid]["fd_q"] = {"elapsed_s": round(fq_t, 2), "path": str(out_fd)}
                fd_crop_board_items.append((f"{jid} 2K Before", p2k, box))
                fd_crop_board_items.append((f"{jid} FD-Q 768 d0.46 ({fq_t:.0f}s)", out_fd, box))

        # 3. Sealed 4K-S1 Export + optional 4K 12-tile Z-Image polish (default True)
        free_vram(comfy_url)
        raw_4k: dict[str, Path] = {}
        for j in jobs:
            jid = j["id"]
            st_2k = stage_to_input(comfy_input, latest_2k[jid], f"wp_4k_in_{jid}.png")
            f4k, t4k = run_workflow(comfy_url, comfy_output, wf_upscale_scale(st_2k, up_4k, w4, h4, f"wp_4k_{jid}"), f"4K-S1_{jid}")
            png_raw = run_dir / "stage3_4k" / f"{jid}_4k_raw.png"
            png_out = run_dir / "stage3_4k" / f"{jid}_4k.png"
            webp_out = run_dir / "stage3_4k" / f"{jid}_4k.webp"
            shutil.copy2(f4k[0], png_raw)
            shutil.copy2(f4k[0], png_out)
            Image.open(png_out).convert("RGB").save(webp_out, "WEBP", quality=95)
            raw_4k[jid] = png_raw
            metrics["jobs"][jid]["export_4k"] = {
                "elapsed_s": round(t4k, 2),
                "png_bytes": png_out.stat().st_size,
                "webp_bytes": webp_out.stat().st_size,
                "png_path": str(png_out),
                "webp_path": str(webp_out),
            }

        tiled_4k_jobs = [j for j in jobs if j.get("tile_4k", True)]
        if tiled_4k_jobs:
            free_vram(comfy_url)
            for j in tiled_4k_jobs:
                jid = j["id"]
                t4_out = run_dir / "stage3_4k" / f"{jid}_4k_12tile.png"
                t4_res = run_tiled_2k(
                    comfy_url, comfy_input, comfy_output, raw_4k[jid], t4_out,
                    int(j.get("seed", 20261207)) + 200, f"wp_t4k_{jid}",
                    prompt=j.get("tile_prompt", PURE_OPTICAL_PROMPT),
                    denoise=float(j.get("tile_4k_denoise", 0.18)),
                )
                png_out = run_dir / "stage3_4k" / f"{jid}_4k.png"
                webp_out = run_dir / "stage3_4k" / f"{jid}_4k.webp"
                shutil.copy2(t4_out, raw_4k[jid])
                shutil.copy2(t4_out, png_out)
                Image.open(png_out).convert("RGB").save(webp_out, "WEBP", quality=95)
                metrics["jobs"][jid]["tile_4k"] = t4_res
                metrics["jobs"][jid]["export_4k"].update({
                    "png_bytes": png_out.stat().st_size,
                    "webp_bytes": webp_out.stat().st_size,
                })

        # 3b. Tiny-face 4K tight-crop rescue (prefers Qwen Dual-Ref when ref_image is provided)
        if tiny_jobs:
            tiny_verify_items = []
            qdual_queue = []
            fdq4k_queue = []
            fdz4k_queue = []
            for j in tiny_jobs:
                jid = j["id"]
                p4 = raw_4k[jid]
                if manual_cli_box:
                    box, src_tag = manual_cli_box, "MANUAL-CLI-4K"
                elif j.get("crop_box"):
                    cb = j["crop_box"]
                    box, src_tag = (int(cb[0]), int(cb[1]), int(cb[2]), int(cb[3])), "MANUAL-JOB-4K"
                else:
                    box, src_tag = detect_face_crop_box(p4, min_crop=280, models_root=models_root)
                tiny_verify_items.append((f"{jid} (4K tiny): {src_tag} {box}", p4, box))
                mode = j.get("face_detail", "qdual" if j.get("ref_image") else "fd-z-tiny").lower()
                if mode == "qdual" and j.get("ref_image"):
                    qdual_queue.append((j, p4, box))
                elif mode in ("fd-q-4k", "qdual"):
                    fdq4k_queue.append((j, p4, box))
                else:
                    fdz4k_queue.append((j, p4, box))
            make_board(tiny_verify_items, cols=min(2, max(1, len(tiny_verify_items))), cell_w=cw, cell_h=ch, out_path=run_dir / "boards" / "board_stage2_tiny4k_crop_verify.png")

            def _save_tiny_outputs(jid: str, p4: Path, patch_file: Path, box: tuple[int, int, int, int], elapsed: float, tag: str) -> None:
                crop_before = run_dir / "stage2b_facedetail" / f"{jid}_4k_crop_768.png"
                crop_after = run_dir / "stage2b_facedetail" / f"{jid}_4k_after_768.png"
                out_4k = run_dir / "stage3_4k" / f"{jid}_4k.png"
                out_2k = run_dir / "stage2_2k" / f"{jid}_2k.png"
                webp_out = run_dir / "stage3_4k" / f"{jid}_4k.webp"
                composite_crop_feathered(p4, patch_file, box, out_4k)
                Image.open(out_4k).convert("RGB").resize((w2, h2), Image.Resampling.LANCZOS).save(out_2k)
                Image.open(out_4k).convert("RGB").save(webp_out, "WEBP", quality=95)
                Image.open(out_4k).convert("RGB").crop(box).resize((768, 768), Image.Resampling.LANCZOS).save(crop_after)
                metrics["jobs"][jid]["export_4k"] = {
                    "face_mode": tag, "elapsed_s": round(elapsed, 2),
                    "png_bytes": out_4k.stat().st_size, "webp_bytes": webp_out.stat().st_size,
                    "png_path": str(out_4k), "webp_path": str(webp_out), "master_2k_path": str(out_2k),
                }
                fd_crop_board_items.append((f"{jid} BEFORE (4K-Tiled)", crop_before, None))
                fd_crop_board_items.append((f"{jid} AFTER ({tag}, {elapsed:.0f}s)", crop_after, None))

            if fdz4k_queue:
                free_vram(comfy_url)
                for j, p4, box in fdz4k_queue:
                    jid = j["id"]
                    crop_p = run_dir / "stage2b_facedetail" / f"{jid}_4k_crop_768.png"
                    Image.open(p4).convert("RGB").crop(box).resize((768, 768), Image.Resampling.LANCZOS).save(crop_p)
                    st_c = stage_to_input(comfy_input, crop_p, f"wp_tz_{jid}.png")
                    f_prompt = j.get("face_prompt", DEFAULT_FDQ_MACRO_PROMPT)
                    fz_files, fz_t = run_workflow(comfy_url, comfy_output, wf_zimage_i2i(st_c, f_prompt, DEFAULT_NEG, int(j.get("seed", 20261207)) + 31, f"wp_tz_{jid}", denoise=float(j.get("face_denoise", 0.52))), f"TinyFD-Z_{jid}")
                    _save_tiny_outputs(jid, p4, fz_files[0], box, fz_t, "FD-Z")

            if qdual_queue or fdq4k_queue:
                free_vram(comfy_url)
                for j, p4, box in qdual_queue:
                    jid = j["id"]
                    crop_p = run_dir / "stage2b_facedetail" / f"{jid}_4k_crop_768.png"
                    Image.open(p4).convert("RGB").crop(box).resize((768, 768), Image.Resampling.LANCZOS).save(crop_p)
                    st_c = stage_to_input(comfy_input, crop_p, f"wp_qd_c_{jid}.png")
                    st_r = stage_to_input(comfy_input, Path(j["ref_image"]), f"wp_qd_r_{jid}.png")
                    f_prompt = j.get("face_prompt", DEFAULT_FDQ_MACRO_PROMPT)
                    fq_files, fq_t = run_workflow(
                        comfy_url, comfy_output,
                        wf_qwen_dual_ref_i2i(st_c, st_r, f_prompt, DEFAULT_NEG, int(j.get("seed", 20261207)) + 41, f"wp_qd_{jid}", denoise=float(j.get("face_denoise", 0.68))),
                        f"TinyQDual_{jid}",
                    )
                    _save_tiny_outputs(jid, p4, fq_files[0], box, fq_t, "QDual")
                for j, p4, box in fdq4k_queue:
                    jid = j["id"]
                    crop_p = run_dir / "stage2b_facedetail" / f"{jid}_4k_crop_768.png"
                    Image.open(p4).convert("RGB").crop(box).resize((768, 768), Image.Resampling.LANCZOS).save(crop_p)
                    st_c = stage_to_input(comfy_input, crop_p, f"wp_fq4_{jid}.png")
                    f_prompt = j.get("face_prompt", DEFAULT_FDQ_MACRO_PROMPT)
                    fq_files, fq_t = run_workflow(comfy_url, comfy_output, wf_qwen_i2i(st_c, f_prompt, DEFAULT_NEG, int(j.get("seed", 20261207)) + 42, f"wp_fq4_{jid}", denoise=float(j.get("face_denoise", 0.58))), f"TinyFD-Q_{jid}")
                    _save_tiny_outputs(jid, p4, fq_files[0], box, fq_t, "FD-Q-4K")

        if fd_crop_board_items:
            rows = (len(fd_crop_board_items) + 1) // 2
            pad, hdr, sz = 16, 34, 512
            cb = Image.new("RGB", (2 * sz + 3 * pad, rows * (sz + hdr) + (rows + 1) * pad), (18, 20, 24))
            cd = ImageDraw.Draw(cb)
            for idx_i, (lbl, p, bx) in enumerate(fd_crop_board_items):
                r, c = divmod(idx_i, 2)
                x, y = pad + c * (sz + pad), pad + r * (sz + hdr + pad)
                cd.text((x + 4, y + 6), lbl, fill=(235, 240, 248))
                im_c = Image.open(p).convert("RGB")
                if bx is not None:
                    im_c = im_c.crop(bx)
                cb.paste(im_c.resize((sz, sz), Image.Resampling.LANCZOS), (x, y + hdr))
            cb.save(run_dir / "boards" / "board_facedetail_crops.png")

        s3_items = [(f"{j['id']} 4K", run_dir / "stage3_4k" / f"{j['id']}_4k.png", None) for j in jobs]
        make_board(s3_items, cols=min(2, max(1, len(s3_items))), cell_w=cw, cell_h=ch, out_path=run_dir / "boards" / "board_stage3_4k_summary.png")

    metrics["finished_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    (run_dir / "metrics.json").write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[PIPELINE DONE] metrics={run_dir / 'metrics.json'}", flush=True)


if __name__ == "__main__":
    main()
