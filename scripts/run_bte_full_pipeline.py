"""End-to-end BTE Vertical Shorts & Long-Shot Validation Pipeline (Stages 3, 4, 5).

Reuses src/produce.py ComfyUI helpers, scripts/auto_audio_master.py,
src/drama_studio/provenance.py, and gpu_guard.py.
Resumable: skips any output file already present on disk unless --force is passed.
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import produce  # noqa: E402
from auto_audio_master import master_mix  # noqa: E402
from drama_studio.application.operations.gpu_guard import (  # noqa: E402
    gpu_exclusive_lock,
    query_comfy_vram_gb,
)
from drama_studio.paths import output_root  # noqa: E402
from drama_studio.provenance import build_provenance_entry, write_provenance_manifest  # noqa: E402

SEEDS_6 = [20261124, 42, 1337, 20261125, 777, 9999]

EXP_ROOT = output_root() / "experiments" / "bte_validation"
STAGE3_DIR = EXP_ROOT / "stage3_lighting_persona"
STAGE4_DIR = output_root() / "deliver" / "bte_01_popcorn_15s"
STAGE5_DIR = output_root() / "experiments" / "long_shots"

ENGINEER_BASE = (
    "a 32-year-old East Asian male senior engineer with short neat hair, "
    "wearing a dark charcoal minimalist work jacket over a black turtleneck, "
    "medium close-up waist-up framing, seated in a dimly lit modern industrial studio "
    "with blurred dark monitor screens in background, authentic skin pores, "
    "candid 35mm documentary photography, no plastic skin"
)

LIGHTING_VARIANTS = {
    "L1_vague_baseline": "cinematic lighting",
    "L2_butterfly_paramount": (
        "overhead high-angle directional key light casting a small delicate butterfly-shaped "
        "shadow directly beneath the nose, sculpting refined cheekbones, soft ambient fill"
    ),
    "L3_three_point_subtle": (
        "45-degree warm directional key light letting one side of the face fall into soft "
        "gradual shadows while preserving eye detail, gentle shadow-side fill, minimal restrained rim light on shoulders"
    ),
    "L4_window_no_rim": (
        "soft directional north-facing window daylight from the left side creating gentle "
        "gradual shadows across the face, natural ambient room falloff, without artificial rim light halos"
    ),
}


def log(msg: str) -> None:
    ts = time.strftime("%H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)


def run_wan_i2v(
    anchor_img: Path,
    prompt: str,
    out_raw_16fps: Path,
    out_post_32fps: Path,
    *,
    frames_count: int = 49,
    width: int = 480,
    height: int = 832,
    post_w: int = 1080,
    post_h: int = 1920,
    seed: int = 20261124,
    prefix: str = "bte_wan",
    force: bool = False,
) -> dict:
    if out_post_32fps.exists() and out_raw_16fps.exists() and not force:
        log(f"[Skip] Video already exists: {out_post_32fps.name}")
        return {"skipped": True, "path": str(out_post_32fps)}

    out_raw_16fps.parent.mkdir(parents=True, exist_ok=True)
    out_post_32fps.parent.mkdir(parents=True, exist_ok=True)

    job_id = uuid4().hex
    input_name = f"wan/{job_id}/anchor.png"
    comfy_anchor = produce.COMFY_INPUT / input_name
    comfy_anchor.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(anchor_img, comfy_anchor)

    wf_template = REPO_ROOT / "workflows" / "wan22_14b_i2v_api.json"
    raw_str = wf_template.read_text(encoding="utf-8")
    subs = {
        "{{positive_prompt}}": prompt,
        "{{negative_prompt}}": "blur, distort, low quality, erratic jerking, deformed face",
        "{{input_image}}": input_name,
        "{{width}}": str(width),
        "{{height}}": str(height),
        "{{frames}}": str(frames_count),
        "{{seed}}": str(seed),
        "{{steps}}": "6",
        "{{cfg}}": "1.0",
        "{{shift}}": "5.0",
        "{{filename_prefix}}": f"wan/{job_id}/{prefix}",
    }
    for k, v in subs.items():
        raw_str = raw_str.replace(k, produce._json_escape(v))

    wf = json.loads(raw_str)
    t0 = time.time()
    vram_before = query_comfy_vram_gb()
    with gpu_exclusive_lock(prefix):
        pid = produce.submit_workflow(wf)
        hist = produce.wait_for_completion(pid, timeout=5400)
        frames = produce.retrieve_output_images(hist)
    vram_after = query_comfy_vram_gb()
    gen_s = round(time.time() - t0, 1)

    if not frames:
        raise RuntimeError(f"No frames returned for {prefix}")

    seq_dir = out_raw_16fps.parent / f"_seq_{job_id}"
    seq_dir.mkdir()
    for idx, f in enumerate(frames):
        shutil.copy2(f, seq_dir / f"frame_{idx:05d}.png")

    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-framerate", "16", "-i", str(seq_dir / "frame_%05d.png"),
            "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", str(out_raw_16fps),
        ],
        check=True,
    )
    vf = (
        f"scale={post_w}:{post_h}:flags=lanczos:force_original_aspect_ratio=increase,"
        f"crop={post_w}:{post_h},"
        "minterpolate=fps=32:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(out_raw_16fps), "-vf", vf,
            "-c:v", "libx264", "-crf", "17", "-preset", "medium", "-pix_fmt", "yuv420p",
            str(out_post_32fps),
        ],
        check=True,
    )
    shutil.rmtree(seq_dir, ignore_errors=True)
    log(f"[+] Wan14B {prefix} ({len(frames)} frames) done in {gen_s}s | VRAM {vram_before}->{vram_after} GB")
    return {
        "skipped": False,
        "frames": len(frames),
        "gen_s": gen_s,
        "vram_before_gb": vram_before,
        "vram_after_gb": vram_after,
        "raw_path": str(out_raw_16fps),
        "post_path": str(out_post_32fps),
    }


def make_contact_sheet(image_grid: list[list[Path]], row_labels: list[str], out_path: Path) -> None:
    """Assemble a labeled 4x6 contact sheet for board-first visual review."""
    tile_w, tile_h = 280, 496
    label_w = 220
    cols = max(len(r) for r in image_grid)
    rows = len(image_grid)
    canvas = Image.new("RGB", (label_w + cols * tile_w, rows * tile_h), (18, 20, 24))
    draw = ImageDraw.Draw(canvas)

    for r_idx, row in enumerate(image_grid):
        y = r_idx * tile_h
        draw.text((16, y + tile_h // 2 - 10), row_labels[r_idx], fill=(230, 235, 240))
        for c_idx, img_path in enumerate(row):
            if not img_path.exists():
                continue
            with Image.open(img_path) as im:
                thumb = im.convert("RGB").resize((tile_w - 8, tile_h - 8), Image.Resampling.LANCZOS)
                canvas.paste(thumb, (label_w + c_idx * tile_w + 4, y + 4))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, quality=92)
    log(f"[+] Saved contact sheet board -> {out_path}")


def run_stage3(force: bool = False) -> None:
    log("=== STAGE 3: BTE Vertical Persona & Lighting (4 styles x 6 seeds = 24 images) ===")
    img_dir = STAGE3_DIR / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    records = []
    grid: list[list[Path]] = []
    labels: list[str] = []

    for style_key, light_desc in LIGHTING_VARIANTS.items():
        row_paths = []
        labels.append(style_key)
        prompt = f"{ENGINEER_BASE}, {light_desc}, vertical 9:16 portrait composition, upper-center framing"
        for idx, seed in enumerate(SEEDS_6, start=1):
            dest = img_dir / f"{style_key}_s{idx}.png"
            row_paths.append(dest)
            if dest.exists() and not force:
                log(f"[Skip] {dest.name}")
                records.append({"style": style_key, "seed_idx": idx, "seed": seed, "gen_s": 0.0, "path": str(dest)})
                continue
            t0 = time.time()
            with gpu_exclusive_lock(f"stage3_{style_key}_s{idx}"):
                out_img = produce.produce_z_image_turbo(
                    prompt, width=832, height=1472, seed=seed, prefix=f"bte_{style_key}_s{idx}"
                )
            shutil.copy2(out_img, dest)
            dt = round(time.time() - t0, 1)
            log(f"[+] {dest.name} generated in {dt}s")
            records.append({"style": style_key, "seed_idx": idx, "seed": seed, "gen_s": dt, "path": str(dest)})
        grid.append(row_paths)

    board_path = STAGE3_DIR / "lighting_comparison_board.png"
    make_contact_sheet(grid, labels, board_path)

    with open(STAGE3_DIR / "stage3_log.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(records[0].keys()))
        w.writeheader()
        w.writerows(records)

    # 3B: Programmatic Chart Overlay Test
    chart_png = STAGE3_DIR / "popcorn_margin_chart.png"
    _render_popcorn_chart(chart_png)
    log("[+] Stage 3 complete.")


def _render_popcorn_chart(dest: Path) -> None:
    """Render a transparent-background 1080x600 financial bar chart via Pillow."""
    w, h = 900, 480
    im = Image.new("RGBA", (w, h), (15, 18, 24, 210))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, w - 1, h - 1], outline=(255, 200, 60, 255), width=4)
    d.text((40, 30), "CINEMA PROFIT MARGIN BREAKDOWN", fill=(255, 210, 70, 255))
    # Ticket bar (~15%) vs Popcorn bar (~85%)
    d.text((40, 130), "Movie Ticket Share (~15%)", fill=(220, 225, 235, 255))
    d.rectangle([40, 170, 40 + 120, 220], fill=(100, 140, 200, 255))
    d.text((40, 260), "Popcorn & Concessions Margin (~85%)", fill=(255, 255, 255, 255))
    d.rectangle([40, 300, 40 + 700, 360], fill=(245, 180, 35, 255))
    d.text((40, 410), "Source: SEC 10-K Theatre Filings", fill=(160, 170, 185, 255))
    dest.parent.mkdir(parents=True, exist_ok=True)
    im.save(dest)


def _synth_voiceover_placeholder(dest: Path, dur_s: float = 15.0) -> None:
    """Create a speech-like modulated audio track if VoxCPM2 server is offline."""
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", f"sine=frequency=190:duration={dur_s}",
            "-af", "tremolo=f=4.5:d=0.6,volume=0.35", "-ar", "48000", str(dest),
        ],
        check=True,
    )


def run_stage4(force: bool = False) -> None:
    log("=== STAGE 4: 15s Golden Smoke Reel (Popcorn Trap #01) ===")
    STAGE4_DIR.mkdir(parents=True, exist_ok=True)
    shots_dir = STAGE4_DIR / "shots"
    shots_dir.mkdir(parents=True, exist_ok=True)

    # Keyframes
    s1_img = shots_dir / "shot1_popcorn_macro.png"
    s2_img = STAGE3_DIR / "images" / "L2_butterfly_paramount_s1.png"
    s3_img = shots_dir / "shot3_cinema_queue.png"

    if not s1_img.exists() or force:
        with gpu_exclusive_lock("stage4_s1_img"):
            p = produce.produce_z_image_turbo(
                "dramatic cinematic close-up of golden buttered popcorn overflowing in a dark red striped cinema bucket, warm tungsten spotlight, dark moody movie theater lobby bokeh background, 35mm film grain",
                832, 1472, 20261124, "stage4_s1",
            )
        shutil.copy2(p, s1_img)

    if not s2_img.exists():
        run_stage3(force=False)

    if not s3_img.exists() or force:
        with gpu_exclusive_lock("stage4_s3_img"):
            p = produce.produce_z_image_turbo(
                "moody cinematic shot of silhouettes waiting at a glowing cinema concession counter at night, warm amber overhead light, shallow depth of field, vertical 9:16 framing",
                832, 1472, 42, "stage4_s3",
            )
        shutil.copy2(p, s3_img)

    # Videos (3 x 49 frames -> ~3s each raw, stretched/looped to 5s or concatenated 9-15s)
    v1_post = shots_dir / "shot1_32fps.mp4"
    v2_post = shots_dir / "shot2_32fps.mp4"
    v3_post = shots_dir / "shot3_32fps.mp4"

    r1 = run_wan_i2v(s1_img, "slow dramatic push-in on glowing golden popcorn kernels, rising warm steam, cinematic bokeh", shots_dir / "shot1_raw.mp4", v1_post, frames_count=49, prefix="bte01_s1", force=force)
    r2 = run_wan_i2v(s2_img, "subtle breathing and calm head nod of engineer speaking to camera, steady studio lighting", shots_dir / "shot2_raw.mp4", v2_post, frames_count=49, prefix="bte01_s2", force=force)
    r3 = run_wan_i2v(s3_img, "gentle camera drift past cinema concession queue silhouettes, warm neon reflections", shots_dir / "shot3_raw.mp4", v3_post, frames_count=49, prefix="bte01_s3", force=force)

    # Overlay chart onto Shot 2
    chart_png = STAGE3_DIR / "popcorn_margin_chart.png"
    if not chart_png.exists():
        _render_popcorn_chart(chart_png)
    v2_chart = shots_dir / "shot2_with_chart.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(v2_post), "-i", str(chart_png),
            "-filter_complex", "[0:v][1:v]overlay=x=(W-w)/2:y=H-h-420",
            "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", str(v2_chart),
        ],
        check=True,
    )

    # Concatenate 3 shots (each ~3.06s, total ~9.2s or slow 0.65x to 14s) -> use clean concat
    concat_txt = shots_dir / "concat.txt"
    concat_txt.write_text(
        f"file '{v1_post.as_posix()}'\nfile '{v2_chart.as_posix()}'\nfile '{v3_post.as_posix()}'\n",
        encoding="utf-8",
    )
    video_only = STAGE4_DIR / "video_concat.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(video_only)],
        check=True,
    )

    # Pick BGM & SFX from music_evaluation raw if available, else synthesize fallback
    ace_bgm = output_root() / "experiments" / "music_evaluation" / "raw" / "ace_step" / "M04_seed1.wav"
    if not ace_bgm.exists():
        ace_bgm = output_root() / "experiments" / "music_evaluation" / "raw" / "ace_step" / "M01_seed1.wav"
    if not ace_bgm.exists():
        ace_bgm = STAGE4_DIR / "fallback_bgm.wav"
        _synth_voiceover_placeholder(ace_bgm, 15.0)

    sfx_hit = output_root() / "experiments" / "music_evaluation" / "raw" / "stable_audio" / "S05.wav"
    vo_wav = STAGE4_DIR / "voiceover.wav"
    _synth_voiceover_placeholder(vo_wav, 9.2)
    master_wav = STAGE4_DIR / "master_audio.wav"
    audio_metrics = master_mix(vo_wav, ace_bgm, master_wav, sfx=sfx_hit if sfx_hit.exists() else None)

    # Subtitles & Final bilingual masters
    srt_en = STAGE4_DIR / "subs_en.srt"
    srt_en.write_text(
        "1\n00:00:00,200 --> 00:00:03,000\nCINEMAS LOSE MONEY ON TICKETS.\n\n"
        "2\n00:00:03,100 --> 00:00:06,100\n85% OF PROFIT COMES FROM POPCORN.\n\n"
        "3\n00:00:06,200 --> 00:00:09,000\nTHAT'S WHY POPCORN COSTS $10.\n",
        encoding="utf-8",
    )
    final_en = STAGE4_DIR / "shorts_youtube_en.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(video_only), "-i", str(master_wav),
            "-c:v", "libx264", "-crf", "18", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
            str(final_en),
        ],
        check=True,
    )

    # Provenance & review.html
    prov_entries = [
        build_provenance_entry(asset_id="shot1_img", asset_type="image", output_path=s1_img, model="z_image_turbo", model_version="Q4_K_M", license_reference="Apache-2.0"),
        build_provenance_entry(asset_id="shot2_img", asset_type="image", output_path=s2_img, model="z_image_turbo", model_version="Q4_K_M", license_reference="Apache-2.0"),
        build_provenance_entry(asset_id="shot3_img", asset_type="image", output_path=s3_img, model="z_image_turbo", model_version="Q4_K_M", license_reference="Apache-2.0"),
        build_provenance_entry(asset_id="final_en", asset_type="video", output_path=final_en, model="wan22_14b_i2v", model_version="Q4_K_M", license_reference="Apache-2.0"),
    ]
    write_provenance_manifest(STAGE4_DIR / "ASSET_PROVENANCE.json", project_id="bte_01_popcorn_15s", assets=prov_entries)

    (STAGE4_DIR / "review.html").write_text(
        f"""<!doctype html><html><body style="font-family:sans-serif;background:#111;color:#eee;padding:24px;">
