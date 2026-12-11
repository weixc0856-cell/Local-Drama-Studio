"""Unlimited-SVG POC client: image -> editable SVG through llama-server :8091.

Padding follows the model card: long edge 2048, centered on a gray 2048x2048
canvas, alpha flattened onto white.
"""
import argparse
import base64
import io
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from xml.etree import ElementTree

import httpx
from PIL import Image, ImageOps

SERVER = "http://127.0.0.1:8091"


def _find_edge() -> str | None:
    found = shutil.which("msedge")
    if found:
        return found
    for env_key in ("PROGRAMFILES(X86)", "PROGRAMFILES"):
        base = os.environ.get(env_key)
        if base:
            candidate = Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
            if candidate.exists():
                return str(candidate)
    return None


def prepare(path, canvas=2048):
    im = Image.open(path)
    if im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info:
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        im = Image.alpha_composite(bg, im.convert("RGBA")).convert("RGB")
    else:
        im = im.convert("RGB")
    im = ImageOps.pad(im, (canvas, canvas), color=(127, 127, 127), method=Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


def render(svg_path, png_path):
    edge = _find_edge()
    if not edge:
        return None
    subprocess.run([edge, "--headless", "--disable-gpu", "--hide-scrollbars",
                    f"--screenshot={png_path}", "--window-size=1024,1024",
                    Path(svg_path).resolve().as_uri()],
                   check=False, capture_output=True, timeout=120)
    return png_path if Path(png_path).exists() else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--temperature", type=float, default=0.0)
    ap.add_argument("--top-p", type=float, default=None)
    ap.add_argument("--repeat-penalty", type=float, default=None)
    ap.add_argument("--max-tokens", type=int, default=16384)
    ap.add_argument("--canvas", type=int, default=2048)
    a = ap.parse_args()
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    b64 = prepare(a.image, a.canvas)
    payload = {
        "model": "unlimited-svg",
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": "<image> SVG:"},
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
        ]}],
        "max_tokens": a.max_tokens,
        "temperature": a.temperature,
        "stream": False,
        # llama.cpp caches KV by token ids; image placeholders look identical
        # across different photos, so a cache hit reuses the previous image's
        # vision KV and poisons the generation (seen as all-"D"/"<" output).
        "cache_prompt": False,
    }
    if a.top_p is not None:
        payload["top_p"] = a.top_p
    if a.repeat_penalty is not None:
        payload["repeat_penalty"] = a.repeat_penalty
        payload["repeat_last_n"] = 256
    t0 = time.time()
    with httpx.Client(trust_env=False, timeout=5400.0) as c:
        r = c.post(f"{SERVER}/v1/chat/completions", json=payload)
        r.raise_for_status()
        data = r.json()
    text = data["choices"][0]["message"]["content"]
    usage = data.get("usage", {})
    m = re.search(r"<svg[\s\S]*?</svg>", text, re.IGNORECASE)
    svg = m.group(0) if m else text.strip()
    svg = re.sub(r"^```[a-z]*\s*|\s*```$", "", svg).strip()
    stem = Path(a.image).stem
    svg_path = out / f"{stem}.svg"
    svg_path.write_text(svg, encoding="utf-8")
    try:
        ElementTree.fromstring(svg)
        valid = True
    except Exception as exc:  # noqa: BLE001
        valid = str(exc)
    png = render(svg_path, out / f"{stem}_preview.png")
    print(json.dumps({
        "image": a.image, "svg": str(svg_path), "svg_bytes": len(svg),
        "valid_xml": valid, "preview": png,
        "elapsed_s": round(time.time() - t0, 1),
        "usage": usage, "raw_chars": len(text),
        "first_120": svg[:120],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
