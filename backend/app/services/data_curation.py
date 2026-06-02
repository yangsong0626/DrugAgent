from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

from app.chem.descriptors import canonical_smiles, mol_from_smiles
from app.services.column_inference import infer_assay_columns


CURATION_VERSION = "assay_admet_curation_v1"
NORMALIZED_PREFIX = "normalized_"
CURATION_PREFIX = "curation_"

NUMBER_RE = re.compile(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?")
RELATION_RE = re.compile(r"^\s*(?P<relation><=|>=|≤|≥|<|>|=|~)")

POTENCY_RAW_RE = re.compile(r"\b(ic50|ec50|ki|kd|ac50|gi50)\b", re.IGNORECASE)
POTENCY_LOG_RE = re.compile(r"\b(p(ic50|ec50|ki|kd)|pchembl|pic50|pec50|pki|pkd)\b", re.IGNORECASE)

ADMET_PATTERNS: tuple[tuple[re.Pattern[str], str, str, str | None], ...] = (
    (re.compile(r"(clint|intrinsic.*clearance|clearance|hlm|mlm|rlm|hepatocyte)", re.IGNORECASE), "clearance", "lower_is_better", None),
    (re.compile(r"(half.*life|t1/2|t_half)", re.IGNORECASE), "half_life", "higher_is_better", "min"),
    (re.compile(r"(solubility|kinetic.*sol|thermo.*sol)", re.IGNORECASE), "solubility", "higher_is_better", None),
    (re.compile(r"(pampa|caco|mdck|permeability|papp)", re.IGNORECASE), "permeability", "higher_is_better", None),
    (re.compile(r"(efflux)", re.IGNORECASE), "efflux", "lower_is_better", None),
    (re.compile(r"(herg|cyp|tox|ames|micronucleus)", re.IGNORECASE), "safety", "lower_is_better", None),
    (re.compile(r"(fub|fu_|fu\b|unbound)", re.IGNORECASE), "binding", "higher_is_better", "%"),
    (re.compile(r"(ppb|protein.*binding|plasma.*binding)", re.IGNORECASE), "binding", "lower_is_better", "%"),
    (re.compile(r"(logd|logp|tpsa|psa|mw|molecular.*weight)", re.IGNORECASE), "property", "context", None),
)
ADMET_LIABILITY_RE = re.compile(r"(herg|cyp|tox|ames|micronucleus)", re.IGNORECASE)

UNIT_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(pm|picomolar)\b", re.IGNORECASE), "pM"),
    (re.compile(r"\b(nm|nanomolar)\b", re.IGNORECASE), "nM"),
    (re.compile(r"\b(um|µm|μm|micromolar)\b", re.IGNORECASE), "uM"),
    (re.compile(r"\b(mm|millimolar)\b", re.IGNORECASE), "mM"),
    (re.compile(r"(ul\s*min\s*mg|ul/min/mg|uL/min/mg|µL/min/mg|μL/min/mg|ul_min_mg)", re.IGNORECASE), "uL/min/mg"),
    (re.compile(r"(ul\s*min\s*million|ul/min/million|ul_min_million|uL/min/10\^6)", re.IGNORECASE), "uL/min/10^6 cells"),
    (re.compile(r"(ml\s*min\s*kg|ml/min/kg|mL/min/kg|ml_min_kg)", re.IGNORECASE), "mL/min/kg"),
    (re.compile(r"(10e6.*cm.*s|10\^-6.*cm.*s)", re.IGNORECASE), "10^-6 cm/s"),
    (re.compile(r"\b(min|minutes)\b", re.IGNORECASE), "min"),
    (re.compile(r"(%|pct|percent)", re.IGNORECASE), "%"),
)


