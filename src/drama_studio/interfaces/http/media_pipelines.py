"""Media pipeline catalog and graph inspection endpoints."""

from typing import Literal

import yaml
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, JSONResponse

from drama_studio.domain.media_pipeline_registry import load_pipelines
from drama_studio.config import load_settings
from drama_studio.paths import output_root, repo_root
from .catalog import catalog_db

router = APIRouter(prefix="/api/media-pipelines")


@router.get("")
def list_pipelines():
    root = repo_root()
    pipelines, errors = load_pipelines(root / "workflows")
    routes = yaml.safe_load((root / "config" / "workflow-routes.yaml").read_text(encoding="utf-8"))["routes"]
    model_config = yaml.safe_load((root / "config" / "models.yaml").read_text(encoding="utf-8"))["models"]
    model_root = load_settings().paths.models_root
    sample_paths = {sample for entry in pipelines.values() for sample in entry.meta.samples}
    available = set()
    if sample_paths:
        try:
            with catalog_db() as db:
                for sample in sample_paths:
                    if (output_root() / sample).is_file() and db.execute(
                        "SELECT 1 FROM artifacts WHERE path = ? AND bytes > 0", (sample,)
                    ).fetchone():
                        available.add(sample)
        except HTTPException:
            pass
    return {"pipelines": [
        {"meta": entry.meta.model_copy(update={"samples": [p for p in entry.meta.samples if p in available]}),
         "components": [{"role": role, "path": path, "present": (model_root / path).exists()}
                        for role, path in model_config.get(entry.meta.model_id, {}).get("files", {}).items()],
         "graph": [{"id": node_id, "type": node["class_type"],
                    "sources": [value[0] for value in node["inputs"].values()
                                if isinstance(value, list) and len(value) == 2
                                and isinstance(value[0], str) and value[0] in entry.graph]}
                   for node_id, node in (entry.graph or {}).items()], "has_ui": entry.ui_graph is not None}
        for entry in pipelines.values() if entry.meta.status != "deprecated"
    ], "errors": errors, "routes": routes}


@router.get("/{pipeline_id}/{version}/graph")
def download_graph(pipeline_id: str, version: str, format: Literal["api", "ui"] = "api"):
    pipelines, _ = load_pipelines(repo_root() / "workflows")
    entry = pipelines.get((pipeline_id, version))
    if entry is None or entry.meta.status == "deprecated":
        raise HTTPException(404, "找不到工作流")
    if format == "ui" and entry.ui_graph:
        return FileResponse(entry.ui_graph, filename="workflow_ui.json")
    if format == "api" and entry.graph:
        return JSONResponse(entry.graph, headers={"Content-Disposition": "attachment; filename=workflow_api.json"})
    raise HTTPException(404, "该格式没有对应文件")
