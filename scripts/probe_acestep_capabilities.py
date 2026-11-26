"""Probe the ACE-Step task types we have never exercised. CPU only.

Our first audio run used only task_type="text2music". The pipeline actually
exposes six (TASK_TYPES in pipeline_ace_step.py): text2music, cover, repaint,
extract, lego, complete. Priority order agreed with the user:

  1. extract  -> native stem separation. One pass unlocks real post-production
                 control (dry vocal for reverb/EQ, accompaniment for 消声).
  2. male vs female vocal, same lyrics and seed, caption is the only variable.
  3. English / Japanese lyrics. vocal_language is a free-form string with no
     validation, so only a real run tells us whether the diction holds up.

Voice direction describes characteristics, never a real performer. Cloning an
identifiable singer's timbre is a voice-rights problem regardless of whether
cover/reference_audio can technically do it.

float32 is mandatory on this CPU: bf16 falls off the oneDNN fast path and is
~414x slower (measured 1262ms vs 3.05ms at 1024^3).

Run with the ComfyUI runtime interpreter (torch + diffusers + soundfile):
  runtime\\ComfyUI\\.venv\\Scripts\\python.exe scripts/probe_acestep_capabilities.py
Never touches the A750, so it can run beside a GPU job.
"""

from __future__ import annotations

import argparse
import gc
import json
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

import yaml  # noqa: E402

from drama_studio.paths import output_root, repo_root  # noqa: E402

SEED = 20261121
BPM = 72
KEY = "F major"
TIMESIG = "4"

# Rewritten after the user judged the first batch's lyrics "词一般" — that was
# a fair hit on abstract filler ("不着急 天还长"). Concrete objects this time,
# no slogans. Original text, nothing borrowed from the reference films.
LYRICS_ZH = """[verse]
豆浆摊的白气 漫过袖口
老板娘记得我 不要糖
钥匙在掌心 攥到发烫
门一开 猫就蹭上裤脚

[chorus]
今天没有大事发生
粥在锅里 轻轻翻身
光从窗帘缝里 挪到桌角
我把这一天 过得很轻"""

LYRICS_EN = """[verse]
Steam from the soy milk cart curls past my sleeve
she remembers mine, no sugar, extra spoon
I hold the key until the metal warms
the cat is waiting where I drop my shoes

[chorus]
Nothing much happened today
the porridge turned over in the pot
light moved from the curtain to the table
I carried this day lightly"""

LYRICS_JA = """[verse]
湯気のむこう 朝の角
砂糖はいらないって 覚えてくれた
鍵をにぎって あたたまるまで
ドアをあければ 猫がまつ

[chorus]
きょうは なにも おこらない
お鍋のなかで おかゆがねむる
カーテンのすきま 光がうつる
この一日を そっといだく"""

# The arrangement is held constant across the vocal arms so the caption's
# voice descriptor is the only thing that changes.
ARRANGEMENT = (
    "healing pop ballad, warm felt piano, nylon-string guitar arpeggios, "
    "gentle glockenspiel, airy string pads, light brushed drums at the chorus, "
    "tender nostalgic hopeful, close-mic intimate delivery, spacious reverb"
)
VOICE_FEMALE = (
    "female Mandarin pop vocal, breathy mezzo-soprano, slight rasp on the upper "
    "register, wide belted chorus"
)
VOICE_MALE = (
    "male Mandarin pop vocal, warm light tenor, breathy close-mic delivery, "
    "soft falsetto on the chorus"
)
VOICE_EN = "female pop vocal, clear warm alto, conversational phrasing"
VOICE_JA = "female Japanese pop vocal, soft airy tone, gentle vibrato"


def audio_models_root() -> Path:
    cfg = repo_root() / "config" / "local-paths.yaml"
    paths = yaml.safe_load(cfg.read_text(encoding="utf-8")) if cfg.exists() else {}
    return Path((paths.get("models") or {}).get("audio_models") or "models/audio")


