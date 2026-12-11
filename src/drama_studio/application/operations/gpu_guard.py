"""Single-GPU exclusivity lock and VRAM guard for Intel Arc A750 (8GB)."""

from __future__ import annotations

import json
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from drama_studio.infrastructure.locks import FileLock, LockHeld
from drama_studio.paths import logs_root


def default_lock_path() -> Path:
    """Resolve the shared A750 GPU lock path lazily (no import-time I/O)."""
    return logs_root() / "a750_gpu.lock"


def query_comfy_vram_gb(comfy_url: str = "http://127.0.0.1:8188") -> float | None:
    """Return used VRAM in GB from ComfyUI /system_stats, or None if unreachable."""
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(f"{comfy_url}/system_stats")
        with opener.open(req, timeout=3) as resp:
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
    lock_path: Path | None = None,
    timeout_s: float = 3600.0,
    poll_s: float = 1.0,
) -> Iterator[None]:
    """Acquire an exclusive cross-process lock for single-GPU (A750 8GB) diffusion jobs."""
    target = Path(lock_path) if lock_path is not None else default_lock_path()
    lock = FileLock(target, name=f"a750_gpu:{job_name}")
    deadline = time.monotonic() + timeout_s

    while True:
        try:
            lock.acquire()
            break
        except LockHeld:
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Timed out waiting for A750 GPU lock ({target})")
            time.sleep(poll_s)

    try:
        yield
    finally:
        lock.release()
