"""Discover workflow metadata and validate bindings against executable graphs."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .media_pipeline import PipelineMeta


@dataclass(frozen=True)
class RegisteredPipeline:
    meta: PipelineMeta
    graph: dict[str, Any] | None
    ui_graph: Path | None


def load_pipelines(
    root: Path,
) -> tuple[dict[tuple[str, str], RegisteredPipeline], dict[str, str]]:
    """Load valid versions and report rejected declarations by relative path."""
    root = root.resolve()
    versions: dict[tuple[str, str], RegisteredPipeline] = {}
    errors: dict[str, str] = {}
    duplicates: set[tuple[str, str]] = set()
    for area, status in (
        ("production", "production"),
        ("experimental", "experimental"),
        ("archive", "deprecated"),
    ):
        for path in sorted((root / area).glob("*/*/workflow_meta.yaml")):
            try:
                if not path.resolve().is_relative_to(root):
                    raise ValueError("Metadata escapes the workflow directory")
                meta = PipelineMeta.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
                if (meta.id, meta.version, meta.status) != (path.parent.parent.name, path.parent.name, status):
                    raise ValueError("Status, ID and version must match the workflow directory")
                key = (meta.id, meta.version)
                if key in versions or key in duplicates:
                    duplicates.add(key)
                    versions.pop(key, None)
                    raise ValueError(f"Duplicate workflow version: {key}")
                graph_path = path.with_name("workflow_api.json")
                ui = path.with_name("workflow_ui.json")
                for candidate in (graph_path, ui):
                    if candidate.exists() and not candidate.resolve().is_relative_to(path.parent.resolve()):
                        raise ValueError("Graph escapes its workflow version directory")
                graph = None
                if meta.executor == "comfyui_local":
                    graph = json.loads(graph_path.read_text(encoding="utf-8"))
                    validate_api_graph(graph, meta)
                versions[key] = RegisteredPipeline(meta, graph, ui if ui.is_file() else None)
            except (OSError, ValueError, yaml.YAMLError) as exc:
                errors[path.relative_to(root).as_posix()] = str(exc)
    return versions, errors


def validate_api_graph(graph: Any, meta: PipelineMeta) -> None:
    if not isinstance(graph, dict) or not graph or any(
        not isinstance(node, dict)
        or not isinstance(node.get("class_type"), str)
        or not isinstance(node.get("inputs"), dict)
        for node in graph.values()
    ):
        raise ValueError("Expected a ComfyUI API graph of node IDs, class types and inputs")
    for parameter, targets in meta.bindings.items():
        if not targets:
            raise ValueError(f"No graph input declared for {parameter}")
        for target in targets:
            if target.input not in graph.get(target.node, {}).get("inputs", {}):
                raise ValueError(f"Missing graph input for {parameter}: {target.node}.{target.input}")
    bound = {(target.node, target.input) for targets in meta.bindings.values() for target in targets}
    for node_id, node in graph.items():
        for pin, value in node["inputs"].items():
            if isinstance(value, str) and value.startswith("{{") and value.endswith("}}") and (node_id, pin) not in bound:
                raise ValueError(f"Unbound template input: {node_id}.{pin}")
