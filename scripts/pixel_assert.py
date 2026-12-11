#!/usr/bin/env python3
"""Pixel-level proof that an engine/plugin/LoRA claim actually changed the render.

House rule (CLAUDE.md): a side-by-side board is not evidence. Any claim that a
LoRA, plugin, node, sampler or setting "took effect" must come with a diff
against the no-plugin baseline rendered at the same seed and prompt.

    python scripts/pixel_assert.py actual.png baseline.png --min-mean 0.5

Exit 0 = measurable effect, exit 1 = no effect (the claim is void).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageChops


def diff_stats(a: Path | str, b: Path | str) -> dict:
    ia = Image.open(a).convert("RGB")
    ib = Image.open(b).convert("RGB")
    if ia.size != ib.size:
        ib = ib.resize(ia.size, Image.LANCZOS)
    hist = ImageChops.difference(ia, ib).convert("L").histogram()
    total = sum(hist)
    max_diff = max(i for i, c in enumerate(hist) if c)
    return {
        "mean": sum(i * c for i, c in enumerate(hist)) / total,
        "max": max_diff,
        "changed_frac": sum(c for i, c in enumerate(hist) if i > 2) / total,
        "size": ia.size,
    }


def assert_effect(actual: Path | str, baseline: Path | str, min_mean: float = 0.5,
                  label: str = "effect") -> dict:
    """Raise AssertionError unless `actual` differs measurably from `baseline`."""
    s = diff_stats(actual, baseline)
    if s["max"] == 0 or s["mean"] < min_mean:
        raise AssertionError(
            f"{label}: NO measurable effect vs baseline "
            f"(mean {s['mean']:.2f} < {min_mean}, max {s['max']}). "
            "The claimed LoRA/plugin/setting is inert.")
    return s


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("actual")
    ap.add_argument("baseline")
    ap.add_argument("--min-mean", type=float, default=0.5)
    ap.add_argument("--label", default="effect")
    args = ap.parse_args()
    try:
        s = assert_effect(args.actual, args.baseline, args.min_mean, args.label)
    except AssertionError as exc:
        print(f"FAIL {exc}")
        return 1
    print(f"PASS {args.label}: mean {s['mean']:.2f}, max {s['max']}, "
          f"changed>2/255 {s['changed_frac']*100:.1f}% at {s['size'][0]}x{s['size'][1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
