#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_vivid_color_models.py
==========================
用 3 种提示词对比两个模型的色彩明艳度：
  - Z-Image-Turbo (基准, 现有管线)
  - Qwen-Image-2.1 (7B, CFG 5.0, 30步, euler + beta)

默认仅测 Z-Image-Turbo（3 种提示词 × 3 个种子）。
结果写到 studio_data/experiments/vivid_color_test/

用法（下载完成后，确认 ComfyUI 在线再执行）：
  python scripts/test_vivid_color_models.py
  python scripts/test_vivid_color_models.py --dry-run   # 只列计划
  python scripts/test_vivid_color_models.py --model M3_qwen_image_2.1 --dry-run
"""

from __future__ import annotations
import argparse
import importlib.util
import json
import sys
import time
from pathlib import Path
from uuid import uuid4

from drama_studio.paths import output_root

HERE = Path(__file__).resolve().parent
REPO = HERE.parent

# ─── 加载 produce.py ──────────────────────────────────────────────────────────
def load_produce():
    spec = importlib.util.spec_from_file_location("produce", REPO / "src" / "produce.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

# ─── 提示词（3种风格，聚焦高饱和色彩表现）────────────────────────────────────
PROMPTS = {
    "P1_wuxia_vivid": {
        "positive": (
            "A dramatic studio wuxia portrait photograph of an exquisitely beautiful young East Asian woman "
            "in her early twenties, oval face with a delicate defined jawline, high nose bridge, "
            "clear expressive almond-shaped eyes, plump coral-vermilion lips, luminous porcelain skin, "
            "high top-bun hairstyle with long white silk hair ribbons flying in strong wind, "
            "set against a pure pitch-black background. "
            "Intense warm golden overhead-back rim spotlight sculpting glowing hair edges, "
            "crisp directional key light on face, deep obsidian shadows, "
            "vibrant saturated color palette, rich chromatic contrast, glowing warm amber highlights, "
            "Contemporary high-end editorial photography, Hasselblad 85mm f/1.4. "
            "Clean frame without graphic overlays."
        ),
        "negative": "dull colors, washed out, muted, desaturated, low contrast, flat lighting, grey, plastic skin",
    },
    "P2_modern_editorial": {
        "positive": (
            "A contemporary 2026 lifestyle editorial photograph of an exquisitely beautiful young East Asian "
            "woman in her early twenties, radiant glowing skin, editorial luminous makeup, "
            "glossy wind-tousled dark hair, wearing minimalist gold hoop earrings, "
            "striding confidently across a sunlit 2026 modern glass-and-steel CBD plaza. "
            "Bright radiant afternoon sunshine, vibrant saturated modern colors, "
            "rich warm golden skin tones, high chromatic brilliance, crisp natural highlight glow. "
            "Shot on Hasselblad X2D 100C 85mm f/1.4. Clean frame without graphic overlays."
        ),
        "negative": "dull colors, washed out, muted, desaturated, low contrast, flat lighting, overcast",
    },
    "P3_cinematic_neon": {
        "positive": (
            "A cinematic portrait photograph of an exquisitely beautiful young East Asian woman "
            "in her early twenties, shot on Kodak Ektachrome E100 reversal film, anamorphic lens, "
            "rich saturated cinematic color grading, deep teal shadows and vivid magenta-amber highlights, "
            "glowing neon rim light, authentic film grain, luminous porcelain skin, "
            "standing beside a rain-wet street at night with colorful neon reflections. "
            "Tight medium close-up chest-up framing, shallow depth of field. "
            "Clean frame without text or watermarks."
        ),
        "negative": "desaturated, pastel, washed out, flat digital look, overexposed white, low contrast",
    },
}

SEEDS = [42, 137, 512]

# ─── 模型配置 ─────────────────────────────────────────────────────────────────
MODEL_CONFIGS = {
    "M1_turbo_baseline": {
        "workflow": REPO / "workflows" / "z_image_turbo_api.json",
        "steps": 8,
        "cfg": 1.0,
        "sampler_name": "euler",
        "scheduler": "simple",
        "use_negative": False,   # CFG 1.0 时 negative 无效
        "width": 832,
        "height": 1472,
        "desc": "Z-Image-Turbo (现有基准, 8步 CFG1.0)",
    },
    "M3_qwen_image_2.1": {
        "workflow": REPO / "workflows" / "archive" / "qwen_image_2.1_api.json",
        "steps": 30,
        "cfg": 5.0,
        "sampler_name": "euler",
        "scheduler": "beta",
        "use_negative": True,
        "width": 832,
        "height": 1472,
        "desc": "Qwen-Image-2.1 (30步 CFG5.0 euler+beta)",
    },
}

OUT_ROOT = output_root() / "experiments" / "vivid_color_test"


def _json_escape(s: str) -> str:
    return json.dumps(s)[1:-1]


def run_test(produce, model_key: str, cfg: dict, prompt_id: str, prompt: dict, seed: int, dry_run: bool) -> dict:
    model_name = cfg["desc"]
    prefix = f"vivid_{prompt_id}_s{seed}"
    out_dir = OUT_ROOT / model_key
    png_path = out_dir / (prefix + ".png")

    if not dry_run and png_path.is_file():
        print(f"  [跳过] {png_path.name} 已存在")
        return {"status": "skip", "path": str(png_path)}

    positive = prompt["positive"]
    negative = prompt["negative"] if cfg["use_negative"] else ""

    wf_template = cfg["workflow"]
    if not wf_template.is_file():
        raise FileNotFoundError(wf_template)

    raw = wf_template.read_text(encoding="utf-8")
    for k, v in {
        "{{positive_prompt}}": positive,
        "{{negative_prompt}}": negative,
        "{{width}}": str(cfg["width"]),
        "{{height}}": str(cfg["height"]),
        "{{seed}}": str(seed),
        "{{steps}}": str(cfg["steps"]),
        "{{cfg}}": str(cfg["cfg"]),
        "{{sampler_name}}": cfg["sampler_name"],
        "{{scheduler}}": cfg["scheduler"],
        "{{filename_prefix}}": f"vivid/{model_key}/{uuid4().hex}/{prefix}",
    }.items():
        raw = raw.replace(k, _json_escape(v) if k in ("{{positive_prompt}}", "{{negative_prompt}}") else v)

    wf = json.loads(raw)
    if dry_run:
        print(f"  [预览] {model_name} | {prompt_id} | seed={seed} -> {png_path}")
        return {"status": "dry_run"}

    print(f"  [生成] {model_name} | {prompt_id} | seed={seed}")
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    try:
        prompt_id_comfy = produce.submit_workflow(wf)
        print(f"  submitted prompt_id={prompt_id_comfy}")
        result = produce.wait_for_completion(prompt_id_comfy, timeout=3600)
        imgs = produce.retrieve_output_images(result)
        if not imgs:
            raise RuntimeError("ComfyUI 未返回图像")
        # copy first image to our named path
        import shutil
        shutil.copy2(imgs[0], png_path)
        elapsed = time.time() - t0
        print(f"  [完成] {png_path.name} ({elapsed:.0f}s)")
        return {"status": "ok", "path": str(png_path), "elapsed_s": round(elapsed, 1)}
    except Exception as exc:
        print(f"  [失败] {exc}")
        return {"status": "error", "error": str(exc)}


def main():
    ap = argparse.ArgumentParser(description="生图模型色彩明艳度对比测试")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--model", choices=list(MODEL_CONFIGS), help="只测一个模型")
    ap.add_argument("--prompt", choices=list(PROMPTS), help="只测一种提示词")
    args = ap.parse_args()

    produce = None if args.dry_run else load_produce()

    if not args.dry_run:
        if not produce.check_comfy_live():
            print("[错误] ComfyUI (8188) 未在线，请先启动 ComfyUI 再运行本脚本")
            sys.exit(1)
        print(f"[OK] ComfyUI 在线")

        OUT_ROOT.mkdir(parents=True, exist_ok=True)

    model_key = args.model or "M1_turbo_baseline"
    model_config = MODEL_CONFIGS[model_key]
    prompts = {args.prompt: PROMPTS[args.prompt]} if args.prompt else PROMPTS

    total = len(prompts) * len(SEEDS)
    print(f"\n计划: 1 模型 × {len(prompts)} 提示词 × {len(SEEDS)} 种子 = {total} 张图")
    print(f"输出目录: {OUT_ROOT}\n")

    log = []
    print(f"\n{'='*60}")
    print(f"模型: {model_config['desc']}")
    print(f"{'='*60}")
    for prompt_key, prompt in prompts.items():
        for seed in SEEDS:
            result = run_test(produce, model_key, model_config, prompt_key, prompt, seed, args.dry_run)
            log.append({"model": model_key, "prompt": prompt_key, "seed": seed, **result})

    log_path = OUT_ROOT / "test_log.json"
    if not args.dry_run:
        log_path.write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n[完成] 测试日志: {log_path}")
        ok = sum(1 for r in log if r.get("status") == "ok")
        skip = sum(1 for r in log if r.get("status") == "skip")
        err = sum(1 for r in log if r.get("status") == "error")
        print(f"结果: 成功 {ok} / 跳过 {skip} / 失败 {err}")
        if err:
            raise SystemExit(1)
    else:
        print("\n[预览完成] --dry-run 模式，未提交任何任务")


if __name__ == "__main__":
    main()
