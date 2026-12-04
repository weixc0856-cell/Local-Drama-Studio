"""W4 · expand the slow-tier ambience pool on pure CPU, in parallel with GPU image batches.

Stable Audio Open 1.0 (Stability Community License, commercial-free under $1M), 25 steps,
torch.float32 on CPU. bf16 falls out of the oneDNN fast path and is ~414x slower here.

Reuses the existing generator in run_music_evaluation.py rather than re-implementing the
pipeline. Outputs land under the external content root; the repo keeps only the manifest.

Every new asset is registered as PENDING / PENDING_HUMAN_REVIEW: rights are clear, but
nothing enters a finished cut until the owner has actually listened to it.

Usage:
    runtime\\ComfyUI\\.venv\\Scripts\\python.exe scripts/expand_ambient_sfx.py
    ... --scenes rainy_bookstore,street_cafe --seconds 30 --steps 25
    ... --dry-run          # print the plan, load nothing
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from drama_studio.paths import output_location  # noqa: E402
from audio_asset_entry import sha256, duration_ms  # noqa: E402

MANIFEST = REPO_ROOT / "assets" / "audio" / "manifest.json"
SFX_README = REPO_ROOT / "assets" / "audio" / "sfx" / "README.md"
NEGATIVE = "music, melody, singing, speech, clipping, glitch, distortion, buzzing"

# One bed per journal_split subject. Descriptive ambience only -- exclusions go in the
# negative prompt, never as "no music" inside the positive.
SCENES = [
    ("rainy_bookstore", "雨天书店",
     "Quiet second-hand bookstore interior on a rainy afternoon, steady rain tapping the "
     "window glass, low distant thunder, soft page turns, wooden floor creaks, warm room tone",
     ["rain", "indoor", "bookstore", "calm"]),
    ("street_cafe", "街头咖啡馆",
     "Outdoor sidewalk cafe ambience, gentle indistinct chatter, cups and saucers clinking, "
     "espresso machine hiss, a passing bicycle, calm city street tone",
     ["cafe", "street", "urban", "daytime"]),
    ("ginkgo_bench", "银杏长椅",
     "Autumn park bench under ginkgo trees, dry leaves rustling and falling, light breeze "
     "through branches, distant sparrows, faint footsteps on gravel, peaceful open air tone",
     ["park", "autumn", "outdoor", "wind"]),
    ("vintage_tram", "老式电车",
     "Old vintage tram interior in motion, rhythmic wheel clatter on rails, wooden body creaks, "
     "a bell ding, muffled street noise through the windows, steady mechanical hum",
     ["tram", "transport", "mechanical", "retro"]),
    ("flower_shop_door", "花店木门",
     "Small flower shop entrance, a wooden door with a brass bell opening and closing, water "
     "sprinkled on petals, scissors trimming stems, quiet street outside, intimate room tone",
     ["shop", "bell", "indoor", "intimate"]),
    ("seaside_lighthouse", "海边灯塔",
     "Seaside headland near a lighthouse, slow ocean waves breaking on rocks, wind gusts across "
     "grass, distant gulls, a faint foghorn far away, wide open coastal tone",
     ["sea", "wind", "outdoor", "wide"]),
    ("afternoon_bakery", "午后烘焙店",
     "Warm neighbourhood bakery in the afternoon, oven door opening, trays clinking, paper bags "
     "rustling, soft indistinct customer murmur, extractor fan hum, cosy interior tone",
     ["bakery", "indoor", "warm", "daytime"]),
    ("dusk_footbridge", "黄昏天桥",
     "City pedestrian footbridge at dusk, steady traffic flowing below, footsteps on a metal "
     "deck, wind across the railing, distant sirens far away, evening urban tone",
     ["city", "dusk", "outdoor", "traffic"]),
]


def asset_id(scene: str, seconds: int) -> str:
    return f"amb_{scene}_{seconds}s"


def manifest_entry(scene: str, zh: str, tags: list[str], wav: Path, seconds: int,
                   steps: int, seed: int, gen_s: float) -> dict:
    return {
        "id": asset_id(scene, seconds),
        "kind": "sfx",
        "name": zh,
        "path": f"assets/audio/sfx/{wav.name}",
        "sha256": sha256(wav),
        "duration_ms": duration_ms(wav),
        "license_type": "self-generated with stable-audio-open-1.0 (Stability Community License)",
        "license_evidence": "assets/audio/sfx/README.md",
        "commercial_allowed": True,
        "attribution_required": False,
        "source_url": None,
        "source": "model:stable_audio_open_1_0, CPU float32",
        "generator": {"engine": "stable_audio_open_1_0", "steps": steps, "seed": seed,
                      "device": "cpu", "dtype": "float32", "generate_s": round(gen_s, 1)},
        "status": "PENDING",
        "review_status": "PENDING_HUMAN_REVIEW",
        "style_tags": tags,
        "default_gain_db": -28.0,
        "note": "环境底噪，供 journal_split 分屏特辑使用。权利清晰，听感未审，不得进成片。",
        "added_on": time.strftime("%Y-%m-%d"),
    }


def register(entries: list[dict]) -> int:
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    known = {a.get("id") or a.get("asset_id") for a in data["assets"]}
    added = 0
    for e in entries:
        if e["id"] in known:
            print(f"[Skip] {e['id']} already registered", flush=True)
            continue
        data["assets"].append(e)
        added += 1
    if added:
        MANIFEST.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        rows = "\n".join(
            f"| `{e['path'].split('/')[-1]}` | {e['name']} | {e['duration_ms'] // 1000} s | "
            f"`PENDING`（听感待审） |" for e in entries)
        with SFX_README.open("a", encoding="utf-8") as fh:
            fh.write(f"\n## 环境底噪扩充（{time.strftime('%Y-%m-%d')}，Stable Audio Open 1.0）\n\n"
                     "模型生成，非第三方采样。Stability Community License，年营收 <100 万美元商用免费。\n"
                     "纯 CPU float32，25 步。**全部 `PENDING`，人工听感通过后才可改 `APPROVED` 进成片。**\n\n"
                     "| 文件 | 场景 | 时长 | 状态 |\n|---|---|---|---|\n" + rows + "\n")
    return added


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenes", default="all", help="comma-separated scene ids, or 'all'")
    ap.add_argument("--seconds", type=int, default=30)
    ap.add_argument("--steps", type=int, default=25)
    ap.add_argument("--seed-base", type=int, default=4200)
    ap.add_argument("--force", action="store_true", help="regenerate even if the wav exists")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-register", action="store_true")
    args = ap.parse_args()

    wanted = None if args.scenes == "all" else set(args.scenes.split(","))
    plan = [(i, s) for i, s in enumerate(SCENES) if wanted is None or s[0] in wanted]
    if not plan:
        raise SystemExit(f"no matching scenes; known: {[s[0] for s in SCENES]}")

    out_dir = output_location("assets", "audio", "sfx")
    log_dir = output_location("experiments", "ambient_sfx", time.strftime("%Y%m%d"))
    out_dir.mkdir(parents=True, exist_ok=True)
    log_dir.mkdir(parents=True, exist_ok=True)

    if args.dry_run:
        for i, (scene, zh, prompt, tags) in plan:
            print(f"{asset_id(scene, args.seconds)} | {zh} | seed {args.seed_base + i}\n  {prompt}\n")
        print(f"{len(plan)} beds x {args.seconds}s x {args.steps} steps, CPU float32. "
              f"Budget ~{len(plan) * 204 / 60:.0f} min (measured 204 s/bed at 25 steps).")
        return 0

    from run_music_evaluation import run_stable_audio_case  # noqa: E402  (loads torch lazily)

    records, entries = [], []
    for i, (scene, zh, prompt, tags) in plan:
        wav = out_dir / f"{asset_id(scene, args.seconds)}.wav"
        if wav.exists() and not args.force:
            print(f"[Skip] {wav.name} exists", flush=True)
            continue
        item = {"case_id": asset_id(scene, args.seconds), "scene": zh, "prompt": prompt,
                "negative_prompt": NEGATIVE, "duration_s": args.seconds,
                "steps": args.steps, "seed": args.seed_base + i}
        t0 = time.time()
        try:
            rec = run_stable_audio_case(item, wav)
            rec["prompt"] = prompt
            records.append(rec)
            entries.append(manifest_entry(scene, zh, tags, wav, args.seconds,
                                          args.steps, args.seed_base + i, time.time() - t0))
        except Exception as exc:
            print(f"[FAIL] {scene}: {exc}", flush=True)
            records.append({"case_id": item["case_id"], "status": "FAILED", "error": str(exc)[:800]})
        (log_dir / "generation.json").write_text(
            json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")

    added = 0 if args.no_register else register(entries)
    ok = sum(1 for r in records if r.get("status") == "SUCCESS")
    print(f"\n[DONE] {ok}/{len(plan)} generated, {added} registered as PENDING. "
          f"Log: {log_dir / 'generation.json'}", flush=True)
    print("下一步：人工试听 → 通过的条目把 status 改成 APPROVED、review_status 改成 HUMAN_APPROVED。", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())