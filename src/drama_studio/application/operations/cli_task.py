"""src/drama_studio/application/operations/cli_task.py
Lightweight CLI asynchronous task management & submit-and-return runner.

Designed for Token Economy Phase B (ADR-032):
Allows agents (Claude, Codex, Antigravity) to submit long production jobs
(produce.py image/video) and return immediately with a job ID and log path,
preventing foreground blocking and massive token consumption.
"""

from __future__ import annotations

import datetime
import json
import os
import signal
import subprocess
import sys
import time
import urllib.request
import uuid
from contextlib import contextmanager
from tempfile import NamedTemporaryFile
from pathlib import Path
from typing import Any, Dict, List, Optional

from drama_studio.config import find_project_root
from drama_studio.infrastructure.locks import FileLock, LockHeld, _pid_alive

REPO_ROOT = find_project_root()


def get_tasks_dir() -> Path:
    """Resolve tasks directory adhering to storage invariants with fallback."""
    env_root = os.environ.get("DRAMA_OUTPUT_ROOT")
    if env_root:
        base = Path(env_root)
    else:
        cfg_file = REPO_ROOT / "config" / "local-paths.yaml"
        if not cfg_file.exists():
            cfg_file = REPO_ROOT / "config" / "local-paths.example.yaml"
        out_str = None
        if cfg_file.exists():
            try:
                import yaml
                with open(cfg_file, "r", encoding="utf-8") as f:
                    data = yaml.safe_load(f) or {}
                    out_str = data.get("output_root")
            except Exception:
                pass
        base = Path(out_str) if out_str else (REPO_ROOT / "studio_data")

    tasks_dir = base / "tasks"
    try:
        tasks_dir.mkdir(parents=True, exist_ok=True)
        # Test write permission
        with NamedTemporaryFile(dir=tasks_dir):
            pass
        return tasks_dir
    except (PermissionError, OSError):
        # Fallback to in-repo build/tasks
        fallback = REPO_ROOT / "build" / "tasks"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def is_pid_alive(pid: int) -> bool:
    """Check if process with given PID is currently active."""
    return _pid_alive(pid)