def measure(path: Path) -> dict:
    """Objective facts only. This is not a listening judgement."""
    import numpy as np
    import soundfile as sf

    data, sr = sf.read(str(path), always_2d=True)
    mono = data.mean(axis=1)
    rms = float(np.sqrt(np.mean(mono ** 2)))
    peak = float(np.max(np.abs(data)))
    spec = np.abs(np.fft.rfft(mono * np.hanning(len(mono))))
    freqs = np.fft.rfftfreq(len(mono), 1 / sr)
    energy = np.cumsum(spec ** 2)
    total = energy[-1] if energy[-1] > 0 else 1.0

    def band(frac: float) -> float:
        idx = int(np.searchsorted(energy, frac * total))
        return float(freqs[min(idx, len(freqs) - 1)])

    db = lambda v: 20 * np.log10(max(v, 1e-12))
    return {
        "sample_rate": sr,
        "duration_s": round(len(mono) / sr, 3),
        "channels": data.shape[1],
        "rms_dbfs": round(float(db(rms)), 1),
        "peak_dbfs": round(float(db(peak)), 1),
        "energy_99_hz": round(band(0.99)),
        "energy_999_hz": round(band(0.999)),
        "silent": bool(peak < 1e-4),
    }


def audition_copy(src: Path, dst: Path) -> dict:
    """Fair-comparison loudness, not a production master."""
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src),
           "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "48000", str(dst)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        return {"audition": None, "ffmpeg_error": proc.stderr.strip()[:400]}
    return {"audition": str(dst)}


def load_pipe():
    import torch
    from diffusers import AceStepPipeline

    model = audio_models_root() / "acestep-v15-xl-turbo-diffusers"
    if not model.exists():
        raise SystemExit(f"ACE-Step not found at {model}")
    t0 = time.time()
    pipe = AceStepPipeline.from_pretrained(str(model), torch_dtype=torch.float32)
    pipe = pipe.to("cpu")
    print(f"[load] ACE-Step 1.5 XL Turbo · CPU · float32 · {time.time() - t0:.1f}s",
          flush=True)
    return pipe


