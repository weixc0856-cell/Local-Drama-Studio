"""Pause the gothic_glimmer video batch at the current shot boundary, then free 8188.

User instruction (2026-11-22): finish the current render group, stop, release the
ports, continue later. Mechanism: wait until the in-flight shot's raw frames are
all extracted (render done, post-processing is pure CPU/ffmpeg), then stop the
ComfyUI process. The batch's own check_comfy_live() gate aborts cleanly before the
next shot is submitted; finished shots are recorded in videos_manifest.json.

Resume later with:
  .venv\\Scripts\\python.exe scripts/generate_gothic_glimmer_videos.py
(completed shots are skipped). ComfyUI must be running again before resuming.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
import produce  # noqa: E402

SIDS = [f"S{i:02d}" for i in range(1, 13)]
FRAME_TARGET = 49
RENDER_TIMEOUT_S = 45 * 60


def comfy_pid() -> int | None:
    out = subprocess.run(["netstat", "-ano", "-p", "TCP"],
                         capture_output=True, text=True).stdout
    for line in out.splitlines():
        if ":8188" in line and "LISTENING" in line:
            try:
                return int(line.split()[-1])
            except ValueError:
                continue
    return None


def current_shot() -> str | None:
    for s in SIDS:
        post = produce.DELIVER_DIR / f"gothic_glimmer_{s}" / f"gothic_glimmer_{s}_32fps_2k.mp4"
        if not post.exists():
            return s
    return None


def main() -> None:
    sid = current_shot()
    if sid is None:
        print("all 12 shots already complete; nothing to pause", flush=True)
    else:
        seq = produce.BUILD_DIR / f"gothic_glimmer_{sid}" / "temp_seq"
        print(f"waiting for {sid} render to finish ({FRAME_TARGET} frames in temp_seq)...",
              flush=True)
        t0 = time.time()
        while time.time() - t0 < RENDER_TIMEOUT_S:
            n = len(list(seq.glob("frame_*.png"))) if seq.exists() else 0
            if n >= FRAME_TARGET:
                print(f"{sid} render complete ({n} frames); post-processing continues on CPU",
                      flush=True)
                break
            time.sleep(5)
        else:
            print(f"timeout waiting for {sid} frames; stopping ComfyUI anyway", flush=True)

    pid = comfy_pid()
    if pid:
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], check=False)
        print(f"stopped ComfyUI pid {pid} (port 8188)", flush=True)
    else:
        print("ComfyUI not listening on 8188 (already stopped?)", flush=True)

    # Give the batch time to finish the current shot's CPU post and hit the abort gate.
    deadline = time.time() + 180
    while time.time() < deadline:
        if comfy_pid() is None:
            mp = produce.OUTPUT_ROOT / "experiments" / "gothic_glimmer" / "videos_manifest.json"
            if mp.exists():
                recs = json.loads(mp.read_text(encoding="utf-8"))
                done = [r["id"] for r in recs if r.get("path")]
                if sid is None or sid in done:
                    break
        time.sleep(5)

    print(f"port 8188 free: {comfy_pid() is None}", flush=True)
    mp = produce.OUTPUT_ROOT / "experiments" / "gothic_glimmer" / "videos_manifest.json"
    if mp.exists():
        for r in json.loads(mp.read_text(encoding="utf-8")):
            print(r["id"], "OK" if r.get("path") else r.get("error"), flush=True)
    print("paused. resume: .venv\\Scripts\\python.exe scripts/generate_gothic_glimmer_videos.py",
          flush=True)


if __name__ == "__main__":
    main()