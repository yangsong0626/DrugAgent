from __future__ import annotations

import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import MODEL_CHECKPOINT_DIR, ensure_runtime_dirs
from app.services.column_inference import infer_assay_columns


FEATURE_COLUMNS = ("mol_weight", "logp", "hbd", "hba", "tpsa", "rotatable_bonds")
RANDOM_SEED = 17
MIN_TRAINING_ROWS = 5


def train_rf_models_for_design_space(
    molecules: list[dict[str, Any]],
    upload_id: str,
) -> dict[str, Any]:
    """Train small RF regressors on uploaded SAR data and save checkpoints."""

    ensure_runtime_dirs()
    inference = infer_assay_columns(molecules)
    target_columns = _target_columns_from_inference(inference)
    bundle: dict[str, Any] = {
        "models": {},
        "metadata": {
            "engine": "random_forest",
            "checkpoint_dir": str(_checkpoint_dir(upload_id)),
            "feature_columns": list(FEATURE_COLUMNS),
            "target_columns": target_columns,
            "trained": [],
            "skipped": [],
        },
    }
    if not target_columns:
        bundle["metadata"]["skipped"].append(
            {"reason": "No potency or ADMET assay columns were detected for RF training."}
        )
        return bundle

    try:
        import joblib
        import numpy as np
        from sklearn.ensemble import RandomForestRegressor
    except Exception as exc:
        bundle["metadata"]["skipped"].append({"reason": f"scikit-learn/joblib unavailable: {exc}"})
        return bundle

    features, feature_rows = _feature_matrix(molecules)
    if len(feature_rows) < MIN_TRAINING_ROWS:
        bundle["metadata"]["skipped"].append(
            {"reason": f"Only {len(feature_rows)} compounds have complete descriptor features."}
        )
        return bundle

    checkpoint_dir = _checkpoint_dir(upload_id)
    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    matrix = np.asarray(features, dtype=float)

    for column in target_columns:
        y_values: list[float] = []
        x_values: list[list[float]] = []
        for vector, molecule in zip(matrix.tolist(), feature_rows):
            value = _numeric_value(molecule.get("properties", {}).get(column, molecule.get(column)))
            if value is None:
                continue
            x_values.append(vector)
            y_values.append(value)
        if len(y_values) < MIN_TRAINING_ROWS:
            bundle["metadata"]["skipped"].append(
                {"column": column, "reason": f"Only {len(y_values)} numeric training rows."}
            )
            continue

        model = RandomForestRegressor(
            n_estimators=128,
            random_state=RANDOM_SEED,
            min_samples_leaf=1 if len(y_values) < 24 else 2,
        )
        model.fit(np.asarray(x_values, dtype=float), np.asarray(y_values, dtype=float))
        slug = _safe_name(column)
        model_path = checkpoint_dir / f"rf_{slug}.joblib"
        metadata_path = checkpoint_dir / f"rf_{slug}.metadata.json"
        joblib.dump(model, model_path)
        metadata = {
            "column": column,
            "model_type": "RandomForestRegressor",
            "feature_columns": list(FEATURE_COLUMNS),
            "training_rows": len(y_values),
            "checkpoint_path": str(model_path),
            "trained_at": datetime.now(timezone.utc).isoformat(),
            "warning": "Small training set; use predictions for prioritization, not final decisions."
            if len(y_values) < 20
            else None,
        }
        with metadata_path.open("w", encoding="utf-8") as handle:
            json.dump(metadata, handle, indent=2, sort_keys=True)
        bundle["models"][column] = {
            "model": model,
            "checkpoint_path": str(model_path),
            "metadata": metadata,
        }
        bundle["metadata"]["trained"].append(metadata)

    return bundle


def attach_rf_predictions(
    points: list[dict[str, Any]],
    model_bundle: dict[str, Any],
) -> list[dict[str, Any]]:
    if not model_bundle.get("models"):
        for point in points:
            point.setdefault("model_predictions", {})
        return points

    try:
        import numpy as np
    except Exception:
        return points

    feature_matrix = np.asarray([_features_from_properties(point.get("properties", {})) for point in points], dtype=float)
    for column, model_info in model_bundle["models"].items():
        model = model_info["model"]
        values = model.predict(feature_matrix)
        for point, value in zip(points, values):
            rounded = _round_prediction(float(value))
            predictions = point.setdefault("model_predictions", {})
            predictions[column] = {
                "value": rounded,
                "model": "random_forest",
                "checkpoint": model_info["checkpoint_path"],
                "training_rows": model_info["metadata"]["training_rows"],
            }
            point.setdefault("properties", {})[f"rf_{column}"] = rounded
    return points


def _target_columns_from_inference(inference: dict[str, Any]) -> list[str]:
    columns: list[str] = []
    recommended = inference.get("recommended_potency_column")
    if recommended:
        columns.append(recommended)
    columns.extend(inference.get("recommended_admet_columns") or [])
    for item in inference.get("potency_columns") or []:
        name = item.get("name")
        if name:
            columns.append(name)
    for item in inference.get("admet_columns") or []:
        name = item.get("name")
        if name:
            columns.append(name)
    return list(dict.fromkeys(columns))[:6]


def _feature_matrix(molecules: list[dict[str, Any]]) -> tuple[list[list[float]], list[dict[str, Any]]]:
    features: list[list[float]] = []
    rows: list[dict[str, Any]] = []
    for molecule in molecules:
        vector = _features_from_properties(molecule)
        if any(math.isnan(value) for value in vector):
            continue
        features.append(vector)
        rows.append(molecule)
    return features, rows


def _features_from_properties(properties: dict[str, Any]) -> list[float]:
    values: list[float] = []
    for column in FEATURE_COLUMNS:
        value = _numeric_value(properties.get(column))
        values.append(value if value is not None else float("nan"))
    return values


def _numeric_value(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(numeric):
        return None
    return numeric


def _round_prediction(value: float) -> float:
    if abs(value) >= 100:
        return round(value, 1)
    if abs(value) >= 10:
        return round(value, 2)
    return round(value, 3)


def _checkpoint_dir(upload_id: str) -> Path:
    return MODEL_CHECKPOINT_DIR / _safe_name(upload_id)


def _safe_name(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", value).strip("._")
    return cleaned or "default"
