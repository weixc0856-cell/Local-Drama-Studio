# CLAUDE.md

Guidance for Claude Code working in Local-Drama-Studio.

## Project Summary & Current State (v2.0)
Local multi-modal short-drama and documentary production pipeline:
- **Image Generation (3-Engine Routing)**:
  - `z_image_turbo` (Daily Primary): Alibaba 6B single-stream DiT (Q4_K_M), 8 steps, CFG 1.0, `euler`/`simple`. Zero-LoRA candid realism, natural skin pores, East Asian bone structure, fast high-throughput & Style Atlas.
  - `qwen_image_2_1` (Optional Flagship Cinema / Portrait): `qwen_image_2.1_Q4_K_M.gguf` + `qwen3vl_8b_w4a8.safetensors` (`type: qwen_image`, CPU) + `qwen_image_2.1_vae_bf16.safetensors` (`optional: true` in `config/models.yaml`). **20 steps, CFG 3.5, `euler`/`simple`**; enable native `EasyCache (0.2, 0.15-0.95)` on soft portrait scenes (~826s), **disable `EasyCache` on complex architecture/perspective** (`s01-t2i-ab`).
  - `flux_3_klein` (Specialist / Compare): 16 steps, CFG 1.0, **`euler`/`simple`** (ADR-033 bans all `*_sde` samplers on Intel XPU), empty negative prompt, mandatory prompt upsampling. Pure landscape, industrial mechanics, aerodynamics, and English typography (no East Asian portraits).
- **Video Generation**:
  - `wan22_14b_i2v` (legacy workflow ID): Wan 2.1 I2V 14B 480p GGUF + LightX2V LoRA + 64GB DDR5 Block Swap + `wan_2.1_vae`. **Wan 5B is RETIRED (ADR-031)**.
  - **Dual Presets**: `quality` (`wan_D`, default production: **8 steps / LightX2V 0.70 / CFG 1.0 / `20→32fps`**) and `fast` (`--draft` default: **6 steps / LightX2V 1.0 / CFG 1.0 / `16→32fps`**).
  - **Widescreen Guard**: On 16:9 480P, enforce medium close-up (waist-up) and shallow DoF. Post-process: 2x Lanczos 2K + FFmpeg `minterpolate` 32fps.
- **Commercial Audio (100% Permissive License)**:
  - `stable_audio_open_1_0` (Stability Community License, 25 steps CPU) & `acestep_1_5_xl` (MIT/Apache 2.0, 8 steps CPU).
  - **Blacklisted**: Meta MusicGen, HKUST YuE (CC-BY-NC 4.0 prohibited).

## Path & Storage Invariants (Zero Absolute Paths in Repo)
- **Decoupled roots**: Repo (`./`) holds code, config, workflows, docs. Content (`$DRAMA_OUTPUT_ROOT`, strictly outside the checkout via `config/local-paths.yaml` or `DRAMA_OUTPUT_ROOT`) holds `projects/`, `build/`, `deliver/`, `experiments/`, `outputs/`.
- **Output areas**: Final packages -> `deliver/<media>/YYYYMMDD-topic/`; disposable intermediates -> `build/`; review media/prompts/notes -> `experiments/YYYYMMDD-topic/`. Use `--draft --async` for test renders.
- **Path Resolution**: Always use `config/local-paths.yaml` or `drama_studio.paths`. Never hardcode drive letters (`C:`, `D:`) or usernames in git-tracked files.
- **Model Storage**: Canonical weights live in `$DRAMA_MODELS_ROOT` (`config/local-paths.yaml`).