def run_arm(pipe, out_dir: Path, label: str, *, prompt: str, lyrics: str,
            language: str, seconds: float, steps: int, task_type: str = "text2music",
            src_audio=None, track_name: str | None = None) -> dict:
    import torch
    import soundfile as sf

    out = out_dir / f"{label}.wav"
    print(f"\n[{label}] task={task_type}"
          f"{' track=' + track_name if track_name else ''}"
          f" · {seconds}s · {steps} steps · lang={language}", flush=True)
    kwargs = dict(
        prompt=prompt,
        lyrics=lyrics,
        vocal_language=language,
        audio_duration=seconds,
        num_inference_steps=steps,
        bpm=BPM,
        keyscale=KEY,
        timesignature=TIMESIG,
        task_type=task_type,
        generator=torch.Generator(device="cpu").manual_seed(SEED),
    )
    if src_audio is not None:
        kwargs["src_audio"] = src_audio
    if track_name:
        kwargs["track_name"] = track_name

    t0 = time.time()
    result = pipe(**kwargs)
    gen_s = time.time() - t0
    audio = result.audios[0]
    sr = getattr(pipe.vae, "sampling_rate", 48000)
    sf.write(str(out), audio.T.float().cpu().numpy(), sr)

    rec = {
        "label": label, "task_type": task_type, "track_name": track_name,
        "path": str(out), "requested_s": seconds, "steps": steps, "seed": SEED,
        "bpm": BPM, "keyscale": KEY, "timesignature": TIMESIG,
        "vocal_language": language, "generate_s": round(gen_s, 1),
        "bytes": out.stat().st_size, "prompt": prompt, "lyrics": lyrics,
        "measured": measure(out),
    }
    rec.update(audition_copy(out, out_dir / "audition" / f"{label}_audition.wav"))
    print(f"[{label}] {gen_s:.1f}s · {rec['measured']}", flush=True)
    del result, audio
    gc.collect()
    return rec


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--steps", type=int, default=8)
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--source", default=None,
                    help="stereo 48kHz wav for the extract arms")
    ap.add_argument("--only", default="all",
                    help="comma-separated arm labels, or 'all'")
    ap.add_argument("--out-dir", default=None)
    args = ap.parse_args()

    out_dir = (Path(args.out_dir) if args.out_dir else
               output_root() / "experiments" / "healing_reel" / "audio_capability")
    (out_dir / "audition").mkdir(parents=True, exist_ok=True)

    source = (Path(args.source) if args.source else
              output_root() / "experiments" / "healing_reel" / "audio" / "song_acestep_zh.wav")

    import torch
    import soundfile as sf

    src_tensor, src_seconds = None, args.seconds
    if source.exists():
        data, sr = sf.read(str(source), always_2d=True)
        if sr != 48000:
            print(f"[warn] source is {sr}Hz, pipeline expects 48000Hz", flush=True)
        src_tensor = torch.from_numpy(data).float().T
        src_seconds = len(data) / sr
        print(f"[source] {source.name} · {src_seconds:.2f}s · {sr}Hz", flush=True)
    else:
        print(f"[warn] source missing, extract arms will be skipped: {source}",
              flush=True)

    extract_caption = (
        "healing pop ballad with female Mandarin vocal, felt piano, nylon-string "
        "guitar, glockenspiel, string pads, brushed drums"
    )
    arms = {
        # priority 1 — stems
        "extract_vocals": lambda p: run_arm(
            p, out_dir, "extract_vocals", prompt=extract_caption, lyrics="",
            language="zh", seconds=src_seconds, steps=args.steps,
            task_type="extract", src_audio=src_tensor, track_name="vocals"),
        "extract_accompaniment": lambda p: run_arm(
            p, out_dir, "extract_accompaniment", prompt=extract_caption, lyrics="",
            language="zh", seconds=src_seconds, steps=args.steps,
            task_type="extract", src_audio=src_tensor, track_name="accompaniment"),
        # priority 2 — voice gender, everything else held constant
        "vocal_female_zh": lambda p: run_arm(
            p, out_dir, "vocal_female_zh", prompt=f"{VOICE_FEMALE}, {ARRANGEMENT}",
            lyrics=LYRICS_ZH, language="zh", seconds=args.seconds, steps=args.steps),
        "vocal_male_zh": lambda p: run_arm(
            p, out_dir, "vocal_male_zh", prompt=f"{VOICE_MALE}, {ARRANGEMENT}",
            lyrics=LYRICS_ZH, language="zh", seconds=args.seconds, steps=args.steps),
        # priority 3 — languages
        "vocal_en": lambda p: run_arm(
            p, out_dir, "vocal_en", prompt=f"{VOICE_EN}, {ARRANGEMENT}",
            lyrics=LYRICS_EN, language="en", seconds=args.seconds, steps=args.steps),
        "vocal_ja": lambda p: run_arm(
            p, out_dir, "vocal_ja", prompt=f"{VOICE_JA}, {ARRANGEMENT}",
            lyrics=LYRICS_JA, language="ja", seconds=args.seconds, steps=args.steps),
    }

    chosen = list(arms) if args.only == "all" else [
        a.strip() for a in args.only.split(",") if a.strip()]
    unknown = [a for a in chosen if a not in arms]
    if unknown:
        raise SystemExit(f"unknown arms: {unknown}; available: {list(arms)}")
    if src_tensor is None:
        chosen = [a for a in chosen if not a.startswith("extract_")]

    pipe = load_pipe()
    summary = {}
    for label in chosen:
        try:
            rec = arms[label](pipe)
        except Exception as exc:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            rec = {"label": label, "error": f"{type(exc).__name__}: {exc}"}
        (out_dir / f"results_{label}.json").write_text(
            json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
        summary[label] = rec
        print("\n" + json.dumps(rec, ensure_ascii=False, indent=2), flush=True)

    (out_dir / "results_all.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[done] {len(summary)} arms -> {out_dir}", flush=True)


if __name__ == "__main__":
    main()