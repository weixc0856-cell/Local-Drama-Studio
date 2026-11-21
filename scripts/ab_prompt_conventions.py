"""A/B: a circulated Chinese portrait prompt vs our Z-Image conventions.

Three arms, identical seed and canvas (native 3:4), so each pair isolates one
variable:
  original_cn  the pasted prompt verbatim, negative block included
  literal_en   faithful English translation, same structure and adjectives
                 original_cn -> literal_en isolates the LANGUAGE variable
  rewritten    our conventions: positives only, exclusions phrased positively,
               concrete hand/arm placement and material contrast kept,
               adjective stacking dropped
                 literal_en -> rewritten isolates the CONVENTION variable

The negative block is carried for fidelity on the first two arms. At CFG 1.0
ComfyUI sets uncond_ = None (comfy/samplers.py:610), so it is never evaluated;
that is a property of the engine, not a difference between the arms.

Each arm: native base -> ESRGAN+refine 2K. Run in background after the GPU is free.
"""

from __future__ import annotations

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

BASE = (768, 1024)      # exact 3:4
TARGET = (1536, 2048)   # exact 3:4, 2K
SEED = 20268301
FOCUS = (0.50, 0.22)    # face sits high in a mid-thigh crop
FOV_FRAC = 0.10
TILE = 320

ORIGINAL_CN = (
    "【构图镜头】原生3:4竖构图，75mm中长焦镜头，电影级中景构图（大腿中上部起裁），面部与眼神为绝对视觉焦点。"
    "【人物设定】25岁绝美东亚女性，优雅椭圆脸庞，深邃杏仁眼，明亮自然白皙肌肤，柔和玫瑰色薄唇，纤细窄肩与修长脖颈，深棕色长发。"
    "【服装造型】烟熏蓝与香槟象牙色丝绸高定，贴合自然曲线的紧身上衣，腰部柔和收束，优雅领口与流动半透明叠层。面料轻柔顺应身形，垂坠出柔软无重感褶皱。"
    "【姿态场景】立于深炭灰色火山岩之间，岩石粗糙棱角面形成强烈雕塑感背景。身体微侧向岩石，面部自然正对镜头，目光平静坚定直视前方。神情自信沉静，微妙诱人，温暖而果断，带一丝了然浅笑。头颈肩自然对齐无夸张扭转。右臂自然伸向旁侧岩石，右手轻搁岩面，五指依岩形自然舒展，手腕放松比例准确。左臂垂落身侧，左手隐约可见于丝绸映衬下。微风吹拂礼服外层，岩石静止不动。"
    "【光影色彩】单一干净侧向光源精准照亮面颊、锁骨与丝绸，揭示逼真皮肤纹理与薄纱细节。深冷岩石阴影与暖调皮肤高光形成极致明暗对照。大气通透，克制胶片颗粒。"
    "【风格材质】极致材质对比：精致发光丝绸 vs 粗犷静止火山岩。直接情感连接，难忘凝视感。当代东方电影奢华时尚摄影质感。"
    "【约束要求】单张独立3:4原生图像，无拼贴，无排版/文字，无水印，无生硬HDR。"
)

NEGATIVE_CN = (
    "面料重叠混乱，深色丝带横穿前景，生硬HDR感，过度磨皮，塑料皮肤，扁平光影，刺眼高光，死黑阴影，"
    "乱码文字，水印，LOGO，拼贴，肩颈比例失调，手指畸形/多余关节，发际线杂乱，现代物品，对称构图，"
    "饱和度过高，硬边裁切，飘带断裂，岩石结构扭曲，手部穿帮"
)

