#!/usr/bin/env python3
"""P0 probe: FLUX.3 Klein photo -> hand-media style transfer, four conditioning arms + i2i counter-example.

Plan: docs/JOURNAL_SPLIT_PLAN.md (W1). Runs sequentially (A750 is single-task).
Outputs under <output_root>/experiments/journal_split/<run>/: inputs/, images/,
cases.json, scores.csv (human-entered, left blank), boards/, report.md.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
import sys
import time
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import produce  # noqa: E402
from drama_studio.paths import output_location  # noqa: E402
from drama_studio.domain.style.z_image_atlas import ZImageStyleAtlas  # noqa: E402
from generate_editorial_series import build_contact_sheet  # noqa: E402

UNET = "flux3\\flux-3-image-klein-Q4_K_M.gguf"
CLIP = "qwen3vl_4b_int8_convrot.safetensors"
VAE = "flux2-vae.safetensors"
STEPS, CFG = 16, 1.0

# Geometry lives in the domain module so the probe, the production route and the
# composition CLI cannot drift apart.
from drama_studio.domain.style.journal_split import (  # noqa: E402
    CANDIDATE_ASPECTS, CANDIDATE_TARGETS, FEED_RATIO,
    snap16, parse_ratio, parse_aspect, feed_area, geometry, platform_note,
)


def layout_mock(crop, g: dict, box: tuple[int, int] = (420, 420)):
    """Shape mock of the finished card. Both halves are the source photo -- the styled half
    does not exist yet. This shows layout and paper proportion only, never a fake result."""
    from PIL import Image
    cw, ch = g["canvas_size"]
    gw, gh = g["gen_size"]
    comp = g["composite_size"]
    m = Image.new("RGB", (cw, ch), (246, 240, 228))
    tile = crop.resize((gw, gh), Image.Resampling.LANCZOS)
    ox, oy = (cw - comp[0]) // 2, (ch - comp[1]) // 2
    m.paste(tile, (ox, oy))
    m.paste(tile, (ox, oy + gh) if g["layout"] == "stack" else (ox + gw, oy))
    m.thumbnail(box, Image.Resampling.LANCZOS)
    return m


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def transfer_prompt(style_id: str) -> str:
    """Medium/texture/constraints only. Subject, scene, composition come from the reference.

    ZImagePromptCompiler.compile() cannot be reused here: its pick() is `override or fallback`,
    so it always emits the registry subject/scene, which would fight the reference image.
    """
    d = ZImageStyleAtlas().get_style(style_id).dimensions
    return (
        f"Repaint this photograph as a {d.medium_style}. "
        f"{d.color_texture[0].upper() + d.color_texture[1:]}. "
        f"{d.constraints[0].upper() + d.constraints[1:]}. "
        "The painted scene fades at its edges into a warm cream sketchbook paper margin."
    )


def base_nodes(prompt: str, src_name: str) -> dict:
    return {
        "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": UNET}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": CLIP, "type": "flux3", "device": "cpu"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": VAE}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["2", 0]}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": "", "clip": ["2", 0]}},
        "6": {"class_type": "LoadImage", "inputs": {"image": src_name}},
        "7": {"class_type": "VAEEncode", "inputs": {"pixels": ["6", 0], "vae": ["3", 0]}},
    }


def tail(wf: dict, sampler: str, seed: int, prefix: str, pos, neg, latent, denoise: float = 1.0) -> dict:
    wf["8"] = {"class_type": "KSampler", "inputs": {
        "model": ["1", 0], "positive": pos, "negative": neg, "latent_image": latent,
        "seed": seed, "steps": STEPS, "cfg": CFG,
        "sampler_name": sampler, "scheduler": "simple", "denoise": denoise}}
    wf["9"] = {"class_type": "VAEDecode", "inputs": {"samples": ["8", 0], "vae": ["3", 0]}}
    wf["10"] = {"class_type": "SaveImage", "inputs": {"images": ["9", 0], "filename_prefix": prefix}}
    return wf


def build_arm(arm: str, prompt: str, src: str, anchor: str, seed: int, prefix: str,
              size: tuple[int, int]) -> dict:
    gw, gh = size
    wf = base_nodes(prompt, src)
    if arm in ("A", "B", "D"):
        wf["11"] = {"class_type": "ReferenceLatent",
                    "inputs": {"conditioning": ["4", 0], "latent": ["7", 0]}}
        pos = ["11", 0]
        if arm == "B":
            wf["13"] = {"class_type": "LoadImage", "inputs": {"image": anchor}}
            wf["14"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["13", 0], "vae": ["3", 0]}}
            wf["15"] = {"class_type": "ReferenceLatent",
                        "inputs": {"conditioning": ["11", 0], "latent": ["14", 0]}}
            pos = ["15", 0]
        wf["12"] = {"class_type": "EmptyFlux2LatentImage",
                    "inputs": {"width": gw, "height": gh, "batch_size": 1}}
        sampler = "er_sde" if arm == "D" else "euler"
        return tail(wf, sampler, seed, prefix, pos, ["5", 0], ["12", 0])
    if arm == "C":
        wf["13"] = {"class_type": "LoadImage", "inputs": {"image": anchor}}
        wf["20"] = {"class_type": "ReferenceMultiLatent", "inputs": {
            "positive": ["4", 0], "negative": ["5", 0], "vae": ["3", 0],
            "resolution": "keep resolution", "images.image0": ["6", 0], "images.image1": ["13", 0]}}
        return tail(wf, "euler", seed, prefix, ["20", 0], ["20", 1], ["20", 2])
    if arm == "E":
        # Counter-example: plain img2img at 0.75, no reference conditioning.
        return tail(wf, "euler", seed, prefix, ["4", 0], ["5", 0], ["7", 0], denoise=0.75)
    raise ValueError(arm)


ARMS = [
    ("A", "single ref + medium text (euler)"),
    ("B", "dual ref: photo + style anchor (euler)"),
    ("C", "ReferenceMultiLatent, both images (euler)"),
    ("E", "plain i2i denoise 0.75 (counter-example)"),
    # D last: er_sde is banned by ADR-033 and may kill the ComfyUI process.
    # Running it last keeps a crash from taking the other arms down with it.
    ("D", "single ref, er_sde control"),
]


def recommend(src: Image.Image, run: Path, megapixels: float,
              crop_top: float = 0.05, crop_left: float = 0.5,
              layout: str = "auto", target: str = "3:4") -> int:
    """No GPU. Compare candidate aspects on this actual source so the frame is chosen, not assumed.

    Tiles are letterboxed (not ImageOps.fit) so each candidate keeps its true shape -- cropping
    them to a common tile would hide exactly the difference being compared.
    """
    from PIL import ImageDraw
    rows = []
    tiles = []
    mocks = []
    for spec in CANDIDATE_ASPECTS:
        g = geometry(src.size, spec, megapixels, crop_top, crop_left, layout, target)
        crop = src.crop(g["crop_box"])
        gw, gh = g["gen_size"]
        cw, ch = g["composite_size"]
        tiles.append((f"{spec}  keep {g['source_area_kept']:.0%}  gen {gw}x{gh}", crop))
        mocks.append((f"{spec}  {g['layout']}  {cw}x{ch}  fill {g['canvas_fill']:.0%}",
                      layout_mock(crop, g)))
        rows.append((spec, g, platform_note(g)))

    box_w, box_h, pad, lab = 420, 420, 18, 34
    cols = 4
    n_rows = -(-len(tiles) // cols)
    canvas = Image.new("RGB", (pad + cols * (box_w + pad), 56 + n_rows * (box_h + lab + pad)), (22, 24, 28))
    draw = ImageDraw.Draw(canvas)
    draw.text((pad, 16), f"ASPECT OPTIONS - source {src.size[0]}x{src.size[1]} - crop_top {crop_top:.0%}",
              fill=(240, 240, 240))
    for i, (label, im) in enumerate(tiles):
        r, c = divmod(i, cols)
        x, y = pad + c * (box_w + pad), 56 + r * (box_h + lab + pad)
        t = im.copy()
        t.thumbnail((box_w, box_h), Image.Resampling.LANCZOS)
        canvas.paste(t, (x + (box_w - t.width) // 2, y + (box_h - t.height) // 2))
        draw.text((x, y + box_h + 6), label, fill=(215, 215, 215))
    board = run / "boards" / "aspect_options.jpg"
    canvas.save(board, quality=92)

    mcanvas = Image.new("RGB", canvas.size, (22, 24, 28))
    mdraw = ImageDraw.Draw(mcanvas)
    mdraw.text((pad, 16), f"CARD LAYOUT MOCK - target {target} - both halves are the source photo",
               fill=(240, 240, 240))
    for i, (label, im) in enumerate(mocks):
        r, c = divmod(i, cols)
        x, y = pad + c * (box_w + pad), 56 + r * (box_h + lab + pad)
        mcanvas.paste(im, (x + (box_w - im.width) // 2, y + (box_h - im.height) // 2))
        mdraw.text((x, y + box_h + 6), label, fill=(215, 215, 215))
    mock_board = run / "boards" / "layout_options.jpg"
    mcanvas.save(mock_board, quality=92)

    lines = ["# 画幅与排布候选（按源图实际画幅计算，未生成）", "",
             f"源图 {src.size[0]}x{src.size[1]} ｜ 预算 {megapixels} MP ｜ crop_top {crop_top:.0%} "
             f"｜ 目标卡片 {target} ｜ layout={layout}", "",
             "| 画幅 | 保留源面积 | 生成尺寸 | 排布 | 拼版 | 纸边画布 | 图像填充 |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    csv = ["aspect,source_area_kept,gen_w,gen_h,layout,composite_w,composite_h,canvas_w,canvas_h,canvas_fill"]
    for spec, g, note in rows:
        gw, gh = g["gen_size"]
        cw, ch = g["composite_size"]
        kw, kh = g["canvas_size"]
        word = "上下" if g["layout"] == "stack" else "左右"
        lines.append(f"| {spec} | {g['source_area_kept']:.0%} | {gw}x{gh} | {word} | {cw}x{ch} | "
                     f"{kw}x{kh} | {g['canvas_fill']:.0%} |")
        csv.append(f"{spec},{g['source_area_kept']},{gw},{gh},{g['layout']},{cw},{ch},{kw},{kh},{g['canvas_fill']}")
    tgt_lines = ["", "## 成品卡片选型（源图零裁切 auto，左右/上下两种排布）", "",
                 "占屏比 = 小红书/抖音信息流里的相对屏幕面积，3:4 竖卡 = 100%。信息流按宽度渲染，"
                 "所以横卡再满幅也只占竖卡的一半——**几何满幅不等于平台最优**。", "",
                 "| 成品卡片 | 排布 | 图像填充 | 纸边 | 首屏占屏 |",
                 "| --- | --- | --- | --- | --- |"]
    for tgt in CANDIDATE_TARGETS:
        for lay in ("side", "stack"):
            g = geometry(src.size, "auto", megapixels, crop_top, crop_left, lay, tgt)
            word = "上下" if lay == "stack" else "左右"
            tgt_lines.append(f"| {tgt} | {word} | {g['canvas_fill']:.0%} | {1 - g['canvas_fill']:.0%} | "
                             f"{g['feed_area']:.0%} |")
    tgt_lines += ["", "首图走 3:4 竖版（占屏最大）；1:1 方卡与 4:3 横卡零裁切、纸边宽阔，"
                  "适合当第二张或轮换排版，不适合当首图。"]
    lines += tgt_lines
    lines += ["", "竖构图源图上下拼会过长，**左右分屏是等价的一等选项**，`--layout side` 强制指定。",
              "`auto` 按目标卡片比例在上下/左右之间选更近的一个；剩余差额由米色纸边画布吸收。",
              "保留面积只说明裁掉多少画面，**不判断主体是否被切**——看图板决定。",
              "选定后用 `--aspect <W:H> --crop-top <0..1> --layout <stack|side>` 跑生成。", "",
              f"裁切图板：`{board}`",
              f"排布示意图板：`{mock_board}`（两半都是原照片，仅示意形状与纸边比例）"]
    (run / "aspect_options.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (run / "aspect_options.csv").write_text("\n".join(csv) + "\n", encoding="utf-8-sig")
    print("\n".join(lines), flush=True)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", default=time.strftime("%Y%m%d_p0"))
    ap.add_argument("--source", required=True)
    ap.add_argument("--anchor", required=True)
    ap.add_argument("--style", default="watercolor")
    ap.add_argument("--seed", type=int, default=137)
    ap.add_argument("--aspect", default="auto",
                    help="'auto' keeps the source frame; or W:H (e.g. 3:2, 4:3, 1:1). Never fixed.")
    ap.add_argument("--megapixels", type=float, default=1.2, help="Generation budget; snapped to /16")
    ap.add_argument("--crop-top", type=float, default=0.5, help="Vertical crop anchor 0..1 (portraits often want ~0.05)")
    ap.add_argument("--crop-left", type=float, default=0.5, help="Horizontal crop anchor 0..1")
    ap.add_argument("--layout", default="auto", choices=["auto", "stack", "side"],
                    help="stack = top/bottom, side = left/right; auto picks the closer fit")
    ap.add_argument("--target", default="3:4",
                    help="Finished card ratio the paper canvas pads to. 3:4 = feed cover (max screen area)")
    ap.add_argument("--recommend", action="store_true",
                    help="No GPU: emit a crop-preview board + geometry table across candidate aspects, then exit")
    ap.add_argument("--arms", default="A,B,C,D,E")
    args = ap.parse_args()

    run = output_location("experiments", "journal_split", args.run_id)
    for sub in ("inputs", "images", "boards"):
        (run / sub).mkdir(parents=True, exist_ok=True)

    src_path, anchor_path = Path(args.source), Path(args.anchor)
    src = Image.open(src_path).convert("RGB")

    if args.recommend:
        return recommend(src, run, args.megapixels, args.crop_top, args.crop_left,
                         args.layout, args.target)

    geo = geometry(src.size, args.aspect, args.megapixels, args.crop_top, args.crop_left,
                   args.layout, args.target)
    gw, gh = geo["gen_size"]
    crop_file = run / "inputs" / f"source_crop_{gw}x{gh}.png"
    src.crop(geo["crop_box"]).resize((gw, gh), Image.Resampling.LANCZOS).save(crop_file)
    print(f"[Geometry] aspect={geo['aspect']} ratio={geo['ratio']} gen={gw}x{gh} "
          f"kept={geo['source_area_kept']:.0%} -> {platform_note(geo)}", flush=True)
    anchor_file = run / "inputs" / "style_anchor.png"
    shutil.copyfile(anchor_path, anchor_file)

    src_name = f"jsplit_{args.run_id}_src.png"
    anchor_name = f"jsplit_{args.run_id}_anchor.png"
    shutil.copyfile(crop_file, produce.COMFY_INPUT / src_name)
    shutil.copyfile(anchor_file, produce.COMFY_INPUT / anchor_name)

    prompt = transfer_prompt(args.style)
    (run / "inputs" / "transfer_prompt.txt").write_text(prompt, encoding="utf-8")
    print(f"[Prompt] {prompt}\n", flush=True)

    if not produce.check_comfy_live():
        raise RuntimeError("ComfyUI offline")

    cases = []
    for arm, desc in ARMS:
        if arm not in args.arms.split(","):
            continue
        prefix = f"jsplit_{args.run_id}_{arm}"
        wf = build_arm(arm, prompt, src_name, anchor_name, args.seed, prefix, (gw, gh))
        wf_json = json.dumps(wf, sort_keys=True, ensure_ascii=False)
        rec = {"arm": arm, "desc": desc, "seed": args.seed, "size": [gw, gh],
               "geometry": geo, "steps": STEPS, "cfg": CFG, "style_id": args.style,
               "workflow_sha256": hashlib.sha256(wf_json.encode()).hexdigest(),
               "workflow": wf, "source_sha256": sha256(crop_file),
               "anchor_sha256": sha256(anchor_file)}
        (run / "inputs" / f"arm_{arm}_workflow.json").write_text(wf_json, encoding="utf-8")
        print(f"[{arm}] {desc} ... submitting", flush=True)
        t0 = time.time()
        try:
            pid = produce.submit_workflow(wf)
            rec["prompt_id"] = pid
            hist = produce.wait_for_completion(pid)
            imgs = produce.retrieve_output_images(hist)
            if not imgs:
                raise RuntimeError("no output images")
            dst = run / "images" / f"arm_{arm}.png"
            shutil.copyfile(imgs[-1], dst)
            rec.update(status="OK", elapsed_s=round(time.time() - t0, 1),
                       image=str(dst), image_sha256=sha256(dst))
            print(f"[{arm}] OK {rec['elapsed_s']}s -> {dst.name}", flush=True)
        except Exception as exc:
            rec.update(status="FAILED", elapsed_s=round(time.time() - t0, 1), error=str(exc)[:1500])
            print(f"[{arm}] FAILED: {exc}", flush=True)
        cases.append(rec)
        (run / "cases.json").write_text(json.dumps(cases, ensure_ascii=False, indent=2), encoding="utf-8")

    tiles = [("SOURCE (photo)", crop_file), ("STYLE ANCHOR", anchor_file)]
    for c in cases:
        if c.get("image"):
            tiles.append((f"{c['arm']} - {c['desc']}", Path(c["image"])))
    board = run / "boards" / "p0_contact_sheet.jpg"
    if len(tiles) > 2:
        build_contact_sheet(tiles, board, f"JOURNAL SPLIT P0 - {args.style} - seed {args.seed}",
                            tile_size=(560, max(1, int(round(560 / geo["ratio"])))), cols=3)

    cols = ["case_id", "arm", "seed", "status", "elapsed_s", "workflow_sha256", "prompt_id",
            "pose_lock", "medium_purity", "paper_margin", "identity", "hard_fail", "notes"]
    lines = [",".join(cols)]
    for c in cases:
        lines.append(",".join([args.run_id, c["arm"], str(c["seed"]), c["status"],
                               str(c.get("elapsed_s", "")), c["workflow_sha256"][:16],
                               c.get("prompt_id", ""), "", "", "", "", "", ""]))
    (run / "scores.csv").write_text("\n".join(lines) + "\n", encoding="utf-8-sig")

    ok = sum(1 for c in cases if c["status"] == "OK")
    rep = [f"# JOURNAL SPLIT P0 探针 · {args.run_id}", "",
           f"风格 `{args.style}` ｜ seed {args.seed} ｜ {gw}x{gh}（aspect={geo['aspect']}）｜ {STEPS} 步 ｜ CFG {CFG}", "",
           f"成功 {ok}/{len(cases)}。评分列全部留空，**待人工审美放行**。", "",
           "| 臂 | 说明 | 状态 | 耗时 |", "| --- | --- | --- | --- |"]
    for c in cases:
        rep.append(f"| {c['arm']} | {c['desc']} | {c['status']} | {c.get('elapsed_s','-')} s |")
    rep += ["", "## 画幅与排布",
            f"- 源图 {src.size[0]}x{src.size[1]} → 裁切保留 {geo['source_area_kept']:.0%} 面积，生成 {gw}x{gh}。",
            f"- {platform_note(geo)}。",
            f"- 首屏占屏 {geo['feed_area']:.0%}（3:4 竖卡 = 100%）。横卡满幅也只占竖卡一半，"
            "几何最优与平台最优要分开判。",
            "- 画幅与排布都不写死：`--aspect auto` 零裁切，`--layout side` 左右分屏，"
            "`--target` 决定纸边画布比例；`--recommend` 出候选对照板供人工选。",
            "", "## 未测量",
            "- 峰值显存未采集（不臆造）。",
            "- 审美全部未判定，见 scores.csv 空列。",
            "", f"图板：`{board}`"]
    (run / "report.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    print(f"\n[DONE] {ok}/{len(cases)} ok. Board: {board}", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())