"""Local-Drama-Studio · Music & Audio Evaluation V1.0 Test Runner

Automated test runner and QC harness for ACE-Step 1.5 XL Turbo and Stable Audio Open 1.0.
Strictly CPU float32 contract (zero VRAM contention with ComfyUI/GPU jobs).

Usage:
    # 1. View all cases in the test matrix
    runtime\\ComfyUI\\.venv\\Scripts\\python.exe scripts/run_music_evaluation.py --list

    # 2. Run calibration smoke test (M01_sA + S01)
    runtime\\ComfyUI\\.venv\\Scripts\\python.exe scripts/run_music_evaluation.py --smoke

    # 3. Run specific case or batch
    runtime\\ComfyUI\\.venv\\Scripts\\python.exe scripts/run_music_evaluation.py --case M01_sA
    runtime\\ComfyUI\\.venv\\Scripts\\python.exe scripts/run_music_evaluation.py --batch instrumental
    runtime\\ComfyUI\\.venv\\Scripts\\python.exe scripts/run_music_evaluation.py --batch vocal
    runtime\\ComfyUI\\.venv\\Scripts\\python.exe scripts/run_music_evaluation.py --batch sfx

    # 4. Run automated technical QC on raw outputs
    runtime\\ComfyUI\\.venv\\Scripts\\python.exe scripts/run_music_evaluation.py --qc

    # 5. Build blind audition set (-16 LUFS normalized, random mapping)
    runtime\\ComfyUI\\.venv\\Scripts\\python.exe scripts/run_music_evaluation.py --make-blind
"""

from __future__ import annotations

import argparse
import csv
import gc
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

import yaml  # noqa: E402
from drama_studio.paths import output_root, repo_root  # noqa: E402

EVAL_DIR = output_root() / "experiments" / "music_evaluation"
MATRIX_CSV = EVAL_DIR / "test_matrix.csv"
RAW_ACE_DIR = EVAL_DIR / "raw" / "ace_step"
RAW_STABLE_DIR = EVAL_DIR / "raw" / "stable_audio"
BLIND_DIR = EVAL_DIR / "blind"
REPORTS_DIR = EVAL_DIR / "reports"
GEN_LOG_CSV = REPORTS_DIR / "generation_log.csv"
QC_CSV = REPORTS_DIR / "technical_qc.csv"
BLIND_MAP_CSV = REPORTS_DIR / "blind_mapping.csv"


def audio_models_root() -> Path:
    cfg = repo_root() / "config" / "local-paths.yaml"
    paths = yaml.safe_load(cfg.read_text(encoding="utf-8")) if cfg.exists() else {}
    raw = (paths.get("models") or {}).get("audio_models") or "models/audio"
    p = Path(raw)
    return p if p.is_absolute() else repo_root() / p


