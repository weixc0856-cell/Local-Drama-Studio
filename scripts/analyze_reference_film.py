"""Shot-level analysis of a reference film, for feasibility judging only.

Splits the film into shots with ffmpeg scene detection, grabs three frames per
shot, and reports:
  - shot count, duration distribution, cutting rhythm
  - a within-shot motion proxy (mean abs luma difference between the 25% and
    75% frames), which separates near-static plates from real camera/subject
    movement. Dissolves inflate it, so it is a proxy, not a verdict.
  - labeled contact sheets, one tile per shot, for board-first review

CPU only: no GPU work, safe to run while ComfyUI owns the A750.
Reference footage is analyzed, never reused in deliverables.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parent.parent
SCENE_THRESHOLD = 0.25
TILE_W = 300
COLS = 6
PER_SHEET = 24


def run(cmd: list[str]) -> str:
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    if p.returncode != 0:
        raise RuntimeError(f"{cmd[0]} failed: {p.stderr[-1500:]}")
    return p.stdout


def probe(video: Path) -> dict:
    out = run(["ffprobe", "-v", "error", "-print_format", "json",
               "-show_format", "-show_streams", str(video)])
    return json.loads(out)


def scene_times(video: Path) -> list[float]:
    out = run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(video),
               "-vf", f"select='gt(scene,{SCENE_THRESHOLD})',metadata=print:file=-",
               "-an", "-f", "null", "-"])
    return [float(m) for m in re.findall(r"pts_time:([0-9.]+)", out)]


def grab(video: Path, t: float, dst: Path) -> bool:
    dst.parent.mkdir(parents=True, exist_ok=True)
    p = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", f"{t:.3f}",
         "-i", str(video), "-frames:v", "1", "-q:v", "3", "-y", str(dst)],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode == 0 and dst.exists() and dst.stat().st_size > 0


def motion_proxy(a: Path, b: Path) -> float | None:
    if not (a.exists() and b.exists()):
        return None
    from PIL import ImageChops
    ia = Image.open(a).convert("L").resize((160, 90), Image.Resampling.BILINEAR)
    ib = Image.open(b).convert("L").resize((160, 90), Image.Resampling.BILINEAR)
    diff = ImageChops.difference(ia, ib)
    return round(sum(i * n for i, n in enumerate(diff.histogram())) / (160 * 90), 2)


def load_font(size: int):
    for cand in ("arial.ttf", "segoeui.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(cand, size)
        except OSError:
            continue
    return ImageFont.load_default()


def sheets(shots: list[dict], out_dir: Path, stem: str) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    f, fs = load_font(15), load_font(12)
    for k in range(0, len(shots), PER_SHEET):
        chunk = shots[k:k + PER_SHEET]
        rows = (len(chunk) + COLS - 1) // COLS
        th = None
        for s in chunk:
            if s["mid_frame"] and Path(s["mid_frame"]).exists():
                im = Image.open(s["mid_frame"])
                th = int(TILE_W * im.height / im.width)
                break
        th = th or 169
        pad, label_h, head_h = 8, 34, 30
        w = pad + COLS * (TILE_W + pad)
        h = head_h + pad + rows * (label_h + th + pad)
        canvas = Image.new("RGB", (w, h), (16, 16, 18))
        d = ImageDraw.Draw(canvas)
        d.text((pad, 6), f"{stem}  shots {k + 1}-{k + len(chunk)} of {len(shots)}"
               f"   [idx  start  dur  motion]", font=f, fill=(240, 240, 240))
        for i, s in enumerate(chunk):
            x = pad + (i % COLS) * (TILE_W + pad)
            y = head_h + pad + (i // COLS) * (label_h + th + pad)
            d.text((x, y), f"S{s['idx']:02d}  {s['start']:.1f}s  {s['dur']:.1f}s",
                   font=fs, fill=(240, 240, 240))
            mo = s["motion"]
            col = (120, 200, 140) if mo is not None and mo < 6 else \
                  (220, 200, 120) if mo is not None and mo < 15 else (230, 130, 120)
            d.text((x, y + 15), f"motion {mo if mo is not None else '-'}",
                   font=fs, fill=col)
            if s["mid_frame"] and Path(s["mid_frame"]).exists():
                im = Image.open(s["mid_frame"]).convert("RGB")
                im = im.resize((TILE_W, th), Image.Resampling.LANCZOS)
                canvas.paste(im, (x, y + label_h))
            else:
                d.rectangle([x, y + label_h, x + TILE_W, y + label_h + th],
                            outline=(90, 60, 60))
        p = out_dir / f"{stem}_sheet{k // PER_SHEET + 1}.png"
        canvas.save(p, "PNG")
        paths.append(p)
        print(f"sheet: {p}", flush=True)
    return paths


def analyze(video: Path, out_root: Path) -> dict:
    stem = video.stem
    out_dir = out_root / stem
    (out_dir / "frames").mkdir(parents=True, exist_ok=True)
    info = probe(video)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    a = [s for s in info["streams"] if s["codec_type"] == "audio"]
    dur = float(info["format"]["duration"])
    num, den = (v.get("avg_frame_rate") or "0/1").split("/")
    fps = float(num) / float(den) if float(den) else 0.0
    print(f"\n=== {stem} ===\n{v['width']}x{v['height']}  {dur:.1f}s  "
          f"{fps:.2f}fps  audio streams {len(a)}", flush=True)

    cuts = [t for t in scene_times(video) if 0.05 < t < dur - 0.05]
    bounds = [0.0] + cuts + [dur]
    shots = []
    for i in range(len(bounds) - 1):
        s, e = bounds[i], bounds[i + 1]
        if e - s < 0.15:
            continue
        idx = len(shots) + 1
        fq = out_dir / "frames" / f"s{idx:03d}_q.jpg"
        fm = out_dir / "frames" / f"s{idx:03d}_m.jpg"
        fl = out_dir / "frames" / f"s{idx:03d}_l.jpg"
        grab(video, s + (e - s) * 0.25, fq)
        ok = grab(video, s + (e - s) * 0.50, fm)
        grab(video, s + (e - s) * 0.75, fl)
        shots.append({"idx": idx, "start": round(s, 2), "end": round(e, 2),
                      "dur": round(e - s, 2),
                      "motion": motion_proxy(fq, fl),
                      "mid_frame": str(fm) if ok else None})
        print(f"  S{idx:02d} {s:6.1f}-{e:6.1f}s  dur {e - s:5.2f}  "
              f"motion {shots[-1]['motion']}", flush=True)

    ds = sorted(s["dur"] for s in shots)
    ms = sorted(s["motion"] for s in shots if s["motion"] is not None)

    def pct(arr, p):
        return arr[min(len(arr) - 1, int(len(arr) * p))] if arr else None

    stats = {
        "video": str(video), "width": v["width"], "height": v["height"],
        "duration_s": round(dur, 2), "fps": round(fps, 3),
        "audio_streams": [{"codec": s.get("codec_name"),
                           "channels": s.get("channels")} for s in a],
        "scene_threshold": SCENE_THRESHOLD,
        "shot_count": len(shots),
        "mean_shot_s": round(sum(ds) / len(ds), 2) if ds else None,
        "median_shot_s": pct(ds, 0.5), "p90_shot_s": pct(ds, 0.9),
        "min_shot_s": ds[0] if ds else None, "max_shot_s": ds[-1] if ds else None,
        "motion_median": pct(ms, 0.5),
        "shots_near_static_lt6": sum(1 for x in ms if x < 6),
        "shots_moderate_6to15": sum(1 for x in ms if 6 <= x < 15),
        "shots_high_gt15": sum(1 for x in ms if x >= 15),
    }
    paths = sheets(shots, out_dir / "boards", stem)
    result = {"stats": stats, "shots": shots, "sheets": [str(p) for p in paths]}
    (out_dir / "analysis.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False, indent=2), flush=True)
    return result


def main() -> None:
    if len(sys.argv) < 3:
        print("usage: analyze_reference_film.py <out_root> <video> [video...]")
        raise SystemExit(2)
    out_root = Path(sys.argv[1])
    out_root.mkdir(parents=True, exist_ok=True)
    all_stats = []
    for arg in sys.argv[2:]:
        try:
            all_stats.append(analyze(Path(arg), out_root)["stats"])
        except Exception as exc:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            all_stats.append({"video": arg, "error": f"{type(exc).__name__}: {exc}"})
    (out_root / "summary.json").write_text(
        json.dumps(all_stats, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()