#!/usr/bin/env python3
"""
src/produce.py
Local Drama Studio · Unified Production Pipeline Entry CLI

Capabilities:
1. Image Production (Automatic Pipeline Routing):
   - portrait | cinematic | editorial: Single-engine Z-Image Turbo (zero-LoRA candid realism)
   - industrial | aero | typography | poster: Dual-engine parallel run (Z-Image vs FLUX.3) + SBS comparison board
2. Video Production (Standardized Wan 14B Pipeline):
   - Wan 2.1 I2V 14B 480p (6-step LightX2V LoRA + 64GB DDR5 Block Swap)
   - Widescreen Guard: Auto-injects medium close-up & shallow DoF on 16:9 to avoid latent token dilution
   - Post-process: 2x Lanczos super-res to 2K + FFmpeg minterpolate 32fps optical flow interpolation
   - Commercial Audio Mux: Pure CPU Stable Audio Open 1.0 (BGM + Foley SFX) -> Master Audiovisual MP4
3. Physical Path Decoupling:
   - Output paths dynamically routed to output root (studio_data/ or configured via config/local-paths.yaml)

Usage:
  python src/produce.py image --project <id> --type portrait --prompt "..."
  python src/produce.py image --project <id> --type industrial --prompt "..."
  python src/produce.py video --project <id> --image <path> --aspect 9:16|16:9
  python src/produce.py status
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from uuid import uuid4
import urllib.error
import urllib.request
from pathlib import Path
from typing import Optional
from PIL import Image, ImageDraw, ImageFont

from drama_studio.application.operations.cli_task import (
    cancel_task_by_id,
    get_task_status,
    list_recent_tasks,
    read_task_log,
    record_task_completion,
    track_comfy_submission,
    submit_async_cli,
)

from drama_studio.application.operations.gpu_guard import gpu_exclusive_lock
from drama_studio.paths import comfy_directories, dated_output, output_location, output_root, repo_root

REPO_ROOT = repo_root()

_LAZY_PATH_LOADERS = {
    "OUTPUT_ROOT": output_root,
    "PROJECTS_DIR": lambda: output_location("projects"),
    "BUILD_DIR": lambda: output_location("build"),
    "DELIVER_DIR": lambda: output_location("deliver"),
    "COMFY_DIRS": comfy_directories,
    "COMFY_INPUT": lambda: comfy_directories()["input"],
    "COMFY_OUTPUT": lambda: comfy_directories()["output"],
}


def __getattr__(name: str):
    if name in _LAZY_PATH_LOADERS:
        return _LAZY_PATH_LOADERS[name]()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def _lazy_path(name: str) -> Path:
    override = globals().get(name)
    if override is not None:
        return override
    return _LAZY_PATH_LOADERS[name]()


def load_comfy_url() -> str:
    config = REPO_ROOT / "config" / "local-paths.yaml"
    if config.is_file():
        import yaml

        with config.open(encoding="utf-8") as handle:
            data = yaml.safe_load(handle) or {}
        return data.get("endpoints", {}).get("comfyui", "http://127.0.0.1:8188")
    return "http://127.0.0.1:8188"


COMFY_URL = load_comfy_url()

OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

WAN_PRESETS = {
    "quality": {"steps": 8, "lora_strength": 0.70, "fps_raw": 20, "label": "wan_D (8-step / LoRA 0.70 / 20->32fps)"},
    "fast": {"steps": 6, "lora_strength": 1.00, "fps_raw": 16, "label": "fast (6-step / LoRA 1.00 / 16->32fps)"},
}


def _run_ffmpeg(cmd: list[str], label: str) -> None:
    """Run an FFmpeg command and surface trailing stderr lines on failure."""
    try:
        proc = subprocess.run(cmd, check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as exc:
        tail = "\n".join((exc.stderr or "").splitlines()[-12:]).strip()
        raise RuntimeError(f"FFmpeg {label} failed (exit {exc.returncode})" + (f":\n{tail}" if tail else "")) from exc
    if proc is not None and getattr(proc, "returncode", 0) not in (0, None):
        tail = "\n".join((getattr(proc, "stderr", "") or "").splitlines()[-12:]).strip()
        raise RuntimeError(f"FFmpeg {label} failed (exit {proc.returncode})" + (f":\n{tail}" if tail else ""))


def check_comfy_live() -> bool:
    """Check whether ComfyUI server is currently reachable."""
    try:
        req = urllib.request.Request(f"{COMFY_URL}/system_stats")
        with OPENER.open(req, timeout=3) as resp:
            return resp.status == 200
    except Exception:
        return False


def submit_workflow(workflow_dict: dict, *, prompt_id: str | None = None) -> str:
    """Submit prompt workflow to ComfyUI /prompt endpoint."""
    request_body = {"prompt": workflow_dict}
    if prompt_id is not None:
        request_body["prompt_id"] = prompt_id
    payload = json.dumps(request_body).encode("utf-8")
    req = urllib.request.Request(
        f"{COMFY_URL}/prompt",
        data=payload,
        headers={"Content-Type": "application/json"}
    )
    try:
        with OPENER.open(req, timeout=30) as resp:
            res = json.loads(resp.read().decode("utf-8"))
            return res["prompt_id"]
    except urllib.error.HTTPError as exc:
        # ComfyUI names the failing node and reason only in the 400 body.
        detail = exc.read().decode("utf-8", "replace")
        raise RuntimeError(f"ComfyUI rejected workflow: {detail}") from exc


def _submit_production_workflow(workflow: dict, task_id: str | None) -> str:
    if task_id is None:
        return submit_workflow(workflow)
    with track_comfy_submission(task_id, COMFY_URL) as prompt_id:
        return submit_workflow(workflow, prompt_id=prompt_id)


def wait_for_completion(prompt_id: str, timeout: int = 1800, poll_interval: float = 3.0) -> dict:
    """Poll ComfyUI /history endpoint until prompt_id is done."""
    print(f"[*] Awaiting ComfyUI prompt ID: {prompt_id}...")
    t0 = time.time()
    last_print = t0
    while time.time() - t0 < timeout:
        try:
            req = urllib.request.Request(f"{COMFY_URL}/history/{prompt_id}")
            with OPENER.open(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                if prompt_id in data:
                    res = data[prompt_id]
                    status_info = res.get("status", {})
                    if status_info.get("status_str") == "error":
                        err_msg = ""
                        for m in status_info.get("messages", []):
                            if m[0] == "execution_error":
                                err_msg = m[1].get("exception_message", str(m[1]))
                        raise RuntimeError(f"ComfyUI Execution Error: {err_msg}")
                    elapsed = time.time() - t0
                    print(f"[+] Task {prompt_id} completed successfully in {elapsed:.1f}s")
                    return res
        except urllib.error.URLError:
            pass

        now = time.time()
        if now - last_print >= 15:
            print(f"    ... inference in progress ({int(now - t0)}s elapsed) ...", flush=True)
            last_print = now
        time.sleep(poll_interval)
    raise TimeoutError(f"Prompt {prompt_id} exceeded timeout of {timeout}s")


def retrieve_output_images(history_data: dict) -> list[Path]:
    """Retrieve output images from history data."""
    images = []
    outputs = history_data.get("outputs", {})
    comfy_output = _lazy_path("COMFY_OUTPUT")
    for node_id, node_out in outputs.items():
        if "images" in node_out:
            for item in node_out["images"]:
                fname = item["filename"]
                subfolder = item.get("subfolder", "")
                fpath = comfy_output / subfolder / fname
                if fpath.exists():
                    images.append(fpath)
    return sorted(images)


# ==============================================================================
# 1. Image Production Module
# ==============================================================================
def _json_escape(value: str) -> str:
    """Escape a substitution value for a JSON string literal in a workflow template.

    Prompts legitimately contain double quotes (the atlas convention puts on-screen
    text in quotes), plus backslashes and newlines. Substituting them raw produces
    invalid JSON. Numeric and enum placeholders pass through unchanged.
    """
    return json.dumps(value, ensure_ascii=False)[1:-1]


def produce_z_image_turbo(prompt: str, width: int, height: int, seed: int, prefix: str,
                          timeout: int = 1800, *, task_id: str | None = None,
                          workflow_path: Path | None = None) -> Path:
    """Generate image via Z-Image Turbo 6B distilled native workflow."""
    wf_template = REPO_ROOT / "workflows" / "z_image_turbo_api.json"
    if not wf_template.exists():
        raise FileNotFoundError(f"Workflow {wf_template} not found")

    raw_str = wf_template.read_text(encoding="utf-8")
    subs = {
        "{{positive_prompt}}": prompt,
        "{{width}}": str(width),
        "{{height}}": str(height),
        "{{seed}}": str(seed),
        "{{steps}}": "8",
        "{{cfg}}": "1.0",
        "{{sampler_name}}": "euler",
        "{{scheduler}}": "simple",
        "{{filename_prefix}}": prefix,
    }
    for k, v in subs.items():
        raw_str = raw_str.replace(k, _json_escape(v))

    wf = json.loads(raw_str)
    if workflow_path is not None:
        workflow_path.write_text(json.dumps(wf, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    pid = _submit_production_workflow(wf, task_id)
    hist = wait_for_completion(pid, timeout=timeout)
    imgs = retrieve_output_images(hist)
    if not imgs:
        raise RuntimeError("No output images returned from Z-Image Turbo")
    return imgs[-1]


def produce_flux3_klein(
    prompt: str, width: int, height: int, seed: int, prefix: str,
    *, task_id: str | None = None, workflow_path: Path | None = None,
) -> Path:
    """Generate image via FLUX.3 Klein distilled workflow."""
    wf_template = REPO_ROOT / "workflows" / "flux3_klein_api.json"
    if not wf_template.exists():
        wf_template = REPO_ROOT / "workflows" / "flux3_lora_t2i_api.json"
    raw_str = wf_template.read_text(encoding="utf-8")
    subs = {
        "{{positive_prompt}}": prompt,
        "{{negative_prompt}}": "",
        "{{width}}": str(width),
        "{{height}}": str(height),
        "{{seed}}": str(seed),
        "{{steps}}": "16",
        "{{cfg}}": "1.0",
        "{{sampler_name}}": "euler",
        "{{scheduler}}": "simple",
        "{{filename_prefix}}": prefix,
    }
    for k, v in subs.items():
        raw_str = raw_str.replace(k, _json_escape(v))

    wf = json.loads(raw_str)
    if workflow_path is not None:
        workflow_path.write_text(json.dumps(wf, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    pid = _submit_production_workflow(wf, task_id)
    hist = wait_for_completion(pid)
    imgs = retrieve_output_images(hist)
    if not imgs:
        raise RuntimeError("No output images returned from FLUX.3 Klein")
    return imgs[-1]


def produce_flux3_style_transfer(
    prompt: str, width: int, height: int, seed: int, prefix: str, input_image: str,
    *, task_id: str | None = None, workflow_path: Path | None = None,
) -> Path:
    """Photo -> hand-media repaint via FLUX.3 Klein, single reference latent (probe arm A).

    euler/simple is mandatory: ADR-033 bans every *_sde sampler on this machine, and the P0
    probe showed er_sde buys nothing here. One reference only -- a second style-anchor
    reference leaks the anchor's content into the scene.
    """
    wf_template = REPO_ROOT / "workflows" / "flux3_style_transfer_api.json"
    raw_str = wf_template.read_text(encoding="utf-8")
    subs = {
        "{{positive_prompt}}": prompt,
        "{{input_image}}": input_image,
        "{{width}}": str(width),
        "{{height}}": str(height),
        "{{seed}}": str(seed),
        "{{steps}}": "16",
        "{{cfg}}": "1.0",
        "{{filename_prefix}}": prefix,
    }
    for k, v in subs.items():
        raw_str = raw_str.replace(k, _json_escape(v))
    wf = json.loads(raw_str)
    # The template quotes numeric placeholders; send real numbers, as the probe did.
    wf["12"]["inputs"]["width"] = int(width)
    wf["12"]["inputs"]["height"] = int(height)
    wf["8"]["inputs"].update(seed=int(seed), steps=16, cfg=1.0, denoise=1.0)

    if workflow_path is not None:
        workflow_path.write_text(json.dumps(wf, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    pid = _submit_production_workflow(wf, task_id)
    hist = wait_for_completion(pid)
    imgs = retrieve_output_images(hist)
    if not imgs:
        raise RuntimeError("No output images returned from FLUX.3 style transfer")
    return imgs[-1]


def _run_journal_split(args, task_id, seed: int, style_tag: str,
                       build_proj: Path, deliver_proj: Path, prompt: str,
                       prompts_dir: Path, workflows_dir: Path) -> Path:
    """Three deliverables per case: original photo, repainted image, composed split card."""
    from drama_studio.domain.style.journal_split import (
        production_geometry, crop_source, compose_card, save_triplet, platform_note,
    )

    if args.image:
        src_path = Path(args.image)
    else:
        src_path = produce_z_image_turbo(
            f"Candid photograph, {args.shot} shot. {args.prompt}",
            1344, 896, seed, f"{args.project}_journal_source_{seed}", task_id=task_id,
            workflow_path=workflows_dir / f"{args.project}_journal_source_{seed}_workflow.json")
    if not src_path.is_file():
        raise FileNotFoundError(f"source photo not found: {src_path}")
    src = Image.open(src_path).convert("RGB")
    geo = production_geometry(src.size, args.aspect, args.megapixels, args.crop_top, args.crop_left,
                   args.layout, args.target)
    gw, gh = geo["gen_size"]
    print(f"[Geometry] aspect={geo['aspect']} gen={gw}x{gh} kept={geo['source_area_kept']:.0%}")
    print(f"[Layout]   {platform_note(geo)}")
    print(f"[Platform] feed screen area {geo['feed_area']:.0%} of a 3:4 vertical card")

    photo = crop_source(src, geo)
    comfy_input = _lazy_path("COMFY_INPUT")
    comfy_input.mkdir(parents=True, exist_ok=True)
    staged_name = f"jsplit_{args.project}_{seed}_{uuid4().hex}.png"
    staged_path = comfy_input / staged_name
    photo.save(staged_path)

    # The frame is part of the identity: two layouts of the same photo/style/seed are two
    # different deliverables and must never overwrite each other.
    def _tag(value: str) -> str:
        return str(value).replace(":", "x").replace(".", "p")

    stem = (f"{args.project}_journal_split{style_tag}"
            f"_{_tag(args.aspect)}_{args.layout}_{_tag(args.target)}_{seed}")
    prefix = f"{stem}_styled"
    try:
        img_path = produce_flux3_style_transfer(
            prompt, gw, gh, seed, prefix, staged_name, task_id=task_id,
            workflow_path=workflows_dir / f"{stem}_workflow.json")
    finally:
        staged_path.unlink(missing_ok=True)
    (prompts_dir / f"{stem}_prompt.txt").write_text(prompt + "\n", encoding="utf-8")
    styled = Image.open(img_path).convert("RGB")
    card = compose_card(photo, styled, geo, title_pos="paper",
                        title=getattr(args, "title", None),
                        watermark=getattr(args, "watermark", None))

    built = save_triplet(photo, styled, card, build_proj, stem)
    delivered = {}
    for kind, src_file in built.items():
        dest = deliver_proj / src_file.name
        delivered[kind] = _publish_image(dest, lambda path, f=src_file: shutil.copyfile(f, path))

    provenance = {
        "project": args.project, "style": args.style, "seed": seed,
        "source": str(src_path), "geometry": geo, "prompt": prompt,
        "workflow": "workflows/flux3_style_transfer_api.json",
        "steps": 16, "cfg": 1.0, "sampler": "euler", "scheduler": "simple",
        "references": 1, "deliverables": {k: str(v) for k, v in delivered.items()},
    }
    prov_path = build_proj / f"{stem}_provenance.json"
    prov_path.write_text(json.dumps(provenance, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n[+] Journal split triplet completed!")
    for kind, path in delivered.items():
        print(f"    {kind:9s} {path}")
    print(f"    provenance {prov_path}")
    return delivered["split"]


def create_sbs_comparison_board(left_img_path: Path, right_img_path: Path, out_path: Path,
                                title_left: str = "Engine A: Z-Image Turbo",
                                title_right: str = "Engine B: FLUX.3 Klein",
                                prompt_text: str = ""):
    """Create a standardized side-by-side comparison board."""
    im_a = Image.open(left_img_path)
    im_b = Image.open(right_img_path)

    w, h = im_a.size
    banner_h = 100
    footer_h = 60
    total_w = w * 2 + 30
    total_h = h + banner_h + footer_h

    canvas = Image.new("RGB", (total_w, total_h), (20, 22, 26))
    draw = ImageDraw.Draw(canvas)

    # Header banner
    draw.rectangle([(0, 0), (total_w, banner_h)], fill=(28, 32, 38))
    draw.text((30, 20), "Local Drama Studio · Dual Engine Architectural AB Comparison Board", fill=(240, 240, 240))
    draw.text((30, 55), f"Task Type Evaluation | Left: {title_left} | Right: {title_right}", fill=(180, 190, 205))

    # Paste images
    canvas.paste(im_a, (10, banner_h + 10))
    canvas.paste(im_b, (w + 20, banner_h + 10))

    # Footer
    draw.rectangle([(0, total_h - footer_h), (total_w, total_h)], fill=(16, 18, 22))
    snippet = prompt_text[:120] + "..." if len(prompt_text) > 120 else prompt_text
    draw.text((20, total_h - 40), f"Prompt: {snippet}", fill=(150, 160, 175))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, quality=95)
    print(f"[SBS] Comparison board saved -> {out_path.name}")


def handle_image_production(args):
    """Execute image production routing."""
    task_id = getattr(args, "task_id", None)
    if getattr(args, "is_async", False):
        meta = submit_async_cli(sys.argv[1:], task_type="image", project_id=args.project)
        print("=" * 70)
        print(" Local Drama Studio · Task Submitted Asynchronously (Phase B)")
        print("=" * 70)
        print(f"  Task ID:    {meta['task_id']}")
        print(f"  Type:       {meta['task_type']}")
        print(f"  Project:    {meta['project_id']}")
        print(f"  PID:        {meta['pid']}")
        print(f"  Status:     {meta['status']}")
        print(f"  Log File:   {meta['log_path']}")
        print("-" * 70)
        print(f"  Check Status: python src/produce.py task status {meta['task_id']}")
        print(f"  Tail Logs:    python src/produce.py task log {meta['task_id']}")
        print("=" * 70)
        return

    try:
        delivery = _run_image_production(args, task_id)
        if task_id:
            record_task_completion(task_id, success=True, validated=delivery is None)
    except Exception as e:
        if task_id:
            record_task_completion(task_id, success=False, error=str(e), return_code=1)
        raise


def _verify_image_delivery(path: Path) -> None:
    if not path.is_file() or path.stat().st_size <= 10 * 1024:
        raise RuntimeError(f"Image delivery is missing or at most 10 KiB: {path}")
    with Image.open(path) as img:
        img.verify()


def _publish_image(path: Path, write_image) -> Path:
    # Stage beside the destination so a failed verification preserves the last delivery.
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(f".{path.stem}.{uuid4().hex}{path.suffix}")
    try:
        write_image(staged)
        _verify_image_delivery(staged)
        staged.replace(path)
    finally:
        staged.unlink(missing_ok=True)
    return path


def _draft_label(project_id: str, draft_run: str | None) -> str:
    if draft_run:
        series, run = draft_run.split("/", 1)
        return run if re.match(r"^\d{8}-", run) else f"{series}-{run}"
    return project_id


def _initialize_experiment(directory: Path) -> None:
    try:
        with (directory / "README.md").open("x", encoding="utf-8") as handle:
            handle.write(
                f"# {directory.name}\n\n"
                "Review outputs, prompt files, and workflows are stored in this directory.\n\n"
                "## Goal and comparison\n\n## Results\n\n## Next run\n"
            )
    except FileExistsError:
        pass


def _run_image_production(args, task_id: Optional[str] = None) -> Path | None:
    project_id = args.project
    task_type = args.type.lower()
    prompt = args.prompt
    width = args.width
    height = args.height
    seed = args.seed if args.seed is not None else int(time.time()) % 1000000

    style_tag = ""
    if task_type == "journal_split":
        if not getattr(args, "style", None):
            raise ValueError("journal_split requires --style <atlas style id>")
        if not getattr(args, "image", None) and (args.target != "3:4" or not args.prompt):
            raise ValueError("Provide --image, or use --target 3:4 with a source photo --prompt")
        from drama_studio.domain.style.journal_split import production_prompt
        from drama_studio.domain.style.z_image_atlas import ZImageStyleAtlas
        _style = ZImageStyleAtlas().get_style(args.style)
        # Medium-only wording: subject, scene and composition come from the reference photo.
        prompt = production_prompt(_style.id)
        style_tag = f"_{_style.code}_{_style.id}"
        print(f"[Atlas] Transfer style: [{_style.code}] {_style.name} ({_style.name_en})")
        print(f"[Atlas] Medium-only prompt: {prompt}")
    elif getattr(args, "style", None):
        from drama_studio.domain.style.z_image_atlas import ZImageStyleAtlas, ZImagePromptCompiler
        atlas = ZImageStyleAtlas()
        style = atlas.get_style(args.style)
        compiler = ZImagePromptCompiler()
        sub = getattr(args, "subject", None) or prompt or None
        prompt = compiler.compile(style=style, subject=sub)
        style_tag = f"_{style.code}_{style.id}"
        print(f"[Atlas] Activated Style: [{style.code}] {style.name} ({style.name_en})")
        print(f"[Atlas] 7-Dimension Prompt: {prompt}")

    if not prompt:
        raise ValueError("Either --prompt or --style must be provided")

    proj_dir = _lazy_path("PROJECTS_DIR") / project_id
    draft = getattr(args, "draft", False)
    draft_run = getattr(args, "draft_run", None)
    build_dir = _lazy_path("BUILD_DIR")
    build_proj = build_dir / project_id
    if draft_run:
        build_proj = build_dir / "runs" / draft_run / project_id
    review_root = (
        dated_output("experiments", _draft_label(project_id, draft_run)) if draft
        else dated_output("deliver", project_id, "images")
    )
    deliver_proj = review_root / "images" if draft else review_root
    prompts_dir = review_root / "prompts" if draft else review_root
    workflows_dir = review_root / "workflows" if draft else review_root
    if getattr(args, "dry_run", False):
        print("[Mode] DRY-RUN / OFFLINE VERIFICATION")
        print(f"       Prompt verified: {prompt[:90]}...")
        if task_type == "journal_split":
            from drama_studio.domain.style.journal_split import production_geometry, platform_note
            _source_size = (1344, 896)
            if args.image:
                with Image.open(args.image) as source:
                    _source_size = source.size
            _geo = production_geometry(_source_size, args.aspect, args.megapixels, args.crop_top,
                            args.crop_left, args.layout, args.target)
            _gw, _gh = _geo["gen_size"]
            print(f"       Source:          {_source_size[0]}x{_source_size[1]} | kept {_geo['source_area_kept']:.0%}")
            print(f"       Resolution:      {_gw}x{_gh} (from --aspect/--megapixels) | Seed: {seed}")
            print(f"       Layout:          {platform_note(_geo)}")
            print(f"       Feed area:       {_geo['feed_area']:.0%} of a 3:4 vertical card")
        else:
            print(f"       Resolution:      {width}x{height} | Seed: {seed}")
        print(f"       Project Output:  {deliver_proj}")
        return None

    if not check_comfy_live():
        raise RuntimeError(f"ComfyUI is offline at {COMFY_URL}")

    work_dirs = (build_proj, deliver_proj, prompts_dir, workflows_dir) if draft else (proj_dir, build_proj, deliver_proj)
    for directory in work_dirs:
        directory.mkdir(parents=True, exist_ok=True)
    if draft:
        _initialize_experiment(review_root)

    print("=" * 70)
    print(f" Production Image Task · Project: {project_id} | Type: {task_type.upper()}")
    print("=" * 70)

    with gpu_exclusive_lock(f"produce:image:{project_id}"):
        # 0. Journal split -> FLUX.3 Klein single-reference repaint + composed card
        if task_type == "journal_split":
            print("[Route] Journal split: FLUX.3 Klein reference-latent repaint (single reference)")
            return _run_journal_split(
                args, task_id, seed, style_tag, build_proj, deliver_proj, prompt, prompts_dir, workflows_dir,
            )

        # 1. Portrait / Cinematic / Editorial -> Single Engine Z-Image Turbo
        if task_type in ("portrait", "cinematic", "editorial"):
            print(f"[Route] Single-Engine Selected: Z-Image Turbo (6B DiT Native Realism)")
            prefix = f"{project_id}_{task_type}{style_tag}_z_image"
            comfy_prefix = f"runs/{draft_run}/{prefix}" if draft_run else prefix
            review_stem = f"{prefix}_{seed}" if draft else f"{prefix}_deliver"
            workflow_path = workflows_dir / f"{review_stem}_workflow.json"
            img_path = produce_z_image_turbo(
                prompt, width, height, seed, comfy_prefix, task_id=task_id,
                workflow_path=workflow_path,
            )

            # Deliverable
            dest_deliver = deliver_proj / f"{review_stem}.png"
            prompt_path = prompts_dir / f"{review_stem}_prompt.txt"
            prompt_path.write_text(prompt + "\n", encoding="utf-8")
            _publish_image(dest_deliver, lambda path: shutil.copyfile(img_path, path))
            print(f"\n[+] Production Completed!")
            print(f"    Deliver Artifact: {dest_deliver}")
            return dest_deliver

        # 2. Industrial / Aero / Typography / Poster -> Dual Engine AB Compare
        elif task_type in ("industrial", "aero", "typography", "poster"):
            print(f"[Route] Dual-Engine Compare Selected: Z-Image Turbo vs FLUX.3 Klein")
            compare_build = build_proj / "compare"
            compare_build.mkdir(parents=True, exist_ok=True)

            prefix_z = f"{project_id}_{task_type}_zimage"
            prefix_f = f"{project_id}_{task_type}_flux3"
            seed_suffix = f"_{seed}"

            print("\n[*] Engine 1/2: Generating Z-Image Turbo native...")
            img_z = produce_z_image_turbo(
                prompt, width, height, seed, f"{prefix_z}{seed_suffix}", task_id=task_id,
                workflow_path=workflows_dir / f"{prefix_z}{seed_suffix}_workflow.json",
            )
            saved_z = compare_build / f"{prefix_z}{seed_suffix}.png"
            shutil.copy(img_z, saved_z)

            print("\n[*] Engine 2/2: Generating FLUX.3 Klein (distilled)...")
            # Ensure semantic expansion for FLUX.3 to avoid short prompt drop
            flux_prompt = prompt
            if len(prompt.split()) < 15:
                flux_prompt += ", professional studio lighting, highly detailed, sharp focus"
            img_f = produce_flux3_klein(
                flux_prompt, width, height, seed, f"{prefix_f}{seed_suffix}", task_id=task_id,
                workflow_path=workflows_dir / f"{prefix_f}{seed_suffix}_workflow.json",
            )
            saved_f = compare_build / f"{prefix_f}{seed_suffix}.png"
            shutil.copy(img_f, saved_f)

            sbs_path = deliver_proj / f"{project_id}_{task_type}{seed_suffix}_sbs_comparison.png"
            (prompts_dir / f"{sbs_path.stem}_prompt.txt").write_text(
                f"Z-Image Turbo\n{prompt}\n\nFLUX.3 Klein\n{flux_prompt}\n", encoding="utf-8",
            )
            _publish_image(sbs_path, lambda path: create_sbs_comparison_board(
                saved_z, saved_f, path,
                title_left="Z-Image Turbo (Native 6B DiT)",
                title_right="FLUX.3 Klein (16-step Distilled)",
                prompt_text=prompt
            ))
            print(f"\n[+] Dual Engine AB Comparison Completed!")
            print(f"    Engine A:    {saved_z}")
            print(f"    Engine B:    {saved_f}")
            print(f"    Deliver SBS: {sbs_path}")
            return sbs_path

        else:
            print(f"[Route] Default fallback to Z-Image Turbo for {task_type}")
            prefix = f"{project_id}_{task_type}"
            stem = f"{prefix}_{seed}" if draft else f"{prefix}_deliver"
            img_path = produce_z_image_turbo(
                prompt, width, height, seed, prefix, task_id=task_id,
                workflow_path=workflows_dir / f"{stem}_workflow.json",
            )
            dest_deliver = deliver_proj / f"{stem}.png"
            (prompts_dir / f"{stem}_prompt.txt").write_text(prompt + "\n", encoding="utf-8")
            _publish_image(dest_deliver, lambda path: shutil.copyfile(img_path, path))
            print(f"[+] Delivered: {dest_deliver}")
            return dest_deliver


# ==============================================================================
# 2. Video Production Module (Wan 14B + Widescreen Guard + Audio Mux)
# ==============================================================================
def handle_video_production(args):
    """Execute video production with Wan 14B and widescreen protection."""
    task_id = getattr(args, "task_id", None)
    if getattr(args, "is_async", False):
        meta = submit_async_cli(sys.argv[1:], task_type="video", project_id=args.project)
        print("=" * 70)
        print(" Local Drama Studio · Video Task Submitted Asynchronously (Phase B)")
        print("=" * 70)
        print(f"  Task ID:    {meta['task_id']}")
        print(f"  Type:       {meta['task_type']}")
        print(f"  Project:    {meta['project_id']}")
        print(f"  PID:        {meta['pid']}")
        print(f"  Status:     {meta['status']}")
        print(f"  Log File:   {meta['log_path']}")
        print("-" * 70)
        print(f"  Check Status: python src/produce.py task status {meta['task_id']}")
        print(f"  Tail Logs:    python src/produce.py task log {meta['task_id']}")
        print("=" * 70)
        return

    try:
        if not check_comfy_live():
            raise RuntimeError(f"ComfyUI is offline at {COMFY_URL}")
        with gpu_exclusive_lock(f"produce:video:{args.project}"):
            _run_video_production(args, task_id)
        if task_id:
            record_task_completion(task_id, success=True)
    except Exception as e:
        if task_id:
            record_task_completion(task_id, success=False, error=str(e), return_code=1)
        raise


def _wan_frame_count(value: str) -> int:
    frames = int(value)
    if frames < 5 or (frames - 1) % 4:
        raise ValueError("Wan frame count must be 4n+1 and at least 5")
    return frames


def _apply_wan_conditioning(workflow, vision_model: str, end_image: str | None):
    conditioning = workflow["9"]
    inputs = conditioning["inputs"]
    if end_image:
        workflow["13"] = {"class_type": "LoadImage", "inputs": {"image": end_image}}
        conditioning["class_type"] = "WanFirstLastFrameToVideo"
        inputs["end_image"] = ["13", 0]
    if vision_model:
        workflow["14"] = {"class_type": "CLIPVisionLoader", "inputs": {"clip_name": vision_model}}
        workflow["15"] = {
            "class_type": "CLIPVisionEncode",
            "inputs": {"clip_vision": ["14", 0], "image": inputs["start_image"], "crop": "center"},
        }
        inputs["clip_vision_start_image" if end_image else "clip_vision_output"] = ["15", 0]
        if end_image:
            workflow["16"] = {
                "class_type": "CLIPVisionEncode",
                "inputs": {"clip_vision": ["14", 0], "image": inputs["end_image"], "crop": "center"},
            }
            inputs["clip_vision_end_image"] = ["16", 0]


def _run_video_production(args, task_id: Optional[str] = None):
    project_id = args.project
    anchor_image_path = Path(args.image)
    end_image_path = Path(args.end_image) if getattr(args, "end_image", None) else None
    frame_count = getattr(args, "frames", 49)
    seed = getattr(args, "seed", None)
    if seed is None:
        seed = int(time.time()) % 1000000
    aspect = args.aspect.strip()
    prompt = args.prompt or "cinematic movie scene, subtle natural motion, photorealistic film grain, 35mm photography"

    if not anchor_image_path.exists():
        raise FileNotFoundError(f"Anchor image not found: {anchor_image_path}")
    if end_image_path is not None and not end_image_path.is_file():
        raise FileNotFoundError(f"End image not found: {end_image_path}")

    # ComfyUI queues resolve LoadImage paths at execution time.
    job_id = uuid4().hex
    build_proj = _lazy_path("BUILD_DIR") / project_id / job_id
    draft_run = getattr(args, "draft_run", None)
    draft = getattr(args, "draft", False)
    preset_name = getattr(args, "preset", None) or ("fast" if draft else "quality")
    if preset_name not in WAN_PRESETS:
        raise ValueError(f"Unknown Wan video preset: {preset_name!r} (expected one of {sorted(WAN_PRESETS)})")
    wan_preset = WAN_PRESETS[preset_name]
    review_root = (
        dated_output("experiments", _draft_label(project_id, draft_run))
        if draft else dated_output("deliver", project_id, "videos")
    )
    deliver_proj = review_root / "videos" if draft else review_root
    prompts_dir = review_root / "prompts" if draft else review_root
    workflows_dir = review_root / "workflows" if draft else review_root
    for directory in (build_proj, deliver_proj, prompts_dir, workflows_dir):
        directory.mkdir(parents=True, exist_ok=True)
    if draft:
        _initialize_experiment(review_root)

    print("=" * 70)
    print(f" Production Video Task · Project: {project_id} | Aspect: {aspect}")
    print("=" * 70)

    # Widescreen Guard & Dimensioning
    if aspect == "16:9":
        raw_w, raw_h = 832, 480
        post_w, post_h = 1664, 960
        print("[Widescreen Guard] Applying 16:9 widescreen token protection:")
        print("  - Target native resolution: 832x480 (Upscaled to 1664x960 2K)")
        # Enforce medium close-up and shallow DoF to avoid token dilution
        guard_modifiers = "medium close-up, waist-up composition, cinematic shallow depth of field, creamy bokeh, softly blurred background"
        if "close-up" not in prompt.lower() and "bokeh" not in prompt.lower():
            prompt = f"{prompt}, {guard_modifiers}"
            print(f"  - Auto-injected prompt modifiers: {guard_modifiers}")
    else:  # 9:16 vertical
        raw_w, raw_h = 480, 832
        post_w, post_h = 960, 1664
        print("[Aspect] 9:16 vertical portrait mode selected: 480x832 (Upscaled to 960x1664 2K)")

    # Prepare anchor keyframe inside ComfyUI input
    comfy_input = _lazy_path("COMFY_INPUT")
    input_dir = comfy_input / "wan" / job_id
    input_dir.mkdir(parents=True, exist_ok=True)
    comfy_anchor = input_dir / "anchor.png"
    with Image.open(anchor_image_path) as im:
        im.resize((raw_w, raw_h), Image.Resampling.LANCZOS).save(comfy_anchor)
    print(f"[Anchor] Keyframe prepared -> {comfy_anchor.name} ({raw_w}x{raw_h})")
    print(f"[Preset] {preset_name}: {wan_preset['label']}")
    comfy_end = None
    if end_image_path is not None:
        comfy_end = input_dir / "end.png"
        with Image.open(end_image_path) as im:
            im.resize((raw_w, raw_h), Image.Resampling.LANCZOS).save(comfy_end)

    # Workflow submission
    wf_template = REPO_ROOT / "workflows" / "wan22_14b_i2v_api.json"
    if not wf_template.exists():
        raise FileNotFoundError(f"Workflow template {wf_template} not found")

    raw_str = wf_template.read_text(encoding="utf-8")
    subs = {
        "{{positive_prompt}}": prompt,
        "{{negative_prompt}}": "blur, distort, low quality, erratic jerking",
        "{{input_image}}": comfy_anchor.relative_to(comfy_input).as_posix(),
        "{{width}}": str(raw_w),
        "{{height}}": str(raw_h),
        "{{frames}}": str(frame_count),
        "{{seed}}": str(seed),
        "{{steps}}": str(wan_preset["steps"]),
        "{{lora_strength}}": str(wan_preset["lora_strength"]),
        "{{cfg}}": "1.0",
        "{{shift}}": "5.0",
        "{{filename_prefix}}": f"wan/{job_id}/{project_id}_wan14b",
    }
    for k, v in subs.items():
        raw_str = raw_str.replace(k, _json_escape(v))

    wf = json.loads(raw_str)
    # Coerce numeric lora_strength when templated inside JSON quotes
    if "2" in wf and isinstance(wf["2"].get("inputs", {}).get("strength_model"), str):
        wf["2"]["inputs"]["strength_model"] = float(wf["2"]["inputs"]["strength_model"])
    end_input = comfy_end.relative_to(comfy_input).as_posix() if comfy_end else None
    _apply_wan_conditioning(wf, getattr(args, "clip_vision", ""), end_input)
    metadata_stem = f"{project_id}_{job_id[:8]}"
    (workflows_dir / f"{metadata_stem}_workflow.json").write_text(
        json.dumps(wf, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    (prompts_dir / f"{metadata_stem}_prompt.txt").write_text(prompt + "\n", encoding="utf-8")
    pid = _submit_production_workflow(wf, task_id)
    hist = wait_for_completion(pid, timeout=3600)
    frames = retrieve_output_images(hist)
    if not frames:
        raise RuntimeError("No frames produced by Wan 14B workflow")

    print(f"\n[+] Extracted {len(frames)} frames from ComfyUI.")

    # Assembly & Super-Resolution with FFmpeg
    post_mp4 = deliver_proj / f"{project_id}_{job_id[:8]}_32fps_2k.mp4"

    fps_raw = int(wan_preset["fps_raw"])
    with tempfile.TemporaryDirectory(prefix="wan-", dir=build_proj) as temp:
        temp_seq = Path(temp)
        raw_mp4 = temp_seq / f"{project_id}_raw_{fps_raw}fps.mp4"

        for idx, f in enumerate(frames):
            shutil.copy(f, temp_seq / f"frame_{idx:05d}.png")

        # 1. Raw source fps
        cmd_raw = [
            "ffmpeg", "-y", "-framerate", str(fps_raw),
            "-i", str(temp_seq / "frame_%05d.png"),
            "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p",
            str(raw_mp4)
        ]
        _run_ffmpeg(cmd_raw, f"raw {fps_raw}fps assembly")
        print(f"[FFmpeg] {fps_raw}fps raw video assembled -> {raw_mp4.name}")

        # 2. 2x Lanczos Super-Res + 32fps Optical Flow Interpolation
        vf = (
            f"scale={post_w}:{post_h}:flags=lanczos,tpad=stop_mode=clone:stop=2,"
            "minterpolate=fps=32:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"
        )
        target_frames = int(round(len(frames) * (32.0 / fps_raw)))
        cmd_post = [
            "ffmpeg", "-y", "-i", str(raw_mp4),
            "-vf", vf, "-frames:v", str(target_frames), "-video_track_timescale", "32",
            "-c:v", "libx264", "-crf", "17", "-preset", "slow", "-pix_fmt", "yuv420p",
            str(post_mp4)
        ]
        print(f"[FFmpeg] Processing 2x Lanczos Super-Res + 32fps optical flow interpolation...")
        _run_ffmpeg(cmd_post, "2x Lanczos + 32fps minterpolate")
        print(f"[FFmpeg] Postprocessed 2K 32fps video delivered -> {post_mp4.name}")

    # 3. Audio Muxing (Commercial Permissive Dual Track)
    master_mp4 = deliver_proj / f"{project_id}_{job_id[:8]}_audiovisual_master.mp4"
    bgm_file = args.bgm
    if not bgm_file:
        # Default to benchmarked ambient soundtrack if available
        default_bgm = output_location("experiments", "benchmarks", "audio_benchmark", "case01_drama_tokyo_rain_ambient.wav")
        if default_bgm.exists():
            bgm_file = str(default_bgm)

    if bgm_file and Path(bgm_file).exists():
        print(f"[Audio] Muxing commercial soundtrack: {Path(bgm_file).name}...")
        cmd_mux = [
            "ffmpeg", "-y",
            "-i", str(post_mp4),
            "-i", str(bgm_file),
            "-filter_complex", "[1:a]volume=0.7[aout]",
            "-map", "0:v", "-map", "[aout]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-shortest", "-video_track_timescale", "32",
            str(master_mp4)
        ]
        _run_ffmpeg(cmd_mux, "audio mux")
        print(f"[+] Final Audiovisual Master Video Created: {master_mp4.name}")
    else:
        master_mp4 = post_mp4

    print(f"\n[+] Video Pipeline Delivery Complete!")
    print(f"    Master Video: {master_mp4}")


# ==============================================================================
# 3. Status Reporting Module
# ==============================================================================
def handle_status():
    """Report repository architecture, paths and service status."""
    out_root = _lazy_path("OUTPUT_ROOT")
    projects_dir = _lazy_path("PROJECTS_DIR")
    build_dir = _lazy_path("BUILD_DIR")
    deliver_dir = _lazy_path("DELIVER_DIR")
    print("=" * 70)
    print(" Local Drama Studio · Standard Architecture Status")
    print("=" * 70)
    print(f"  Repository Root:     {REPO_ROOT}")
    print(f"  External Output Root:{out_root}")
    print(f"    - Projects:        {projects_dir} (exists: {projects_dir.exists()})")
    print(f"    - Build:           {build_dir} (exists: {build_dir.exists()})")
    print(f"    - Deliver:         {deliver_dir} (exists: {deliver_dir.exists()})")

    # ComfyUI check
    live = check_comfy_live()
    print(f"  ComfyUI Server:      {COMFY_URL} (Status: {'ONLINE' if live else 'OFFLINE'})")

    # Pipeline check
    pipe_cfg = REPO_ROOT / "config" / "pipelines.yaml"
    print(f"  Pipelines Config:    {pipe_cfg} (exists: {pipe_cfg.exists()})")
    print("=" * 70)


def handle_task(args):
    """Manage background production tasks."""
    action = args.task_action
    if action == "list":
        tasks = list_recent_tasks(limit=args.limit)
        print("\n" + "=" * 85)
        print(f" Local Drama Studio · Asynchronous Tasks (Recent {len(tasks)})")
        print("=" * 85)
        if not tasks:
            print("  No tasks found.")
        else:
            fmt = "{:<32} | {:<7} | {:<12} | {:<10} | {:<19}"
            print(fmt.format("Task ID", "Type", "Project", "Status", "Submitted At"))
            print("-" * 85)
            for t in tasks:
                sub_at = (t.get("submitted_at") or "")[:19].replace("T", " ")
                print(fmt.format(
                    t.get("task_id", "-"),
                    t.get("task_type", "-"),
                    t.get("project_id", "-"),
                    t.get("status", "-"),
                    sub_at
                ))
        print("=" * 85 + "\n")

    elif action == "status":
        meta = get_task_status(args.task_id)
        if not meta:
            print(f"[!] Task '{args.task_id}' not found.")
            sys.exit(1)
        print("\n" + "=" * 70)
        print(f" Task Status: {meta.get('task_id')}")
        print("=" * 70)
        print(f"  Type:         {meta.get('task_type')}")
        print(f"  Project:      {meta.get('project_id')}")
        print(f"  Status:       {meta.get('status')}")
        print(f"  PID:          {meta.get('pid')}")
        print(f"  Submitted At: {meta.get('submitted_at')}")
        print(f"  Finished At:  {meta.get('finished_at')}")
        print(f"  Return Code:  {meta.get('return_code')}")
        if meta.get("error"):
            print(f"  Error:        {meta.get('error')}")
        print(f"  Log File:     {meta.get('log_path')}")
        print("=" * 70 + "\n")

    elif action == "log":
        content = read_task_log(args.task_id, tail_lines=args.tail)
        print(f"\n--- Log for {args.task_id} (Tail {args.tail} lines) ---")
        encoding = sys.stdout.encoding or "utf-8"
        print(content.encode(encoding, errors="backslashreplace").decode(encoding))
        print("--- End of Log ---\n")

    elif action == "cancel":
        success = cancel_task_by_id(args.task_id)
        if success:
            print(f"[+] Task '{args.task_id}' has been cancelled.")
        else:
            print(f"[!] Unable to cancel task '{args.task_id}' (it may have already finished).")


def handle_atlas(extra_args: list[str]) -> None:
    """Delegate to the Z-Image Visual Style Atlas testbench (single CLI entry point)."""
    script = REPO_ROOT / "scripts" / "run_z_image_style_atlas.py"
    if not extra_args or extra_args[0] in ("-h", "--help"):
        extra_args = ["--help"] if not extra_args else extra_args
    cmd = [sys.executable, str(script)] + list(extra_args)
    raise SystemExit(subprocess.call(cmd, cwd=str(REPO_ROOT)))


def main():
    parser = argparse.ArgumentParser(
        description="Local Drama Studio · Production Command Line Interface",
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # Subcommand: status
    subparsers.add_parser("status", help="Check system status and paths")

    # Subcommand: image
    p_img = subparsers.add_parser("image", help="Produce images with auto-routing")
    p_img.add_argument("--project", required=True, help="Project Identifier")
    p_img.add_argument("--type", default="portrait", choices=["portrait", "cinematic", "editorial", "industrial", "aero", "typography", "poster", "journal_split"], help="Task routing category")
    p_img.add_argument("--prompt", default="", help="Prompt text (optional if --style is provided)")
    p_img.add_argument("--style", default=None, help="Style ID or code from Z-Image Atlas (e.g. editorial_fashion, 01, song_aesthetics)")
    p_img.add_argument("--image", default=None, help="Source photo (journal_split)")
    p_img.add_argument("--shot", choices=["medium", "wide"], default="medium",
                       help="Shot size for journal_split native 3:2 source generation")
    p_img.add_argument("--aspect", default="auto",
                       help="journal_split frame: 'auto' keeps the source frame, or W:H. Never fixed.")
    p_img.add_argument("--megapixels", type=float, default=1.2,
                       help="journal_split generation budget, snapped to /16")
    p_img.add_argument("--crop-top", type=float, default=0.5, help="Vertical crop anchor 0..1")
    p_img.add_argument("--crop-left", type=float, default=0.5, help="Horizontal crop anchor 0..1")
    p_img.add_argument("--layout", default="auto", choices=["auto", "stack", "side"],
                       help="stack = top/bottom, side = left/right; auto picks the closer fit")
    p_img.add_argument("--target", default="3:4",
                       help="Finished card ratio; 3:4 is the feed cover, 1:1 the zero-crop rotation")
    p_img.add_argument("--title", default=None, help="Handwritten English title on the paper margin")
    p_img.add_argument("--watermark", default=None, help="Small signature on the card")
    p_img.add_argument("--subject", default=None, help="Custom subject when using --style")
    p_img.add_argument("--width", type=int, default=768, help="Image width (default 768)")
    p_img.add_argument("--height", type=int, default=1360, help="Image height (default 1360)")
    p_img.add_argument("--seed", type=int, default=None, help="Random seed")
    p_img.add_argument("--dry-run", action="store_true", help="Validate workflow payload and routing without submitting to ComfyUI")
    p_img.add_argument("--draft", action="store_true", help="Write review images to a dated experiment instead of deliver")
    p_img.add_argument("--draft-run", metavar="SERIES/RUN", help="Share one dated experiment across related images")
    p_img.add_argument("--async", "-a", dest="is_async", action="store_true", help="Submit task asynchronously in background and return immediately (Phase B)")
    p_img.add_argument("--task-id", default=None, help=argparse.SUPPRESS)

    # Subcommand: atlas (Z-Image Visual Style Atlas testbench)
    p_atlas = subparsers.add_parser(
        "atlas", help="Z-Image style atlas: list | compile | vocab | mix | benchmark | board | score | report",
        add_help=False,
    )
    p_atlas.add_argument("atlas_args", nargs=argparse.REMAINDER)

    # Subcommand: video
    p_vid = subparsers.add_parser("video", help="Produce Wan 14B video from keyframe")
    p_vid.add_argument("--project", required=True, help="Project Identifier")
    p_vid.add_argument("--image", required=True, help="Path to anchor keyframe image")
    p_vid.add_argument("--end-image", help="Optional target keyframe for experimental first/last conditioning")
    p_vid.add_argument("--clip-vision", nargs="?", const="clip_vision_h.safetensors", default="",
                       help="Enable optional Wan image embedding, with an optional model filename")
    p_vid.add_argument("--frames", type=_wan_frame_count, default=49, help="Frame count (4n+1)")
    p_vid.add_argument("--preset", choices=["quality", "fast"], default=None,
                       help="Wan preset: quality=wan_D (8-step/LoRA 0.70/20->32fps, default), fast=(6-step/LoRA 1.0/16->32fps, default with --draft)")
    p_vid.add_argument("--seed", type=int, help="Fixed seed for repeatable comparisons")
    p_vid.add_argument("--aspect", required=True, choices=["9:16", "16:9"], help="Video aspect ratio")
    p_vid.add_argument("--prompt", default="", help="Optional video motion prompt")
    p_vid.add_argument("--bgm", default="", help="Optional background music file")
    p_vid.add_argument("--draft", action="store_true", help="Write review videos to a dated experiment instead of deliver")
    p_vid.add_argument("--draft-run", metavar="SERIES/RUN", help="Share one dated experiment across related videos")
    p_vid.add_argument("--async", "-a", dest="is_async", action="store_true", help="Submit video task asynchronously in background and return immediately (Phase B)")
    p_vid.add_argument("--task-id", default=None, help=argparse.SUPPRESS)

    # Subcommand: task
    p_task = subparsers.add_parser("task", help="Manage asynchronous background production tasks (Phase B)")
    task_subs = p_task.add_subparsers(dest="task_action", required=True)

    t_list = task_subs.add_parser("list", help="List recent background tasks")
    t_list.add_argument("--limit", type=int, default=20, help="Maximum tasks to show (default 20)")

    t_status = task_subs.add_parser("status", help="Get status of a specific task")
    t_status.add_argument("task_id", help="Task ID (e.g. task_image_20261121_...)")

    t_log = task_subs.add_parser("log", help="View logs of a specific task")
    t_log.add_argument("task_id", help="Task ID")
    t_log.add_argument("--tail", type=int, default=30, help="Number of trailing lines to view (default 30)")

    t_cancel = task_subs.add_parser("cancel", help="Cancel a running background task")
    t_cancel.add_argument("task_id", help="Task ID")

    args = parser.parse_args()
    if getattr(args, "draft_run", None) and (
        not args.draft
        or not re.fullmatch(r"[a-z0-9][a-z0-9_-]*/[a-z0-9][a-z0-9_-]*", args.draft_run)
        or not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", args.project)
    ):
        parser.error("--draft-run requires --draft, a SERIES/RUN slug, and a project slug")

    if args.command == "status":
        handle_status()
    elif args.command == "image":
        handle_image_production(args)
    elif args.command == "video":
        handle_video_production(args)
    elif args.command == "atlas":
        handle_atlas(args.atlas_args)
    elif args.command == "task":
        handle_task(args)


if __name__ == "__main__":
    main()
