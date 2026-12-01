#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_wan21_still.py
===================
验证本机 Wan 2.1 14B I2V Q4_K_M + Lightx2v (6步 CFG1.0) 用于静态单图精修/重光影的能力。
输入 Z-Image-Turbo 基准图，设 frames=5（4k+1 对齐 Wan 时序），取第 3 帧作为静态精修结果，
输出到 studio_data/experiments/vivid_color_test/M4_wan21_i2v_refine/。
"""

from __future__ import annotations
import argparse
import importlib.util
import json
import shutil
import time
from pathlib import Path
from uuid import uuid4

from drama_studio.paths import output_root

HERE = Path(__file__).resolve().parent
REPO = HERE.parent


def load_produce():
    spec = importlib.util.spec_from_file_location("produce", REPO / "src" / "produce.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    produce = load_produce()
    if not produce.check_comfy_live():
        raise SystemExit("[错误] ComfyUI (8188) 未在线")

    experiment = output_root() / "experiments" / "vivid_color_test"
    src_img = experiment / "M1_turbo_baseline" / "vivid_P1_wuxia_vivid_s42.png"
    if not src_img.is_file():
        raise SystemExit(f"[错误] 基准图不存在: {src_img}")

    job_id = uuid4().hex
    input_name = f"wan/{job_id}/anchor.png"
    comfy_input = produce.COMFY_INPUT / input_name
    comfy_input.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_img, comfy_input)

    wf_path = REPO / "workflows" / "wan22_14b_i2v_api.json"
    raw = wf_path.read_text(encoding="utf-8")

    positive = (
        "Dramatic wuxia portrait, intense warm golden overhead-back rim spotlight sculpting glowing hair edges, "
        "crisp directional key light on face, deep obsidian shadows, vibrant saturated color palette, "
        "rich chromatic contrast, flowing white silk hair ribbons in wind, photorealistic cinema still, 8k."
    )
    negative = "dull colors, washed out, muted, desaturated, low contrast, blurry, artifacts, distorted face"

    replacements = {
        "{{positive_prompt}}": json.dumps(positive)[1:-1],
        "{{negative_prompt}}": json.dumps(negative)[1:-1],
        "{{input_image}}": input_name,
        "{{width}}": "480",
        "{{height}}": "832",
        "{{frames}}": "5",
        "{{seed}}": "42",
        "{{steps}}": "6",
        "{{cfg}}": "1.0",
        "{{shift}}": "5.0",
        "{{filename_prefix}}": f"wan/{job_id}/wan21_still_test",
    }
    for k, v in replacements.items():
        raw = raw.replace(k, v)

    wf = json.loads(raw)
    t0 = time.time()
    pid = produce.submit_workflow(wf)
    print(f"submitted prompt_id={pid}")
    res = produce.wait_for_completion(pid, timeout=1800)
    imgs = produce.retrieve_output_images(res)
    if len(imgs) != 5:
        raise RuntimeError(f"Expected 5 Wan frames, got {len(imgs)}")
    out_dir = experiment / "M4_wan21_i2v_refine" / job_id
    out_dir.mkdir(parents=True, exist_ok=True)
    saved = []
    for idx, p in enumerate(imgs):
        dst = out_dir / f"wan21_P1_s42_f{idx}.png"
        shutil.copy2(p, dst)
        saved.append(str(dst))
    elapsed = time.time() - t0
    print(f"[完成] {len(saved)} 帧, 耗时 {elapsed:.1f}s -> {out_dir}")


if __name__ == "__main__":
    main()
