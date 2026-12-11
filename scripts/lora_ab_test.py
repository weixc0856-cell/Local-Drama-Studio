#!/usr/bin/env python3
"""Same-seed A/B: render without and with a LoRA, then assert a real pixel difference.

This is the enforced way to claim a LoRA "works" (see CLAUDE.md, Engine-Effect Claims).
Both renders use the same prompt, seed, size, steps and sampler; only the LoRA node differs.

  python scripts/lora_ab_test.py --lora "flux3/flux3_klein_angles_akhaliq_comfy.safetensors" \
      --prompt "side view of a young woman standing in a sunlit courtyard, full body"
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import produce  # noqa: E402

from drama_studio.paths import dated_output  # noqa: E402
from pixel_assert import assert_effect  # noqa: E402

DEFAULT_PROMPT = (
    "side view of a young woman standing in a sunlit courtyard, wearing a simple linen dress, "
    "full body shot, soft afternoon light, shallow depth of field, photorealistic"
)


def build_workflow(lora: str | None, prompt: str, seed: int, prefix: str,
                   strength: float, width: int, height: int, steps: int,
                   vae: str | None = None) -> dict:
    template = "flux3_klein_lora_api.json" if lora else "flux3_klein_api.json"
    raw = (REPO_ROOT / "workflows" / template).read_text(encoding="utf-8")
    subs = {
        "{{positive_prompt}}": prompt, "{{width}}": str(width), "{{height}}": str(height),
        "{{seed}}": str(seed), "{{steps}}": str(steps), "{{cfg}}": "1.0",
        "{{sampler_name}}": "euler", "{{scheduler}}": "simple", "{{filename_prefix}}": prefix,
        "{{lora_name}}": lora or "", "{{lora_strength}}": str(strength),
    }
    for key, value in subs.items():
        raw = raw.replace(key, json.dumps(value)[1:-1])
    wf = json.loads(raw)
    if vae:
        for node in wf.values():
            if node.get("class_type") == "VAELoader":
                node["inputs"]["vae_name"] = vae
    return wf


def render(lora: str | None, prompt: str, seed: int, out_dir: Path, tag: str,
           strength: float, width: int, height: int, steps: int,
           vae: str | None = None) -> Path:
    stem = f"ab_{tag}_s{seed}"
    wf = build_workflow(lora, prompt, seed, stem, strength, width, height, steps, vae)
    (out_dir / f"{stem}_workflow.json").write_text(json.dumps(wf, indent=2), encoding="utf-8")
    started = time.time()
    pid = produce.submit_workflow(wf)
    hist = produce.wait_for_completion(pid, timeout=1800)
    outs = produce.retrieve_output_images(hist)
    if not outs:
        raise RuntimeError(f"{tag}: no image returned")
    dest = out_dir / f"{stem}.png"
    shutil.copyfile(outs[-1], dest)
    print(f"[done] {tag} {round(time.time() - started, 1)}s -> {dest}")
    return dest


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lora", required=True, help="as ComfyUI lists it, e.g. flux3/foo_comfy.safetensors")
    ap.add_argument("--strength", type=float, default=1.0)
    ap.add_argument("--seed", type=int, default=20261205)
    ap.add_argument("--prompt", default=DEFAULT_PROMPT)
    ap.add_argument("--width", type=int, default=1360)
    ap.add_argument("--height", type=int, default=768)
    ap.add_argument("--steps", type=int, default=16)
    ap.add_argument("--vae", default=None, help="override vae_name (e.g. when the template's VAE is missing)")
    ap.add_argument("--min-mean", type=float, default=0.5)
    args = ap.parse_args()
    # ComfyUI lists LoRAs with the OS separator; normalize forward slashes.
    args.lora = args.lora.replace("/", "\\")

    if not produce.check_comfy_live():
        raise SystemExit("ComfyUI offline at " + produce.COMFY_URL)

    out_dir = dated_output("experiments", "lora-ab")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "prompt.txt").write_text(args.prompt + "\n", encoding="utf-8")
    print(f"[out] {out_dir}")

    base = render(None, args.prompt, args.seed, out_dir, "nolora", 0.0,
                  args.width, args.height, args.steps, args.vae)
    lora = render(args.lora, args.prompt, args.seed, out_dir, "lora", args.strength,
                  args.width, args.height, args.steps, args.vae)

    stats = assert_effect(str(lora), str(base), min_mean=args.min_mean, label=args.lora)
    print(f"[PASS] {args.lora}: mean {stats['mean']:.2f}, max {stats['max']}, "
          f"changed {stats['changed_frac'] * 100:.1f}% of pixels")
    print(f"[files] baseline={base.name} lora={lora.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
