"""Original score + ambience for a 温馨治愈系 / 日系氛围感 reel. CPU only.

Division of labour follows the upstream guidance, not habit:
  ACE-Step 1.5 XL Turbo  -> the music. Its pipeline exposes bpm / keyscale /
                            timesignature, so the cue is specified musically
                            instead of hinted at in prose. Turbo is guidance-
                            distilled: the pipeline coerces guidance_scale to
                            1.0 itself (pipeline_ace_step.py:944).
  Stable Audio Open 1.0  -> the ambience bed. Its model card states it is
                            "better at generating sound effects and field
                            recordings than music", ceiling 47s / 44.1kHz.
                            Steps raised from our usual 25 toward the card's
                            100-200 examples.

Instrumental is expressed as lyrics="" plus "instrumental" in the caption;
this pipeline has no [inst] token.

Run with the ComfyUI runtime interpreter (torch + diffusers + soundfile):
  runtime\\ComfyUI\\.venv\\Scripts\\python.exe scripts/generate_healing_score.py
Never touches the A750, so it can run beside a GPU job.
"""

from __future__ import annotations

import argparse
import gc
import json
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

import yaml  # noqa: E402

from drama_studio.paths import output_root, repo_root  # noqa: E402

SEED = 20261121

# Comma-separated tags per ACE-Step's own UI guidance. Caption budget is 256
# tokens (max_text_length), so this stays a tag list, not an essay.
MUSIC_PROMPT = (
    "Japanese healing ambient pop, warm felt piano, soft nylon-string guitar arpeggios, "
    "gentle glockenspiel, airy sustained string pads, faint tape warmth, "
    "tender nostalgic hopeful, slow gentle bloom, spacious reverb, "
    "no drums, no percussion beat, instrumental"
)
MUSIC_BPM = 72
MUSIC_KEY = "F major"
MUSIC_TIMESIG = "4"

VOCAL_PROMPT = (
    "Japanese healing pop ballad, soft intimate female vocal, close-mic breathy delivery, "
    "warm felt piano, nylon-string guitar arpeggios, gentle glockenspiel, airy string pads, "
    "light brushed drums entering at the chorus, tender nostalgic hopeful, spacious reverb"
)

AMBIENCE_PROMPT = (
    "Quiet night city ambience heard from a pedestrian overpass, distant steady traffic hum, "
    "occasional car passing far below, soft light wind, faint low urban rumble, "
    "field recording, wide stereo, no music"
)
AMBIENCE_NEGATIVE = (
    "music, melody, instruments, piano, guitar, vocals, speech, talking, "
    "loud horns, sirens, distortion, crackling, low quality"
)

# Original lyrics written for this test. Structure tags follow ACE-Step's own
# guidance ([verse] / [chorus]). Nothing here is borrowed from the reference
# films' songs or copy.
LYRICS_ZH = """[verse]
风把窗帘掀起一角
面包的香气还没散
我把昨天的话 留在杯底
今天的太阳 替我说完

[chorus]
不着急 天还长
光会一寸一寸挪到手上
不着急 慢慢暖
平常的一天 也值得被喜欢"""


def audio_models_root() -> Path:
    cfg = repo_root() / "config" / "local-paths.yaml"
    paths = yaml.safe_load(cfg.read_text(encoding="utf-8")) if cfg.exists() else {}
    return Path((paths.get("models") or {}).get("audio_models") or "models/audio")


def make_acestep(out: Path, seconds: float, steps: int, *, prompt: str,
                 lyrics: str = "", vocal_language: str = "en", label: str) -> dict:
    import torch
    import soundfile as sf
    from diffusers import AceStepPipeline

    model = audio_models_root() / "acestep-v15-xl-turbo-diffusers"
    if not model.exists():
        raise SystemExit(f"ACE-Step not found at {model}")
    print(f"\n[{label}] ACE-Step 1.5 XL Turbo · CPU · {seconds}s · {steps} steps · "
          f"{MUSIC_BPM}bpm {MUSIC_KEY} {MUSIC_TIMESIG}/4 · lang {vocal_language} · "
          f"{'vocal' if lyrics.strip() else 'instrumental'}", flush=True)
    t0 = time.time()
    # float32, not bfloat16: on this CPU a bf16 matmul is ~400x slower than fp32
    # (measured 1262ms vs 3.05ms at 1024^3), because bf16 falls off the oneDNN
    # fast path. A bf16 CPU run of this pipeline does not finish in useful time.
    pipe = AceStepPipeline.from_pretrained(str(model), torch_dtype=torch.float32)
    pipe = pipe.to("cpu")
    load_s = time.time() - t0
    print(f"[{label}] loaded in {load_s:.1f}s", flush=True)

    t1 = time.time()
    result = pipe(
        prompt=prompt,
        lyrics=lyrics,
        vocal_language=vocal_language,
        audio_duration=seconds,
        num_inference_steps=steps,
        bpm=MUSIC_BPM,
        keyscale=MUSIC_KEY,
        timesignature=MUSIC_TIMESIG,
        generator=torch.Generator(device="cpu").manual_seed(SEED),
    )
    gen_s = time.time() - t1
    audio = result.audios[0]
    sr = getattr(pipe.vae, "sampling_rate", 48000)
    sf.write(str(out), audio.T.float().cpu().numpy(), sr)
    rec = {"engine": "acestep_1_5_xl", "label": label, "path": str(out),
           "sample_rate": sr, "requested_s": seconds, "steps": steps, "seed": SEED,
           "bpm": MUSIC_BPM, "keyscale": MUSIC_KEY, "timesignature": MUSIC_TIMESIG,
           "vocal_language": vocal_language, "has_lyrics": bool(lyrics.strip()),
           "load_s": round(load_s, 1), "generate_s": round(gen_s, 1),
           "bytes": out.stat().st_size, "prompt": prompt, "lyrics": lyrics}
    print(f"[{label}] wrote {out.name} in {gen_s / 60:.1f} min @ {sr}Hz", flush=True)
    del pipe, result, audio
    gc.collect()
    return rec