LITERAL_EN = (
    "[Composition] Native 3:4 vertical framing, 75mm medium telephoto lens, cinematic medium shot "
    "cropped from the upper-middle thigh, face and gaze as the absolute visual focus. "
    "[Character] A stunningly beautiful 25-year-old East Asian woman, elegant oval face, deep almond "
    "eyes, bright naturally fair skin, soft rose thin lips, slender narrow shoulders and a long neck, "
    "deep brown long hair. "
    "[Wardrobe] Smoke-blue and champagne-ivory silk haute couture, a fitted top following natural "
    "curves, softly cinched at the waist, elegant neckline and flowing semi-transparent layers. The "
    "fabric follows the body gently, falling in soft weightless folds. "
    "[Pose and scene] Standing among deep charcoal volcanic rocks, their rough angular faces forming "
    "a strongly sculptural background. Body angled slightly toward the rock, face naturally square to "
    "the lens, gaze calm and firm looking straight ahead. Confident and composed, subtly alluring, "
    "warm yet decisive, with a trace of a knowing smile. Head, neck and shoulders naturally aligned "
    "without exaggerated twist. Right arm extends naturally to the rock beside her, right hand resting "
    "lightly on the rock face, five fingers spread naturally along its contour, wrist relaxed and "
    "correctly proportioned. Left arm falls at her side, left hand faintly visible against the silk. "
    "A breeze stirs the outer layer of the gown, the rocks stay motionless. "
    "[Light and color] A single clean side light precisely illuminates cheek, collarbone and silk, "
    "revealing lifelike skin texture and sheer fabric detail. Deep cool rock shadows against warm skin "
    "highlights form an extreme chiaroscuro. Atmospheric clarity, restrained film grain. "
    "[Style and material] Ultimate material contrast: refined luminous silk versus rugged static "
    "volcanic rock. Direct emotional connection, an unforgettable gaze. Contemporary Oriental cinematic "
    "luxury fashion photography quality. "
    "[Constraints] A single standalone native 3:4 image, no collage, no typography or text, no "
    "watermark, no harsh HDR."
)

NEGATIVE_EN = (
    "chaotic overlapping fabric, dark ribbon crossing the foreground, harsh HDR look, over-smoothed "
    "skin, plastic skin, flat lighting, glaring highlights, crushed dead blacks, garbled text, "
    "watermark, logo, collage, disproportionate shoulders and neck, deformed fingers or extra joints, "
    "messy hairline, modern objects, symmetrical composition, oversaturation, hard-edge cropping, "
    "broken ribbons, distorted rock structure, malformed hands"
)

# Our conventions: observable physical facts instead of adjective stacking,
# exclusions phrased positively, hand/arm placement and material contrast kept.
REWRITTEN = (
    "A contemporary East Asian cinematic fashion photograph of a 25-year-old woman with a natural "
    "oval face, dark almond eyes, authentic translucent skin with fine visible micro-pores, soft rose "
    "lips, slender narrow shoulders and a long neck, deep brown long hair. She stands among deep "
    "charcoal volcanic rocks whose rough angular faces form a sculptural backdrop. Native 3:4 vertical "
    "framing on a 75mm short telephoto lens, medium shot cropped at mid-thigh, her face and gaze "
    "carrying the focal weight. Her body angles slightly toward the rock while her face turns squarely "
    "to the lens, eyes steady and direct, a calm closed-lip half smile. Head, neck and shoulders stay "
    "in natural alignment. Her right arm extends to the rock beside her, right palm resting lightly on "
    "the stone with all five fingers spread along its contour and the wrist relaxed. Her left arm hangs "
    "at her side, left hand partly visible against the silk. She wears a fitted smoke-blue and "
    "champagne-ivory silk couture top following her natural curves, softly cinched at the waist, with a "
    "flowing translucent outer layer falling in weightless folds; a light breeze lifts the outer layer "
    "while the rock stays still. One clean side light rakes across her cheekbone, collarbone and the "
    "silk, revealing real skin texture and the weave of the sheer overlay. Deep cool rock shadows sit "
    "against warm skin highlights. Luminous fine silk against coarse static volcanic stone. Clear air, "
    "restrained film grain, a clean frame without graphic overlays."
)

