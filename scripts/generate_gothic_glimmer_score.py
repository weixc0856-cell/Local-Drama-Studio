"""Original score for 《拾光》 (Gathering Light). CPU only, ACE-Step 1.5 XL.

Reuses generate_healing_score.make_acestep (fp32 CPU contract, explicit
bpm/keyscale/timesignature) with the film's musical direction: slow 3/4
waltz, strings + piano, tender dreamy with a magical shimmer, not sad.
45s cue covers ~40s picture plus fade headroom. Never touches the A750.

Run with the ComfyUI runtime interpreter:
  runtime\\ComfyUI\\.venv\\Scripts\\python.exe scripts/generate_gothic_glimmer_score.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import generate_healing_score as hs  # noqa: E402
from drama_studio.paths import output_root  # noqa: E402

SCORE_PROMPT = (
    "cinematic dreamy fantasy waltz, lush orchestral strings, warm felt piano, "
    "gentle celesta sparkles, soft harp arpeggios, tender enchanting hopeful, "
    "slow swirling waltz, magical shimmer, delicate music-box accents, "
    "spacious reverb, no drums, no percussion beat, instrumental"
)


def main() -> None:
    hs.MUSIC_BPM = 72
    hs.MUSIC_KEY = "F major"
    hs.MUSIC_TIMESIG = "3"
    hs.SEED = 4212

    out_dir = output_root() / "experiments" / "gothic_glimmer" / "audio"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / "score_gathering_light.wav"
    if out.exists():
        print(f"SKIP (exists): {out}", flush=True)
        return
    rec = hs.make_acestep(out, 45.0, 8, prompt=SCORE_PROMPT, label="GatheringLight")
    (out_dir / "results_score.json").write_text(
        json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rec, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()