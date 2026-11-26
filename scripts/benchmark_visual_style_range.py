"""Premium Glamour & Aesthetic Photography — YAML-driven style range benchmark.

Reads config/visual_style_catalog.yaml + visual_style_profiles.yaml. Each theme is a
content subject (M/A/P/H), rendered through the existing atlas compiler so the 38-recipe
asset is reused. People themes use 2 compositions; scenery/macro themes use 2 scene
variants. Two shared seeds (A=7101, B=7102) are reused across all themes: a row difference
is seed stability, a column difference is composition/variant.

Content boundary: adults 18+. Boldness/coverage is a creative goal — barer is better, and
over-covering a bold theme is a defect. The only hard boundary is no explicit genital
display and no sexual acts. Zero negative prompt.

Native size only, no refine. Run in background. Resume skips existing PNGs.
Outputs under studio_data/experiments/style_range/<run>/{series}/{theme}/.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import urllib.request
from pathlib import Path

import yaml
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import produce  # noqa: E402
import test_image_2k_4k as probe  # noqa: E402

from drama_studio.domain.style.z_image_atlas import (  # noqa: E402
    ZImageStyleAtlas, ZImagePromptCompiler,
)

CFG = REPO_ROOT / "config"
TILE = 300
IMG_TIMEOUT = 600  # generous vs 36-250s baseline; fail fast if the XPU worker dies


def worker_stuck() -> bool:
    """True if ComfyUI HTTP is up but nothing running while prompts sit pending (dead worker)."""
    try:
        req = urllib.request.Request(f"{produce.COMFY_URL}/queue")
        with produce.OPENER.open(req, timeout=5) as resp:
            q = json.loads(resp.read().decode("utf-8"))
        return not q.get("queue_running") and bool(q.get("queue_pending"))
    except Exception:
        return False


def load_cfg(catalog_name="visual_style_catalog.yaml", profiles_name="visual_style_profiles.yaml"):
    catalog = yaml.safe_load((CFG / catalog_name).read_text(encoding="utf-8"))
    profiles = yaml.safe_load((CFG / profiles_name).read_text(encoding="utf-8"))
    return catalog, profiles


def shots_for(catalog, theme):
    """Yield (cell_tag, subject, scene, composition) for the 2 shots/variants."""
    meta = catalog["meta"]
    if theme.get("kind", "people") == "people":
        for ck in theme["comps"]:
            comp = catalog["compositions"][ck]
            subject = f"{theme.get('identity', meta['identity'])}, {theme['appearance']}, {theme['wardrobe']}, {comp['pose']}"
            yield ck, subject, theme["environment"], comp["composition"]
    else:
        for i, v in enumerate(theme["variants"][:2], 1):
            yield f"v{i}", v["subject"], v["environment"], v["composition"]


def build_prompt(atlas, catalog, theme, subject, scene, composition):
    meta = catalog["meta"]
    if theme.get("constraints"):
        constraints = theme["constraints"]
    elif theme.get("swim"):
        constraints = meta["swim_constraints"]
    else:
        constraints = meta["default_constraints"]
    return ZImagePromptCompiler().compile(
        style=atlas.get_style(theme["base"]),
        subject=subject, scene=scene, composition=composition,
        lighting=theme["lighting"], medium_style=theme["photography"],
        color_texture=theme["color"], constraints=constraints,
    )


def theme_size(profiles, theme):
    kind = theme.get("kind", "people")
    return profiles["sizes"].get(kind, profiles["sizes"]["people"])


def theme_board(theme_id, theme, cells, size, path):
    """2 cols (shots) x 2 rows (seeds A/B), tile aspect from size."""
    cells_keys = sorted({c["cell"] for c in cells})
    seeds = sorted({c["seed_letter"] for c in cells})
    by = {(c["cell"], c["seed_letter"]): c for c in cells}
    pad, label_h, head_h, left = 12, 26, 40, 70
    th = int(TILE * size[1] / size[0])
    width = left + pad + len(cells_keys) * (TILE + pad)
    height = head_h + pad + len(seeds) * (label_h + th + pad)
    canvas = Image.new("RGB", (width, height), (16, 16, 18))
    d = ImageDraw.Draw(canvas)
    f, fs = probe.load_font(17), probe.load_font(13)
    d.text((pad, 6), f"{theme_id} {theme['name']} / {theme['zh']}", font=f, fill=(240, 240, 240))
    for j, ck in enumerate(cells_keys):
        d.text((left + pad + j * (TILE + pad), head_h - 18), ck, font=fs, fill=(200, 200, 120))
    for i, sl in enumerate(seeds):
        y = head_h + pad + i * (label_h + th + pad)
        d.text((pad, y + th // 2), f"seed {sl}", font=f, fill=(240, 240, 240))
        for j, ck in enumerate(cells_keys):
            c = by.get((ck, sl))
            x = left + pad + j * (TILE + pad)
            if c and c.get("seconds"):
                d.text((x, y), f"{c['seconds']}s", font=fs, fill=(150, 200, 150))
            yy = y + label_h
            if not c or not c.get("path"):
                d.rectangle([x, yy, x + TILE, yy + th], outline=(90, 60, 60))
                d.text((x + 8, yy + 8), "missing", font=fs, fill=(200, 120, 120))
            else:
                im = Image.open(c["path"]).convert("RGB")
                canvas.paste(im.resize((TILE, th), Image.Resampling.LANCZOS), (x, yy))
    path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(path, "PNG")


def overview_board(all_cells, themes, path):
    pad, label_h, left, tw = 10, 20, 230, 130
    by = {}
    for c in all_cells:
        by.setdefault(c["theme"], []).append(c)
    row_h = label_h + int(tw * 1216 / 832) + pad
    width = left + pad + 4 * (tw + pad)
    height = pad + len(themes) * row_h + pad
    canvas = Image.new("RGB", (width, height), (16, 16, 18))
    d = ImageDraw.Draw(canvas)
    f, fs = probe.load_font(15), probe.load_font(11)
    for i, tid in enumerate(themes):
        y = pad + i * row_h
        d.text((pad, y + 40), f"{tid} {themes[tid]['zh']}", font=f, fill=(240, 240, 240))
        cells = sorted(by.get(tid, []), key=lambda z: (z["cell"], z["seed_letter"]))
        for j, c in enumerate(cells[:4]):
            x = left + pad + j * (tw + pad)
            d.text((x, y), f"{c['cell']}/{c['seed_letter']}", font=fs, fill=(200, 200, 120))
            if c.get("path"):
                im = Image.open(c["path"]).convert("RGB")
                w, h = im.size
                th = int(tw * h / w)
                canvas.paste(im.resize((tw, th), Image.Resampling.LANCZOS), (x, y + label_h))
            else:
                d.rectangle([x, y + label_h, x + tw, y + label_h + 160], outline=(90, 60, 60))
    path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(path, "PNG")
    print(f"overview: {path}", flush=True)


def review_template(theme_id, theme, profiles, path):
    w = profiles["rubric"]["weights"]
    lines = [f"# 审图 · {theme_id} {theme['name']} / {theme['zh']}", "",
             "> rubric 分数只由人工录入。下方模型观感为初判，标 reviewer=claude-visual-review，待人工确认。",
             "", "## 100 分制（人工录入）", "", "| 项目 | 权重 | 人工分 |", "|---|---|---|"]
    for k, v in w.items():
        lines.append(f"| {k} | {v} |  |")
    lines += ["| 总计 | 100 |  |", "", "## 硬性缺陷记录（逐项勾选）", ""]
    for d in profiles["rubric"]["hard_defects"]:
        lines.append(f"- [ ] {d}")
    lines += ["", "## 等级（人工）：S / A / B / C / D", "",
              "## 模型初判（reviewer=claude-visual-review，待人工确认）", "",
              "_（board-first 观感，生成后填写；不伪造人工分数）_", ""]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="round1")
    ap.add_argument("--themes", help="comma list of theme ids; default = profiles.first_round.themes")
    ap.add_argument("--all", action="store_true", help="run every theme defined in the catalog")
    ap.add_argument("--seeds", help="comma list of A,B; default = profiles.first_round.seeds")
    ap.add_argument("--catalog", default="visual_style_catalog.yaml", help="catalog YAML filename under config/")
    ap.add_argument("--profiles", default="visual_style_profiles.yaml", help="profiles YAML filename under config/")
    args = ap.parse_args()

    catalog, profiles = load_cfg(args.catalog, args.profiles)
    fr = profiles["first_round"]
    if args.all:
        theme_ids = list(catalog["themes"].keys())
    elif args.themes:
        theme_ids = [t.strip() for t in args.themes.split(",")]
    else:
        theme_ids = fr["themes"]
    seed_letters = [s.strip() for s in args.seeds.split(",")] if args.seeds else fr["seeds"]
    seeds = profiles["seeds"]
    themes = {tid: catalog["themes"][tid] for tid in theme_ids}

    run_dir = produce.OUTPUT_ROOT / "experiments" / "style_range" / args.run
    run_dir.mkdir(parents=True, exist_ok=True)
    atlas = ZImageStyleAtlas()
    shots = sum(len(list(shots_for(catalog, t))) for t in themes.values())
    n = shots * len(seed_letters)
    print(f"run dir: {run_dir}\n{len(themes)} themes x {shots} shots x seeds {seed_letters} = {n} images",
          flush=True)

    all_cells = []
    consecutive = 0

    def flush():
        (run_dir / "manifest.json").write_text(
            json.dumps(all_cells, ensure_ascii=False, indent=2), encoding="utf-8")

    def abort(msg):
        flush()
        ok = sum(1 for c in all_cells if c["path"])
        (run_dir / "REPORT.md").write_text(
            f"# ABORTED\n\n{msg}\n\n{ok}/{len(all_cells)} images on disk before abort.\n"
            f"Restart ComfyUI then re-run: --all --run {args.run} (resume skips existing PNGs).\n",
            encoding="utf-8")
        print(f"\nABORT: {msg}", flush=True)
        raise SystemExit(1)

    for tid, theme in themes.items():
        series = theme["series"]
        size = theme_size(profiles, theme)
        tdir = run_dir / series / tid
        tdir.mkdir(parents=True, exist_ok=True)
        cells = []
        for cell_tag, subject, scene, composition in shots_for(catalog, theme):
            prompt = build_prompt(atlas, catalog, theme, subject, scene, composition)
            for sl in seed_letters:
                seed = seeds[sl]
                dst = tdir / f"{cell_tag}_s{sl}.png"
                cell = {"theme": tid, "series": series, "name": theme["name"], "zh": theme["zh"],
                        "cell": cell_tag, "seed_letter": sl, "seed": seed, "size": size,
                        "path": None, "seconds": None, "error": None, "prompt": prompt}
                (tdir / f"{cell_tag}_s{sl}_prompt.txt").write_text(prompt, encoding="utf-8")
                cells.append(cell)
                all_cells.append(cell)
                if dst.exists():
                    cell.update(path=str(dst), seconds=0)
                    consecutive = 0
                    print(f"  {tid}/{cell_tag}_s{sl} REUSED", flush=True)
                    continue
                if not produce.check_comfy_live():
                    cell["error"] = "SKIPPED: ComfyUI unreachable"
                    print(f"  {tid}/{cell_tag}_s{sl} SKIPPED", flush=True)
                    abort("ComfyUI process unreachable (HTTP down).")
                tag = f"{tid}_{cell_tag}_s{sl}"
                print(f"\n=== {tag}  seed {seed} ===", flush=True)

                def gen(d, p=prompt, s=seed, t=tag, sz=size, out=dst):
                    res = produce.produce_z_image_turbo(p, sz[0], sz[1], s, f"pg_{t}",
                                                        timeout=IMG_TIMEOUT)
                    shutil.copy(res, out)
                    return out

                rec = probe.run_arm(tag, gen, tdir)
                cell.update(path=rec["path"], seconds=rec["seconds"], error=rec["error"])
                flush()  # an external kill must not lose completed cells (rel_path was null)
                if rec["ok"]:
                    consecutive = 0
                else:
                    consecutive += 1
                    stuck = worker_stuck()
                    if stuck or consecutive >= 2:
                        abort(f"ComfyUI worker appears dead (queue_stuck={stuck}, "
                              f"consecutive_failures={consecutive}, last_error={rec['error']}).")
        flush()
        theme_board(tid, theme, cells, size, run_dir / "boards" / f"{tid}.png")
        review_template(tid, theme, profiles, run_dir / "quality_reviews" / f"{tid}.md")
        print(f"board: {run_dir / 'boards' / (tid + '.png')}", flush=True)

    overview_board(all_cells, themes, run_dir / "boards" / "overview.png")
    ok = sum(1 for c in all_cells if c["path"])
    times = [c["seconds"] for c in all_cells if c["seconds"]]
    lines = ["# Premium Glamour benchmark — run report", "",
             f"{ok}/{len(all_cells)} images on disk",
             f"mean {round(sum(times) / len(times), 1)}s (excl. reused)" if times else "", "",
             "| theme | comp | seed | ok | seconds | error |", "|---|---|---|---|---|---|"]
    for c in all_cells:
        lines.append(f"| {c['theme']} | {c['cell']} | {c['seed']} | "
                     f"{'yes' if c['path'] else 'NO'} | {c['seconds']} | {c['error'] or ''} |")
    (run_dir / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\ndone: {ok}/{len(all_cells)} images on disk", flush=True)


if __name__ == "__main__":
    main()