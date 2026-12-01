"""Unit tests for Stage 2 reusable tools (auto_audio_master, provenance, gpu_guard)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from drama_studio.application.operations.gpu_guard import gpu_exclusive_lock  # noqa: E402
from drama_studio.provenance import build_provenance_entry, write_provenance_manifest  # noqa: E402
from auto_audio_master import master_mix  # noqa: E402
import download_new_models  # noqa: E402


def _make_tone(path: Path, freq: int, dur_s: float, vol: float) -> None:
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={dur_s}",
            "-af", f"volume={vol}", "-ar", "48000", str(path),
        ],
        check=True,
    )


def test_auto_audio_master_ducking_and_loudness(tmp_path: Path) -> None:
    vo = tmp_path / "vo.wav"
    bgm = tmp_path / "bgm.wav"
    sfx = tmp_path / "sfx.wav"
    out = tmp_path / "master.wav"

    _make_tone(vo, 440, 4.0, 0.25)
    _make_tone(bgm, 220, 4.0, 0.20)
    _make_tone(sfx, 880, 1.0, 0.15)

    metrics = master_mix(vo, bgm, out, sfx=sfx, target_lufs=-16.0, true_peak=-1.5)
    assert out.exists()
    assert metrics["sample_rate"] == 48000
    assert -18.0 <= metrics["integrated_lufs"] <= -14.0
    assert metrics["true_peak_dbtp"] <= -1.0


def test_provenance_manifest(tmp_path: Path) -> None:
    asset_file = tmp_path / "sample.png"
    asset_file.write_bytes(b"fake-png-bytes")
    dest = tmp_path / "ASSET_PROVENANCE.json"

    entry = build_provenance_entry(
        asset_id="shot_01",
        asset_type="image",
        output_path=asset_file,
        model="z_image_turbo",
        model_version="Q4_K_M",
        license_reference="Apache-2.0",
        prompt="test prompt",
    )
    write_provenance_manifest(dest, project_id="test_proj", assets=[entry])
    data = json.loads(dest.read_text(encoding="utf-8"))
    assert data["project_id"] == "test_proj"
    assert len(data["assets"]) == 1
    assert data["assets"][0]["output_sha256"].startswith("sha256:")
    assert data["assets"][0]["human_review"] is False


def test_gpu_exclusive_lock_blocks_concurrent_holder(tmp_path: Path) -> None:
    lock_file = tmp_path / "gpu.lock"
    with gpu_exclusive_lock("job_a", lock_path=lock_file, timeout_s=1.0):
        assert lock_file.exists()
        with pytest.raises(TimeoutError):
            with gpu_exclusive_lock("job_b", lock_path=lock_file, timeout_s=0.3, poll_s=0.05):
                pass
    assert not lock_file.exists()


def test_model_download_preview_uses_configured_root_without_writes(tmp_path, monkeypatch, capsys):
    models = tmp_path / "models"
    monkeypatch.setenv("DRAMA_MODELS_ROOT", str(models))
    monkeypatch.setattr(sys, "argv", ["download_new_models.py", "--only", "z-image-base", "--dry-run"])
    monkeypatch.setattr(download_new_models.urllib.request, "urlopen", lambda *a, **kw: pytest.fail("download attempted"))

    download_new_models.main()

    assert str(models / "diffusion_models" / "z_image") in capsys.readouterr().out
    assert not models.exists()