ARMS = [
    ("original_cn", ORIGINAL_CN, NEGATIVE_CN),
    ("literal_en", LITERAL_EN, NEGATIVE_EN),
    ("rewritten", REWRITTEN, ""),
]


def txt2img(positive: str, negative: str, seed: int, prefix: str) -> dict:
    """Production Z-Image graph, with the negative node addressable."""
    raw = (REPO_ROOT / "workflows" / "z_image_turbo_api.json").read_text(encoding="utf-8")
    for k, v in {
        "{{positive_prompt}}": json.dumps(positive, ensure_ascii=False)[1:-1],
        "{{width}}": str(BASE[0]), "{{height}}": str(BASE[1]),
        "{{seed}}": str(seed), "{{steps}}": "8", "{{cfg}}": "1.0",
        "{{sampler_name}}": "euler", "{{scheduler}}": "simple",
        "{{filename_prefix}}": prefix,
    }.items():
        raw = raw.replace(k, v)
    wf = json.loads(raw)
    wf["5"]["inputs"]["text"] = negative
    return wf


def run_arm(tag: str, positive: str, negative: str, run_dir: Path) -> dict:
    adir = run_dir / tag
    adir.mkdir(parents=True, exist_ok=True)
    (adir / "positive.txt").write_text(positive, encoding="utf-8")
    (adir / "negative.txt").write_text(negative, encoding="utf-8")
    print(f"\n########## {tag} ##########", flush=True)

    base_path = adir / "base.png"

    def gen(d: Path) -> Path:
        pid = produce.submit_workflow(txt2img(positive, negative, SEED, f"ab_{tag}"))
        hist = produce.wait_for_completion(pid, timeout=1800)
        outs = produce.retrieve_output_images(hist)
        if not outs:
            raise RuntimeError("no output image in history")
        shutil.copy(outs[0], base_path)
        return base_path

    base_rec = probe.run_arm("base", gen, adir)
    if not base_rec["ok"]:
        return {"arm": tag, "base": None, "records": [base_rec]}

    def refine(d: Path) -> Path:
        staged = produce.COMFY_INPUT / f"ab_{tag}_base.png"
        shutil.copy(base_path, staged)
        wf = probe.refine_workflow(staged.name, TARGET[0], TARGET[1], False,
                                   prompt=positive, seed=SEED)
        pid = produce.submit_workflow(wf)
        hist = produce.wait_for_completion(pid, timeout=2400)
        outs = produce.retrieve_output_images(hist)
        if not outs:
            raise RuntimeError("no output image in history")
        dst = adir / "esrgan_2k.png"
        shutil.copy(outs[0], dst)
        return dst

    if produce.check_comfy_live():
        rec = probe.run_arm("esrgan_2k", refine, adir)
    else:
        rec = {"arm": "esrgan_2k", "ok": False, "seconds": 0.0, "path": None,
               "size": None, "bytes": None, "error": "SKIPPED: ComfyUI unreachable"}
        print("  esrgan_2k SKIPPED: ComfyUI unreachable", flush=True)

    records = [rec]
    result = {"arm": tag, "base": str(base_path), "base_record": base_rec,
              "records": records}
    (adir / "results.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    probe.build_board(records, base_path, adir / "board.png",
                      focus=FOCUS, fov_frac=FOV_FRAC, anchor_label="base")
    return result


