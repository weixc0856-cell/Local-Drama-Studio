"""
Z-Image-Turbo-Fun-Controlnet-Union-2.1 & Tile-2.1-lite Multi-Category Benchmark
=============================================================================
Tests 4 control categories (3 images each = 12 runs total) on Intel Arc A750:
  1. Canny (edge-locked style/outfit/background transfer, 3 variants)
  2. Pose  (OpenPose skeleton consistency across scenes + alternate pose, 3 variants)
  3. Depth (grayscale depth map spatial composition control, 3 variants)
  4. Tile  (4x-downscaled blurry low-res restoration via Tile-2.1-lite, 3 variants)

Usage:
    .venv\\Scripts\\python.exe scripts\\test_zimage_controlnet.py
"""
from __future__ import annotations

import argparse
import copy
import io
import json
import sys
import time
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))
import produce  # noqa: E402
from drama_studio.paths import output_root  # noqa: E402

COMFY_URL = produce.COMFY_URL
OUT_ROOT = output_root() / "experiments" / "zimage_controlnet_test"
INPUT_DIR = OUT_ROOT / "inputs"
VIVID_M1_DIR = OUT_ROOT.parent / "vivid_color_test" / "M1_turbo_baseline"

UNION_MODEL = "Z-Image-Turbo-Fun-Controlnet-Union-2.1-lite-2602-8steps.safetensors"
TILE_MODEL = "Z-Image-Turbo-Fun-Controlnet-Tile-2.1-lite-2601-8steps.safetensors"

W, H = 832, 1472


def upload_image_to_comfy(local_path: Path, subfolder: str = "cn_test") -> str:
    """Upload a local PNG to ComfyUI input/ via multipart/form-data and return the LoadImage name."""
    boundary = "----AntigravityBoundary7MA4YWxkTrZu0gW"
    data = local_path.read_bytes()
    body = io.BytesIO()
    body.write(f"--{boundary}\r\n".encode())
    body.write(
        f'Content-Disposition: form-data; name="image"; filename="{local_path.name}"\r\n'.encode()
    )
    body.write(b"Content-Type: image/png\r\n\r\n")
    body.write(data)
    body.write(f"\r\n--{boundary}\r\n".encode())
    body.write(b'Content-Disposition: form-data; name="subfolder"\r\n\r\n')
    body.write(subfolder.encode())
    body.write(f"\r\n--{boundary}\r\n".encode())
    body.write(b'Content-Disposition: form-data; name="overwrite"\r\n\r\ntrue\r\n')
    body.write(f"--{boundary}--\r\n".encode())
    req = urllib.request.Request(
        f"{COMFY_URL}/upload/image",
        data=body.getvalue(),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        res = json.loads(resp.read().decode("utf-8"))
    sub = res.get("subfolder", "")
    name = res["name"]
    return f"{sub}/{name}" if sub else name


def _draw_openpose_skeleton(path: Path, joints: dict[str, tuple[float, float]]) -> None:
    """Draw a clean OpenPose-style RGB skeleton on black 832x1472 canvas."""
    img = Image.new("RGB", (W, H), (0, 0, 0))
    draw = ImageDraw.Draw(img)

    def px(pt):
        return (int(pt[0] * W), int(pt[1] * H))

    # Standard OpenPose limb pairs & distinct bright colors
    limbs = [
        ("neck", "r_shoulder", (255, 0, 0)),
        ("r_shoulder", "r_elbow", (255, 85, 0)),
        ("r_elbow", "r_wrist", (255, 170, 0)),
        ("neck", "l_shoulder", (255, 255, 0)),
        ("l_shoulder", "l_elbow", (170, 255, 0)),
        ("l_elbow", "l_wrist", (85, 255, 0)),
        ("neck", "r_hip", (0, 255, 0)),
        ("r_hip", "r_knee", (0, 255, 85)),
        ("r_knee", "r_ankle", (0, 255, 170)),
        ("neck", "l_hip", (0, 255, 255)),
        ("l_hip", "l_knee", (0, 170, 255)),
        ("l_knee", "l_ankle", (0, 85, 255)),
        ("neck", "nose", (0, 0, 255)),
        ("nose", "r_eye", (85, 0, 255)),
        ("r_eye", "r_ear", (170, 0, 255)),
        ("nose", "l_eye", (255, 0, 255)),
        ("l_eye", "l_ear", (255, 0, 170)),
    ]
    for a, b, color in limbs:
        if a in joints and b in joints:
            draw.line([px(joints[a]), px(joints[b])], fill=color, width=10)
    for name, pt in joints.items():
        x, y = px(pt)
        r = 7
        draw.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 255))
    img.save(path)


