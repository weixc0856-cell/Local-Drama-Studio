"""Machine-readable commercial provenance (ASSET_PROVENANCE.json) helpers."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Compute hex SHA-256 digest of a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(chunk_size):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    """Compute hex SHA-256 digest of UTF-8 text (e.g., prompt)."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_provenance_entry(
    *,
    asset_id: str,
    asset_type: str,
    output_path: Path,
    model: str,
    model_version: str,
    license_reference: str,
    prompt: str = "",
    checkpoint_path: Path | None = None,
    workflow_version: str = "1.0",
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a single asset provenance record."""
    ckpt_hash = f"sha256:{sha256_file(checkpoint_path)}" if checkpoint_path and checkpoint_path.exists() else None
    out_hash = f"sha256:{sha256_file(output_path)}" if output_path.exists() else None
    entry: dict[str, Any] = {
        "asset_id": asset_id,
        "asset_type": asset_type,
        "output_path": str(output_path),
        "output_sha256": out_hash,
        "model": model,
        "model_version": model_version,
        "checkpoint_hash": ckpt_hash,
        "workflow_version": workflow_version,
        "prompt_hash": f"sha256:{sha256_text(prompt)}" if prompt else None,
        "generation_date": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "license_reference": license_reference,
        "human_review": False,
        "commercial_review": "pending",
    }
    if extra:
        entry.update(extra)
    return entry


def write_provenance_manifest(
    dest_path: Path,
    *,
    project_id: str,
    assets: list[dict[str, Any]],
) -> Path:
    """Write ASSET_PROVENANCE.json for a deliverable project."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": "1.0.0",
        "project_id": project_id,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "assets": assets,
    }
    dest_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return dest_path