def curate_records(records: list[dict[str, Any]], parser_skipped_count: int = 0) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Normalize assay/ADMET values and deduplicate records before storage."""
    stats = _new_stats()
    curated: list[dict[str, Any]] = []
    by_smiles: dict[str, dict[str, Any]] = {}

    for record in records:
        clean_record = _copy_record(record)
        canonical = _canonicalize_smiles(clean_record.get("smiles"))
        if not canonical:
            stats["invalid_count"] += 1
            continue

        clean_record["smiles"] = canonical
        properties = _clean_properties(clean_record.get("properties") or {})
        clean_record["properties"] = properties
        _normalize_properties(properties, stats)
        properties[f"{CURATION_PREFIX}canonical_smiles"] = canonical
        properties[f"{CURATION_PREFIX}pipeline"] = CURATION_VERSION

        existing = by_smiles.get(canonical)
        if existing is not None:
            stats["duplicate_count"] += 1
            _merge_duplicate(existing, clean_record, stats)
            continue

        properties[f"{CURATION_PREFIX}duplicate_count"] = 1
        by_smiles[canonical] = clean_record
        curated.append(clean_record)

    for record in curated:
        duplicate_count = int(record.get("properties", {}).get(f"{CURATION_PREFIX}duplicate_count") or 1)
        if duplicate_count > 1:
            record["properties"][f"{CURATION_PREFIX}merged_duplicate_count"] = duplicate_count - 1

    return curated, _build_report(
        records=curated,
        input_count=len(records),
        parser_skipped_count=parser_skipped_count,
        stats=stats,
    )


def summarize_curated_molecules(molecules: list[dict[str, Any]], parser_skipped_count: int = 0) -> dict[str, Any]:
    stats = _new_stats()
    duplicate_count = 0
    for molecule in molecules:
        properties = molecule.get("properties") or {}
        duplicate_count += max(int(_numeric_or_default(properties.get(f"{CURATION_PREFIX}duplicate_count"), 1)) - 1, 0)
        _scan_properties(properties, stats)
    stats["duplicate_count"] = duplicate_count
    return _build_report(
        records=molecules,
        input_count=len(molecules) + duplicate_count,
        parser_skipped_count=parser_skipped_count,
        stats=stats,
    )


def _copy_record(record: dict[str, Any]) -> dict[str, Any]:
    copied = dict(record)
    copied["properties"] = dict(record.get("properties") or {})
    return copied


def _clean_properties(properties: dict[str, Any]) -> dict[str, Any]:
    return {
        str(key).strip(): _json_safe(value)
        for key, value in properties.items()
        if str(key).strip() and _json_safe(value) is not None
    }


def _normalize_properties(properties: dict[str, Any], stats: dict[str, Any]) -> None:
    for column, value in list(properties.items()):
        if str(column).startswith((NORMALIZED_PREFIX, CURATION_PREFIX)):
            continue
        measurement = _parse_measurement(value)
        if measurement is None:
            continue

        stats["numeric_columns"].add(column)
        classification = _classify_column(column, measurement.get("text"))
        if classification is None:
            continue

        category = classification["category"]
        unit = measurement["unit"] or classification.get("unit")
        if unit and classification.get("unit_inferred") and not measurement["unit"]:
            stats["unit_inferred_count"] += 1
        if unit is None and classification.get("default_unit"):
            unit = classification["default_unit"]
            stats["unit_inferred_count"] += 1

        slug = _slug(column)
        if category == "potency":
            if _add_potency_fields(properties, slug, measurement, unit, classification):
                _track_normalized_columns(properties, slug, stats)
                stats["potency_columns"].add(column)
                stats["standardized_value_count"] += 1
                if measurement["relation"] != "=":
                    stats["censored_value_count"] += 1
            continue

        _add_normalized_value(properties, slug, measurement, unit, classification)
        _track_normalized_columns(properties, slug, stats)
        stats["admet_columns"].add(column)
        stats["standardized_value_count"] += 1
        if measurement["relation"] != "=":
            stats["censored_value_count"] += 1


def _scan_properties(properties: dict[str, Any], stats: dict[str, Any]) -> None:
    for column, value in properties.items():
        column_text = str(column)
        if column_text.startswith(NORMALIZED_PREFIX):
            stats["normalized_columns"].add(column_text)
            if _parse_measurement(value) is not None:
                stats["standardized_value_count"] += 1
            continue
        if column_text.startswith(CURATION_PREFIX):
            continue
        measurement = _parse_measurement(value)
        if measurement is None:
            continue
        stats["numeric_columns"].add(column_text)
        classification = _classify_column(column_text, measurement.get("text"))
        if classification is None:
            continue
        if classification["category"] == "potency":
            stats["potency_columns"].add(column_text)
        else:
            stats["admet_columns"].add(column_text)


def _add_potency_fields(
    properties: dict[str, Any],
    slug: str,
    measurement: dict[str, Any],
    unit: str | None,
    classification: dict[str, Any],
) -> bool:
    value = float(measurement["value"])
    relation = measurement["relation"]
    is_log_value = classification.get("scale") == "log"

    if is_log_value:
        pic50 = value
        potency_nm = _pic50_to_nm(pic50)
        pic50_relation = relation
        potency_relation = _invert_relation(relation)
        display_unit = "pIC50"
    else:
        display_unit = unit or "nM"
        potency_nm = _potency_to_nm(value, display_unit)
        if potency_nm is None:
            return False
        pic50 = _nm_to_pic50(potency_nm)
        potency_relation = relation
        pic50_relation = _invert_relation(relation)

    if potency_nm is None or pic50 is None:
        return False

    base = f"{NORMALIZED_PREFIX}{slug}"
    properties[f"{base}_value"] = _round_float(value)
    properties[f"{base}_unit"] = display_unit
    properties[f"{base}_relation"] = relation
    properties[f"{base}_direction"] = classification.get("direction") or "lower_is_better"
    properties[f"{base}_category"] = "potency"
    properties[f"{base}_potency_nm"] = _round_float(potency_nm)
    properties[f"{base}_potency_nm_relation"] = potency_relation
    properties[f"{base}_pic50"] = _round_float(pic50)
    properties[f"{base}_pic50_relation"] = pic50_relation
    return True


def _add_normalized_value(
    properties: dict[str, Any],
    slug: str,
    measurement: dict[str, Any],
    unit: str | None,
    classification: dict[str, Any],
) -> None:
    base = f"{NORMALIZED_PREFIX}{slug}"
    properties[f"{base}_value"] = _round_float(float(measurement["value"]))
    properties[f"{base}_unit"] = unit
    properties[f"{base}_relation"] = measurement["relation"]
    properties[f"{base}_direction"] = classification.get("direction")
    properties[f"{base}_category"] = classification.get("category")


def _merge_duplicate(target: dict[str, Any], duplicate: dict[str, Any], stats: dict[str, Any]) -> None:
    target_properties = target.setdefault("properties", {})
    duplicate_properties = duplicate.get("properties") or {}
    target_properties[f"{CURATION_PREFIX}duplicate_count"] = int(target_properties.get(f"{CURATION_PREFIX}duplicate_count") or 1) + 1
    if not target.get("name") and duplicate.get("name"):
        target["name"] = duplicate["name"]

    for key, value in duplicate_properties.items():
        if key == f"{CURATION_PREFIX}duplicate_count":
            continue
        current = target_properties.get(key)
        if _is_missing(current):
            target_properties[key] = value
        elif not _is_missing(value) and current != value:
            stats["property_conflict_count"] += 1


def _build_report(
    records: list[dict[str, Any]],
    input_count: int,
    parser_skipped_count: int,
    stats: dict[str, Any],
) -> dict[str, Any]:
    inference = infer_assay_columns(records) if records else {}
    quality_flags = _quality_flags(
        input_count=input_count,
        curated_count=len(records),
        parser_skipped_count=parser_skipped_count,
        stats=stats,
        inference=inference,
    )
    return {
        "version": CURATION_VERSION,
        "input_count": input_count,
        "curated_count": len(records),
        "parser_skipped_count": parser_skipped_count,
        "duplicate_count": int(stats["duplicate_count"]),
        "invalid_count": int(stats["invalid_count"]),
        "property_conflict_count": int(stats["property_conflict_count"]),
        "numeric_column_count": len(stats["numeric_columns"]),
        "potency_column_count": len(stats["potency_columns"]),
        "admet_column_count": len(stats["admet_columns"]),
        "standardized_value_count": int(stats["standardized_value_count"]),
        "censored_value_count": int(stats["censored_value_count"]),
        "unit_inferred_count": int(stats["unit_inferred_count"]),
        "potency_columns": sorted(stats["potency_columns"]),
        "admet_columns": sorted(stats["admet_columns"]),
        "normalized_column_count": len(stats["normalized_columns"]),
        "recommended_potency_column": inference.get("recommended_potency_column"),
        "recommended_admet_columns": inference.get("recommended_admet_columns", []),
        "quality_flags": quality_flags,
    }


def _quality_flags(
    input_count: int,
    curated_count: int,
    parser_skipped_count: int,
    stats: dict[str, Any],
    inference: dict[str, Any],
) -> list[dict[str, str]]:
    flags: list[dict[str, str]] = []
    if parser_skipped_count:
        flags.append({"severity": "warning", "message": f"{parser_skipped_count} rows could not be parsed into valid structures."})
    if stats["duplicate_count"]:
        flags.append({"severity": "info", "message": f"{stats['duplicate_count']} duplicate structures were merged by canonical SMILES."})
    if stats["property_conflict_count"]:
        flags.append({"severity": "warning", "message": f"{stats['property_conflict_count']} duplicate property conflicts were preserved from the first record."})
    if not inference.get("recommended_potency_column"):
        flags.append({"severity": "warning", "message": "No reliable potency column was detected; model training will be descriptor-only until an assay column is mapped."})
    if curated_count < max(input_count, 1) * 0.5:
        flags.append({"severity": "warning", "message": "Less than half of the input records survived parsing and curation."})
    if stats["unit_inferred_count"]:
        flags.append({"severity": "info", "message": f"Units were inferred for {stats['unit_inferred_count']} assay values from column names."})
    if stats["censored_value_count"]:
        flags.append({"severity": "info", "message": f"{stats['censored_value_count']} censored values were retained with < or > relations."})
    if not flags:
        flags.append({"severity": "success", "message": "No major intake quality issues detected."})
    return flags


def _new_stats() -> dict[str, Any]:
    return {
        "numeric_columns": set(),
        "potency_columns": set(),
        "admet_columns": set(),
        "normalized_columns": set(),
        "standardized_value_count": 0,
        "censored_value_count": 0,
        "unit_inferred_count": 0,
        "duplicate_count": 0,
        "invalid_count": 0,
        "property_conflict_count": 0,
        "column_hits": Counter(),
    }


def _parse_measurement(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        numeric = float(value)
        if not math.isfinite(numeric):
            return None
        return {"value": numeric, "relation": "=", "unit": None, "text": ""}

    text = str(value).strip()
    if not text or text.lower() in {"nan", "none", "na", "n/a", "nd", "not determined"}:
        return None

    relation_match = RELATION_RE.search(text)
    relation = _normalize_relation(relation_match.group("relation")) if relation_match else "="
    number_match = NUMBER_RE.search(text.replace(",", ""))
    if not number_match:
        return None
    try:
        numeric = float(number_match.group(0))
    except ValueError:
        return None
    if not math.isfinite(numeric):
        return None

    return {
        "value": numeric,
        "relation": relation,
        "unit": _infer_unit("", text),
        "text": text,
    }


def _classify_column(column: str, value_text: str | None = None) -> dict[str, Any] | None:
    normalized = _normalize_text(column)
    liability = _classify_admet_column(normalized, column, value_text)
    if liability and ADMET_LIABILITY_RE.search(normalized):
        return liability
    if POTENCY_LOG_RE.search(normalized):
        return {
            "category": "potency",
            "direction": "higher_is_better",
            "scale": "log",
            "unit": "pIC50",
            "unit_inferred": False,
            "default_unit": None,
        }
    if POTENCY_RAW_RE.search(normalized):
        explicit_unit = _infer_unit(column, value_text)
        return {
            "category": "potency",
            "direction": "lower_is_better",
            "scale": "linear",
            "unit": explicit_unit or "nM",
            "unit_inferred": explicit_unit is None,
            "default_unit": "nM",
        }
    return liability


def _classify_admet_column(normalized: str, column: str, value_text: str | None = None) -> dict[str, Any] | None:
    for pattern, category, direction, default_unit in ADMET_PATTERNS:
        if not pattern.search(normalized):
            continue
        explicit_unit = _infer_unit(column, value_text)
        return {
            "category": category,
            "direction": _admet_direction(normalized, direction),
            "scale": "linear",
            "unit": explicit_unit or default_unit,
            "unit_inferred": explicit_unit is None and default_unit is not None,
            "default_unit": default_unit,
        }
    return None


def _admet_direction(normalized: str, default: str) -> str:
    if re.search(r"(herg|cyp)", normalized) and re.search(r"(ic50|ki|ec50|ac50)", normalized):
        return "higher_is_better"
    return default


def _infer_unit(column: str, value_text: str | None = None) -> str | None:
    text = _normalize_text(f"{column} {value_text or ''}")
    for pattern, unit in UNIT_PATTERNS:
        if pattern.search(text):
            return unit
    return None


def _canonicalize_smiles(smiles: Any) -> str | None:
    if smiles is None:
        return None
    mol = mol_from_smiles(str(smiles))
    if mol is None:
        return None
    return canonical_smiles(mol)


def _potency_to_nm(value: float, unit: str | None) -> float | None:
    if value <= 0:
        return None
    unit_key = (unit or "nM").strip().lower()
    if unit_key in {"pm", "picomolar"}:
        return value * 0.001
    if unit_key in {"nm", "nanomolar"}:
        return value
    if unit_key in {"um", "µm", "μm", "micromolar"}:
        return value * 1000.0
    if unit_key in {"mm", "millimolar"}:
        return value * 1_000_000.0
    return value


def _nm_to_pic50(value_nm: float) -> float | None:
    if value_nm <= 0:
        return None
    return 9.0 - math.log10(value_nm)


def _pic50_to_nm(value: float) -> float | None:
    if value <= 0:
        return None
    return 10 ** (9.0 - value)


def _invert_relation(relation: str) -> str:
    return {
        "<": ">",
        "<=": ">=",
        ">": "<",
        ">=": "<=",
    }.get(relation, relation)


def _normalize_relation(relation: str) -> str:
    return {
        "≤": "<=",
        "≥": ">=",
        "~": "=",
    }.get(relation, relation)


def _normalize_text(value: str) -> str:
    return re.sub(r"[_\-/]+", " ", str(value)).strip().lower()


def _slug(value: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "_", str(value).strip().lower()).strip("_")
    return slug[:80] or "assay"


def _track_normalized_columns(properties: dict[str, Any], slug: str, stats: dict[str, Any]) -> None:
    prefix = f"{NORMALIZED_PREFIX}{slug}_"
    stats["normalized_columns"].update(key for key in properties if key.startswith(prefix))


def _round_float(value: float, digits: int = 4) -> float:
    return round(float(value), digits)


def _json_safe(value: Any) -> Any:
    if value is None:
        return None
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _is_missing(value: Any) -> bool:
    return value is None or value == ""


def _numeric_or_default(value: Any, default: float) -> float:
    measurement = _parse_measurement(value)
    return float(measurement["value"]) if measurement else default