## Standard Commands
```powershell
# Status & Tests
python src/produce.py status
.venv\Scripts\python.exe -m pytest

# Image Production (add --async for non-blocking submit-and-return)
python src/produce.py image --project <id> --type portrait --prompt "..." --async
python src/produce.py image --project <id> --type industrial --prompt "..." --async   # AB compare
python src/produce.py image --project <id> --type journal_split --image <photo.png> --style watercolor --async

# Video Production & Task Management
python src/produce.py video --project <id> --image <DRAMA_OUTPUT_ROOT>/deliver/images/<id>/anchor.png --aspect 9:16 --preset quality --async
python src/produce.py task list | status <task_id> | log <task_id> [--tail 50]

# Z-Image Style Atlas
python src/produce.py atlas list -c C
python src/produce.py atlas compile -s song_aesthetics --subject "..."
python src/produce.py atlas mix --base song_aesthetics --borrow luxury_product --dims lighting,color_texture
python src/produce.py atlas benchmark --mode recipe --all --seeds 42 --size square --live --resume
```

## Z-Image Style Atlas (`config/z_image_styles.yaml`)
- **46 recipes** across 9 categories, 7 dimensions (`subject`, `scene`, `composition`, `lighting`, `medium_style`, `color_texture`, `constraints`), plus `config/z_image_style_vocabulary.yaml` (75 phrases).
- **Zero negative prompt**: Turbo is 8-step distilled; express exclusions positively (`a clean frame without graphic overlays`). Put on-screen text in `"double quotes"`.
- **One primary medium per prompt.** `atlas mix` warns on cross-medium `medium_style` borrows.
- **Baseline (A750, 1024x1024)**: mean ~192s (36s resident, 200-250s when text encoder spills to CPU).
- **Human-only rubric scores** (`atlas score`); never fabricate scores. Details & known failure modes: `docs/Z_IMAGE_TURBO_STYLE_ATLAS.md`, `docs/Z_IMAGE_STYLE_FINDINGS.md`.

## Hardware & Runtime Rules (Intel Arc A750 8GB + 64GB DDR5)
- **Environments**: Root `.venv` (Python 3.12, orchestration); `runtime/ComfyUI/.venv` (PyTorch XPU + ComfyUI).
- **GPU Exclusivity**: A750 (8GB VRAM) runs one Diffusion task at a time; CPU audio runs concurrently.
- **Ports**: ComfyUI `8188`; local LLM `8080`; VoxCPM2 `50000`.
- **Repo Hygiene**: Never commit `*.mp4`, `*.wav`, `*.png` or large binaries; keep under `$DRAMA_OUTPUT_ROOT`.

## Engine-Effect Claims (Hard Rule)
Never claim a LoRA, node, or setting "took effect" by eyeballing a board. Render the same seed and prompt with/without the change and verify pixel diff (`tests/test_pixel_assert.py`):
```powershell
python scripts/pixel_assert.py actual.png baseline.png --min-mean 0.5
```
- **Flux3 LoRAs**: Only Flux3-native keys (`content_mode_blocks.*`, `single_blocks.*`, `txt_mode_blocks.*`) with `diffusion_model.` prefix load; convert diffusers LoRAs via `scripts/convert_lora_keys.py`.
- **Cache trap**: `LoraLoaderModelOnly` has no `IS_CHANGED` — rename the file or restart ComfyUI after modifying a LoRA in place.

## Token Economy & Session Hygiene
- **One phase per session**: Persist results to disk, then `/compact` or start fresh (<150K context; auto-compact backstop at 180K).
- **No foreground waits**: Run long jobs in background (`--async` / `run_in_background`), end turn, and resume on completion. No sleep/polling loops.
- **Board-first image review**: Inspect `boards/` contact sheets first; open full-res or `crop` images only to resolve specific doubts.
- **Bounded reads**: Use file read/search tools rather than `cat`/`sed`/`head` shell pipelines.
- **Enforcement & Audit**: Claude (`scripts/hooks/token_guard.py`), Codex (`scripts/hooks/codex_token_guard.py`), audit spend via `python scripts/token_audit.py --app claude|codex|agy --days 7`. Port details: `docs/TOKEN_ECONOMY_PORT.md`.
