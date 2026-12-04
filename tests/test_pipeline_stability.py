import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

import produce
from drama_studio.application.operations import cli_task, tasks
from drama_studio.infrastructure.storage.store import WorkspaceStore


@pytest.fixture
def image_task(tmp_path, monkeypatch):
    monkeypatch.setenv("DRAMA_OUTPUT_ROOT", str(tmp_path))
    for field in ("PROJECTS_DIR", "BUILD_DIR", "DELIVER_DIR"):
        monkeypatch.setattr(produce, field, tmp_path / field.lower())
    args = SimpleNamespace(
        project="sample", prompt="test", type="portrait", width=128, height=128,
        seed=1, task_id="test_image", dry_run=False,
    )
    meta = cli_task.get_tasks_dir() / "test_image.json"
    meta.write_text('{"status":"RUNNING"}', encoding="utf-8")
    return args, meta


def test_offline_image_fails_even_with_existing_delivery(image_task, monkeypatch):
    args, meta = image_task
    old = produce.DELIVER_DIR / args.project / "previous.png"
    old.parent.mkdir(parents=True)
    Image.frombytes("RGB", (128, 128), bytes(range(256)) * 192).save(old)
    monkeypatch.setattr(produce, "check_comfy_live", lambda: False)

    with pytest.raises(RuntimeError, match="offline"):
        produce.handle_image_production(args)
    assert json.loads(meta.read_text(encoding="utf-8"))["status"] == "FAILED"


@pytest.mark.parametrize("kind", ["missing", "tiny", "invalid", "valid"])
def test_image_completion_checks_this_delivery(kind, image_task, tmp_path, monkeypatch):
    args, meta = image_task
    source = tmp_path / "source.png"
    if kind == "tiny":
        Image.new("RGB", (8, 8)).save(source)
    elif kind == "invalid":
        source.write_bytes(b"invalid" * 3000)
    elif kind == "valid":
        from random import Random

        Image.frombytes("RGB", (128, 128), Random(1).randbytes(128 * 128 * 3)).save(source)
    monkeypatch.setattr(produce, "check_comfy_live", lambda: True)
    monkeypatch.setattr(produce, "produce_z_image_turbo", lambda *args, **kwargs: source)

    if kind == "valid":
        produce.handle_image_production(args)
        assert json.loads(meta.read_text(encoding="utf-8"))["status"] == "COMPLETED"
    else:
        with pytest.raises((OSError, RuntimeError)):
            produce.handle_image_production(args)
        assert json.loads(meta.read_text(encoding="utf-8"))["status"] == "FAILED"


def test_explicit_dry_run_is_validated_without_rendering(image_task, monkeypatch):
    args, meta = image_task
    args.dry_run = True
    monkeypatch.setattr(produce, "check_comfy_live", lambda: False)
    produce.handle_image_production(args)
    assert json.loads(meta.read_text(encoding="utf-8"))["status"] == "VALIDATED"


def test_two_wan_runs_isolate_inputs_frames_and_exports(tmp_path, monkeypatch):
    monkeypatch.setenv("DRAMA_OUTPUT_ROOT", str(tmp_path))
    for field in ("COMFY_INPUT", "BUILD_DIR", "DELIVER_DIR"):
        monkeypatch.setattr(produce, field, tmp_path / field.lower())
    anchors = [tmp_path / "red.png", tmp_path / "blue.png"]
    for path in anchors:
        Image.new("RGB", (10, 10), path.stem).save(path)
    soundtrack = tmp_path / "music.wav"
    soundtrack.write_bytes(b"audio fixture for mocked FFmpeg")
    workflows, encodes = [], []

    def submit(workflow, **kwargs):
        workflows.append(workflow)
        return "fake"

    def encode(argv, **kwargs):
        encodes.append(argv)
        Path(argv[-1]).write_bytes(b"video")

    monkeypatch.setattr(produce, "submit_workflow", submit)
    monkeypatch.setattr(produce, "wait_for_completion", lambda *a, **k: {})
    monkeypatch.setattr(produce, "retrieve_output_images", lambda history: [anchors[0]])
    monkeypatch.setattr(produce.subprocess, "run", encode)
    for index in range(2):
        produce._run_video_production(SimpleNamespace(
            project="same", image=str(anchors[index]), end_image=str(anchors[1-index]),
            aspect="9:16", prompt="test", bgm=str(soundtrack),
        ))

    for color, workflow in zip(("red", "blue"), workflows):
        name = workflow["7"]["inputs"]["image"]
        with Image.open(produce.COMFY_INPUT / name) as image:
            assert image.getpixel((0, 0)) == ((255, 0, 0) if color == "red" else (0, 0, 255))
    raw = [argv for argv in encodes if "-framerate" in argv]
    assert len({argv[argv.index("-i") + 1] for argv in raw}) == 2
    assert all(not Path(argv[argv.index("-i") + 1]).parent.exists() for argv in raw)
    outputs = list((tmp_path / "deliver" / "videos").glob("*-same/*.mp4"))
    post = {path.stem.removesuffix("_32fps_2k") for path in outputs if path.stem.endswith("_32fps_2k")}
    master = {path.stem.removesuffix("_audiovisual_master") for path in outputs if path.stem.endswith("_audiovisual_master")}
    assert len(outputs) == 4
    assert len(post) == 2 and post == master


