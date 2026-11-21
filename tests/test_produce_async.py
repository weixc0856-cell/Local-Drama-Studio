"""Tests for produce.py --async submit-and-return and task management (Phase B)."""

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest
from drama_studio.application.operations.cli_task import (
    get_tasks_dir,
    get_task_status,
    list_recent_tasks,
    read_task_log,
    record_task_completion,
    submit_async_cli,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_cli_task_lifecycle(tmp_path, monkeypatch):
    monkeypatch.setenv("DRAMA_OUTPUT_ROOT", str(tmp_path))

    tasks_dir = get_tasks_dir()
    assert tasks_dir.exists()

    # Test submitting a mock worker command
    mock_cmd = ["-c", "import time; time.sleep(0.05); print('Task output line 1'); print('[+] Production Completed!')"]
    meta = submit_async_cli(mock_cmd, task_type="image", project_id="test_proj")

    task_id = meta["task_id"]
    assert meta["status"] == "RUNNING"
    assert meta["pid"] is not None
    assert Path(meta["log_path"]).exists()
    assert Path(meta["json_path"]).exists()

    # Wait for completion
    time.sleep(0.2)

    status = get_task_status(task_id)
    assert status is not None
    assert status["task_id"] == task_id

    # Verify log reading
    logs = read_task_log(task_id, tail_lines=10)
    assert "Task ID:" in logs

    # Verify listing
    recent = list_recent_tasks(limit=5)
    assert any(t["task_id"] == task_id for t in recent)


def test_produce_image_async_dry_run(tmp_path, monkeypatch):
    monkeypatch.setenv("DRAMA_OUTPUT_ROOT", str(tmp_path))

    cmd = [
        sys.executable,
        str(REPO_ROOT / "src" / "produce.py"),
        "image",
        "--project", "unit_async_proj",
        "--type", "portrait",
        "--prompt", "a candid portrait",
        "--dry-run",
        "--async",
    ]
    res = subprocess.run(cmd, cwd=str(REPO_ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    assert res.returncode == 0
    assert "Task Submitted Asynchronously" in res.stdout
    assert "Task ID:" in res.stdout
    assert "Check Status:" in res.stdout


def test_produce_task_subcommand_cli(tmp_path, monkeypatch):
    monkeypatch.setenv("DRAMA_OUTPUT_ROOT", str(tmp_path))

    # Test produce.py task list
    res_list = subprocess.run(
        [sys.executable, str(REPO_ROOT / "src" / "produce.py"), "task", "list"],
        cwd=str(REPO_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert res_list.returncode == 0
    assert "Asynchronous Tasks" in res_list.stdout
