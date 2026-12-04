"""Versioned declarations and typed requests for media pipelines."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class PipelineModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class License(PipelineModel):
    name: str
    source: str
    terms: str


class NodeInput(PipelineModel):
    node: str
    input: str


class AudioRuntime(PipelineModel):
    device: Literal["cpu"] = "cpu"
    dtype: Literal["float32"] = "float32"
    omp_threads: int = Field(ge=1)
    steps: int = Field(ge=1)
    sample_rate: int = Field(ge=1)
    format: Literal["wav"] = "wav"


class Measurement(PipelineModel):
    sample: str
    duration_sec: float = Field(gt=0)
    steps: int = Field(gt=0)
    inference_sec: float = Field(gt=0)
    peak_vram_mb: int | None = Field(default=None, ge=0)


class VisualRequest(PipelineModel):
    prompt: str = Field(min_length=1, max_length=12000)
    negative_prompt: str = Field(default="", max_length=12000)
    seed: int = Field(ge=0, le=2**64 - 1)
    width: int = Field(ge=16, le=4096)
    height: int = Field(ge=16, le=4096)


class ImageRequest(VisualRequest):
    kind: Literal["image"]


class VideoRequest(VisualRequest):
    kind: Literal["video"]
    frames: int = Field(ge=1, le=1025)
    fps: float = Field(gt=0, le=120)
    input_image: str = Field(min_length=1)


class FoleyRequest(PipelineModel):
    kind: Literal["foley"]
    prompt: str = Field(min_length=1, max_length=12000)
    seed: int = Field(ge=0, le=2**64 - 1)
    duration_sec: float = Field(ge=1.0, le=47.0)
    output_duration_sec: float | None = Field(default=None, gt=47.0, le=3600.0)


class MusicRequest(PipelineModel):
    kind: Literal["music"]
    prompt: str = Field(min_length=1, max_length=12000)
    seed: int = Field(ge=0, le=2**64 - 1)
    duration_sec: float = Field(ge=1.0, le=180.0)
    bpm: int = Field(gt=0)
    key_scale: str = Field(pattern=r"^[A-G][#b]? (major|minor)$")
    time_signature: str = Field(pattern=r"^[1-9][0-9]*/4$")
    vocal_language: Literal["zh", "instrumental"]
    lyrics: str = Field(default="", max_length=4000)

    @model_validator(mode="after")
    def validate_lyrics(self):
        if self.vocal_language == "instrumental" and self.lyrics.strip():
            raise ValueError("Instrumental generation does not accept lyrics")
        if self.vocal_language == "zh" and not self.lyrics.strip():
            raise ValueError("Chinese vocal generation requires lyrics")
        return self


RunRequest = Annotated[
    ImageRequest | VideoRequest | FoleyRequest | MusicRequest,
    Field(discriminator="kind"),
]


class PipelineMeta(PipelineModel):
    schema_version: Literal[1] = 1
    id: str = Field(pattern=r"^[a-z0-9]+(?:[-_][a-z0-9]+)*$")
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    name: str
    status: Literal["production", "experimental", "deprecated"]
    executor: Literal["comfyui_local", "local_cpu_audio", "dashscope"]
    model_id: str
    description: str
    style_tags: list[str] = Field(default_factory=list)
    commercial_license: License
    golden: RunRequest
    bindings: dict[str, list[NodeInput]] = Field(default_factory=dict)
    samples: list[str] = Field(default_factory=list)
    measurements: list[Measurement] = Field(default_factory=list)
    audio_runtime: AudioRuntime | None = None
    sampler_defaults: dict[str, str | int | float] = Field(default_factory=dict)
    model_sha256: dict[str, str] = Field(default_factory=dict)
    frame_multiple: int | None = Field(default=None, ge=2)
    retirement_reason: str | None = None

    @model_validator(mode="after")
    def validate_executor(self):
        audio = self.golden.kind in ("foley", "music")
        if audio != (self.executor == "local_cpu_audio"):
            raise ValueError("Audio payloads require the local CPU audio executor")
        if audio != (self.audio_runtime is not None):
            raise ValueError("Audio pipelines must declare CPU runtime settings")
        if self.audio_runtime is not None:
            if self.golden.kind == "foley" and self.audio_runtime.sample_rate != 44100:
                raise ValueError("Stable Audio Open emits 44.1 kHz WAV")
            if self.golden.kind == "music" and self.audio_runtime.steps != 8:
                raise ValueError("The ACE-Step Turbo pipeline is locked to eight steps")
        if self.bindings and self.executor != "comfyui_local":
            raise ValueError("Node bindings require a ComfyUI executable graph")
        if self.status == "deprecated" and not self.retirement_reason:
            raise ValueError("Deprecated pipelines require a retirement reason")
        if any(len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest)
               for digest in self.model_sha256.values()):
            raise ValueError("Model digests must be complete lowercase SHA-256 values")
        return self


class PipelineTrial(PipelineModel):
    id: str = Field(pattern=r"^[a-z0-9]+(?:[-_][a-z0-9]+)*$")
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    request: RunRequest
    batch: str | None = Field(default=None, pattern=r"^[a-z0-9]{8,32}$")
