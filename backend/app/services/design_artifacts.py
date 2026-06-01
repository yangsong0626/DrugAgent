from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import DESIGN_ARTIFACT_DIR, ensure_runtime_dirs


def load_design_artifact(
    upload_id: str,
    target_count: int,
    cluster_count: int | None,
) -> dict[str, Any] | None:
    path = design_artifact_path(upload_id, target_count, cluster_count)
    if not path.exists():
        return None
    try:
        with path.open("r", encoding="utf-8") as handle:
            artifact = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return None
    metadata = artifact.setdefault("metadata", {})
    metadata["cache_status"] = "hit"
    metadata["artifact_path"] = str(path)
    return artifact


def save_design_artifact(
    upload_id: str,
    target_count: int,
    cluster_count: int | None,
    design_space: dict[str, Any],
) -> Path:
    ensure_runtime_dirs()
    path = design_artifact_path(upload_id, target_count, cluster_count)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(design_space)
    metadata = dict(payload.get("metadata") or {})
    metadata["cache_status"] = "generated"
    metadata["artifact_path"] = str(path)
    metadata["saved_at"] = datetime.now(timezone.utc).isoformat()
    payload["metadata"] = metadata
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
    design_space["metadata"] = metadata
    return path


def design_artifact_path(upload_id: str, target_count: int, cluster_count: int | None) -> Path:
    safe_upload = _safe_name(upload_id)
    cluster_label = "auto" if cluster_count is None else str(int(cluster_count))
    filename = f"design_space_{int(target_count)}_clusters_{cluster_label}.json"
    return DESIGN_ARTIFACT_DIR / safe_upload / filename


def _safe_name(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", value).strip("._")
    return cleaned or "default"
