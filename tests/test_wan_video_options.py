from copy import deepcopy
from types import SimpleNamespace

from PIL import Image
import produce
from produce import _apply_wan_conditioning, _wan_frame_count

import pytest


def test_wan_conditioning_keeps_default_workflow():
    workflow = {"7": {"class_type": "LoadImage", "inputs": {}},
                "9": {"class_type": "WanImageToVideo", "inputs": {"start_image": ["7", 0]}}}
    original = deepcopy(workflow)
    _apply_wan_conditioning(workflow, "", None)
    assert workflow == original


def test_wan_conditioning_adds_vision_and_end_frame():
    workflow = {"7": {"class_type": "LoadImage", "inputs": {}},
                "9": {"class_type": "WanImageToVideo", "inputs": {"start_image": ["7", 0]}}}
    _apply_wan_conditioning(workflow, "clip_vision_h.safetensors", "end.png")
    conditioning = workflow["9"]
    assert conditioning["class_type"] == "WanFirstLastFrameToVideo"
    for end, image_id in ((False, "7"), (True, conditioning["inputs"]["end_image"][0])):
        field = "clip_vision_end_image" if end else "clip_vision_start_image"
        encoder = workflow[conditioning["inputs"][field][0]]
        assert encoder["inputs"]["image"] == [image_id, 0]
        assert workflow[encoder["inputs"]["clip_vision"][0]]["inputs"]["clip_name"] == "clip_vision_h.safetensors"
    assert workflow[conditioning["inputs"]["end_image"][0]]["inputs"]["image"] == "end.png"


def test_wan_vision_only_uses_standard_i2v_input():
    workflow = {"7": {"class_type": "LoadImage", "inputs": {}},
                "9": {"class_type": "WanImageToVideo", "inputs": {"start_image": ["7", 0]}}}
    _apply_wan_conditioning(workflow, "clip_vision_h.safetensors", None)
    assert workflow["9"]["class_type"] == "WanImageToVideo"
    assert "clip_vision_output" in workflow["9"]["inputs"]


@pytest.mark.parametrize("frames", ["4", "16", "0"])
def test_wan_frame_count_rejects_invalid_values(frames):
    with pytest.raises(ValueError):
        _wan_frame_count(frames)


def test_wan_frame_count_accepts_preview():
    assert _wan_frame_count("17") == 17


def test_video_production_submits_configured_preview(monkeypatch, tmp_path):
    start = tmp_path / "first.png"
    end = tmp_path / "last.png"
    for path in (start, end):
        Image.new("RGB", (48, 84)).save(path)
    monkeypatch.setattr(produce, "COMFY_INPUT", tmp_path / "input")
    monkeypatch.setattr(produce, "BUILD_DIR", tmp_path / "build")
    monkeypatch.setattr(produce, "DELIVER_DIR", tmp_path / "deliver")

    class Submitted(Exception):
        pass

    def submit(workflow):
        assert str(workflow["10"]["inputs"]["seed"]) == "0"
        assert str(workflow["9"]["inputs"]["length"]) == "17"
        assert workflow["9"]["class_type"] == "WanFirstLastFrameToVideo"
        assert workflow["9"]["inputs"]["clip_vision_end_image"] == ["16", 0]
        assert (produce.COMFY_INPUT / workflow["13"]["inputs"]["image"]).is_file()
        raise Submitted

    monkeypatch.setattr(produce, "submit_workflow", submit)
    args = SimpleNamespace(project="sample", image=str(start), end_image=str(end), aspect="9:16",
                           prompt="Locked framing", seed=0, frames=17, clip_vision="clip_vision_h.safetensors")
    with pytest.raises(Submitted):
        produce._run_video_production(args)
