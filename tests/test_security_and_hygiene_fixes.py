"""Regression tests for security boundaries, crash fixes, single-source config, and hygiene."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
if str(REPO_ROOT / "scripts" / "hooks") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts" / "hooks"))


def test_tasks_rejects_path_traversal_and_ssrf(tmp_path: Path) -> None:
    from drama_studio.application.operations import tasks

    with pytest.raises(tasks.TaskError, match="路径越界"):
        tasks._resolve_workspace_path(tmp_path, "../../outside.json")
    with pytest.raises(tasks.TaskError, match="路径越界"):
        tasks._resolve_workspace_path(tmp_path, str(tmp_path.parent / "sibling.json"))
    inside = tasks._resolve_workspace_path(tmp_path, "projects/p1/out.json")
    assert inside.is_relative_to(tmp_path.resolve())

    with pytest.raises(tasks.TaskError, match="仅允许本机服务地址"):
        tasks._validate_local_base_url("http://169.254.169.254/latest/meta-data")
    with pytest.raises(tasks.TaskError, match="仅允许本机服务地址"):
        tasks._validate_local_base_url("https://example.com/tts")
    assert tasks._validate_local_base_url("http://127.0.0.1:50000") == "http://127.0.0.1:50000"
    assert tasks._validate_local_base_url("http://localhost:50000") == "http://localhost:50000"


def test_motion_render_after_imports_check_motion_quality(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from drama_studio.application.operations import tasks
    from drama_studio.application import quality as quality_mod
    from drama_studio.infrastructure.storage.store import WorkspaceStore

    store = WorkspaceStore(root=tmp_path, db_path=tmp_path / "workspace.db")
    proj = store.create_project({"name": "p"})
    ep = store.create_episode({"project_id": proj["id"], "number": 1, "title": "e1",
                               "track": "video", "artifact_root": "artifacts/ep1"})
    motion_dir = tmp_path / "artifacts" / "ep1" / "motion" / "build-001"
    motion_dir.mkdir(parents=True)
    (motion_dir / "motion_manifest.json").write_text(
        json.dumps({"shots": [], "sequence": None}), encoding="utf-8"
    )
    called = {}

    def fake_check(manifest: Path, *, root: Path):
        called["manifest"] = manifest
        return {"report": str(manifest.parent / "motion_quality_report.json"), "status": "PASS", "code": "OK"}

    monkeypatch.setattr(quality_mod, "check_motion_quality", fake_check)
    params = tasks.MotionRenderParams(episode_id=ep["id"], quality=True)
    res = tasks._motion_render_after(params, "t1", store)
    assert res["quality_status"] == "PASS"
    assert called["manifest"] == motion_dir / "motion_manifest.json"


def test_build_wan_jobs_with_style_pack_no_unbound_local(tmp_path: Path) -> None:
    from PIL import Image
    from drama_studio.application.film.jobs import build_wan_jobs
    from drama_studio.application.film.project import FilmProject
    from drama_studio.domain.film.schemas import (
        ArtDirection, CameraLanguage, CameraMove, CameraSpec, CharacterDesign,
        ContinuitySpec, EnvironmentDesign, GenerationSpec, Layers, MotionSpec,
        ShotSize, ShotSpec, Storyboard, VisualBible,
    )

    proj_dir = tmp_path / "projects" / "p1"
    kf = proj_dir / "assets" / "keyframes" / "S01" / "S01.png"
    kf.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 64)).save(kf)

    project = FilmProject(
        root=tmp_path,
        project_id="p1",
        style_id="oriental.ink_wash",
        bible=VisualBible(
            project_id="p1",
            art_direction=ArtDirection(style="ink", lighting="golden_hour", palette=["warm"]),
            protagonist=CharacterDesign(identity="poet"),
            environment=EnvironmentDesign(landscape="mountains_river"),
            camera_language=CameraLanguage(),
        ),
        storyboard=Storyboard(
            project_id="p1",
            shots=[ShotSpec(
                shot_id="S01",
                scene_id="SC01",
                narration_ids=[],
                duration_seconds=3.0,
                shot_size=ShotSize.WS,
                camera=CameraSpec(move=CameraMove.STATIC),
                layers=Layers(midground="stone pavilion"),
                motion=MotionSpec(primary="environment_drift"),
                continuity=ContinuitySpec(
                    previous_shot=None, next_shot=None,
                    lighting="golden_hour", environment="mountains_river",
                ),
                generation=GenerationSpec(),
            )],
        ),
    )
    out = build_wan_jobs(project, tmp_path, allow_missing_keyframes=True)
    assert out["count"] == 1


def test_media_endpoint_sets_security_headers(workspace, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(workspace.api, "_store", workspace.store)
    monkeypatch.setattr(workspace.api, "_runner", workspace.tasks.TaskRunner(workspace.store))
    sample = workspace.root / "projects" / "demo" / "note.txt"
    sample.parent.mkdir(parents=True, exist_ok=True)
    sample.write_text("hello", encoding="utf-8")

    client = TestClient(workspace.api.app)
    resp = client.get("/api/media/projects/demo/note.txt")
    assert resp.status_code == 200
    assert resp.headers.get("x-content-type-options") == "nosniff"
    assert resp.headers.get("content-security-policy") == "sandbox"


def test_artifact_directory_resolves_relative_under_output_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from drama_studio import paths

    monkeypatch.setenv("DRAMA_OUTPUT_ROOT", str(tmp_path))
    monkeypatch.setenv("DRAMA_ARTIFACTS_DIR", "custom/artifacts")
    resolved = paths.artifact_directory()
    assert resolved == (tmp_path / "custom" / "artifacts").resolve()


def test_doctor_handles_directory_models_and_optional_models(tmp_path: Path) -> None:
    from drama_studio.application.doctor import FAIL, NOT_RUN, PASS_VERIFIED, _model_checks
    from drama_studio.config import ModelRegistry, ModelSpec

    dir_model = tmp_path / "acestep" / "transformer"
    dir_model.mkdir(parents=True)
    (dir_model / "weights.bin").write_bytes(b"x" * 1024)

    reg = ModelRegistry(models={
        "dir_ok": ModelSpec(role="audio", family="acestep", files={"transformer": dir_model}),
        "opt_missing": ModelSpec(role="image", family="qwen", optional=True,
                                 files={"unet": tmp_path / "missing.gguf"}),
        "req_missing": ModelSpec(role="image", family="z_image", optional=False,
                                 files={"unet": tmp_path / "missing_req.gguf"}),
    })
    results = {c.id: c for c in _model_checks(reg)}
    assert results["model.dir_ok"].status == PASS_VERIFIED
    assert results["model.opt_missing"].status == NOT_RUN
    assert results["model.opt_missing"].required is False
    assert results["model.req_missing"].status == FAIL
    assert results["model.req_missing"].required is True


def test_token_guard_jpg_boards_and_bypass_prevention(tmp_path: Path) -> None:
    import token_guard

    # Guard 2 detects .jpg contact boards (atlas output format)
    run_dir = tmp_path / "experiments" / "atlas_run"
    boards = run_dir / "boards"
    imgs = run_dir / "images"
    boards.mkdir(parents=True)
    imgs.mkdir(parents=True)
    (boards / "board_A.jpg").write_bytes(b"jpg")
    img = imgs / "01_test.png"
    img.write_bytes(b"png")
    assert token_guard.find_boards(img) == boards

    # Guard 1 cannot be bypassed by unrelated -a flag or "benchmark" substring in project name
    assert token_guard.is_foreground_generation(
        {"command": "ls -a; python src/produce.py image --project demo --prompt hi"}
    ) is True
    assert token_guard.is_foreground_generation(
        {"command": "python src/produce.py image --project benchmark_v1 --prompt hi"}
    ) is True
    # Legitimate --async on produce.py is allowed
    assert token_guard.is_foreground_generation(
        {"command": "python src/produce.py image --project benchmark_v1 --prompt hi --async"}
    ) is False


def test_produce_uses_euler_and_wan_presets(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import produce

    captured: dict = {}

    def fake_submit(wf, task_id=None):
        captured["wf"] = wf
        raise RuntimeError("stop_after_capture")

    monkeypatch.setattr(produce, "_submit_production_workflow", fake_submit)
    with pytest.raises(RuntimeError, match="stop_after_capture"):
        produce.produce_flux3_klein("test prompt", 1024, 1024, 42, "pfx")
    assert captured["wf"]["7"]["inputs"]["sampler_name"] == "euler"
    assert captured["wf"]["5"]["inputs"]["text"] == ""

    assert produce.WAN_PRESETS["quality"]["steps"] == 8
    assert produce.WAN_PRESETS["quality"]["lora_strength"] == 0.70
    assert produce.WAN_PRESETS["fast"]["steps"] == 6
    assert produce.WAN_PRESETS["fast"]["lora_strength"] == 1.00


def test_default_voice_profile_matches_approved_manifest_entry() -> None:
    voices = yaml.safe_load((REPO_ROOT / "config" / "voices.yaml").read_text(encoding="utf-8"))
    manifest = json.loads((REPO_ROOT / "assets" / "audio" / "manifest.json").read_text(encoding="utf-8"))
    entries = {item.get("id"): item for item in manifest.get("assets", [])}

    default_id = voices["default_profile"]
    profile = next(p for p in voices["profiles"] if p["profile_id"] == default_id)
    assert profile["status"] == "APPROVED"
    assert profile["commercial_allowed"] is True
    entry = entries[profile["asset_id"]]
    assert entry["status"] == "APPROVED"
    assert entry["commercial_allowed"] is True
    assert entry["path"] == profile["prompt_audio"]


def test_repo_hygiene_drive_scanner_catches_paths_and_ignores_regex(tmp_path: Path) -> None:
    import check_repo_hygiene as hygiene

    bad = tmp_path / "bad.py"
    bad.write_text('PATH = r"' + "D" + ':\\DramaStudio\\out"\n', encoding="utf-8")
    good = tmp_path / "good.py"
    good.write_text('re.search(r"Integrated loudness:\\s+I:\\s+([\\d.]+)", out)\n'
                    'os.environ.get("WINDIR", "C:/Windows")\n', encoding="utf-8")
    issues = hygiene.scan_hardcoded_paths(tmp_path, [bad, good])
    assert any("bad.py:1" in item for item in issues)
    assert not any("good.py" in item for item in issues)


def test_fts5_retrieval_handles_special_characters(tmp_path: Path) -> None:
    sys.path.insert(0, str(REPO_ROOT))
    from literary_intelligence.harness.retrieval import RetrievalIndex

    idx = RetrievalIndex(tmp_path / "idx.sqlite")
    try:
        hits = idx.search('foo:bar -baz (test) "quoted"')
        assert hits == []
    finally:
        idx.close()


def test_cli_registers_film_and_style_subcommands() -> None:
    from drama_studio.interfaces import cli

    group_names = {g.name for g in cli.app.registered_groups}
    assert "film" in group_names
    assert "style" in group_names
