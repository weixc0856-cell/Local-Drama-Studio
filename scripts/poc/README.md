# Isolated model POCs

Everything here is additive and self-contained; production ComfyUI on `:8188` and the production model store are never modified.

```
scripts/poc/
  start_svg_llama.ps1        # CPU llama-server on :8091 for Unlimited-SVG
  run_svg_poc.py             # image -> SVG + preview render
  make_board.py              # POC comparison board helper
```

## Archived / Rejected POCs
- **MiniMax H3 (2026-12-04)**: Dropped — 33B DiT + 27 GB int8 text encoder cannot fit A750 8 GB VRAM / 64 GB RAM at usable speed.
- **MOSS-Image & OmniXPU `int8_convrot` (2026-12-04–12-06)**: Dropped & scripts removed — ecosystem/quality beaten by `Z-Image Turbo`, `FLUX.3 Klein`, and `Qwen-Image-2.1`, and `int8_convrot` showed no end-to-end speedup on A750 due to VRAM/PCIe offload bottleneck.
