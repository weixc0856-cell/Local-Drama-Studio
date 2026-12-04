from pathlib import Path

import pytest
from pydantic import ValidationError

from drama_studio.application.operations.media_trial import render_graph, retire_trial_cache
from drama_studio.domain.media_pipeline import FoleyRequest, MusicRequest
from drama_studio.domain.media_pipeline_registry import load_pipelines


def test_registered_graphs_compile_typed_parameters():
    root = Path(__file__).resolve().parents[1] / "workflows"
    entries, errors = load_pipelines(root)
    assert not errors
    assert len(entries) == 5
    assert all("qwen_image" not in pipeline_id for pipeline_id, _ in entries)
    for entry in entries.values():
        if entry.graph is None:
            continue
        graph = render_graph(entry, entry.meta.golden, {"filename_prefix": "test"})
        for target in entry.meta.bindings["seed"]:
            assert graph[target.node]["inputs"][target.input] == entry.meta.golden.seed
        for target in entry.meta.bindings["width"]:
            assert graph[target.node]["inputs"][target.input] == entry.meta.golden.width
        assert graph is not entry.graph


@pytest.mark.parametrize("seconds", [0.5, 47.1])
def test_stable_audio_rejects_segments_outside_supported_range(seconds):
    with pytest.raises(ValidationError):
        FoleyRequest(kind="foley", prompt="rain", seed=4, duration_sec=seconds)


def test_long_foley_sets_a_separate_postprocessing_duration():
    request = FoleyRequest(kind="foley", prompt="rain", seed=4, duration_sec=47, output_duration_sec=75)
    assert request.duration_sec == 47
    assert request.output_duration_sec == 75


def test_ace_accepts_structured_chinese_lyrics_and_three_four_time():
    data = dict(kind="music", prompt="waltz", seed=4, duration_sec=12, bpm=78,
                key_scale="C minor", time_signature="3/4", vocal_language="zh",
                lyrics="[verse]\n星光\n[chorus]\n晚安")
    request = MusicRequest.model_validate(data)
    assert request.lyrics.endswith("晚安")
    with pytest.raises(ValidationError):
        MusicRequest.model_validate({**data, "vocal_language": "instrumental"})


def test_retire_trial_cache_preserves_bytes_and_other_jobs(tmp_path, monkeypatch):
    monkeypatch.setenv("DRAMA_OUTPUT_ROOT", str(tmp_path))
    output = tmp_path / "comfyui" / "output"
    owned = output / "media-trials" / "task_owned"
    unrelated = output / "media-trials" / "task_other"
    for folder in (owned, unrelated):
        folder.mkdir(parents=True)
        (folder / "frame.png").write_bytes(folder.name.encode())

    retire_trial_cache("task_owned", {"output": output, "input": tmp_path / "comfyui" / "input"})

    archive = tmp_path / "archive" / "20261204-retired-visual-experiments" / "comfyui-trial-cache"
    assert (archive / "task_owned" / "output" / "frame.png").read_bytes() == b"task_owned"
    assert (unrelated / "frame.png").read_bytes() == b"task_other"
    assert not owned.exists()