def kill_pid_tree(pid: int) -> bool:
    """Kill process tree for given PID."""
    if not is_pid_alive(pid):
        return False
    if sys.platform == "win32":
        res = subprocess.call(
            ["taskkill", "/F", "/T", "/PID", str(pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return res == 0
    else:
        try:
            os.kill(pid, signal.SIGKILL)
            return True
        except Exception:
            return False


def generate_task_id(task_type: str) -> str:
    now_str = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    rand_str = uuid.uuid4().hex[:6]
    return f"task_{task_type}_{now_str}_{rand_str}"


def submit_async_cli(
    cmd_args: list[str],
    task_type: str,
    project_id: str,
) -> dict[str, Any]:
    """Launch the command in a detached, independent background process."""
    tasks_dir = get_tasks_dir()
    task_id = generate_task_id(task_type)
    log_path = tasks_dir / f"{task_id}.log"
    json_path = tasks_dir / f"{task_id}.json"

    # Clean cmd_args: remove --async and add --task-id
    worker_argv = [sys.executable]
    if cmd_args and not cmd_args[0].endswith(".py"):
        worker_argv.append(str(REPO_ROOT / "src" / "produce.py"))
    skip_next = False
    for arg in cmd_args:
        if skip_next:
            skip_next = False
            continue
        if arg in ("--async", "-a"):
            continue
        worker_argv.append(arg)

    worker_argv.extend(["--task-id", task_id])

    submitted_at = datetime.datetime.now().isoformat()
    meta = {
        "task_id": task_id,
        "task_type": task_type,
        "project_id": project_id,
        "status": "RUNNING",
        "submitted_at": submitted_at,
        "finished_at": None,
        "pid": None,
        "return_code": None,
        "argv": worker_argv,
        "log_path": str(log_path),
        "json_path": str(json_path),
        "error": None,
    }

    # Write initial header to log
    log_path.write_text(
        f"=== Local Drama Studio · Asynchronous Task Execution ===\n"
        f"Task ID:      {task_id}\n"
        f"Task Type:    {task_type}\n"
        f"Project:      {project_id}\n"
        f"Submitted At: {submitted_at}\n"
        f"Command:      {' '.join(worker_argv)}\n"
        f"{'=' * 60}\n\n",
        encoding="utf-8",
    )

    # The worker may finish before the launcher returns from Popen.
    _write_metadata(json_path, meta)
    # Spawn background process
    creationflags = 0
    if sys.platform == "win32":
        creationflags = subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS

    log_fh = open(log_path, "ab")
    try:
        proc = subprocess.Popen(
            worker_argv,
            cwd=str(REPO_ROOT),
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            env={**os.environ, "PYTHONIOENCODING": "utf-8:backslashreplace", "PYTHONUNBUFFERED": "1"},
            creationflags=creationflags,
            close_fds=(sys.platform != "win32"),
        )
    except OSError as exc:
        record_task_completion(task_id, success=False, error=str(exc), return_code=1)
        raise
    finally:
        log_fh.close()

    with _task_lock(json_path):
        meta = _read_metadata(json_path) or meta
        meta["pid"] = proc.pid
        _write_metadata(json_path, meta)
    return meta


@contextmanager
def _task_lock(path: Path):
    lock = FileLock(path.with_suffix(".lock"), name=path.stem)
    deadline = time.monotonic() + 45
    while True:
        try:
            lock.acquire()
            break
        except LockHeld:
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Timed out acquiring CLI task lock: {path.stem}")
            time.sleep(0.05)
    try:
        yield
    finally:
        lock.release()


def _read_metadata(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_metadata(path: Path, meta: dict) -> None:
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        for attempt in range(5):
            try:
                temp.replace(path)
                break
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.025)
    finally:
        temp.unlink(missing_ok=True)


@contextmanager
def track_comfy_submission(task_id: str, url: str):
    path = get_tasks_dir() / f"{task_id}.json"
    with _task_lock(path):
        meta = _read_metadata(path)
        if not meta or meta["status"] != "RUNNING":
            raise RuntimeError(f"Task is no longer accepting submissions: {task_id}")
        prompt_id = str(uuid.uuid4())
        meta.update(comfy_prompt_id=prompt_id, comfy_url=url)
        _write_metadata(path, meta)
        # Hold the lock until ComfyUI acknowledges submission so cancel cannot
        # delete the queue entry before the request has been sent.
        yield prompt_id


def _finish(meta: dict, status: str, error: str | None, return_code: int) -> None:
    meta.update(
        status=status,
        finished_at=datetime.datetime.now().isoformat(),
        return_code=return_code,
        error=error,
    )


def record_task_completion(
    task_id: str,
    success: bool,
    error: Optional[str] = None,
    return_code: int = 0,
    *,
    validated: bool = False,
) -> None:
    """Record the worker's final outcome without overwriting cancellation."""
    path = get_tasks_dir() / f"{task_id}.json"
    with _task_lock(path):
        meta = _read_metadata(path)
        if meta and meta.get("status") == "RUNNING":
            status = ("VALIDATED" if validated else "COMPLETED") if success else "FAILED"
            _finish(meta, status, error, return_code)
            _write_metadata(path, meta)


def get_task_status(task_id: str) -> Optional[dict[str, Any]]:
    """Read the outcome and detect workers that exited without reporting one."""
    path = get_tasks_dir() / f"{task_id}.json"
    meta = _read_metadata(path)
    if meta and meta.get("status") == "RUNNING" and meta.get("pid") and not is_pid_alive(meta["pid"]):
        with _task_lock(path):
            meta = _read_metadata(path)
            if meta and meta.get("status") == "RUNNING":
                _finish(meta, "FAILED", "Process terminated without reporting a result", 1)
                _write_metadata(path, meta)
    return meta


def list_recent_tasks(limit: int = 20) -> list[dict[str, Any]]:
    """List recent tasks sorted by submission time descending."""
    tasks_dir = get_tasks_dir()
    task_files = list(tasks_dir.glob("task_*.json"))
    results = []
    for tf in task_files:
        try:
            with open(tf, "r", encoding="utf-8") as f:
                meta = json.load(f)
                results.append(meta)
        except Exception:
            continue
    results.sort(key=lambda x: x.get("submitted_at") or "", reverse=True)
    return results[:limit]


def read_task_log(task_id: str, tail_lines: int = 50) -> str:
    """Read tail lines from task log."""
    tasks_dir = get_tasks_dir()
    log_path = tasks_dir / f"{task_id}.log"
    if not log_path.exists():
        return f"[Error] Log file for task '{task_id}' not found at {log_path}"
    try:
        lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        tail = lines[-tail_lines:] if len(lines) > tail_lines else lines
        return "\n".join(tail)
    except Exception as e:
        return f"[Error reading log]: {e}"


def cancel_task_by_id(task_id: str) -> bool:
    """Stop the worker and cancel only the recorded ComfyUI prompt."""
    path = get_tasks_dir() / f"{task_id}.json"
    with _task_lock(path):
        meta = _read_metadata(path)
        if not meta:
            return False
        status = meta.get("status")
        prompt_id = meta.get("comfy_prompt_id")
        if status not in ("RUNNING", "CANCELLING") and not (status == "FAILED" and prompt_id):
            return False
        pid = meta.get("pid")
        if status == "RUNNING" and pid and is_pid_alive(pid) and not kill_pid_tree(pid):
            return False
        if status == "RUNNING" and not pid:
            return False

        if prompt_id:
            meta.update(status="CANCELLING", error=None)
            _write_metadata(path, meta)
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            endpoints = (
                ("/queue", {"delete": [prompt_id]}),
                ("/interrupt", {"prompt_id": prompt_id}),
            )
            try:
                for endpoint, body in endpoints:
                    request = urllib.request.Request(
                        meta["comfy_url"].rstrip("/") + endpoint,
                        data=json.dumps(body).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                    )
                    with opener.open(request, timeout=5):
                        pass
            except OSError as exc:
                meta["error"] = f"ComfyUI cancellation not confirmed: {exc}"
                _write_metadata(path, meta)
                return False

        _finish(meta, "CANCELLED", "Cancelled by user/task command", -1)
        _write_metadata(path, meta)
    return True
