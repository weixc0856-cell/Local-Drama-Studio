"""2K refine sweep across aspect ratios and styles.

For each combo: native base -> Lanczos 2K -> ESRGAN+refine 2K, then a 3-column
board (full / same field of view / native 1:1). Capped at 2K by design; 4K was
measured separately in test_image_2k_4k.py and is not a default route.

The same-FOV crop is deliberately tight (10% of width) because the wider 18%
crop used in the first probe made the portrait detail gain hard to see.

Writes each combo's artifacts as it finishes, so a crash mid-sweep keeps the
completed combos. Also writes contact sheets (4 combos each) for board-first
review. Run in background.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import produce  # noqa: E402
import test_image_2k_4k as probe  # noqa: E402

from drama_studio.domain.style.z_image_atlas import (  # noqa: E402
    ZImageStyleAtlas, ZImagePromptCompiler,
)

# base is the generation size; target is the 2K deliverable. Both are exact for
# the stated ratio, so the refine never rescales geometry. (The 1344x768 Wan
# keyframe default is 7:4, not 16:9 — fine for video, wrong for a detail A/B.)
ASPECTS = {
    "9:16": ((720, 1280), (1152, 2048)),
    "16:9": ((1280, 720), (2048, 1152)),
    "1:1": ((1024, 1024), (2048, 2048)),
    "4:5": ((1024, 1280), (1632, 2040)),
}

COMBOS = [
    dict(tag="street_9x16", style="street_documentary", aspect="9:16", focus=(0.50, 0.28),
         subject="a serene 20-year-old Chinese woman walking on a plane-tree lined Shanghai "
                 "street in golden autumn, holding a takeaway latte, oversized cream cashmere sweater"),
    dict(tag="beauty_1x1", style="beauty_skincare", aspect="1:1", focus=(0.50, 0.45),
         subject="an extreme close-up of a 25-year-old East Asian woman's cheek and eye, "
                 "bare skin with fine visible pores and natural uneven texture"),
    dict(tag="fashion_4x5", style="editorial_fashion", aspect="4:5", focus=(0.50, 0.25),
         subject="a 24-year-old East Asian fashion model in a tailored wool coat, "
                 "waist-up three-quarter turn"),
    dict(tag="shinkai_16x9", style="shinkai_scenery", aspect="16:9", focus=(0.50, 0.50),
         subject=None),
    dict(tag="ink_16x9", style="chinese_ink_wash", aspect="16:9", focus=(0.50, 0.50),
         subject=None),
    dict(tag="luxury_1x1", style="luxury_product", aspect="1:1", focus=(0.50, 0.50),
         subject=None),
    dict(tag="food_4x5", style="food_photography", aspect="4:5", focus=(0.50, 0.50),
         subject=None),
    dict(tag="swiss_9x16", style="swiss_style", aspect="9:16", focus=(0.50, 0.35),
         subject=None, text="LESS IS MORE"),
]

FOV_FRAC = 0.10
TILE = 300


def run_combo(combo: dict, idx: int, run_dir: Path) -> dict:
    tag = combo["tag"]
    seed = 20268201 + idx
    (bw, bh), (tw, th) = ASPECTS[combo["aspect"]]
    cdir = run_dir / tag
    cdir.mkdir(parents=True, exist_ok=True)

    atlas = ZImageStyleAtlas()
    style = atlas.get_style(combo["style"])
    prompt = ZImagePromptCompiler().compile(
        style=style, subject=combo["subject"], text_quote=combo.get("text"))
    (cdir / "prompt.txt").write_text(prompt, encoding="utf-8")
    print(f"\n########## {tag}  [{style.id}] {combo['aspect']} "
          f"{bw}x{bh} -> {tw}x{th} ##########", flush=True)

    records = []
    base_path = cdir / "base.png"

    def gen_base(d: Path) -> Path:
        out = produce.produce_z_image_turbo(prompt, bw, bh, seed, f"sweep_{tag}")
        shutil.copy(out, base_path)
        return base_path

    if not produce.check_comfy_live():
        print("  SKIPPED: ComfyUI unreachable", flush=True)
        return {"tag": tag, "style": combo["style"], "aspect": combo["aspect"],
                "seed": seed, "base": None, "records": [],
                "error": "SKIPPED: ComfyUI unreachable"}

    base_rec = probe.run_arm("base", gen_base, cdir)
    if not base_rec["ok"]:
        return {"tag": tag, "style": combo["style"], "aspect": combo["aspect"],
                "seed": seed, "base": None, "base_record": base_rec,
                "records": [base_rec], "error": base_rec["error"]}

    def lanz(d: Path) -> Path:
        dst = cdir / "lanczos_2k.png"
        probe.lanczos(base_path, dst, tw, th)
        return dst

    records.append(probe.run_arm("lanczos_2k", lanz, cdir))

    def refine(d: Path) -> Path:
        staged = produce.COMFY_INPUT / f"sweep_{tag}_base.png"
        shutil.copy(base_path, staged)
        wf = probe.refine_workflow(staged.name, tw, th, False, prompt=prompt, seed=seed)
        pid = produce.submit_workflow(wf)
        hist = produce.wait_for_completion(pid, timeout=2400)
        outs = produce.retrieve_output_images(hist)
        if not outs:
            raise RuntimeError("no output image in history")
        dst = cdir / "esrgan_2k.png"
        shutil.copy(outs[0], dst)
        return dst

    if produce.check_comfy_live():
        records.append(probe.run_arm("esrgan_2k", refine, cdir))
    else:
        records.append({"arm": "esrgan_2k", "ok": False, "seconds": 0.0, "path": None,
                        "size": None, "bytes": None,
                        "error": "SKIPPED: ComfyUI unreachable"})
        print("  esrgan_2k SKIPPED: ComfyUI unreachable", flush=True)

    result = {"tag": tag, "style": combo["style"], "aspect": combo["aspect"],
              "seed": seed, "base": str(base_path), "base_size": [bw, bh],
              "target_size": [tw, th], "focus": list(combo["focus"]),
              "base_record": base_rec, "records": records, "error": None}
    (cdir / "results.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    probe.build_board(records, base_path, cdir / "board.png",
                      focus=combo["focus"], fov_frac=FOV_FRAC, anchor_label="base")
    return result


def contact_sheet(results: list[dict], path: Path) -> None:
    """One row per combo: base / lanczos_2k / esrgan_2k at the same tight FOV."""
    rows = [r for r in results if r.get("base")]
    if not rows:
        return
    pad, label_h, head_h = 14, 30, 34
    col_w = TILE
    width = pad + 3 * (col_w + pad) + 260
    height = head_h + pad + len(rows) * (label_h + TILE + pad)
    canvas = Image.new("RGB", (width, height), (18, 18, 20))
    draw = ImageDraw.Draw(canvas)
    f = probe.load_font(17)
    fs = probe.load_font(13)

    for j, name in enumerate(("base (native)", "lanczos_2k", "esrgan_2k")):
        draw.text((pad + 260 + j * (col_w + pad), pad), name, font=f, fill=(240, 240, 240))

    for i, r in enumerate(rows):
        y = head_h + pad + i * (label_h + TILE + pad)
        draw.text((pad, y), r["tag"], font=f, fill=(240, 240, 240))
        draw.text((pad, y + 22), r["style"], font=fs, fill=(150, 200, 150))
        draw.text((pad, y + 40), f"{r['aspect']}  {r['base_size'][0]}x{r['base_size'][1]}"
                  f" -> {r['target_size'][0]}x{r['target_size'][1]}", font=fs, fill=(150, 150, 160))
        ok = {x["arm"]: x for x in r["records"] if x["ok"]}
        draw.text((pad, y + 62), f"refine {ok['esrgan_2k']['seconds']}s"
                  if "esrgan_2k" in ok else "refine FAILED", font=fs, fill=(200, 180, 120))

        sources = [Path(r["base"])] + [
            Path(ok[k]["path"]) if k in ok else None for k in ("lanczos_2k", "esrgan_2k")]
        for j, src in enumerate(sources):
            x = pad + 260 + j * (col_w + pad)
            if src is None:
                draw.rectangle([x, y + label_h, x + TILE, y + label_h + TILE],
                               outline=(90, 60, 60))
                draw.text((x + 8, y + label_h + 8), "missing", font=fs, fill=(200, 120, 120))
                continue
            im = Image.open(src).convert("RGB")
            W, H = im.size
            cx, cy = r["focus"][0] * W, r["focus"][1] * H
            fov = FOV_FRAC * W
            box = (int(cx - fov / 2), int(cy - fov / 2), int(cx + fov / 2), int(cy + fov / 2))
            canvas.paste(im.crop(box).resize((TILE, TILE), Image.Resampling.LANCZOS),
                         (x, y + label_h))
    path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(path, "PNG")
    print(f"contact sheet: {path}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="comma-separated combo tags; default is all")
    args = ap.parse_args()
    combos = COMBOS
    if args.only:
        want = {t.strip() for t in args.only.split(",")}
        combos = [c for c in COMBOS if c["tag"] in want]
        if not combos:
            raise SystemExit(f"no combo matches {sorted(want)}")

    run_dir = (produce.OUTPUT_ROOT / "experiments" / "upscale_2k_sweep"
               / datetime.now().strftime("%Y%m%d_%H%M%S"))
    run_dir.mkdir(parents=True, exist_ok=True)
    produce.COMFY_INPUT.mkdir(parents=True, exist_ok=True)
    print(f"run dir: {run_dir}", flush=True)

    results = []
    for i, combo in enumerate(combos):
        t0 = time.time()
        try:
            results.append(run_combo(combo, i, run_dir))
        except Exception as exc:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            results.append({"tag": combo["tag"], "style": combo["style"],
                            "aspect": combo["aspect"], "base": None, "records": [],
                            "error": f"{type(exc).__name__}: {exc}"})
        print(f"  combo total {round(time.time() - t0, 1)}s", flush=True)
        (run_dir / "results.json").write_text(
            json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = ["# 2K refine sweep — aspects x styles", "",
             "| combo | style | aspect | base | 2K | base s | refine s | error |",
             "|---|---|---|---|---|---|---|---|"]
    for r in results:
        recs = {x["arm"]: x for x in r.get("records", [])}
        b = r.get("base_record") or {}
        e = recs.get("esrgan_2k", {})
        bs = "x".join(map(str, r.get("base_size", []))) or "-"
        ts = "x".join(map(str, r.get("target_size", []))) or "-"
        lines.append(f"| {r['tag']} | {r['style']} | {r['aspect']} | {bs} | {ts} | "
                     f"{b.get('seconds', '-')} | {e.get('seconds', '-')} | "
                     f"{r.get('error') or e.get('error') or ''} |")
    (run_dir / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    for k in range(0, len(results), 4):
        contact_sheet(results[k:k + 4], run_dir / "boards" / f"sheet_{k // 4 + 1}.png")
    print("\n" + "\n".join(lines), flush=True)


if __name__ == "__main__":
    main()