def load_matrix() -> list[dict]:
    if not MATRIX_CSV.exists():
        raise SystemExit(f"Matrix file not found: {MATRIX_CSV}")
    with open(MATRIX_CSV, "r", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def get_raw_path(item: dict) -> Path:
    engine = item["engine"]
    case_id = item["case_id"]
    if "ace" in engine.lower():
        return RAW_ACE_DIR / f"{case_id}.wav"
    return RAW_STABLE_DIR / f"{case_id}.wav"


# ---------------------------------------------------------------------------
# Generation Engines (CPU float32)
# ---------------------------------------------------------------------------

_ACE_PIPE = None
_STABLE_PIPE = None


def get_ace_pipe():
    global _ACE_PIPE
    if _ACE_PIPE is None:
        import torch
        from diffusers import AceStepPipeline

        model_dir = audio_models_root() / "acestep-v15-xl-turbo-diffusers"
        if not model_dir.exists():
            raise SystemExit(f"ACE-Step model not found at {model_dir}")
        print(f"[Load] Loading ACE-Step 1.5 XL Turbo on CPU (torch.float32)...", flush=True)
        t0 = time.time()
        _ACE_PIPE = AceStepPipeline.from_pretrained(str(model_dir), torch_dtype=torch.float32)
        _ACE_PIPE = _ACE_PIPE.to("cpu")
        print(f"[Load] ACE-Step loaded in {time.time() - t0:.1f}s", flush=True)
    return _ACE_PIPE


def get_stable_pipe():
    global _STABLE_PIPE
    if _STABLE_PIPE is None:
        import torch
        from diffusers import StableAudioPipeline

        model_dir = audio_models_root() / "stable-audio-open-1.0"
        if not model_dir.exists():
            raise SystemExit(f"Stable Audio Open model not found at {model_dir}")
        print(f"[Load] Loading Stable Audio Open 1.0 on CPU (torch.float32)...", flush=True)
        t0 = time.time()
        _STABLE_PIPE = StableAudioPipeline.from_pretrained(str(model_dir), torch_dtype=torch.float32)
        _STABLE_PIPE = _STABLE_PIPE.to("cpu")
        print(f"[Load] Stable Audio loaded in {time.time() - t0:.1f}s", flush=True)
    return _STABLE_PIPE


def run_acestep_case(item: dict, out_path: Path) -> dict:
    import torch
    import soundfile as sf

    pipe = get_ace_pipe()
    seconds = float(item["duration_s"])
    steps = int(item.get("steps") or 8)
    seed = int(item["seed"])
    bpm = int(item.get("bpm") or 72)
    key = item.get("key") or "C major"
    timesig = str(item.get("timesig") or "4")
    vocal_lang = item.get("vocal_lang") or "en"
    lyrics = item.get("lyrics") or ""
    prompt = item["prompt"]

    print(f"\n>>> Running ACE-Step [{item['case_id']}] · {item['scene']} · {seconds}s · Seed {seed} · {bpm}bpm {key}", flush=True)
    t0 = time.time()
    generator = torch.Generator(device="cpu").manual_seed(seed)

    kwargs = dict(
        prompt=prompt,
        lyrics=lyrics,
        vocal_language=vocal_lang,
        audio_duration=seconds,
        num_inference_steps=steps,
        bpm=bpm,
        keyscale=key,
        timesignature=timesig,
        task_type="text2music",
        generator=generator,
    )

    result = pipe(**kwargs)
    gen_s = time.time() - t0
    audio = result.audios[0]
    sr = getattr(pipe.vae, "sampling_rate", 48000)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out_path), audio.T.float().cpu().numpy(), sr)

    print(f"[+] Wrote {out_path.name} ({gen_s:.1f}s, {out_path.stat().st_size / 1024 / 1024:.2f}MB)", flush=True)
    return {
        "case_id": item["case_id"],
        "engine": "acestep_1_5_xl",
        "path": str(out_path),
        "duration_s": seconds,
        "sample_rate": sr,
        "steps": steps,
        "seed": seed,
        "generate_s": round(gen_s, 1),
        "status": "SUCCESS",
    }


def run_stable_audio_case(item: dict, out_path: Path) -> dict:
    import torch
    import soundfile as sf

    pipe = get_stable_pipe()
    seconds = float(item["duration_s"])
    steps = int(item.get("steps") or 25)
    seed = int(item["seed"])
    prompt = item["prompt"]
    neg_prompt = item.get("negative_prompt") or "clipping, glitch, distortion, buzzing"

    print(f"\n>>> Running Stable Audio [{item['case_id']}] · {item['scene']} · {seconds}s · {steps} steps · Seed {seed}", flush=True)
    t0 = time.time()
    generator = torch.Generator(device="cpu").manual_seed(seed)

    result = pipe(
        prompt=prompt,
        negative_prompt=neg_prompt,
        num_inference_steps=steps,
        audio_end_in_s=seconds,
        generator=generator,
    )
    gen_s = time.time() - t0
    audio = result.audios[0]
    sr = 44100

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out_path), audio.T.float().cpu().numpy(), sr)

    print(f"[+] Wrote {out_path.name} ({gen_s:.1f}s, {out_path.stat().st_size / 1024 / 1024:.2f}MB)", flush=True)
    return {
        "case_id": item["case_id"],
        "engine": "stable_audio_open_1_0",
        "path": str(out_path),
        "duration_s": seconds,
        "sample_rate": sr,
        "steps": steps,
        "seed": seed,
        "generate_s": round(gen_s, 1),
        "status": "SUCCESS",
    }


def execute_item(item: dict, force: bool = False) -> dict | None:
    out_path = get_raw_path(item)
    if out_path.exists() and not force:
        print(f"[Skip] {item['case_id']} already exists at {out_path.name}")
        return None

    engine = item["engine"]
    if "ace" in engine.lower():
        rec = run_acestep_case(item, out_path)
    else:
        rec = run_stable_audio_case(item, out_path)

    log_generation(rec)
    return rec


