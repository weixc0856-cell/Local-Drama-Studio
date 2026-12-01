"""Single-GPU exclusivity lock and VRAM guard for Intel Arc A750 (8GB)."""

from __future__ import annotations

import json
import os
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from drama_studio.infrastructure.locks import _pid_alive
from drama_studio.paths import logs_root


DEFAULT_LOCK_PATH = logs_root() / "a750_gpu.lock"


def query_comfy_vram_gb(comfy_url: str = "http://127.0.0.1:8188") -> float | None:
    """Return used VRAM in GB from ComfyUI /system_stats, or None if unreachable."""
    try:
        req = urllib.request.Request(f"{comfy_url}/system_stats")
        with urllib.request.urlopen(req, timeout=3) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        devices = data.get("devices") or []
        if not devices:
            return None
        dev = devices[0]
        total = float(dev.get("vram_total", 0))
        free = float(dev.get("vram_free", 0))
        return round((total - free) / (1024 ** 3), 2) if total > 0 else None
    except Exception:
        return None


@contextmanager
def gpu_exclusive_lock(
    job_name: str,
    *,
    lock_path: Path = DEFAULT_LOCK_PATH,
    timeout_s: float = 3600.0,
    poll_s: float = 1.0,
) -> Iterator[None]:
    """Acquire an exclusive lock file for single-GPU (A750 8GB) diffusion jobs."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout_s
    acquired = False

    while not acquired:
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            try:
                meta = json.dumps({"pid": os.getpid(), "job": job_name, "ts": time.time()})
                os.write(fd, meta.encode("utf-8"))
            finally:
                os.close(fd)
            acquired = True
        except FileExistsError:
            # Clean up stale lock if owning PID is no longer alive
            try:
                data = json.loads(lock_path.read_text(encoding="utf-8"))
                owner_pid = int(data.get("pid", 0))
                if owner_pid and not _pid_alive(owner_pid):
                    lock_path.unlink(missing_ok=True)
                    continue
            except Exception:
                pass
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Timed out waiting for A750 GPU lock ({lock_path})")
            time.sleep(poll_s)

    try:
        yield
    finally:
        lock_path.unlink(missing_ok=True)
