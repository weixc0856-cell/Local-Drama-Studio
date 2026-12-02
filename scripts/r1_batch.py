"""R1 batch runner for FLUX asset jobs.

Reuses the verified R0 HTTP probe (submit -> poll -> download) and adds only
what R1-E needs: a job manifest, resume/skip, bounded retries, reference-image
staging, and per-asset provenance.

No new dependencies. Run with the project venv:

    .venv\\Scripts\\python.exe scripts\\r1_batch.py --jobs experiments/r1/jobs.json

A job can resume when its input fingerprint and recorded output hashes match.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from drama_studio.infrastructure.locks import FileLock, LockHeld
from drama_studio.paths import comfy_directories, output_location, output_root

ROOT = Path(__file__).resolve().parents[1]

PROBE = ROOT / "scripts" / "r0_comfy_probe.py"
COMFY_INPUT = comfy_directories()["input"]
MAX_ATTEMPTS = 3  # initial try + 2 retries


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def resolve_job_path(value: str) -> Path:
    """Workflows and config live in the repo; generated runs live in the workspace."""
    path = Path(value)
    if path.is_absolute():
        return path
    if str(value).replace("\\", "/").startswith(("workflows/", "config/")):
        return (ROOT / path).resolve()
    return (output_root() / path).resolve()


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def input_fingerprint(job: dict, workflow_sha: str, params: dict, reference: dict | None) -> str:
    # Canonical JSON covers prompt variants, seeds, and model overrides. The
    # workflow hash also covers model selections embedded directly in the graph.
    inputs = {
        "params": params,
        "model": job.get("model"),
        "workflow_version": job.get("workflow_version"),
        "workflow_sha256": workflow_sha,
        "reference_sha256": reference["sha256"] if reference else None,
    }
    canonical = json.dumps(inputs, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def job_is_done(job: dict, *, fingerprint: str | None = None) -> bool:
    out_dir = resolve_job_path(job["out"])
    meta_path = out_dir / "job.json"
    if not meta_path.is_file():
        return False
    meta = read_json(meta_path)
    if meta.get("status") != "success":
        return False
    if fingerprint is None:
        fingerprint = input_fingerprint(
            job, sha256(resolve_job_path(job["workflow"])), read_json(resolve_job_path(job["params"])),
            resolve_reference(job),
        )
    if meta.get("input_fingerprint") != fingerprint:
        return False
    for item in meta.get("outputs", []):
        path = Path(item["path"])
        if not path.is_file() or sha256(path) != item["sha256"]:
            return False
    return bool(meta.get("outputs"))


def resolve_reference(job: dict) -> dict | None:
    ref = job.get("reference")
    if not ref:
        return None
    pinned = ref.get("pinned_source") or ref.get("source")
    source = None
    if ref.get("selector") == "latest" and ref.get("keyframe_dir"):
        directory = (ROOT / ref["keyframe_dir"]).resolve()
        matches = [p for p in directory.glob(f"{ref['shot_id']}_*.png") if p.is_file()]             if directory.is_dir() and ref.get("shot_id") else []
        if matches:
            source = max(matches, key=lambda p: (p.stat().st_mtime, p.name))
    if source is None and pinned:
        source = resolve_job_path(pinned)
    if source is None or not source.is_file():
        raise FileNotFoundError(
            f"reference image not found for {job['id']} "
            f"(selector={ref.get('selector')!r}, pinned={pinned!r})")
    resolved_sha = sha256(source)
    pinned_sha = ref.get("pinned_sha256")
    return {
        "source": str(source),
        "input_name": ref["input_name"],
        "sha256": resolved_sha,
        "pinned_source": str((ROOT / pinned).resolve()) if pinned else None,
        "pinned_sha256": pinned_sha,
        "stale_pin": bool(pinned_sha and pinned_sha != resolved_sha),
    }


def stage_reference(reference: dict) -> None:
    target = COMFY_INPUT / reference["input_name"]
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(reference["source"], target)


def run_job(job: dict, force: bool = False, timeout: int = 1800) -> dict:
    job_id = job["id"]
    out_dir = resolve_job_path(job["out"])
    out_dir.mkdir(parents=True, exist_ok=True)
    workflow = resolve_job_path(job["workflow"])
    params_path = resolve_job_path(job["params"])

    workflow_sha = sha256(workflow)
    params = read_json(params_path)
    reference = resolve_reference(job)
    fingerprint = input_fingerprint(job, workflow_sha, params, reference)
    if not force and job_is_done(job, fingerprint=fingerprint):
        meta = read_json(out_dir / "job.json")
        return {"id": job_id, "status": "skipped", "attempts": meta.get("attempts", 0)}

    if reference:
        stage_reference(reference)
    last_error = ""

    for attempt in range(1, MAX_ATTEMPTS + 1):
        cmd = [
            sys.executable,
            str(PROBE),
            "--workflow",
            str(workflow),
            "--params",
            str(params_path),
            "--out",
            str(out_dir),
            "--timeout",
            str(timeout),
        ]
        proc = subprocess.run(
            cmd,
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        (out_dir / f"probe_attempt{attempt}.log").write_text(
            (proc.stdout or "") + (proc.stderr or ""), encoding="utf-8"
        )

        run_json = out_dir / "run.json"
        if proc.returncode == 0 and run_json.is_file():
            run = read_json(run_json)
            outputs = []
            for raw in run.get("outputs", []):
                path = Path(raw)
                if not path.is_absolute():
                    path = (ROOT / path).resolve()
                if path.is_file():
                    outputs.append(
                        {"path": str(path), "sha256": sha256(path), "bytes": path.stat().st_size}
                    )
            if not outputs:
                last_error = "probe succeeded but no output files were downloaded"
                continue
            meta = {
                "job_id": job_id,
                "status": "success",
                "attempts": attempt,
                "workflow": str(workflow),
                "workflow_sha256": workflow_sha,
                "input_fingerprint": fingerprint,
                "params": params,
                "reference": reference,
                "prompt_id": run.get("prompt_id"),
                "submitted_at": run.get("submitted_at"),
                "elapsed_seconds": run.get("elapsed_seconds"),
                "peak_vram_used_bytes": run.get("peak_vram_used_bytes"),
                "outputs": outputs,
                "created_at": datetime.now().isoformat(timespec="seconds"),
            }
            write_json(out_dir / "job.json", meta)
            return {
                "id": job_id,
                "status": "success",
                "attempts": attempt,
                "elapsed_seconds": meta["elapsed_seconds"],
                "outputs": [o["path"] for o in outputs],
            }

        last_error = (proc.stderr or proc.stdout or f"exit code {proc.returncode}").strip()[-2000:]
        write_json(
            out_dir / "job.json",
            {
                "job_id": job_id,
                "status": "failed",
                "attempts": attempt,
                "workflow": str(workflow),
                "params": params,
                "reference": reference,
                "error": last_error,
                "created_at": datetime.now().isoformat(timespec="seconds"),
            },
        )

    return {"id": job_id, "status": "failed", "attempts": MAX_ATTEMPTS, "error": last_error}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--jobs", required=True, type=Path)
    parser.add_argument("--only", default="", help="comma-separated job ids")
    parser.add_argument("--force", action="store_true", help="ignore existing success metadata")
    parser.add_argument("--timeout", type=int, default=1800, help="per-job timeout in seconds")
    args = parser.parse_args()
    lock_path = output_location("logs", "locks", "gpu-comfy.lock")
    try:
        with FileLock(lock_path, name="r1_batch"):
            return _run(args)
    except LockHeld as exc:
        print(f"[locked] {exc}", file=sys.stderr)
        print("[locked] another generation job is running; refusing to start", file=sys.stderr)
        return 3


def _run(args: argparse.Namespace) -> int:
    jobs = read_json(ROOT / args.jobs)
    only = {x.strip() for x in args.only.split(",") if x.strip()}
    if only:
        jobs = [j for j in jobs if j["id"] in only]

    results = []
    for job in jobs:
        print(f"[job] {job['id']} -> {job['out']}")
        result = run_job(job, force=args.force, timeout=args.timeout)
        print(f"[job] {job['id']} {result['status']} attempts={result.get('attempts')}")
        results.append(result)

    summary = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "counts": {
            "success": sum(r["status"] == "success" for r in results),
            "skipped": sum(r["status"] == "skipped" for r in results),
            "failed": sum(r["status"] == "failed" for r in results),
        },
        "results": results,
    }
    manifest_path = ROOT / args.jobs.parent / f"{args.jobs.stem}_manifest.json"
    write_json(manifest_path, summary)
    print(json.dumps(summary["counts"], ensure_ascii=False))
    return 0 if summary["counts"]["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
