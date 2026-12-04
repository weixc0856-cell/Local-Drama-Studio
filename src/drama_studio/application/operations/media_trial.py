"""Execute a catalog trial in a dedicated task subprocess."""

import json
import hashlib
import os
import re
import shutil
import subprocess
import sys
import time
from copy import deepcopy
from pathlib import Path

import yaml

from drama_studio.config import load_settings
from drama_studio.domain.media_pipeline import FoleyRequest, MusicRequest, PipelineTrial, VideoRequest
from drama_studio.domain.media_pipeline_registry import load_pipelines
from drama_studio.infrastructure.media import safe_path
from drama_studio.paths import comfy_directories, dated_output, output_location, output_root, repo_root


def trial_entry(trial):
    entries, _ = load_pipelines(repo_root() / "workflows")
    entry = entries.get((trial.id, trial.version))
    if entry is None or entry.meta.status == "deprecated" or entry.meta.executor == "dashscope":
        raise ValueError("该管线版本当前不可试跑")
    if trial.request.kind != entry.meta.golden.kind:
        raise ValueError("试跑参数与管线类型不匹配")
    if isinstance(trial.request, VideoRequest):
        multiple = entry.meta.frame_multiple
        if multiple and (trial.request.frames - 1) % multiple:
            raise ValueError(f"帧数必须满足 {multiple}n+1")
        anchor = safe_path(trial.request.input_image)
        if anchor.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
            raise ValueError("首帧须为 PNG、JPEG 或 WebP")
    return entry


def render_graph(entry, request, bindings):
    graph = deepcopy(entry.graph)
    values = {**entry.meta.sampler_defaults, **request.model_dump(), **bindings}
    for field, targets in entry.meta.bindings.items():
        if field not in values:
            raise ValueError(f"未提供节点参数 {field}")
        for target in targets:
            graph[target.node]["inputs"][target.input] = values[field]
    return graph


def model_files(model_id):
    models = yaml.safe_load((repo_root() / "config/models.yaml").read_text(encoding="utf-8"))["models"]
    root = load_settings().paths.models_root
    return {name: root / path for name, path in models[model_id]["files"].items()}


def model_path(model_id):
    return next(iter(model_files(model_id).values())).parent