def log_generation(rec: dict):
    GEN_LOG_CSV.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = ["timestamp", "case_id", "engine", "duration_s", "sample_rate", "steps", "seed", "generate_s", "status", "path"]
    exists = GEN_LOG_CSV.exists()
    with open(GEN_LOG_CSV, "a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if not exists:
            writer.writeheader()
        writer.writerow({
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            **rec
        })


# ---------------------------------------------------------------------------
# Automated Technical QC (FFmpeg Non-Destructive)
# ---------------------------------------------------------------------------

def run_technical_qc():
    matrix = load_matrix()
    print("=" * 80)
    print("Running Non-Destructive Technical QC (FFprobe + EBU R128 + silencedetect)")
    print("=" * 80)

    results = []
    temp_dir = EVAL_DIR / "_qc_temp"
    temp_dir.mkdir(parents=True, exist_ok=True)

    for item in matrix:
        raw_path = get_raw_path(item)
        case_id = item["case_id"]
        if not raw_path.exists():
            continue

        print(f"QC checking [{case_id}] {raw_path.name}...")
        # 1. ffprobe
        probe_cmd = [
            "ffprobe", "-v", "error", "-show_entries",
            "format=duration,size,bit_rate:stream=sample_rate,channels,codec_name",
            "-of", "json", str(raw_path)
        ]
        probe_proc = subprocess.run(probe_cmd, capture_output=True, text=True)
        if probe_proc.returncode != 0:
            results.append({
                "case_id": case_id, "engine": item["engine"], "status": "FAIL_DECODE",
                "notes": f"ffprobe decode failed: {probe_proc.stderr[:100]}"
            })
            continue

        probe_data = json.loads(probe_proc.stdout)
        fmt = probe_data.get("format", {})
        stream = (probe_data.get("streams") or [{}])[0]
        actual_duration = float(fmt.get("duration", 0))
        sample_rate = int(stream.get("sample_rate", 0))
        channels = int(stream.get("channels", 0))

        # 2. EBU R128 Loudness & True Peak
        ebur_cmd = [
            "ffmpeg", "-nostats", "-i", str(raw_path),
            "-filter_complex", "ebur128=peak=true", "-f", "null", "-"
        ]
        ebur_proc = subprocess.run(ebur_cmd, capture_output=True, text=True)
        ebur_out = ebur_proc.stderr

        i_lufs = re.search(r"Integrated loudness:\s+I:\s+([-\d.]+)\s+LUFS", ebur_out)
        tp_dbtp = re.search(r"True peak:\s+Peak:\s+([-\d.]+)\s+dBFS", ebur_out)
        lra_lu = re.search(r"Loudness range:\s+LRA:\s+([-\d.]+)\s+LU", ebur_out)

        i_val = float(i_lufs.group(1)) if i_lufs else -99.0
        tp_val = float(tp_dbtp.group(1)) if tp_dbtp else 0.0
        lra_val = float(lra_lu.group(1)) if lra_lu else 0.0

        # 3. Non-destructive silence check via +30dB temp gain copy (avoids killing weak sfx)
        temp_gain = temp_dir / f"gain30_{case_id}.wav"
        gain_cmd = [
            "ffmpeg", "-y", "-i", str(raw_path),
            "-af", "volume=30dB", "-c:a", "pcm_s16le", str(temp_gain)
        ]
        subprocess.run(gain_cmd, capture_output=True)

        silence_cmd = [
            "ffmpeg", "-nostats", "-i", str(temp_gain),
            "-af", "silencedetect=noise=-25dB:d=1.0", "-f", "null", "-"
        ]
        silence_proc = subprocess.run(silence_cmd, capture_output=True, text=True)
        silence_detected = "silence_start" in silence_proc.stderr

        if temp_gain.exists():
            temp_gain.unlink()

        # Decision flags
        verdict = "PASS"
        notes = []
        if tp_val > 0.0:
            notes.append(f"TruePeak({tp_val}dBTP > 0) ClippingRisk")
        if abs(actual_duration - float(item["duration_s"])) > 2.0:
            notes.append(f"DurationMismatch({actual_duration:.1f}s vs {item['duration_s']}s)")
        if silence_detected:
            notes.append("LowEnergySilenceSegmentsFound")

        if not notes:
            notes.append("Clean")

        results.append({
            "case_id": case_id,
            "engine": item["engine"],
            "scene": item["scene"],
            "target_duration_s": item["duration_s"],
            "actual_duration_s": round(actual_duration, 2),
            "sample_rate": sample_rate,
            "channels": channels,
            "integrated_lufs": i_val,
            "true_peak_dbtp": tp_val,
            "loudness_range_lu": lra_val,
            "verdict": verdict,
            "notes": "; ".join(notes),
        })

    if temp_dir.exists():
        shutil.rmtree(temp_dir, ignore_errors=True)

    # Write QC CSV
    QC_CSV.parent.mkdir(parents=True, exist_ok=True)
    if results:
        with open(QC_CSV, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(results[0].keys()))
            writer.writeheader()
            writer.writerows(results)
    print(f"\n[+] QC Report written to: {QC_CSV}")


# ---------------------------------------------------------------------------
# Blind Audition Export
# ---------------------------------------------------------------------------

def make_blind_set():
    matrix = load_matrix()
    available = []
    for item in matrix:
        raw_path = get_raw_path(item)
        if raw_path.exists():
            available.append(item)

    if not available:
        print("[!] No raw audio found. Run generation first.")
        return

    BLIND_DIR.mkdir(parents=True, exist_ok=True)
    # Shuffle for blind listening
    shuffled = list(available)
    random.seed(20261124)
    random.shuffle(shuffled)

    mappings = []
    print(f"Creating blind audition copies for {len(shuffled)} tracks (-16 LUFS normalized)...")
    for idx, item in enumerate(shuffled, start=1):
        blind_id = f"BLIND_{idx:02d}"
        raw_path = get_raw_path(item)
        blind_wav = BLIND_DIR / f"{blind_id}.wav"

        # -16 LUFS / TP -1.5 loudnorm
        cmd = [
            "ffmpeg", "-y", "-i", str(raw_path),
            "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-ar", "48000", str(blind_wav)
        ]
        subprocess.run(cmd, capture_output=True)

        mappings.append({
            "blind_id": blind_id,
            "case_id": item["case_id"],
            "engine": item["engine"],
            "category": item["category"],
            "scene": item["scene"],
            "seed": item["seed"],
            "blind_path": str(blind_wav),
            "raw_path": str(raw_path),
        })

    with open(BLIND_MAP_CSV, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(mappings[0].keys()))
        writer.writeheader()
        writer.writerows(mappings)

    print(f"[+] Blind set generated in {BLIND_DIR}")
    print(f"[+] Private mapping saved to {BLIND_MAP_CSV} (Keep secret during listening!)")


# ---------------------------------------------------------------------------
# Main CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Local-Drama-Studio Audio Evaluation V1.0 Runner")
    parser.add_argument("--list", action="store_true", help="List all 22 test matrix cases and status")
    parser.add_argument("--smoke", action="store_true", help="Run calibration smoke test (M01_sA + S01)")
    parser.add_argument("--case", type=str, help="Run specific case ID (e.g. M01_sA, V01_sB, S01)")
    parser.add_argument("--batch", choices=["instrumental", "vocal", "sfx", "all"], help="Run batch by category")
    parser.add_argument("--qc", action="store_true", help="Run automated technical QC")
    parser.add_argument("--make-blind", action="store_true", help="Create normalized blind audition files")
    parser.add_argument("--force", action="store_true", help="Overwrite existing raw audio files")
    args = parser.parse_args()

    matrix = load_matrix()

    if args.list:
        print("=" * 90)
        print(f"{'Case ID':<10} | {'Engine':<12} | {'Category':<14} | {'Dur':<4} | {'Seed':<8} | {'Scene':<18} | {'Status'}")
        print("-" * 90)
        for item in matrix:
            raw_path = get_raw_path(item)
            status = "READY" if raw_path.exists() else "PENDING"
            print(f"{item['case_id']:<10} | {item['engine']:<12} | {item['category']:<14} | {item['duration_s']:<4} | {item['seed']:<8} | {item['scene']:<18} | {status}")
        print("=" * 90)
        return

    if args.qc:
        run_technical_qc()
        return

    if args.make_blind:
        make_blind_set()
        return

    if args.smoke:
        print("\n=== CALIBRATION SMOKE TEST (M01_sA & S01) ===")
        m01 = next(m for m in matrix if m["case_id"] == "M01_sA")
        s01 = next(m for m in matrix if m["case_id"] == "S01")
        execute_item(m01, force=args.force)
        execute_item(s01, force=args.force)
        print("\nCalibration smoke test completed.")
        return

    if args.case:
        matched = [m for m in matrix if m["case_id"] == args.case]
        if not matched:
            raise SystemExit(f"Case ID '{args.case}' not found in matrix.")
        execute_item(matched[0], force=args.force)
        return

    if args.batch:
        cat_map = {
            "instrumental": "ace_instrumental",
            "vocal": "ace_vocal",
            "sfx": "stable_sfx",
        }
        targets = matrix if args.batch == "all" else [m for m in matrix if m["category"] == cat_map[args.batch]]
        print(f"\n=== RUNNING BATCH: {args.batch} ({len(targets)} cases) ===")
        for item in targets:
            execute_item(item, force=args.force)
        return

    parser.print_help()


if __name__ == "__main__":
    main()
