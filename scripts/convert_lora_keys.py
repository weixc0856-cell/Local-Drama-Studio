#!/usr/bin/env python3
"""Convert diffusers-format FLUX.3 Image Klein LoRA keys to ComfyUI naming.

Mapping (FLUX.3 Image Klein 5.6B):
  transformer.mode_blocks.*                -> content_mode_blocks.*
  transformer.single_transformer_blocks.*  -> single_blocks.*
  transformer.txt_mode_blocks.*            -> txt_mode_blocks.*
  attn.to_q / to_k / to_v / to_out.0       -> q_proj / k_proj / v_proj / attn_out
  ff.linear_in / ff.linear_out             -> mlp_in / mlp_out

The source file is never modified; the output is <stem>_comfy.safetensors (or --out).
Every converted module must exist in the base GGUF tensor list, otherwise exit 1.

  python scripts/convert_lora_keys.py "<models_root>/loras/flux3/foo.safetensors"
"""

from __future__ import annotations

import argparse
import json
import os
import re
import struct
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))


def default_gguf_path() -> Path:
    models_root = os.environ.get("DRAMA_MODELS_ROOT")
    if not models_root:
        try:
            from drama_studio.config import load_settings
            models_root = str(load_settings().paths.models_root)
        except Exception:
            models_root = "models"
    return Path(models_root) / "diffusion_models" / "flux3" / "flux-3-image-klein-Q4_K_M.gguf"

PREFIX_MAP = [
    ("transformer.single_transformer_blocks.", "single_blocks."),
    ("transformer.mode_blocks.", "content_mode_blocks."),
    ("transformer.txt_mode_blocks.", "txt_mode_blocks."),
]
SUFFIX_MAP = {
    "attn.to_q": "q_proj",
    "attn.to_k": "k_proj",
    "attn.to_v": "v_proj",
    "attn.to_out.0": "attn_out",
    "ff.linear_in": "mlp_in",
    "ff.linear_out": "mlp_out",
}


def gguf_modules(path: Path) -> set[str]:
    """Return base module names (no .weight/.scale) from a GGUF checkpoint."""
    with open(path, "rb") as f:
        magic = f.read(4)
        if magic != b"GGUF":
            raise SystemExit(f"not a GGUF file: {path}")
        f.read(4)
        n_tensors, n_kv = struct.unpack("<QQ", f.read(16))

        def read_str() -> str:
            n = struct.unpack("<Q", f.read(8))[0]
            return f.read(n).decode("utf-8", "replace")

        def skip_value(t: int) -> None:
            size = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 11: 8, 12: 8}
            if t == 8:
                read_str()
            elif t == 9:
                at = struct.unpack("<I", f.read(4))[0]
                n = struct.unpack("<Q", f.read(8))[0]
                for _ in range(n):
                    skip_value(at)
            elif t == 10:
                kt = struct.unpack("<I", f.read(4))[0]
                n = struct.unpack("<Q", f.read(8))[0]
                for _ in range(n):
                    skip_value(kt)
                    skip_value(kt)
            else:
                f.read(size[t])

        for _ in range(n_kv):
            read_str()
            skip_value(struct.unpack("<I", f.read(4))[0])
        names = set()
        for _ in range(n_tensors):
            name = read_str()
            nd = struct.unpack("<I", f.read(4))[0]
            for _ in range(nd):
                f.read(8)
            f.read(4)
            f.read(8)
            names.add(re.sub(r"\.(weight|scale|bias)$", "", name))
        return names


def convert_key(key: str) -> str | None:
    for old, new in PREFIX_MAP:
        if key.startswith(old):
            key = new + key[len(old):]
            break
    m = re.match(r"^(.*)\.(attn\.to_q|attn\.to_k|attn\.to_v|attn\.to_out\.0|ff\.linear_in|ff\.linear_out)"
                 r"\.(lora_A|lora_B|lora_down|lora_up)\.weight$", key)
    if not m:
        return None
    # ComfyUI builds its key map from "diffusion_model."-prefixed model keys, and
    # comfy/lora_convert.py has no Flux3 diffusers converter, so the prefix is mandatory.
    return f"diffusion_model.{m.group(1)}.{SUFFIX_MAP[m.group(2)]}.{m.group(3)}.weight"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("--out", default=None)
    ap.add_argument("--gguf", default=None, help="Base GGUF path (defaults to <models_root>/diffusion_models/flux3/flux-3-image-klein-Q4_K_M.gguf)")
    args = ap.parse_args()

    from safetensors.torch import load_file, save_file

    src = Path(args.src)
    out = Path(args.out) if args.out else src.with_name(src.stem + "_comfy.safetensors")
    model = gguf_modules(Path(args.gguf) if args.gguf else default_gguf_path())

    tensors = load_file(str(src))
    converted, skipped = {}, []
    for k, v in tensors.items():
        nk = convert_key(k)
        if nk is None:
            skipped.append(k)
            continue
        converted[nk] = v

    modules = {re.sub(r"\.(lora_A|lora_B|lora_down|lora_up)\.weight$", "", k)[len("diffusion_model."):]
               for k in converted}
    missing = sorted(m for m in modules if m not in model)
    if missing or skipped:
        print(f"[fail] {len(missing)} modules not in base model, {len(skipped)} unparsed keys", file=sys.stderr)
        for m in missing[:10]:
            print("  missing:", m, file=sys.stderr)
        for k in skipped[:10]:
            print("  unparsed:", k, file=sys.stderr)
        return 1

    meta = {
        "converted_from": src.name,
        "converted_by": "scripts/convert_lora_keys.py",
        "base_model": "flux-3-image-klein (ComfyUI naming)",
    }
    save_file(converted, str(out), metadata=meta)
    print(f"[ok] {len(converted)} tensors -> {out}")
    print(f"     modules {len(modules)}/{len(modules)} matched base GGUF")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