def cross_sheet(results: list[dict], path: Path) -> None:
    """Rows = arms, cols = base crop / 2K crop / 2K native 1:1."""
    rows = [r for r in results if r.get("base")]
    if not rows:
        return
    pad, label_h, head_h, left = 14, 26, 34, 170
    width = left + pad + 3 * (TILE + pad)
    height = head_h + pad + len(rows) * (label_h + TILE + pad)
    canvas = Image.new("RGB", (width, height), (18, 18, 20))
    draw = ImageDraw.Draw(canvas)
    f, fs = probe.load_font(17), probe.load_font(13)
    for j, name in enumerate(("base 768x1024", "refine 2K (same FOV)", "refine 2K native 1:1")):
        draw.text((left + pad + j * (TILE + pad), pad), name, font=f, fill=(240, 240, 240))

    for i, r in enumerate(rows):
        y = head_h + pad + i * (label_h + TILE + pad)
        draw.text((pad, y), r["arm"], font=f, fill=(240, 240, 240))
        ok = {x["arm"]: x for x in r["records"] if x["ok"]}
        if "esrgan_2k" in ok:
            draw.text((pad, y + 24), f"{ok['esrgan_2k']['seconds']}s", font=fs, fill=(200, 180, 120))
        base = Image.open(r["base"]).convert("RGB")
        two = Image.open(ok["esrgan_2k"]["path"]).convert("RGB") if "esrgan_2k" in ok else None

        for j, (im, native) in enumerate(((base, False), (two, False), (two, True))):
            x = left + pad + j * (TILE + pad)
            if im is None:
                draw.rectangle([x, y + label_h, x + TILE, y + label_h + TILE], outline=(90, 60, 60))
                continue
            W, H = im.size
            cx, cy = FOCUS[0] * W, FOCUS[1] * H
            if native:
                h = TILE // 2
                box = (int(cx - h), int(cy - h), int(cx + h), int(cy + h))
                tile = im.crop(box)
                if tile.size != (TILE, TILE):
                    tile = tile.resize((TILE, TILE), Image.Resampling.NEAREST)
            else:
                fov = FOV_FRAC * W
                box = (int(cx - fov / 2), int(cy - fov / 2), int(cx + fov / 2), int(cy + fov / 2))
                tile = im.crop(box).resize((TILE, TILE), Image.Resampling.LANCZOS)
            canvas.paste(tile, (x, y + label_h))
    path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(path, "PNG")
    print(f"cross-arm sheet: {path}", flush=True)


def main() -> None:
    run_dir = (produce.OUTPUT_ROOT / "experiments" / "prompt_ab_3x4"
               / datetime.now().strftime("%Y%m%d_%H%M%S"))
    run_dir.mkdir(parents=True, exist_ok=True)
    produce.COMFY_INPUT.mkdir(parents=True, exist_ok=True)
    print(f"run dir: {run_dir}\nseed {SEED}  {BASE} -> {TARGET}", flush=True)

    results = []
    for tag, pos, neg in ARMS:
        if not produce.check_comfy_live():
            print(f"{tag} SKIPPED: ComfyUI unreachable", flush=True)
            results.append({"arm": tag, "base": None, "records": []})
            continue
        t0 = time.time()
        try:
            results.append(run_arm(tag, pos, neg, run_dir))
        except Exception as exc:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            results.append({"arm": tag, "base": None, "records": [],
                            "error": f"{type(exc).__name__}: {exc}"})
        print(f"  arm total {round(time.time() - t0, 1)}s", flush=True)
        (run_dir / "results.json").write_text(
            json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = ["# Prompt A/B — native 3:4", "",
             f"Seed {SEED}, base {BASE[0]}x{BASE[1]} -> 2K {TARGET[0]}x{TARGET[1]}", "",
             "| arm | base ok | base s | 2K ok | 2K s | error |", "|---|---|---|---|---|---|"]
    for r in results:
        recs = {x["arm"]: x for x in r.get("records", [])}
        b, e = r.get("base_record") or {}, recs.get("esrgan_2k", {})
        lines.append(f"| {r['arm']} | {'yes' if b.get('ok') else 'NO'} | {b.get('seconds', '-')} | "
                     f"{'yes' if e.get('ok') else 'NO'} | {e.get('seconds', '-')} | "
                     f"{r.get('error') or e.get('error') or ''} |")
    (run_dir / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    cross_sheet(results, run_dir / "boards" / "cross_arm.png")
    print("\n" + "\n".join(lines), flush=True)


if __name__ == "__main__":
    main()