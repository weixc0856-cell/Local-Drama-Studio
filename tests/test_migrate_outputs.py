from pathlib import Path
import runpy
import sys

import pytest


def test_migration_preview_preserves_conflicting_files(tmp_path, monkeypatch, capsys):
    source = tmp_path / "checkout" / "logs" / "task.log"
    target = tmp_path / "output" / "logs" / "task.log"
    for path, data in ((source, b"source"), (target, b"existing destination")):
        path.parent.mkdir(parents=True)
        path.write_bytes(data)
    before = sorted(tmp_path.rglob("*"))
    script = Path(__file__).resolve().parents[1] / "scripts" / "migrate_outputs.py"
    module = runpy.run_path(str(script))
    main = module["main"]
    monkeypatch.setitem(main.__globals__, "plan", lambda: [(source, target)])
    monkeypatch.setattr(sys, "argv", [str(script)])

    def reject_unlink(path, *args, **kwargs):
        pytest.fail(f"Preview attempted to delete {path}")

    monkeypatch.setattr(Path, "unlink", reject_unlink)

    main()

    assert "conflict" in capsys.readouterr().out.lower()
    assert source.read_bytes() == b"source"
    assert target.read_bytes() == b"existing destination"
    assert sorted(tmp_path.rglob("*")) == before


def test_scoped_migration_preserves_existing_file_and_verifies_archived_bytes(tmp_path, monkeypatch):
    repo, out = tmp_path / "repo", tmp_path / "out"
    source = repo / "runtime/ComfyUI/output/frame.png"
    existing = out / "comfyui/output/frame.png"
    for path, data in ((source, b"historical frame"), (existing, b"current frame")):
        path.parent.mkdir(parents=True)
        path.write_bytes(data)
    script = Path(__file__).resolve().parents[1] / "scripts/migrate_outputs.py"
    module = runpy.run_path(str(script))
    monkeypatch.setattr("subprocess.check_output", lambda *args, **kwargs: b"")
    before = sorted(tmp_path.rglob("*"))
    entries = module["scoped_plan"]("history", repo, out)
    assert sorted(tmp_path.rglob("*")) == before
    assert len(entries) == 1
    assert entries[0]["existing_sha256"] == module["digest"](existing)

    module["apply_scoped"](entries, repo, out, out / "receipt.jsonl")

    assert not source.exists()
    assert existing.read_bytes() == b"current frame"
    archived = out / entries[0]["destination"]
    assert archived.read_bytes() == b"historical frame"
    assert module["digest"](archived) == entries[0]["sha256"]
