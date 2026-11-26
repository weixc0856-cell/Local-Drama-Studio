"""Assembly for 《拾光》 (Gathering Light): title cards + concat + score mux.

Reuses render_title_card.py (OFL fonts, composited text — never diffusion-
generated) and the cloud_palace concat/loudnorm pattern. Expects all 12
post-processed shots from generate_gothic_glimmer_videos.py.

  .venv\\Scripts\\python.exe scripts/assemble_gothic_glimmer.py --cards-only
  .venv\\Scripts\\python.exe scripts/assemble_gothic_glimmer.py
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from drama_studio.paths import output_root  # noqa: E402

W, H, FPS = 1664, 960, 32
SIDS = [f"S{i:02d}" for i in range(1, 13)]
TITLE_S, END_S = 2.5, 2.0

_spec = importlib.util.spec_from_file_location(
    "title_card_renderer", REPO_ROOT / "scripts" / "render_title_card.py")
renderer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(renderer)


def _ffmpeg(args: list[str]) -> None:
    subprocess.run(["ffmpeg", "-y", *args], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True, check=True)
    return float(out.stdout.strip())


def render_cards(out_dir: Path) -> tuple[Path, Path]:
    title_png = out_dir / "title_card.png"
    renderer.render_title_card(
        title_png, title="拾光", subtitle="GATHERING LIGHT",
        font_key="lxgw_wenkai_medium", latin_key="cinzel", latin_weight=500,
        width=W, height=H, title_size=150, tracking_em=0.34)
    end_png = out_dir / "end_card.png"
    renderer.render_title_card(
        end_png, title="愿每一次心动，都明亮如初", subtitle="LOCAL DRAMA STUDIO",
        font_key="lxgw_wenkai_medium", latin_key="cinzel", latin_weight=500,
        width=W, height=H, title_size=72, tracking_em=0.30)
    return title_png, end_png


def card_clip(png: Path, clip: Path, seconds: float,
              fade_in: float, fade_out: float) -> Path:
    _ffmpeg(["-loop", "1", "-i", str(png), "-t", str(seconds),
             "-vf", f"fade=t=in:st=0:d={fade_in},"
                    f"fade=t=out:st={seconds - fade_out:.2f}:d={fade_out}",
             "-r", str(FPS), "-c:v", "libx264", "-crf", "17",
             "-preset", "slow", "-pix_fmt", "yuv420p", str(clip)])
    return clip


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cards-only", action="store_true",
                    help="render card PNGs + preview board, then exit")
    args = ap.parse_args()

    root = output_root()
    out_dir = root / "deliver" / "gothic_glimmer"
    out_dir.mkdir(parents=True, exist_ok=True)
    title_png, end_png = render_cards(out_dir)

    if args.cards_only:
        from PIL import Image
        tw = 832
        th = int(tw * H / W)
        board = Image.new("RGB", (tw * 2 + 24, th + 16), (16, 16, 18))
        for i, png in enumerate((title_png, end_png)):
            board.paste(Image.open(png).resize((tw, th), Image.Resampling.LANCZOS),
                        (8 + i * (tw + 8), 8))
        bp = root / "experiments" / "gothic_glimmer" / "boards" / "title_cards_board.png"
        bp.parent.mkdir(parents=True, exist_ok=True)
        board.save(bp)
        print(f"cards: {title_png.name}, {end_png.name}\nboard: {bp}", flush=True)
        return

    shots = [root / "deliver" / f"gothic_glimmer_{s}" / f"gothic_glimmer_{s}_32fps_2k.mp4"
             for s in SIDS]
    missing = [p.name for p in shots if not p.exists()]
    if missing:
        raise SystemExit(f"missing {len(missing)} shots: {missing}")

    title_clip = card_clip(title_png, out_dir / "title_card.mp4", TITLE_S, 0.7, 0.7)
    end_clip = card_clip(end_png, out_dir / "end_card.mp4", END_S, 0.5, 0.7)
    parts = [title_clip, *shots, end_clip]
    concat_list = out_dir / "concat.txt"
    concat_list.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts),
                           encoding="utf-8")
    silent = out_dir / "gothic_glimmer_silent.mp4"
    _ffmpeg(["-f", "concat", "-safe", "0", "-i", str(concat_list),
             "-c", "copy", str(silent)])
    total = _duration(silent)
    print(f"concat: {len(parts)} parts -> {silent.name} ({total:.2f}s)", flush=True)

    score = root / "experiments" / "gothic_glimmer" / "audio" / "score_gathering_light.wav"
    final = out_dir / "gothic_glimmer_master.mp4"
    if score.exists():
        af = (f"loudnorm=I=-16:TP=-1.5:LRA=11,"
              f"afade=t=in:st=0:d=0.8,afade=t=out:st={total - 2.0:.2f}:d=2.0")
        _ffmpeg(["-i", str(silent), "-i", str(score),
                 "-filter_complex", f"[1:a]{af}[aout]",
                 "-map", "0:v", "-map", "[aout]",
                 "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                 "-shortest", str(final)])
        print(f"score muxed (loudnorm -16 LUFS, 2s fade) -> {final.name}", flush=True)
    else:
        import shutil
        shutil.copy(silent, final)
        print(f"no score found -> silent master {final.name}", flush=True)

    manifest = {"deliverable": str(final), "shots": [str(p) for p in shots],
                "title_s": TITLE_S, "end_s": END_S,
                "duration_s": round(_duration(final), 2),
                "score": str(score) if score.exists() else None,
                "loudnorm": "I=-16:TP=-1.5:LRA=11"}
    (out_dir / "assembly_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()