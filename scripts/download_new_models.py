#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
download_new_models.py
======================
下载两组生图实验权重，用于色彩明艳度对比测试。

模型清单：
  1. Z-Image-Base Q4_K_M (4.59 GB)   -- babakarto/z-image-base-gguf
     Apache 2.0 | 复用现有 Qwen3-4B 文本编码器 + ae.safetensors VAE
  2. Qwen-Image-2.1 Q4_K_M (3.90 GB) -- Abiray/Qwen-Image-2.1-GGUF
     Qwen Research License（仅测试，非商业）
     需要额外下载：
       - qwen3vl_8b_w4a8.safetensors (5.88 GB) -- Comfy-Org/Qwen-Image-2.1
       - qwen_image_2.1_vae_bf16.safetensors (0.63 GB) -- Comfy-Org/Qwen-Image-2.1

用法：
  python scripts/download_new_models.py
  python scripts/download_new_models.py --only z-image-base
  python scripts/download_new_models.py --only qwen-image-2.1
  python scripts/download_new_models.py --dry-run   # 只列出计划，不下载
"""

from __future__ import annotations
import argparse
import os
import sys
import time
import urllib.request
from pathlib import Path

import yaml

from drama_studio.config import find_project_root


def resolve_models_root() -> Path:
    repo = find_project_root()
    configured = os.environ.get("DRAMA_MODELS_ROOT")
    if configured:
        return (repo / Path(configured).expanduser()).resolve()
    local = repo / "config" / "local-paths.yaml"
    if local.is_file():
        config = yaml.safe_load(local.read_text(encoding="utf-8-sig")) or {}
        diffusion = config.get("models", {}).get("diffusion_models")
        if diffusion:
            return (repo / Path(diffusion).expanduser()).resolve().parent
    return repo / "models"

DOWNLOADS = {
    "z-image-base": [
        {
            "desc": "Z-Image-Base Q4_K_M 扩散模型 (4.59 GB)",
            "url": "https://huggingface.co/babakarto/z-image-base-gguf/resolve/main/z_image_base_Q4_K_M.gguf",
            "dest": Path("diffusion_models/z_image/z-image-base-Q4_K_M.gguf"),
            "size_gb": 4.59,
        }
    ],
    "qwen-image-2.1": [
        {
            "desc": "Qwen-Image-2.1 Q4_K_M 扩散模型 (3.90 GB)",
            "url": "https://huggingface.co/Abiray/Qwen-Image-2.1-GGUF/resolve/main/qwen_image_2.1_Q4_K_M.gguf",
            "dest": Path("diffusion_models/qwen_image_2.1/qwen_image_2.1_Q4_K_M.gguf"),
            "size_gb": 3.90,
        },
        {
            "desc": "Qwen3VL-8B W4A8 文本编码器 (5.88 GB)",
            "url": "https://huggingface.co/Comfy-Org/Qwen-Image-2.1/resolve/main/text_encoders/qwen3vl_8b_w4a8.safetensors",
            "dest": Path("text_encoders/qwen3vl_8b_w4a8.safetensors"),
            "size_gb": 5.88,
        },
        {
            "desc": "Qwen-Image-2.1 VAE BF16 (0.63 GB)",
            "url": "https://huggingface.co/Comfy-Org/Qwen-Image-2.1/resolve/main/vae/qwen_image_2.1_vae_bf16.safetensors",
            "dest": Path("vae/qwen_image_2.1_vae_bf16.safetensors"),
            "size_gb": 0.63,
        },
    ],
}


def _sizeof_fmt(num: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if abs(num) < 1024.0:
            return f"{num:.1f} {unit}"
        num /= 1024.0
    return f"{num:.1f} TB"


def download_file(url: str, dest: Path, desc: str, dry_run: bool = False) -> bool:
    if dest.exists():
        print(f"  [跳过] {desc} 已存在: {dest.name} ({_sizeof_fmt(dest.stat().st_size)})")
        return True

    if dry_run:
        print(f"  [预览] 将下载 -> {dest}")
        return True

    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"  [下载] {desc}")
    print(f"         URL : {url}")
    print(f"         目标: {dest}")

    tmp = dest.with_suffix(".tmp")
    t0 = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "python-urllib"})
        with urllib.request.urlopen(req, timeout=30) as resp, open(tmp, "wb") as fh:
            total = int(resp.headers.get("Content-Length", 0))
            downloaded = 0
            block = 1 << 20  # 1 MB
            last_print = t0
            while True:
                chunk = resp.read(block)
                if not chunk:
                    break
                fh.write(chunk)
                downloaded += len(chunk)
                now = time.time()
                if now - last_print >= 10:
                    pct = downloaded / total * 100 if total else 0
                    speed = downloaded / (now - t0) / (1 << 20)
                    print(f"         {_sizeof_fmt(downloaded)} / {_sizeof_fmt(total)} ({pct:.1f}%)  {speed:.1f} MB/s")
                    last_print = now
        tmp.rename(dest)
        elapsed = time.time() - t0
        print(f"  [完成] {desc} ({elapsed:.0f}s, {_sizeof_fmt(dest.stat().st_size)})")
        return True
    except Exception as exc:
        if tmp.exists():
            tmp.unlink()
        print(f"  [失败] {desc}: {exc}")
        return False


def main() -> None:
    ap = argparse.ArgumentParser(description="下载新模型权重")
    ap.add_argument("--only", choices=list(DOWNLOADS), help="只下载指定模型组")
    ap.add_argument("--dry-run", action="store_true", help="只预览，不下载")
    ap.add_argument("--models-root", type=Path, help="覆盖本机模型目录")
    args = ap.parse_args()

    root = args.models_root or resolve_models_root()
    targets = {args.only: DOWNLOADS[args.only]} if args.only else DOWNLOADS

    total_gb = sum(f["size_gb"] for group in targets.values() for f in group
                   if not (root / f["dest"]).exists())
    print(f"\n待下载: {total_gb:.1f} GB  {'[预览模式]' if args.dry_run else ''}\n")

    failed = []
    for group_name, files in targets.items():
        print(f"{'='*60}")
        print(f"模型组: {group_name}")
        print(f"{'='*60}")
        for f in files:
            ok = download_file(f["url"], root / f["dest"], f["desc"], dry_run=args.dry_run)
            if not ok:
                failed.append(f["desc"])
        print()

    if failed:
        print(f"[警告] {len(failed)} 个文件下载失败:")
        for n in failed:
            print(f"  - {n}")
        sys.exit(1)
    elif not args.dry_run:
        print("[完成] 所有文件下载成功。")


if __name__ == "__main__":
    main()