@pytest.mark.parametrize("change", ["positive_prompt", "negative_prompt", "seed", "model", "workflow_version"])
def test_batch_cache_uses_current_inputs(tmp_path, monkeypatch, change):
    import sys

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import r1_batch

    workflow = tmp_path / "workflow.json"
    workflow.write_text("{}", encoding="utf-8")
    params_path = tmp_path / "params.json"
    params = {"positive_prompt": "new", "negative_prompt": "low quality", "seed": 1,
              "model": "v1", "workflow_version": "a"}
    params_path.write_text(json.dumps(params), encoding="utf-8")
    result = tmp_path / "render.png"
    result.write_bytes(b"cached")
    job = {"out": str(tmp_path), "workflow": str(workflow), "params": str(params_path)}
    workflow_sha = r1_batch.sha256(workflow)
    manifest = tmp_path / "job.json"
    meta = {
        "status": "success", "workflow_sha256": workflow_sha, "params": params,
        "outputs": [{"path": str(result), "sha256": r1_batch.sha256(result)}],
    }
    manifest.write_text(json.dumps(meta), encoding="utf-8")
    assert not r1_batch.job_is_done(job)
    meta["input_fingerprint"] = r1_batch.input_fingerprint(job, workflow_sha, params, None)
    manifest.write_text(json.dumps(meta), encoding="utf-8")
    assert r1_batch.job_is_done(job)
    params_path.write_text(json.dumps({**params, change: "changed"}), encoding="utf-8")
    assert not r1_batch.job_is_done(job)
    params_path.write_text(json.dumps(params), encoding="utf-8")
    workflow.write_text('{"new":"graph"}', encoding="utf-8")
    assert not r1_batch.job_is_done(job)


def test_workbench_lock_conflict_reaches_terminal_state(tmp_path, monkeypatch):
    monkeypatch.setattr(tasks, "ROOT", tmp_path)
    monkeypatch.setattr(tasks, "LOG_DIR", tmp_path / "logs")

    async def run():
        store = WorkspaceStore(root=tmp_path)
        runner = tasks.TaskRunner(store)
        release = asyncio.Event()

        async def launching(*args, **kwargs):
            await release.wait()
            raise OSError("test launcher exits")

        monkeypatch.setattr(tasks.asyncio, "create_subprocess_exec", launching)
        first = runner.create("doctor.run", {})
        second = runner.create("doctor.run", {})
        try:
            await runner._tasks[second["id"]]
            assert store.get_task(second["id"])["status"] == "BLOCKED"
        finally:
            release.set()
            await runner._tasks[first["id"]]

    asyncio.run(run())


