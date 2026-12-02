"""Wait for the running style queue to finish, then finish the remaining batches in order.

Why a watcher at all: the Arc A750 runs one diffusion task at a time (CLAUDE.md), and the
style queue still owns the GPU. The queue process was started before `p_resort` and
`fixes_v1` were added to run_style_queue.STAGES, so it will NOT run them itself; the
older watcher that was supposed to take over died with the previous session.

Chain:
  1. wait for the current run_style_queue.py to exit
  2. run the two remaining style stages: p_resort_v1 (32) + fixes_v1 (20)
  3. ensure ComfyUI is up, run a seven-image taxonomy smoke that spans the medium
     families most likely to fail (photoreal trend, alt-process, woodblock, 2D, 3D,
     graphic pattern, ink animation)
  4. stop ComfyUI

谁启动谁停止: run_style_queue --only already starts and stops ComfyUI; this script
restarts it for the smoke and stops it again.

  python scripts/queue_then_smoke.py            # chain, run smoke1
  python scripts/queue_then_smoke.py --run x1
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from drama_studio.paths import output_location

REPO = Path(__file__).resolve().parent.parent
PY = REPO / ".venv" / "Scripts" / "python.exe"
COMFY = "http://127.0.0.1:8188"
STYLES = ("cream_style,cyanotype,taohuawu_nianhua,xianxia_character_art,"
          "archviz_blue_hour,xiangyun_pattern,shuimo_animation")
QUEUE_MARKER = "run_style_queue.py"


def log(msg: str, fh) -> None:
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    fh.write(line + "\n")
    fh.flush()


def queue_alive() -> bool:
    """Any python process still running the style queue?"""
    cmd = ("Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
           "Select-Object -ExpandProperty CommandLine")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", cmd],
                             capture_output=True, text=True, timeout=60)
    except Exception:
        return True  # cannot tell -> assume busy, keep waiting
    return QUEUE_MARKER in (out.stdout or "")


def comfy_live() -> bool:
    try:
        with urllib.request.urlopen(f"{COMFY}/queue", timeout=5) as r:
            json.loads(r.read().decode("utf-8"))
        return True
    except Exception:
        return False


def ensure_comfy(fh) -> bool:
    if comfy_live():
        log("ComfyUI already live", fh)
        return True
    log("starting ComfyUI", fh)
    subprocess.call(["powershell", "-NoProfile", "-File", str(REPO / "scripts" / "start.ps1")],
                    cwd=REPO)
    for _ in range(30):
        if comfy_live():
            log("ComfyUI is live", fh)
            return True
        time.sleep(6)
    return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="smoke1")
    ap.add_argument("--max-wait-hours", type=float, default=14.0)
    ap.add_argument("--styles", default=STYLES)
    args = ap.parse_args()

    out_dir = output_location("experiments", "image_styles") / args.run
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(out_dir / "runner.log", "a", encoding="utf-8") as fh:
        log(f"watcher armed; waiting for {QUEUE_MARKER} to exit", fh)
        deadline = time.time() + args.max_wait_hours * 3600
        while queue_alive():
            if time.time() > deadline:
                log(f"queue still running after {args.max_wait_hours}h; giving up", fh)
                return 2
            time.sleep(60)
        log("queue finished", fh)

        # The running queue predates these stages, so run them explicitly now.
        log("running remaining style stages: p_resort,fixes_v1", fh)
        rc_style = subprocess.call([str(PY), "scripts/run_style_queue.py",
                                    "--only", "p_resort,fixes_v1"], cwd=REPO)
        log(f"style stages exited {rc_style}", fh)

        if not ensure_comfy(fh):
            log("ComfyUI did not come up; smoke not run", fh)
            return 3

        argv = [str(PY), "scripts/benchmark_image_styles.py", "--plan", "phase1",
                "--styles", args.styles, "--run", args.run]
        log("running: " + " ".join(argv), fh)
        rc = subprocess.call(argv, cwd=REPO)
        log(f"smoke exited {rc}", fh)

        log("stopping ComfyUI (谁启动谁停止)", fh)
        subprocess.call(["powershell", "-NoProfile", "-File", str(REPO / "scripts" / "stop.ps1")],
                        cwd=REPO)
        return rc


if __name__ == "__main__":
    raise SystemExit(main())
