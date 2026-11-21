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
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from drama_studio.config import find_project_root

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
        test_file = tasks_dir / ".perm_check"
        test_file.touch()
        test_file.unlink(missing_ok=True)
        return tasks_dir
    except (PermissionError, OSError):
        # Fallback to in-repo build/tasks
        fallback = REPO_ROOT / "build" / "tasks"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def is_pid_alive(pid: int) -> bool:
    """Check if process with given PID is currently active."""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
            if handle:
                kernel32.CloseHandle(handle)
                return True
            return False
        except Exception:
            # Fallback to tasklist
            try:
                out = subprocess.check_output(
                    f'tasklist /fi "PID eq {pid}" /fo csv /nh',
                    shell=True,
                    stderr=subprocess.DEVNULL,
                    text=True,
                )
                return str(pid) in out
            except Exception:
                return False
    else:
        try:
            os.kill(pid, 0)
            return True
        except (OSError, ProcessLookupError):
            return False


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
            creationflags=creationflags,
            close_fds=(sys.platform != "win32"),
        )
    finally:
        log_fh.close()

    meta["pid"] = proc.pid
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    return meta


def record_task_completion(
    task_id: str,
    success: bool,
    error: Optional[str] = None,
    return_code: int = 0,
) -> None:
    """Record task completion into metadata file."""
    tasks_dir = get_tasks_dir()
    json_path = tasks_dir / f"{task_id}.json"
    if not json_path.exists():
        return
    try:
        with open(json_path, "r", encoding="utf-8") as f:
            meta = json.load(f)
        meta["status"] = "COMPLETED" if success else "FAILED"
        meta["finished_at"] = datetime.datetime.now().isoformat()
        meta["return_code"] = return_code
        meta["error"] = error
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[Warn] Failed to record task completion for {task_id}: {e}", file=sys.stderr)


def get_task_status(task_id: str) -> Optional[dict[str, Any]]:
    """Retrieve up-to-date task status with active PID check."""
    tasks_dir = get_tasks_dir()
    json_path = tasks_dir / f"{task_id}.json"
    if not json_path.exists():
        return None
    try:
        with open(json_path, "r", encoding="utf-8") as f:
            meta = json.load(f)
    except Exception:
        return None

    # If recorded as RUNNING, check if process died unexpectedly
    if meta.get("status") == "RUNNING":
        pid = meta.get("pid")
        if pid and not is_pid_alive(pid):
            # Process terminated, check log for completion signs
            log_path = Path(meta.get("log_path", ""))
            completed_cleanly = False
            if log_path.exists():
                try:
                    last_bytes = log_path.read_bytes()[-2000:].decode("utf-8", "ignore")
                    if "[+] Production Completed!" in last_bytes or "[+] Video Pipeline Delivery Complete!" in last_bytes:
                        completed_cleanly = True
                except Exception:
                    pass
            meta["status"] = "COMPLETED" if completed_cleanly else "FAILED"
            meta["finished_at"] = datetime.datetime.now().isoformat()
            if not completed_cleanly:
                meta["error"] = "Process terminated unexpectedly"
            try:
                with open(json_path, "w", encoding="utf-8") as f:
                    json.dump(meta, f, ensure_ascii=False, indent=2)
            except Exception:
                pass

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
    """Cancel a running task by killing its process tree."""
    meta = get_task_status(task_id)
    if not meta or meta.get("status") != "RUNNING":
        return False
    pid = meta.get("pid")
    if not pid:
        return False
    success = kill_pid_tree(pid)
    if success:
        record_task_completion(task_id, success=False, error="Cancelled by user/task command", return_code=-1)
    return success