def test_cli_cancel_addresses_only_registered_remote_prompt(tmp_path, monkeypatch):
    monkeypatch.setenv("DRAMA_OUTPUT_ROOT", str(tmp_path))
    prompt_id = "77e0d281-2217-4370-b766-247eacf260ef"
    meta = cli_task.get_tasks_dir() / "test_cancel.json"
    meta.write_text(json.dumps({
        "status": "RUNNING", "pid": 123, "comfy_prompt_id": prompt_id,
        "comfy_url": "http://127.0.0.1:8188",
    }), encoding="utf-8")
    monkeypatch.setattr(cli_task, "is_pid_alive", lambda pid: True)
    monkeypatch.setattr(cli_task, "kill_pid_tree", lambda pid: True)
    calls = []

    def request(req, timeout):
        calls.append((req.full_url, json.loads(req.data)))
        from io import BytesIO

        return BytesIO(b"{}")

    from urllib.request import OpenerDirector

    monkeypatch.setattr(OpenerDirector, "open", lambda self, req, timeout: request(req, timeout))
    assert cli_task.cancel_task_by_id("test_cancel")
    assert ("http://127.0.0.1:8188/queue", {"delete": [prompt_id]}) in calls
    assert ("http://127.0.0.1:8188/interrupt", {"prompt_id": prompt_id}) in calls




def test_workbench_timeout_releases_lock(tmp_path, monkeypatch):
    monkeypatch.setattr(tasks, "ROOT", tmp_path)
    monkeypatch.setattr(tasks, "LOG_DIR", tmp_path / "logs")

    async def run():
        store = WorkspaceStore(root=tmp_path)
        runner = tasks.TaskRunner(store, execution_timeout=0.01)
        stream = asyncio.StreamReader()
        proc = SimpleNamespace(pid=123, stdout=stream, returncode=None)

        async def launch(*args, **kwargs):
            return proc

        async def wait():
            assert proc.returncode == -1
            return proc.returncode

        def kill(pid):
            assert pid == proc.pid
            proc.returncode = -1
            stream.feed_eof()

        proc.wait = wait
        monkeypatch.setattr(tasks.asyncio, "create_subprocess_exec", launch)
        monkeypatch.setattr(tasks, "_kill_tree", kill)
        first = runner.create("doctor.run", {})
        future = runner._tasks[first["id"]]
        await future
        assert store.get_task(first["id"])["status"] == "FAILED"
        assert "TimeoutError" in store.get_task(first["id"])["error"]
        assert store.running_lock("doctor") is None
        assert not runner._procs

    asyncio.run(run())


def test_recovery_finalizes_pending_task(tmp_path):
    store = WorkspaceStore(root=tmp_path)
    store.insert_task({
        "id": "abandoned", "kind": "doctor.run", "lock_key": "doctor",
        "status": "PENDING", "params": {}, "result": {}, "created_at": tasks.now_iso(),
    })
    assert store.recover_stale_tasks() == 1
    assert store.get_task("abandoned")["status"] == "FAILED"


def test_fast_worker_does_not_lose_completion(tmp_path, monkeypatch):
    monkeypatch.setenv("DRAMA_OUTPUT_ROOT", str(tmp_path))
    monkeypatch.setattr(cli_task, "generate_task_id", lambda task_type: "fast_worker")

    def launch(*args, **kwargs):
        cli_task.record_task_completion("fast_worker", success=False, error="worker error", return_code=1)
        return SimpleNamespace(pid=123)

    monkeypatch.setattr(cli_task.subprocess, "Popen", launch)
    result = cli_task.submit_async_cli(["-c", "pass"], "image", "sample")
    assert result["pid"] == 123
    assert result["status"] == "FAILED"
    assert result["error"] == "worker error"


def test_comfy_prompt_id_is_persisted_before_http_submission(tmp_path, monkeypatch):
    monkeypatch.setenv("DRAMA_OUTPUT_ROOT", str(tmp_path))
    meta = cli_task.get_tasks_dir() / "test_submit.json"
    meta.write_text('{"status":"RUNNING"}', encoding="utf-8")

    def submit(workflow, *, prompt_id):
        state = json.loads(meta.read_text(encoding="utf-8"))
        assert prompt_id == state["comfy_prompt_id"]
        assert state["comfy_url"] == produce.COMFY_URL
        return prompt_id

    monkeypatch.setattr(produce, "submit_workflow", submit)
    assert produce._submit_production_workflow({}, "test_submit") == json.loads(
        meta.read_text(encoding="utf-8")
    )["comfy_prompt_id"]