def make_ambience(out: Path, seconds: float, steps: int) -> dict:
    import torch
    import soundfile as sf
    from diffusers import StableAudioPipeline

    model = audio_models_root() / "stable-audio-open-1.0"
    if not model.exists():
        raise SystemExit(f"Stable Audio not found at {model}")
    print(f"\n[Ambience] Stable Audio Open 1.0 · CPU · {seconds}s · {steps} steps", flush=True)
    t0 = time.time()
    pipe = StableAudioPipeline.from_pretrained(str(model), torch_dtype=torch.float32)
    pipe = pipe.to("cpu")
    load_s = time.time() - t0
    print(f"[Ambience] loaded in {load_s:.1f}s", flush=True)

    t1 = time.time()
    result = pipe(
        prompt=AMBIENCE_PROMPT,
        negative_prompt=AMBIENCE_NEGATIVE,
        num_inference_steps=steps,
        audio_end_in_s=seconds,
        num_waveforms_per_prompt=1,
        generator=torch.Generator(device="cpu").manual_seed(SEED),
    )
    gen_s = time.time() - t1
    audio = result.audios[0].T.float().cpu().numpy()
    sr = pipe.vae.sampling_rate
    sf.write(str(out), audio, sr)
    rec = {"engine": "stable_audio_open_1_0", "path": str(out), "sample_rate": sr,
           "requested_s": seconds, "steps": steps, "seed": SEED,
           "load_s": round(load_s, 1), "generate_s": round(gen_s, 1),
           "bytes": out.stat().st_size, "prompt": AMBIENCE_PROMPT,
           "negative": AMBIENCE_NEGATIVE}
    print(f"[Ambience] wrote {out.name} in {gen_s / 60:.1f} min @ {sr}Hz", flush=True)
    del pipe, result, audio
    gc.collect()
    return rec


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=42.0,
                    help="instrumental cue length; Stable Audio caps at 47s")
    ap.add_argument("--vocal-seconds", type=float, default=60.0,
                    help="verse+chorus needs more room than an instrumental bed")
    ap.add_argument("--music-steps", type=int, default=8)
    ap.add_argument("--ambience-steps", type=int, default=100)
    ap.add_argument("--only", choices=["all", "music", "vocal", "ambience"], default="all")
    ap.add_argument("--out-dir")
    args = ap.parse_args()

    out_dir = (Path(args.out_dir) if args.out_dir else
               output_root() / "experiments" / "healing_reel" / "audio")
    out_dir.mkdir(parents=True, exist_ok=True)

    arms = {
        "music": lambda: make_acestep(
            out_dir / "score_acestep.wav", args.seconds, args.music_steps,
            prompt=MUSIC_PROMPT, label="Music"),
        "vocal": lambda: make_acestep(
            out_dir / "song_acestep_zh.wav", args.vocal_seconds, args.music_steps,
            prompt=VOCAL_PROMPT, lyrics=LYRICS_ZH, vocal_language="zh", label="Vocal"),
        "ambience": lambda: make_ambience(
            out_dir / "ambience_stableaudio.wav", min(args.seconds, 47.0),
            args.ambience_steps),
    }
    chosen = list(arms) if args.only == "all" else [args.only]

    for label in chosen:
        try:
            rec = arms[label]()
        except Exception as exc:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            rec = {"engine": label, "error": f"{type(exc).__name__}: {exc}"}
        (out_dir / f"results_{label}.json").write_text(
            json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
        print("\n" + json.dumps(rec, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()