#!/usr/bin/env python3
"""Style-series probe: learn an oriental-fantasy reference set, then render our own frame.

The reference set (four frames, one series) shares a fixed look:
  16:9 anamorphic · low warm sun behind the subject · golden rim light on hair/cheek/silk
  cool teal-blue shadow · vermilion + indigo + antique-gold palette · gold-thread brocade
  foreground occlusion melting into bokeh · drifting golden motes · fine film grain.

This script renders the same scene as our own frame, on FLUX.3 Klein, optionally with a
character LoRA (FLUX.3 Klein LoRAs live under loras/flux3/).

  python scripts/oriental_series_probe.py --seeds 20261204,771
  python scripts/oriental_series_probe.py --lora flux3/<name>.safetensors --strength 0.8
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
import produce  # noqa: E402

from drama_studio.paths import dated_output  # noqa: E402

WIDTH, HEIGHT = 1360, 768

STYLE_PROMPT = (
    "Cinematic anamorphic film still. A beautiful young Chinese woman with a delicate oval face, "
    "luminous fair skin, gentle almond-shaped dark eyes, soft rose lips and long black hair dressed "
    "with gold hairpins and pearl tassels, seated on a worn stone step at the edge of a shallow mirror-calm pool at "
    "golden hour, one hand trailing in the water. She wears layered indigo-blue brocade robes embroidered with gold thread over a "
    "vermilion inner robe, the translucent organza sleeves catching the warm light. She looks up and "
    "away into the low sun. Warm backlight rims her cheek, her hair and the silk edges in gold while "
    "the temple eaves, stone bridge and distant hills behind her fall into cool teal-blue shadow. "
    "Golden dust motes and drifting sparks hang in the air, foreground lotus leaves and trailing "
    "fabric blur into soft bokeh, gentle atmospheric haze, fine 35mm film grain, rich "
    "vermilion-indigo-gold palette."
)


def font(size: int):
    for name in ("segoeui.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def flux_workflow(lora: str | None, prompt: str, seed: int, prefix: str, strength: float) -> dict:
    template = "flux3_klein_lora_api.json" if lora else "flux3_klein_api.json"
    raw = (REPO_ROOT / "workflows" / template).read_text(encoding="utf-8")
    subs = {
        "{{positive_prompt}}": prompt, "{{width}}": str(WIDTH), "{{height}}": str(HEIGHT),
        "{{seed}}": str(seed), "{{steps}}": "16", "{{cfg}}": "1.0",
        "{{sampler_name}}": "euler", "{{scheduler}}": "simple", "{{filename_prefix}}": prefix,
        "{{lora_name}}": lora or "", "{{lora_strength}}": str(strength),
    }
    for key, value in subs.items():
        raw = raw.replace(key, json.dumps(value)[1:-1])
    wf = json.loads(raw)
    for node in wf.values():
        inputs = node["inputs"]
        if node["class_type"] == "KSampler":
            inputs.update(seed=seed, steps=16, cfg=1.0)
            if lora:
                inputs["sampler_name"] = "euler"
    return wf


def render(seed: int, lora: str | None, strength: float, out_dir: Path,
           prompt: str = STYLE_PROMPT, tag: str | None = None) -> dict:
    if tag is None:
        tag = ("lora_" + Path(lora).stem[:28]) if lora else "base"
    stem = f"series_{tag}_s{seed}"
    started = time.time()
    wf = flux_workflow(lora, prompt, seed, stem, strength)
    (out_dir / f"{stem}_workflow.json").write_text(json.dumps(wf, indent=2), encoding="utf-8")
    pid = produce.submit_workflow(wf)
    hist = produce.wait_for_completion(pid, timeout=1800)
    outs = produce.retrieve_output_images(hist)
    if not outs:
        raise RuntimeError("no image returned")
    dest = out_dir / f"{stem}.png"
    shutil.copyfile(outs[-1], dest)
    (out_dir / f"{stem}_prompt.txt").write_text(prompt + "\n", encoding="utf-8")
    elapsed = round(time.time() - started, 1)
    print(f"[done] {stem} {elapsed}s -> {dest}")
    return {"stem": stem, "path": dest, "seconds": elapsed, "lora": lora, "strength": strength}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", default="20261204")
    ap.add_argument("--lora", default=None, help="LoRA name as ComfyUI sees it, e.g. flux3/foo.safetensors")
    ap.add_argument("--strength", type=float, default=0.8)
    args = ap.parse_args()

    out_dir = dated_output("experiments", "oriental-series")
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"[out] {out_dir}")
    if not produce.check_comfy_live():
        raise SystemExit("ComfyUI offline at " + produce.COMFY_URL)

    rows = []
    for raw in args.seeds.split(","):
        seed = int(raw.strip())
        try:
            rows.append(render(seed, args.lora, args.strength, out_dir))
        except Exception as exc:
            print(f"[fail] seed {seed}: {exc}")

    if rows:
        tile_w = 900
        tile_h = round(tile_w * HEIGHT / WIDTH)
        pad, head = 12, 30
        canvas = Image.new("RGB", (tile_w + 2 * pad, len(rows) * (tile_h + head + pad) + pad), (18, 20, 24))
        draw = ImageDraw.Draw(canvas)
        f = font(18)
        y = pad
        for row in rows:
            tag = f"{row['stem']} · {row['seconds']}s" + (f" · lora {row['strength']}" if row["lora"] else " · no lora")
            draw.text((pad, y), tag, fill=(235, 235, 238), font=f)
            with Image.open(row["path"]) as im:
                canvas.paste(im.convert("RGB").resize((tile_w, tile_h), Image.LANCZOS), (pad, y + head))
            y += tile_h + head + pad
        board = out_dir / f"board_{rows[0]['stem'].rsplit('_s', 1)[0]}.png"
        canvas.save(board)
        print(f"[board] {board}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