def write_audio(entry, request, out):
    os.environ["CUDA_VISIBLE_DEVICES"] = ""
    threads = min(entry.meta.audio_runtime.omp_threads, max(1, (os.cpu_count() or 2) - 1))
    for name in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
        os.environ[name] = str(threads)
    import numpy as np
    import soundfile as sf
    import torch

    torch.set_num_threads(threads)
    settings = entry.meta.audio_runtime
    folder = model_path(entry.meta.model_id)
    if isinstance(request, MusicRequest):
        from diffusers import AceStepPipeline

        pipe = AceStepPipeline.from_pretrained(str(folder), torch_dtype=torch.float32, local_files_only=True).to("cpu")
        with torch.inference_mode():
            audio = pipe(
                prompt=request.prompt, lyrics=request.lyrics, vocal_language=request.vocal_language,
                bpm=request.bpm, keyscale=request.key_scale, timesignature=request.time_signature.split("/")[0],
                audio_duration=request.duration_sec, num_inference_steps=settings.steps,
                generator=torch.Generator(device="cpu").manual_seed(request.seed),
            ).audios[0]
    else:
        from diffusers import StableAudioPipeline

        pipe = StableAudioPipeline.from_pretrained(str(folder), torch_dtype=torch.float32, local_files_only=True).to("cpu")
        with torch.inference_mode():
            audio = pipe(
                prompt=request.prompt, audio_end_in_s=request.duration_sec,
                num_inference_steps=settings.steps,
                generator=torch.Generator(device="cpu").manual_seed(request.seed),
            ).audios[0]
    samples = audio.detach().cpu().float().numpy().T
    if samples.ndim == 1:
        samples = samples[:, None]
    target = round(request.duration_sec * settings.sample_rate)
    samples = samples[:target]
    if isinstance(request, FoleyRequest) and request.output_duration_sec:
        target = round(request.output_duration_sec * settings.sample_rate)
        overlap = min(settings.sample_rate // 2, len(samples) // 4)
        if not overlap:
            raise ValueError("拟音输出太短，无法循环拼接")
        ramp = np.linspace(0, 1, overlap, dtype=np.float32)[:, None]
        cycle = np.concatenate((samples[-overlap:] * (1 - ramp) + samples[:overlap] * ramp,
                                samples[overlap:-overlap]))
        with sf.SoundFile(out, mode="w", samplerate=settings.sample_rate, channels=samples.shape[1],
                          subtype="FLOAT", format="WAV") as handle:
            for start in range(0, target, len(cycle)):
                block = cycle[:min(len(cycle), target - start)].copy()
                first = min(len(block), max(0, overlap - start))
                block[:first] *= ramp[start:start + first]
                last = max(0, start + len(block) - (target - overlap))
                if last:
                    offset = start + len(block) - last - (target - overlap)
                    block[-last:] *= 1 - ramp[offset:offset + last]
                handle.write(block)
    else:
        sf.write(out, samples, settings.sample_rate, subtype="FLOAT", format="WAV")


def encode_trial_video(frames, fps, output):
    command = [
        "ffmpeg", "-nostdin", "-y", "-f", "image2pipe", "-framerate", str(fps),
        "-c:v", "png", "-i", "pipe:0", "-pix_fmt", "yuv420p", "-f", "mp4", str(output),
    ]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        try:
            with encoder.stdin:
                for frame in frames:
                    with frame.open("rb") as source:
                        shutil.copyfileobj(source, encoder.stdin)
        except BrokenPipeError:
            if encoder.wait() == 0:
                raise
            raise subprocess.CalledProcessError(encoder.returncode, command) from None
        if encoder.wait():
            raise subprocess.CalledProcessError(encoder.returncode, command)


def retire_trial_cache(task_id, directories):
    for kind in ("input", "output"):
        root = directories[kind].resolve()
        source = root / "media-trials" / task_id
        if not source.exists():
            continue
        if source.resolve() != source or not source.is_dir():
            raise ValueError(f"Unexpected ComfyUI cache path: {source}")
        if not any(source.iterdir()):
            source.rmdir()
            continue
        archive = output_location(
            "archive", "20261204-retired-visual-experiments", "comfyui-trial-cache", task_id,
        )
        archive.mkdir(parents=True, exist_ok=True)
        destination = archive / kind
        if destination.exists():
            raise FileExistsError(destination)
        shutil.move(str(source), str(destination))


def write_comfy(entry, request, batch, stem, task_id):
    sys.path.insert(0, str(repo_root() / "src"))
    from produce import COMFY_INPUT, COMFY_OUTPUT, _submit_production_workflow, retrieve_output_images, wait_for_completion

    dynamic = {"filename_prefix": f"media-trials/{task_id}/{stem}"}
    if isinstance(request, VideoRequest):
        anchor = safe_path(request.input_image)
        rel = Path("media-trials") / task_id / anchor.name
        (COMFY_INPUT / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(anchor, COMFY_INPUT / rel)
        dynamic["input_image"] = rel.as_posix()
    graph = render_graph(entry, request, dynamic)
    (batch / "workflows" / f"{stem}_workflow.json").write_text(
        json.dumps(graph, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    from drama_studio.application.operations.cli_task import cancel_task_by_id, record_task_completion, register_comfy_worker

    register_comfy_worker(task_id)
    try:
        prompt_id = _submit_production_workflow(graph, task_id)
        frames = retrieve_output_images(wait_for_completion(prompt_id))
    except Exception as exc:
        record_task_completion(task_id, False, str(exc), 1)
        cancel_task_by_id(task_id)
        raise
    else:
        record_task_completion(task_id, True)
    if not frames:
        raise RuntimeError("ComfyUI 未返回输出")
    task_output = COMFY_OUTPUT.resolve() / "media-trials" / task_id
    frames = [frame.resolve(strict=True) for frame in frames]
    if any(not frame.is_relative_to(task_output) for frame in frames):
        raise ValueError("ComfyUI 输出不在当前任务的目录内")
    if isinstance(request, VideoRequest):
        out = batch / "videos" / f"{stem}.mp4"
        staging = out.with_suffix(".part")
        try:
            encode_trial_video(frames, request.fps, staging)
            staging.replace(out)
        finally:
            staging.unlink(missing_ok=True)
    else:
        out = batch / "images" / f"{stem}{frames[0].suffix.lower()}"
        shutil.move(str(frames[0]), str(out))
    return out


def trial_result_path(task_id):
    return output_root() / "logs" / "workspace" / "tasks" / f"{task_id}-media-result.json"


def audio_python():
    configured = os.environ.get("DRAMA_AUDIO_PYTHON")
    if configured:
        return Path(configured)
    if sys.platform == "win32":
        return repo_root() / "runtime" / "ComfyUI" / ".venv" / "Scripts" / "python.exe"
    return repo_root() / "runtime" / "ComfyUI" / ".venv" / "bin" / "python"


def run(trial, task_id):
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", task_id):
        raise ValueError("Invalid media trial task ID")
    entry = trial_entry(trial)
    request = trial.request
    started = time.monotonic()
    batch = dated_output("experiments", f"pipeline-trials-{trial.batch or task_id.rsplit('_', 1)[-1]}")
    media = {"image": "images", "video": "videos", "foley": "audio", "music": "audio"}[request.kind]
    folders = ["prompts", "records", media]
    if entry.meta.executor == "comfyui_local":
        folders.append("workflows")
    for folder in folders:
        (batch / folder).mkdir(parents=True, exist_ok=True)
    readme = batch / "README.md"
    if not readme.exists():
        readme.write_text("# Media pipeline trial\n\nSee records for pipeline versions and request parameters.\n", encoding="utf-8")
    stem = f"{trial.id}-{task_id}"
    (batch / "prompts" / f"{stem}_prompt.txt").write_text(request.prompt, encoding="utf-8")
    if entry.meta.executor == "local_cpu_audio":
        out = batch / "audio" / f"{stem}.wav"
        staging = out.with_suffix(".part")
        try:
            write_audio(entry, request, staging)
            staging.replace(out)
        finally:
            staging.unlink(missing_ok=True)
    else:
        out = write_comfy(entry, request, batch, stem, task_id)
    artifact = out.relative_to(output_root()).as_posix()
    files = model_files(entry.meta.model_id)
    model_root = load_settings().paths.models_root
    graph_file = batch / "workflows" / f"{stem}_workflow.json"
    details = {
        "artifact": artifact, "trial": trial.model_dump(mode="json"),
        "pipeline": entry.meta.model_dump(mode="json"), "elapsed_sec": round(time.monotonic() - started, 2),
        "model_files": {role: path.relative_to(model_root).as_posix() for role, path in files.items()},
        "submitted_graph_sha256": hashlib.sha256(graph_file.read_bytes()).hexdigest() if graph_file.is_file() else None,
    }
    (batch / "records" / f"{stem}.json").write_text(json.dumps(details, ensure_ascii=False, indent=2), encoding="utf-8")
    index_trial(batch)
    if entry.meta.executor == "comfyui_local":
        try:
            retire_trial_cache(task_id, comfy_directories())
        except (OSError, ValueError) as exc:
            print(f"ComfyUI cache remains available after archival error: {exc}", file=sys.stderr)
    result = trial_result_path(task_id)
    result.parent.mkdir(parents=True, exist_ok=True)
    result.write_text(json.dumps({"artifact": artifact}, ensure_ascii=False), encoding="utf-8")


def index_trial(batch):
    import sqlite3

    sys.path.insert(0, str(repo_root() / "scripts"))
    from studio_catalog import SCHEMA, index_run

    root = output_root()
    path = root / "catalog" / "studio.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True)
    run = batch.relative_to(root).as_posix()
    with sqlite3.connect(path, timeout=30) as db:
        db.executescript(SCHEMA)
        db.execute("BEGIN IMMEDIATE")
        db.execute("""DELETE FROM links WHERE artifact_path IN
                    (SELECT path FROM artifacts WHERE run_path = ?) OR related_path IN
                    (SELECT path FROM artifacts WHERE run_path = ?)""", (run, run))
        db.execute("DELETE FROM artifacts WHERE run_path = ?", (run,))
        db.execute("DELETE FROM runs WHERE path = ?", (run,))
        index_run(db, root, batch, "experiment", None, None)


if __name__ == "__main__":
    task_id, payload = sys.argv[1:]
    run(PipelineTrial.model_validate_json(Path(payload).read_text(encoding="utf-8")), task_id)
