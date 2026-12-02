"""Detached chain: whoever owns the GPU gets followed by the next job, in priority order.

Why this exists: the Arc A750 runs one diffusion task at a time. Three jobs are queued
behind a style queue that started before two of its stages were added, so it will not
run them itself. This script is the single owner of that chain.

Order (deliberate — smoke first, because P2 must pass before P3 may start):

  1. wait for run_style_queue.py to exit
  2. ensure ComfyUI is up, run the seven-style taxonomy smoke (plan `smoke`,
     one image each)
  3. GATE: every smoke image exists, is non-trivial in size, and its manifest record
     has no error. If the gate fails the chain stops and says why — Phase 1 never runs
     on a broken chain.
  4. run the two remaining style-range stages (p_resort_v1 + fixes_v1)
  5. ensure ComfyUI is up, run Phase 1 over every L2 style — four variations
     per style (A typical / B subject / C framing / D intensity), see
     config/style_taxonomy/variations.yaml
  6. rebuild the browser so the new images are browsable
  7. stop ComfyUI (谁启动谁停止)

  python scripts/after_queue_chain.py --smoke-run smoke1 --phase1-run phase1_zimage
  python scripts/after_queue_chain.py --skip-smoke          # resume an interrupted chain
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import time
import urllib.request
from pathlib import Path

from drama_studio.paths import output_location

REPO = Path(__file__).resolve().parent.parent
PY = REPO / ".venv" / "Scripts" / "python.exe"
COMFY = "http://127.0.0.1:8188"
QUEUE_MARKER = "run_style_queue.py"
SMOKE_STYLES = ("cream_style,cyanotype,taohuawu_nianhua,xianxia_character_art,"
                "archviz_blue_hour,xiangyun_pattern,shuimo_animation")
EXPERIMENTS = output_location("experiments", "image_styles")


def log(msg: str, fh) -> None:
    line = f"[{time.strftime('%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True)
    fh.write(line + "\n")
    fh.flush()


def queue_alive() -> bool:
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
    for _ in range(40):
        if comfy_live():
            log("ComfyUI is live", fh)
            return True
        time.sleep(6)
    return False


def stop_comfy(fh) -> None:
    log("stopping ComfyUI (谁启动谁停止)", fh)
    subprocess.call(["powershell", "-NoProfile", "-File", str(REPO / "scripts" / "stop.ps1")],
                    cwd=REPO)


def bench(run: str, styles: str | None, fh, limit: int | None = None,
          plan: str = "phase1", log_path: Path | None = None) -> int:
    argv = [str(PY), "scripts/benchmark_image_styles.py", "--plan", plan, "--run", run]
    if styles:
        argv += ["--styles", styles]
    if limit:
        argv += ["--limit", str(limit)]
    log("running: " + " ".join(argv), fh)
    if log_path:
        with open(log_path, "a", encoding="utf-8") as out:
            rc = subprocess.call(argv, cwd=REPO, stdout=out, stderr=subprocess.STDOUT)
    else:
        rc = subprocess.call(argv, cwd=REPO)
    log(f"{run} exited {rc}", fh)
    return rc


DONE_RE = re.compile(r"done: (\d+)/(\d+) on disk")


def last_progress(log_path: Path | None) -> tuple[int | None, int | None]:
    """Read the last 'done: X/Y on disk' line; a resume skips images already on disk."""
    if not log_path or not Path(log_path).exists():
        return None, None
    hits = DONE_RE.findall(Path(log_path).read_text(encoding="utf-8", errors="replace"))
    return (int(hits[-1][0]), int(hits[-1][1])) if hits else (None, None)


def restart_comfy(fh) -> bool:
    log("restarting ComfyUI before the next attempt", fh)
    subprocess.call(["powershell", "-NoProfile", "-File", str(REPO / "scripts" / "stop.ps1")],
                    cwd=REPO)
    return ensure_comfy(fh)


def smoke_gate(run: str, expected: int, fh) -> bool:
    """A smoke passes only if the whole chain left artifacts: image + manifest, no error."""
    run_dir = EXPERIMENTS / run
    manifest_path = run_dir / "manifest.json"
    if not manifest_path.exists():
        log(f"GATE FAIL: no manifest at {manifest_path}", fh)
        return False
    records = json.loads(manifest_path.read_text(encoding="utf-8"))
    if len(records) < expected:
        log(f"GATE FAIL: {len(records)} manifest records, expected {expected}", fh)
        return False
    bad = []
    for r in records:
        if r.get("error"):
            bad.append(f"{r['case_id']}: error={r['error']}")
            continue
        p = run_dir / (r.get("rel_path") or "")
        if not r.get("rel_path") or not p.exists():
            bad.append(f"{r['case_id']}: image missing on disk")
        elif p.stat().st_size < 20_000:
            bad.append(f"{r['case_id']}: image only {p.stat().st_size} bytes")
    if bad:
        log(f"GATE FAIL: {len(bad)} bad record(s)", fh)
        for b in bad:
            log("  " + b, fh)
        return False
    log(f"GATE PASS: {len(records)} smoke images, all non-trivial, all in the manifest", fh)
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke-run", default="smoke1")
    ap.add_argument("--phase1-run", default="phase1_zimage")
    ap.add_argument("--skip-smoke", action="store_true", help="resume after a passing smoke")
    ap.add_argument("--skip-stages", action="store_true")
    ap.add_argument("--max-wait-hours", type=float, default=16.0)
    ap.add_argument("--phase1-attempts", type=int, default=8,
                    help="resume attempts for Phase 1 before giving up (each reuses on-disk images)")
    args = ap.parse_args()

    EXPERIMENTS.mkdir(parents=True, exist_ok=True)
    with open(EXPERIMENTS / "chain.log", "a", encoding="utf-8") as fh:
        log("chain armed; waiting for the style queue to exit", fh)
        deadline = time.time() + args.max_wait_hours * 3600
        while queue_alive():
            if time.time() > deadline:
                log(f"queue still running after {args.max_wait_hours}h; giving up", fh)
                return 2
            time.sleep(60)
        log("queue finished", fh)

        # ---- P2: smoke, and refuse to go on unless the whole chain is proven
        if not args.skip_smoke:
            if not ensure_comfy(fh):
                log("ComfyUI did not come up; chain stopped before the smoke", fh)
                return 3
            # The smoke phase carries no variations: seven images, never counted toward
            # a style's four Phase-1 samples.
            rc = bench(args.smoke_run, SMOKE_STYLES, fh, plan="smoke")
            if rc != 0 or not smoke_gate(args.smoke_run, 7, fh):
                stop_comfy(fh)
                log("chain stopped at the smoke gate; Phase 1 NOT started", fh)
                return 4

        # ---- the two remaining style-range stages (own ComfyUI lifecycle)
        if not args.skip_stages:
            log("running remaining style stages: p_resort,fixes_v1", fh)
            rc = subprocess.call([str(PY), "scripts/run_style_queue.py",
                                  "--only", "p_resort,fixes_v1"], cwd=REPO)
            log(f"style stages exited {rc}", fh)

        # ---- P3: every L2 style, four variations each — resumable and self-healing.
        # A 50-hour run on one GPU card will lose a worker at some point; each attempt
        # reuses every PNG already on disk, so a restart costs one image, not the run.
        if not ensure_comfy(fh):
            log("ComfyUI did not come up; Phase 1 not run", fh)
            return 5
        phase_log = EXPERIMENTS / f"{args.phase1_run}.log"
        rc = 1
        for attempt in range(1, args.phase1_attempts + 1):
            rc = bench(args.phase1_run, None, fh, log_path=phase_log)
            done, total = last_progress(phase_log)
            if rc == 0 and done is not None and total is not None and done >= total:
                log(f"phase1 complete: {done}/{total} images on disk", fh)
                break
            log(f"phase1 attempt {attempt}/{args.phase1_attempts}: "
                f"rc={rc} progress={done}/{total}", fh)
            if attempt == args.phase1_attempts:
                log("phase1 attempts exhausted; the run stays resumable on disk", fh)
                break
            if not restart_comfy(fh):
                log("ComfyUI did not come back; stopping the chain", fh)
                break
        log(f"phase1 exited {rc}", fh)

        # ---- P4 support: browsable evidence
        log("rebuilding the browser over every run", fh)
        subprocess.call([str(PY), "scripts/build_style_browser.py", "--all"], cwd=REPO)

        stop_comfy(fh)
        return rc


if __name__ == "__main__":
    raise SystemExit(main())
