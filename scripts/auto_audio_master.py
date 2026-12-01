"""Automated sidechain ducking and EBU R128 loudness mastering via FFmpeg.

Normalizes voiceover + BGM (+ optional SFX) into a broadcast-compliant master
(-16.0 LUFS integrated, <= -1.5 dBTP true peak) with automatic BGM ducking.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path


def measure_audio(path: Path) -> dict:
    """Measure duration, integrated LUFS, true peak (dBTP), and LRA via FFmpeg."""
    probe = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries",
            "format=duration:stream=sample_rate,channels",
            "-of", "json", str(path),
        ],
        capture_output=True, text=True, check=True,
    )
    info = json.loads(probe.stdout)
    fmt = info.get("format") or {}
    stream = (info.get("streams") or [{}])[0]

    ebur = subprocess.run(
        ["ffmpeg", "-nostats", "-i", str(path), "-filter_complex", "ebur128=peak=true", "-f", "null", "-"],
        capture_output=True, text=True, check=True,
    )
    out = ebur.stderr
    i_m = re.search(r"Integrated loudness:\s+I:\s+([-\d.]+)\s+LUFS", out)
    tp_m = re.search(r"True peak:\s+Peak:\s+([-\d.]+)\s+dBFS", out)
    lra_m = re.search(r"Loudness range:\s+LRA:\s+([-\d.]+)\s+LU", out)
    return {
        "path": str(path),
        "duration_s": round(float(fmt.get("duration", 0.0)), 3),
        "sample_rate": int(stream.get("sample_rate", 0)),
        "channels": int(stream.get("channels", 0)),
        "integrated_lufs": float(i_m.group(1)) if i_m else -99.0,
        "true_peak_dbtp": float(tp_m.group(1)) if tp_m else 0.0,
        "loudness_range_lu": float(lra_m.group(1)) if lra_m else 0.0,
    }


def master_mix(
    voiceover: Path,
    bgm: Path,
    output: Path,
    *,
    sfx: Path | None = None,
    target_lufs: float = -16.0,
    true_peak: float = -1.5,
    bgm_gain_db: float = -8.0,
    sfx_gain_db: float = -4.0,
) -> dict:
    """Mix voiceover, ducked BGM, and optional SFX into an EBU R128 compliant master."""
    output.parent.mkdir(parents=True, exist_ok=True)
    inputs = ["-i", str(voiceover), "-i", str(bgm)]
    if sfx is not None:
        inputs.extend(["-i", str(sfx)])
        fc = (
            f"[1:a]volume={bgm_gain_db}dB[bgm_pre];"
            "[bgm_pre][0:a]sidechaincompress=threshold=0.05:ratio=5:attack=20:release=250[ducked_bgm];"
            f"[2:a]volume={sfx_gain_db}dB[sfx_pre];"
            f"[0:a][ducked_bgm][sfx_pre]amix=inputs=3:duration=first:dropout_transition=2:normalize=0,"
            f"loudnorm=I={target_lufs}:TP={true_peak}:LRA=11[out]"
        )
    else:
        fc = (
            f"[1:a]volume={bgm_gain_db}dB[bgm_pre];"
            "[bgm_pre][0:a]sidechaincompress=threshold=0.05:ratio=5:attack=20:release=250[ducked_bgm];"
            f"[0:a][ducked_bgm]amix=inputs=2:duration=first:dropout_transition=2:normalize=0,"
            f"loudnorm=I={target_lufs}:TP={true_peak}:LRA=11[out]"
        )

    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *inputs, "-filter_complex", fc, "-map", "[out]", "-ar", "48000", str(output)]
    subprocess.run(cmd, check=True)
    return measure_audio(output)


def main() -> None:
    ap = argparse.ArgumentParser(description="Automated Ducking & EBU R128 Audio Mastering")
    ap.add_argument("--voice", type=Path, required=True)
    ap.add_argument("--bgm", type=Path, required=True)
    ap.add_argument("--sfx", type=Path, default=None)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--lufs", type=float, default=-16.0)
    ap.add_argument("--tp", type=float, default=-1.5)
    args = ap.parse_args()

    metrics = master_mix(args.voice, args.bgm, args.out, sfx=args.sfx, target_lufs=args.lufs, true_peak=args.tp)
    print(json.dumps(metrics, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
