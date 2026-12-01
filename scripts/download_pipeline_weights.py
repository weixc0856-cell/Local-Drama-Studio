"""Download and verify weights for the ComfyUI pipeline probes."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import file_digest
from pathlib import Path
import subprocess

import yaml

ROOT = Path(__file__).resolve().parents[1]
ASSETS = {
    "vision": (
        ("Comfy-Org/Wan-2.1", "split_files/clip_vision/clip_vision_h.safetensors",
         "clip_vision", "64a7ef761bfccbadbaa3da77366aac4185a6c58fa5de5f589b42a65bcc21f161"),
    ),
    "rife": (
        ("Comfy-Org/Frame-Interpolation", "frame_interpolation/rife_v4.25_lite.safetensors",
         "frame_interpolation", "e5e5fe0286d30708f4c36aa23639a38d3d7cd0c724922c66e6b04130ae12c6e4"),
    ),
    "pose": (
        ("yzd-v/DWPose", "yolox_l.onnx", "annotators/yzd-v/DWPose",
         "7860ae79de6c89a3c1eb72ae9a2756c0ccfbe04b7791bb5880afabd97855a411"),
        ("yzd-v/DWPose", "dw-ll_ucoco_384.onnx", "annotators/yzd-v/DWPose",
         "724f4ff2439ed61afb86fb8a1951ec39c6220682803b4a8bd4f598cd913b1843"),
    ),
    "depth": (
        ("depth-anything/Depth-Anything-V2-Small", "depth_anything_v2_vits.pth",
         "annotators/depth-anything/Depth-Anything-V2-Small",
         "715fade13be8f229f8a70cc02066f656f2423a59effd0579197bbf57860e1378"),
    ),
}


def verify(path: Path, digest: str) -> None:
    with path.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError(f"SHA-256 mismatch: {path}")


def install(root: Path, asset: tuple[str, str, str, str]) -> None:
    repo, remote_path, directory, digest = asset
    target = root / directory / Path(remote_path).name
    if target.is_file():
        verify(target, digest)
        print(f"Verified existing {target}", flush=True)
        return

    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    url = f"https://huggingface.co/{repo}/resolve/main/{remote_path}?download=true"
    for attempt in range(1, 5):
        print(f"{target.name}: transfer attempt {attempt}", flush=True)
        completed = subprocess.run(
            ["curl.exe", "-fLsS", "--connect-timeout", "20", "--speed-time", "90",
             "--speed-limit", "1024", "-C", "-", "-o", str(partial), url],
            check=False,
        )
        if completed.returncode == 0:
            break
        # curl reports range-not-satisfiable when the partial file is already complete.
        if completed.returncode in (22, 33) and partial.is_file():
            try:
                verify(partial, digest)
                break
            except ValueError:
                pass
    else:
        raise RuntimeError(f"Transfer failed for {target.name}, partial data kept at {partial}")
    verify(partial, digest)
    partial.replace(target)
    print(f"Installed {target}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assets", nargs="*", metavar="ASSET",
                        help="Groups to install: vision, rife, pose, depth (default: all)")
    parser.add_argument("--models-root", type=Path)
    args = parser.parse_args()
    unknown = set(args.assets) - ASSETS.keys()
    if unknown:
        parser.error(f"Unknown asset group: {', '.join(sorted(unknown))}")
    models_root = args.models_root
    if models_root is None:
        local = ROOT / "config" / "local-paths.yaml"
        cfg = yaml.safe_load(local.read_text(encoding="utf-8-sig"))
        models_root = Path(cfg["models"]["diffusion_models"]).parent
    assets = [asset for group in dict.fromkeys(args.assets or ASSETS) for asset in ASSETS[group]]
    with ThreadPoolExecutor(max_workers=3) as pool:
        for job in [pool.submit(install, models_root, asset) for asset in assets]:
            job.result()


if __name__ == "__main__":
    main()
