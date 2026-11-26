"""Serial style-range queue: one GPU, one stage at a time, restart-and-resume on failure.

Each stage runs the benchmark; if it aborts (dead XPU worker / HTTP down) ComfyUI is
restarted and the SAME stage re-run once — resume skips PNGs already on disk. Boards and
review pages are built after the images. ComfyUI is stopped at the end (谁启动谁停止).

  python scripts/run_style_queue.py
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PY = REPO / ".venv" / "Scripts" / "python.exe"
BENCH = ["scripts/benchmark_visual_style_range.py"]

STAGES = [
    ("bold_v3", BENCH + ["--all", "--run", "bold_v3"],
     [["scripts/build_style_review_pages.py", "--run", "bold_v3"]]),
    ("x_round1", BENCH + ["--catalog", "visual_style_x_catalog.yaml",
                          "--profiles", "visual_style_x_profiles.yaml",
                          "--all", "--run", "x_round1"],
     [["scripts/build_style_review_pages.py", "--run", "x_round1"]]),
    ("boldness_ladder_v2", BENCH + ["--catalog", "visual_style_boldness_ladder_v2.yaml",
                                    "--profiles", "visual_style_boldness_profiles.yaml",
                                    "--all", "--run", "boldness_ladder_v2"],
     [["scripts/boldness_ladder.py", "board", "--run", "boldness_ladder_v2"]]),
    # bold_v3's P series came out all-swimwear: boldness was reached by collapsing the
    # garment category. Re-run with resort garments at equally extreme cuts.
    ("p_resort", BENCH + ["--themes", "P1,P2,P3,P4,P5,P6,P7,P8", "--run", "p_resort_v1"],
     [["scripts/build_style_review_pages.py", "--run", "p_resort_v1"]]),
    # Diversity audit fixes: equipment nouns removed from lighting (A12/A14/M3),
    # M3/M5 lighting de-duplicated, H5 wardrobe no longer identical to H3.
    ("fixes_v1", BENCH + ["--themes", "A12,A14,M3,M5,H5", "--run", "fixes_v1"],
     [["scripts/build_style_review_pages.py", "--run", "fixes_v1"]]),
]


def run(argv: list[str]) -> int:
    print(f"\n>>> {' '.join(argv)}", flush=True)
    return subprocess.call([str(PY), *argv], cwd=REPO)


def restart_comfy() -> bool:
    subprocess.call(["powershell", "-File", str(REPO / "scripts" / "stop.ps1")], cwd=REPO)
    return subprocess.call(["powershell", "-File", str(REPO / "scripts" / "start.ps1")],
                           cwd=REPO) == 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="comma list of stage names to run; default = all")
    args = ap.parse_args()
    stages = STAGES
    if args.only:
        want = {s.strip() for s in args.only.split(",")}
        stages = [s for s in STAGES if s[0] in want]
    sys.path.insert(0, str(REPO / "src"))
    import produce
    if not produce.check_comfy_live() and not restart_comfy():
        print("ComfyUI could not be started; aborting", flush=True)
        sys.exit(1)
    failed = []
    for name, argv, after in stages:
        print(f"\n===== STAGE {name} =====", flush=True)
        code = run(argv)
        if code != 0:
            print(f"{name} exited {code}; restarting ComfyUI and resuming once", flush=True)
            code = run(argv) if restart_comfy() else code
        if code != 0:
            failed.append(name)
            print(f"{name} FAILED after retry; continuing to next stage", flush=True)
        for extra in after:
            run(extra)
    subprocess.call(["powershell", "-File", str(REPO / "scripts" / "stop.ps1")], cwd=REPO)
    print("\nqueue finished. failed stages: " + (", ".join(failed) or "none"), flush=True)
    sys.exit(1 if failed else 0)