def prepare_inputs() -> dict[str, Path]:
    """Generate/prepare control input images for all 4 categories."""
    INPUT_DIR.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}

    # 1. Canny source (raw photo; ComfyUI Canny node extracts edges inside workflow)
    canny_src = VIVID_M1_DIR / "vivid_P1_wuxia_vivid_s42.png"
    if not canny_src.exists():
        raise FileNotFoundError(f"Missing Canny source image: {canny_src}")
    paths["canny_src"] = canny_src

    # 2. Pose A: Dynamic martial-arts / raised-arm stance (tested across 2 different genres)
    pose_a = INPUT_DIR / "pose_A_action.png"
    _draw_openpose_skeleton(
        pose_a,
        {
            "nose": (0.48, 0.17),
            "r_eye": (0.45, 0.155),
            "l_eye": (0.51, 0.155),
            "r_ear": (0.42, 0.17),
            "l_ear": (0.54, 0.17),
            "neck": (0.49, 0.25),
            "r_shoulder": (0.37, 0.27),
            "r_elbow": (0.25, 0.20),
            "r_wrist": (0.18, 0.12),   # raised right arm high
            "l_shoulder": (0.61, 0.28),
            "l_elbow": (0.73, 0.36),
            "l_wrist": (0.82, 0.42),   # extended left arm
            "r_hip": (0.43, 0.50),
            "r_knee": (0.34, 0.69),
            "r_ankle": (0.28, 0.88),
            "l_hip": (0.57, 0.50),
            "l_knee": (0.67, 0.68),
            "l_ankle": (0.75, 0.87),
        },
    )
    paths["pose_a"] = pose_a

    # 3. Pose B: Confident editorial striding pose with hand on hip
    pose_b = INPUT_DIR / "pose_B_editorial.png"
    _draw_openpose_skeleton(
        pose_b,
        {
            "nose": (0.50, 0.15),
            "r_eye": (0.47, 0.135),
            "l_eye": (0.53, 0.135),
            "r_ear": (0.44, 0.15),
            "l_ear": (0.56, 0.15),
            "neck": (0.50, 0.23),
            "r_shoulder": (0.38, 0.25),
            "r_elbow": (0.29, 0.38),
            "r_wrist": (0.39, 0.48),   # hand on hip
            "l_shoulder": (0.62, 0.25),
            "l_elbow": (0.67, 0.40),
            "l_wrist": (0.69, 0.55),   # relaxed arm
            "r_hip": (0.44, 0.50),
            "r_knee": (0.43, 0.70),
            "r_ankle": (0.42, 0.90),
            "l_hip": (0.56, 0.50),
            "l_knee": (0.60, 0.70),
            "l_ankle": (0.63, 0.89),
        },
    )
    paths["pose_b"] = pose_b

    # 4. Depth A: Foreground central figure silhouette + architectural archway background
    depth_a = INPUT_DIR / "depth_A_archway.png"
    d_img = Image.new("L", (W, H), 30)
    d_draw = ImageDraw.Draw(d_img)
    # Background gradient floor
    for y in range(int(H * 0.65), H):
        val = int(35 + 140 * ((y - H * 0.65) / (H * 0.35)))
        d_draw.line([(0, y), (W, y)], fill=val)
    # Midground framing pillars
    d_draw.rectangle((40, 80, 150, int(H * 0.85)), fill=110)
    d_draw.rectangle((W - 150, 80, W - 40, int(H * 0.85)), fill=110)
    # Foreground central figure silhouette (brighter = closer)
    d_draw.ellipse((W // 2 - 75, int(H * 0.12), W // 2 + 75, int(H * 0.25)), fill=225)
    d_draw.polygon(
        [
            (W // 2 - 110, int(H * 0.27)),
            (W // 2 + 110, int(H * 0.27)),
            (W // 2 + 150, int(H * 0.88)),
            (W // 2 - 150, int(H * 0.88)),
        ],
        fill=215,
    )
    d_img = d_img.filter(ImageFilter.GaussianBlur(radius=14))
    d_img.convert("RGB").save(depth_a)
    paths["depth_a"] = depth_a

    # 5. Tile low-res degraded inputs (downscaled 4x to 208x368 then bilinear back to 832x1472)
    for tag, fname in [
        ("tile_p1", "vivid_P1_wuxia_vivid_s42.png"),
        ("tile_p2", "vivid_P2_modern_editorial_s42.png"),
        ("tile_p3", "vivid_P3_cinematic_neon_s42.png"),
    ]:
        src = VIVID_M1_DIR / fname
        if not src.exists():
            raise FileNotFoundError(f"Missing Tile source image: {src}")
        out_low = INPUT_DIR / f"{tag}_lowres_4x.png"
        im = Image.open(src).convert("RGB")
        small = im.resize((W // 4, H // 4), Image.Resampling.BILINEAR)
        blurry = small.resize((W, H), Image.Resampling.BILINEAR)
        blurry.save(out_low)
        paths[tag] = out_low

    return paths


def build_controlnet_workflow(
    *,
    prompt: str,
    seed: int,
    patch_model: str,
    control_image_name: str,
    prefix: str,
    strength: float = 0.75,
    use_canny: bool = False,
    tile_source_name: str | None = None,
    denoise: float = 1.0,
) -> dict:
    """Build Z-Image-Turbo + ZImageFunControlnet workflow."""
    wf: dict[str, dict] = {
        "1": {
            "class_type": "UnetLoaderGGUF",
            "inputs": {"unet_name": "z_image\\z-image-turbo-Q4_K_M.gguf"},
        },
        "2": {
            "class_type": "CLIPLoaderGGUF",
            "inputs": {"clip_name": "Qwen3-4B-Q4_K_M.gguf", "type": "lumina2"},
        },
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "ae.safetensors"}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["2", 0]}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": "", "clip": ["2", 0]}},
        "10": {"class_type": "ModelPatchLoader", "inputs": {"name": patch_model}},
        "11": {"class_type": "LoadImage", "inputs": {"image": control_image_name}},
    }

    ctrl_ref: list = ["11", 0]
    if use_canny:
        wf["12"] = {
            "class_type": "Canny",
            "inputs": {"image": ["11", 0], "low_threshold": 0.30, "high_threshold": 0.70},
        }
        ctrl_ref = ["12", 0]

    wf["13"] = {
        "class_type": "ZImageFunControlnet",
        "inputs": {
            "model": ["1", 0],
            "model_patch": ["10", 0],
            "vae": ["3", 0],
            "strength": strength,
            "image": ctrl_ref,
            "start_percent": 0.0,
            "end_percent": 1.0,
        },
    }

    if tile_source_name is not None:
        wf["14"] = {"class_type": "LoadImage", "inputs": {"image": tile_source_name}}
        wf["6"] = {
            "class_type": "VAEEncode",
            "inputs": {"pixels": ["14", 0], "vae": ["3", 0]},
        }
    else:
        wf["6"] = {
            "class_type": "EmptySD3LatentImage",
            "inputs": {"width": W, "height": H, "batch_size": 1},
        }

    wf["7"] = {
        "class_type": "KSampler",
        "inputs": {
            "model": ["13", 0],
            "seed": seed,
            "steps": 8,
            "cfg": 1.0,
            "sampler_name": "euler",
            "scheduler": "simple",
            "positive": ["4", 0],
            "negative": ["5", 0],
            "latent_image": ["6", 0],
            "denoise": denoise,
        },
    }
    wf["8"] = {"class_type": "VAEDecode", "inputs": {"samples": ["7", 0], "vae": ["3", 0]}}
    wf["9"] = {"class_type": "SaveImage", "inputs": {"images": ["8", 0], "filename_prefix": prefix}}
    return wf


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    if not produce.check_comfy_live():
        print(f"[ERR] ComfyUI not live at {COMFY_URL}")
        return 1

    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    local_inputs = prepare_inputs()
    uploaded = {k: upload_image_to_comfy(p) for k, p in local_inputs.items()}
    print(f"[INFO] Uploaded {len(uploaded)} control inputs to ComfyUI")

    cases = [
        # ─── Category 1: Canny (3 style/outfit transfers on same structure) ───
        {
            "category": "canny",
            "id": "canny_01_crimson_hanfu",
            "patch": UNION_MODEL,
            "ctrl": uploaded["canny_src"],
            "use_canny": True,
            "strength": 0.75,
            "seed": 101,
            "prompt": (
                "An ultra-detailed portrait photograph of a young East Asian woman wearing an ornate "
                "crimson red and gold embroidered silk hanfu robe, warm lantern festival bokeh in a "
                "dark night courtyard, golden rim lighting on hair, cinematic crisp focus."
            ),
        },
        {
            "category": "canny",
            "id": "canny_02_cyberpunk_neon",
            "patch": UNION_MODEL,
            "ctrl": uploaded["canny_src"],
            "use_canny": True,
            "strength": 0.75,
            "seed": 102,
            "prompt": (
                "A futuristic cyberpunk portrait photograph of a young East Asian woman wearing "
                "sleek silver-and-cyan high-tech armor jacket, glowing neon magenta and cyan rim lights, "
                "rainy dark futuristic metropolis background, sharp editorial detail."
            ),
        },
        {
            "category": "canny",
            "id": "canny_03_ink_vermilion",
            "patch": UNION_MODEL,
            "ctrl": uploaded["canny_src"],
            "use_canny": True,
            "strength": 0.75,
            "seed": 103,
            "prompt": (
                "A stylized high-fashion studio portrait of a young East Asian woman in flowing ivory "
                "silk and vermilion silk sash, dramatic high-contrast chiaroscuro lighting against a "
                "pure obsidian black studio background, museum-grade fine art photography."
            ),
        },
        # ─── Category 2: Pose (2 same-pose cross-scene + 1 alternate pose) ────
        {
            "category": "pose",
            "id": "poseA_01_wuxia_rooftop",
            "patch": UNION_MODEL,
            "ctrl": uploaded["pose_a"],
            "use_canny": False,
            "strength": 0.75,
            "seed": 201,
            "prompt": (
                "Full-body cinematic shot of a young East Asian female martial artist in flowing "
                "emerald and gold wuxia robes on a moonlit tiled rooftop, one arm raised high holding "
                "a gleaming jian sword, dramatic billowing fabric, crisp focus."
            ),
        },
        {
            "category": "pose",
            "id": "poseA_02_modern_dancer",
            "patch": UNION_MODEL,
            "ctrl": uploaded["pose_a"],
            "use_canny": False,
            "strength": 0.75,
            "seed": 202,
            "prompt": (
                "Full-body contemporary editorial photograph of a young East Asian dancer wearing "
                "a vibrant cobalt blue satin jumpsuit in a sunlit minimalist concrete loft, "
                "expressive raised-arm dynamic pose, warm golden sunlight beams."
            ),
        },
        {
            "category": "pose",
            "id": "poseB_03_street_editorial",
            "patch": UNION_MODEL,
            "ctrl": uploaded["pose_b"],
            "use_canny": False,
            "strength": 0.75,
            "seed": 203,
            "prompt": (
                "Full-body 2026 fashion editorial photograph of a young East Asian woman in a tailored "
                "burgundy trench coat and cream trousers, confident hand-on-hip pose on a sunlit "
                "glass-and-steel city plaza, Hasselblad 85mm crisp natural lighting."
            ),
        },
        # ─── Category 3: Depth (spatial archway composition, 3 worlds) ─────────
        {
            "category": "depth",
            "id": "depth_01_palace_sunset",
            "patch": UNION_MODEL,
            "ctrl": uploaded["depth_a"],
            "use_canny": False,
            "strength": 0.70,
            "seed": 301,
            "prompt": (
                "Full-body architectural portrait of a young East Asian empress standing centered "
                "between two massive vermilion lacquered palace pillars at golden sunset, "
                "ornate imperial silk robes, warm volumetric sunbeams."
            ),
        },
        {
            "category": "depth",
            "id": "depth_02_marble_museum",
            "patch": UNION_MODEL,
            "ctrl": uploaded["depth_a"],
            "use_canny": False,
            "strength": 0.70,
            "seed": 302,
            "prompt": (
                "Full-body editorial photograph of a young East Asian woman in a sleek emerald velvet "
                "evening gown standing centered between two grand fluted white marble columns in a "
                "bright classical museum atrium, crisp architectural symmetry."
            ),
        },
        {
            "category": "depth",
            "id": "depth_03_neon_subway",
            "patch": UNION_MODEL,
            "ctrl": uploaded["depth_a"],
            "use_canny": False,
            "strength": 0.70,
            "seed": 303,
            "prompt": (
                "Full-body cyberpunk portrait of a young East Asian woman in a metallic dark trench "
                "coat standing centered between two glowing neon-lit concrete subway pillars at night, "
                "wet reflective floor, teal and magenta highlights."
            ),
        },
        # ─── Category 4: Tile (4x blurry low-res restoration via Tile-2.1-lite) ─
        {
            "category": "tile",
            "id": "tile_01_wuxia_restore",
            "patch": TILE_MODEL,
            "ctrl": uploaded["tile_p1"],
            "tile_src": uploaded["tile_p1"],
            "use_canny": False,
            "strength": 0.80,
            "denoise": 0.45,
            "seed": 401,
            "prompt": (
                "Ultra-sharp studio photograph of a young East Asian martial arts heroine in sapphire "
                "blue silk robes, crisp fine hair strands, delicate skin pores, embroidered fabric "
                "texture, golden rim lighting, pure black background."
            ),
        },
        {
            "category": "tile",
            "id": "tile_02_editorial_restore",
            "patch": TILE_MODEL,
            "ctrl": uploaded["tile_p2"],
            "tile_src": uploaded["tile_p2"],
            "use_canny": False,
            "strength": 0.80,
            "denoise": 0.45,
            "seed": 402,
            "prompt": (
                "Ultra-crisp Hasselblad 100MP editorial photograph of a young East Asian woman in a "
                "sunlit modern plaza, sharp eyelashes, luminous skin texture, crisp gold hoop earrings, "
                "natural warm sunlight, high detail."
            ),
        },
        {
            "category": "tile",
            "id": "tile_03_neon_restore",
            "patch": TILE_MODEL,
            "ctrl": uploaded["tile_p3"],
            "tile_src": uploaded["tile_p3"],
            "use_canny": False,
            "strength": 0.80,
            "denoise": 0.45,
            "seed": 403,
            "prompt": (
                "Sharp cinematic portrait photograph of a young East Asian woman at night with neon "
                "teal and magenta rim lights, crisp eyelashes, detailed luminous porcelain skin, "
                "rain-wet street bokeh reflections, sharp focus."
            ),
        },
    ]

    results = []
    for idx, c in enumerate(cases, 1):
        cat_dir = OUT_ROOT / c["category"]
        cat_dir.mkdir(parents=True, exist_ok=True)
        out_png = cat_dir / f"{c['id']}.png"
        if out_png.exists():
            print(f"[SKIP] ({idx}/{len(cases)}) {out_png.name} already exists")
            results.append({"id": c["id"], "category": c["category"], "status": "skipped", "path": str(out_png)})
            continue

        wf = build_controlnet_workflow(
            prompt=c["prompt"],
            seed=c["seed"],
            patch_model=c["patch"],
            control_image_name=c["ctrl"],
            prefix=f"cn_{c['id']}",
            strength=c["strength"],
            use_canny=c["use_canny"],
            tile_source_name=c.get("tile_src"),
            denoise=c.get("denoise", 1.0),
        )
        print(f"[RUN] ({idx}/{len(cases)}) {c['category']}/{c['id']} (strength={c['strength']}, denoise={c.get('denoise', 1.0)})")
        t0 = time.time()
        pid = produce.submit_workflow(wf)
        res = produce.wait_for_completion(pid, timeout=600)
        imgs = produce.retrieve_output_images(res)
        elapsed = round(time.time() - t0, 1)
        if imgs:
            out_png.write_bytes(imgs[0].read_bytes())
            print(f"  -> OK ({elapsed}s): {out_png.name}")
            results.append({"id": c["id"], "category": c["category"], "status": "ok", "elapsed_s": elapsed, "path": str(out_png)})
        else:
            print(f"  -> FAIL ({elapsed}s)")
            results.append({"id": c["id"], "category": c["category"], "status": "fail", "elapsed_s": elapsed})

    (OUT_ROOT / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    print("[DONE] All ControlNet tests finished.")
    return int(any(result["status"] == "fail" for result in results))


if __name__ == "__main__":
    raise SystemExit(main())
