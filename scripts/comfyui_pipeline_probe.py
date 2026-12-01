"""Queue a short ComfyUI pipeline probe and collect its image output."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import produce

RIFE = "rife_v4.25_lite.safetensors"
OUTPUT = produce.OUTPUT_ROOT / "experiments" / "comfyui_pipeline_upgrade"


def build_workflow(mode: str, input_name: str, prefix: str) -> dict:
    workflow = {"1": {"class_type": "LoadImage", "inputs": {"image": input_name}}}
    result = ["2", 0]
    if mode == "pose":
        workflow["2"] = {
            "class_type": "DWPreprocessor",
            "inputs": {"image": ["1", 0], "resolution": 512, "detect_body": "enable",
                       "detect_hand": "enable", "detect_face": "disable",
                       "bbox_detector": "yolox_l.onnx", "pose_estimator": "dw-ll_ucoco_384.onnx"},
        }
    elif mode == "depth":
        workflow["2"] = {
            "class_type": "DepthAnythingV2Preprocessor",
            "inputs": {"image": ["1", 0], "resolution": 512, "ckpt_name": "depth_anything_v2_vits.pth"},
        }
    elif mode == "esrgan":
        workflow["2"] = {
            "class_type": "UpscaleModelLoader",
            "inputs": {"model_name": "RealESRGAN_x4plus.safetensors"},
        }
        workflow["3"] = {
            "class_type": "ImageUpscaleWithModel",
            "inputs": {"upscale_model": ["2", 0], "image": ["1", 0]},
        }
        result = ["3", 0]
    elif mode == "rife":
        workflow["1"] = {"class_type": "LoadVideo", "inputs": {"file": input_name}}
        workflow["2"] = {"class_type": "GetVideoComponents", "inputs": {"video": ["1", 0]}}
        workflow["3"] = {
            "class_type": "FrameInterpolationModelLoader",
            "inputs": {"model_name": RIFE},
        }
        workflow["4"] = {
            "class_type": "FrameInterpolate",
            "inputs": {"interp_model": ["3", 0], "images": ["2", 0], "multiplier": 2},
        }
        result = ["4", 0]
    else:
        raise ValueError(f"Unknown probe: {mode}")
    workflow["9"] = {"class_type": "SaveImage", "inputs": {"images": result, "filename_prefix": prefix}}
    return workflow


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    run = commands.add_parser("submit")
    run.add_argument("mode", choices=("pose", "depth", "esrgan", "rife"))
    run.add_argument("input", type=Path)
    collect = commands.add_parser("collect")
    collect.add_argument("prompt_id", type=UUID)
    args = parser.parse_args()

    if args.action == "submit":
        token = uuid4().hex
        name = f"pipeline_probe/{token}{args.input.suffix.lower()}"
        destination = produce.COMFY_INPUT / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(args.input, destination)
        print(produce.submit_workflow(build_workflow(args.mode, name, f"pipeline_probe/{args.mode}_{token}")))
        return

    prompt_id = str(args.prompt_id)
    history = produce.wait_for_completion(prompt_id, timeout=5)
    images = produce.retrieve_output_images(history)
    if not images:
        raise RuntimeError(f"No images in ComfyUI output for {args.prompt_id}")
    out = OUTPUT / prompt_id
    out.mkdir(parents=True, exist_ok=True)
    for index, image in enumerate(images):
        shutil.copyfile(image, out / f"frame_{index:05d}{image.suffix}")
    print(out)


if __name__ == "__main__":
    main()