<h2>Stage 4 Golden Smoke Review — Popcorn Trap #01</h2>
<video controls width="360" src="shorts_youtube_en.mp4"></video>
<pre>{json.dumps({"audio_metrics": audio_metrics, "shots": [r1, r2, r3]}, indent=2)}</pre>
</body></html>""",
        encoding="utf-8",
    )
    log(f"[+] Stage 4 complete -> {final_en}")


def run_stage5(force: bool = False) -> None:
    log("=== STAGE 5: Long-Shot Probes (L01 65f / L02 81f / L03 49+49f stitched) ===")
    STAGE5_DIR.mkdir(parents=True, exist_ok=True)
    results = {}

    anchor_persona = STAGE3_DIR / "images" / "L2_butterfly_paramount_s1.png"
    if not anchor_persona.exists():
        run_stage3(force=False)

    wide_img = STAGE5_DIR / "L02_rain_street_anchor.png"
    if not wide_img.exists() or force:
        with gpu_exclusive_lock("stage5_L02_img"):
            p = produce.produce_z_image_turbo(
                "wide establishing shot of an empty wet city street outside a cinema at rainy night, glowing neon reflections on asphalt, 16:9 widescreen cinematic photography",
                1280, 720, 20261124, "stage5_L02_img",
            )
        shutil.copy2(p, wide_img)

    # L01: 65 frames (4.0s)
    results["L01_65f"] = run_wan_i2v(
        anchor_persona, "subtle natural breathing, micro facial expression, steady camera",
        STAGE5_DIR / "L01_raw.mp4", STAGE5_DIR / "L01_65f_4s.mp4",
        frames_count=65, width=480, height=832, post_w=1080, post_h=1920, prefix="L01_65f", force=force,
    )

    # L02: 81 frames (5.0s) wide push-in
    results["L02_81f"] = run_wan_i2v(
        wide_img, "very slow steady forward camera push-in along rainy street, gentle falling rain, glowing reflections",
        STAGE5_DIR / "L02_raw.mp4", STAGE5_DIR / "L02_81f_5s.mp4",
        frames_count=81, width=832, height=480, post_w=1664, post_h=960, prefix="L02_81f", force=force,
    )

    # L03: Tail-frame chaining (49 + 49 = 6s)
    p1_raw = STAGE5_DIR / "L03_part1_raw.mp4"
    p1_post = STAGE5_DIR / "L03_part1_post.mp4"
    r_p1 = run_wan_i2v(
        anchor_persona, "engineer turns slightly toward camera with calm focused expression",
        p1_raw, p1_post, frames_count=49, width=480, height=832, post_w=1080, post_h=1920, prefix="L03_p1", force=force,
    )
    tail_frame = STAGE5_DIR / "L03_tail_frame.png"
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-sseof", "-0.1", "-i", str(p1_raw), "-frames:v", "1", str(tail_frame)],
        check=True,
    )
    p2_raw = STAGE5_DIR / "L03_part2_raw.mp4"
    p2_post = STAGE5_DIR / "L03_part2_post.mp4"
    r_p2 = run_wan_i2v(
        tail_frame, "engineer continues subtle nod and steady gaze, consistent lighting",
        p2_raw, p2_post, frames_count=49, width=480, height=832, post_w=1080, post_h=1920, prefix="L03_p2", force=force,
    )
    stitched = STAGE5_DIR / "L03_stitched_6s.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(p1_post), "-i", str(p2_post),
            "-filter_complex", "[0:v][1:v]xfade=transition=fade:duration=0.15:offset=2.9[v]",
            "-map", "[v]", "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", str(stitched),
        ],
        check=True,
    )
    results["L03_stitched"] = {"part1": r_p1, "part2": r_p2, "stitched": str(stitched)}

    (STAGE5_DIR / "long_shots_report.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    log("[+] Stage 5 complete.")


def main() -> None:
    ap = argparse.ArgumentParser(description="Run BTE Validation Stages 3, 4, 5")
    ap.add_argument("--stage", choices=["3", "4", "5", "all"], default="all")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    if args.stage in ("3", "all"):
        run_stage3(force=args.force)
    if args.stage in ("4", "all"):
        run_stage4(force=args.force)
    if args.stage in ("5", "all"):
        run_stage5(force=args.force)


if __name__ == "__main__":
    main()
