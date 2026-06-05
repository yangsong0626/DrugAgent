from __future__ import annotations

import hashlib
import json
import math
import re
import time
from typing import Any

from rdkit import Chem
from rdkit.Chem.Scaffolds import MurckoScaffold

from app.services.column_inference import infer_assay_columns
from app.services.design_ideas import _canonical_smiles_set, _generated_analogs
from app.services.design_preferences import apply_preference_profile
from app.services.medchem_alerts import medchem_alerts
from app.services.property_predictions import predict_property_plugins
from app.services.retrosynthesis import preview_retrosynthesis_route, propose_retrosynthesis_route
from app.services.synthetic_feasibility import score_synthetic_feasibility


DEFAULT_OBJECTIVES = {
    "improve_potency": True,
    "reduce_logp": True,
    "improve_solubility": True,
    "improve_microsomal_stability": False,
}

DIVERSITY_SELECTION_BUCKETS = ("easy_make", "low_risk", "property_gain", "novel_vector", "feedback_match", "exploratory")
NEXT_ROUND_CANDIDATE_CACHE_TTL_SECONDS = 600
NEXT_ROUND_CANDIDATE_CACHE_MAX_KEYS = 16
NEXT_ROUND_CANDIDATE_CACHE: dict[str, tuple[float, list[dict[str, Any]], list[dict[str, Any]]]] = {}


def generate_next_round_designs(
    molecules: list[dict[str, Any]],
    potency_column: str | None = None,
    potency_direction: str = "lower_is_better",
    admet_columns: list[str] | None = None,
    objectives: dict[str, Any] | None = None,
    constraints: dict[str, Any] | None = None,
    count: int = 24,
    preference_profile: dict[str, Any] | None = None,
    refresh_token: str | None = None,
    route_detail: str = "full",
    exclude_smiles: list[str] | None = None,
) -> dict[str, Any]:
    if not molecules:
        raise ValueError("Upload compounds before generating next-round designs.")
    if potency_direction not in {"lower_is_better", "higher_is_better"}:
        raise ValueError("potency_direction must be lower_is_better or higher_is_better.")

    inferred = infer_assay_columns(molecules)
    potency_column = potency_column or inferred.get("recommended_potency_column")
    admet_columns = admet_columns or inferred.get("recommended_admet_columns", [])
    objectives = {**DEFAULT_OBJECTIVES, **(objectives or {})}
    constraints = constraints or {}
    count = max(1, min(int(count), 80))

    default_seed_count = max(10, min(24, count // 2 + 8))
    seeds = _seed_molecules(
        molecules,
        potency_column,
        potency_direction,
        max_seeds=int(constraints.get("max_seed_compounds", default_seed_count)),
    )
    tested_smiles = _canonical_smiles_set(molecules)

    cache_key = _candidate_cache_key(
        molecules=molecules,
        potency_column=potency_column,
        potency_direction=potency_direction,
        admet_columns=admet_columns,
        objectives=objectives,
        constraints=constraints,
        count=count,
    )
    cached = _get_candidate_cache(cache_key)
    cache_hit = cached is not None
    if cached:
        candidates, seeds = cached
    else:
        candidates = []
        for seed in seeds:
            for analog in _generated_analogs(seed, tested_smiles):
                candidate = _candidate_from_analog(
                    analog=analog,
                    seed=seed,
                    potency_column=potency_column,
                    potency_direction=potency_direction,
                    admet_columns=admet_columns,
                    objectives=objectives,
                    constraints=constraints,
                )
                if candidate is not None:
                    candidates.append(candidate)

        candidates = _dedupe_and_rank(candidates)
        _set_candidate_cache(cache_key, candidates, seeds)
    candidates = apply_preference_profile(candidates, preference_profile or {})
    selection_pool = _annotate_candidate_quality(candidates, refresh_token=refresh_token)
    excluded_smiles = _canonical_smiles_values(exclude_smiles or [])
    fresh_pool = _exclude_previous_designs(selection_pool, excluded_smiles)
    excluded_candidate_count = len(selection_pool) - len(fresh_pool)
    selection_pool_for_refresh = fresh_pool if fresh_pool else selection_pool
    selected = _select_recommendation_portfolio(selection_pool_for_refresh, count)
    selected = [_attach_route(candidate, detail=route_detail) for candidate in selected]
    portfolio_metrics = _portfolio_metrics(selected)
    selected = [_strip_internal_candidate(candidate) for candidate in selected]
    return {
        "potency_column": potency_column,
        "potency_direction": potency_direction,
        "admet_columns": admet_columns,
        "objectives": objectives,
        "constraints": constraints,
        "seed_compounds": [_seed_summary(seed, potency_column) for seed in seeds],
        "recommendations": selected,
        "metadata": {
            "generated_candidate_count": len(candidates),
            "selection_pool_count": len(selection_pool_for_refresh),
            "selection_strategy": "diversity_aware_medchem_portfolio",
            "refresh_token": refresh_token or "",
            "route_detail": route_detail,
            "excluded_previous_design_count": len(excluded_smiles),
            "excluded_candidate_count": excluded_candidate_count,
            "fresh_design_pool_count": len(fresh_pool),
            "fresh_designs_only": bool(excluded_smiles) and bool(fresh_pool),
            "quality_threshold": 55,
            "preference_feedback_count": (preference_profile or {}).get("feedback_count", 0),
            "candidate_cache_hit": cache_hit,
            "portfolio_metrics": portfolio_metrics,
            "bucket_counts": _bucket_counts(selected),
            "method": (
                "RDKit analog transforms from potency- and diversity-selected seed compounds, scored by objective fit, "
                "descriptor movement, medchem alerts, synthetic feasibility, project design feedback, scaffold novelty, "
                "and a fingerprint-diverse portfolio selector. Retrosynthesis routes are attached only to the final "
                "chemist-facing shortlist."
            ),
        },
    }


def _candidate_from_analog(
    analog: dict[str, Any],
    seed: dict[str, Any],
    potency_column: str | None,
    potency_direction: str,
    admet_columns: list[str],
    objectives: dict[str, Any],
    constraints: dict[str, Any],
) -> dict[str, Any] | None:
    descriptors = analog.get("predicted_descriptors") or {}
    if not _passes_constraints(descriptors, constraints):
        return None

    smiles = analog["analog_smiles"]
    alerts = medchem_alerts(smiles, descriptors)
    feasibility = score_synthetic_feasibility(
        smiles=smiles,
        source_smiles=seed.get("smiles"),
        transform_title=analog.get("title"),
        descriptor_deltas=analog.get("descriptor_deltas"),
    )
    score, score_parts = _score_candidate(analog, descriptors, alerts, feasibility, objectives)
    priority = "high" if score >= 78 else "medium" if score >= 58 else "low"

    if constraints.get("prefer_one_step_from_existing") and feasibility["score"] < 0.48:
        return None

    property_predictions = predict_property_plugins(smiles, descriptors=descriptors, alerts=alerts)
    source_similarity = _source_similarity(smiles, seed.get("smiles"))
    novelty_score = round(max(0.0, min(1.0, 1.0 - source_similarity)), 3)
    scaffold = _scaffold_key(smiles)

    return {
        "smiles": smiles,
        "name": f"NRD-{seed.get('id')}-{_slug(analog.get('title', 'analog'))}",
        "score": score,
        "base_score": score,
        "preference_adjustment": 0.0,
        "preference_reasons": [],
        "priority": priority,
        "source_molecule_id": int(seed["id"]),
        "source_molecule_name": seed.get("name"),
        "source_smiles": seed.get("smiles"),
        "source_similarity": round(source_similarity, 3),
        "novelty_score": novelty_score,
        "diversity_group": scaffold,
        "design_hypothesis": _design_hypothesis(analog, novelty_score, feasibility),
        "transform_title": analog.get("title"),
        "property_goal": analog.get("property_goal"),
        "rationale": _rationale(analog, objectives, score_parts, potency_column, potency_direction),
        "expected_benefit": _expected_benefit(analog, objectives),
        "main_risk": _main_risk(alerts, feasibility),
        "supporting_evidence": _supporting_evidence(seed, analog, potency_column, admet_columns),
        "synthetic_note": feasibility["reason"],
        "synthetic_feasibility": feasibility,
        "property_predictions": property_predictions,
        "alerts": alerts,
        "predicted_descriptors": descriptors,
        "descriptor_deltas": analog.get("descriptor_deltas") or {},
    }


def _score_candidate(
    analog: dict[str, Any],
    descriptors: dict[str, Any],
    alerts: list[dict[str, str]],
    feasibility: dict[str, Any],
    objectives: dict[str, Any],
) -> tuple[float, dict[str, float]]:
    deltas = analog.get("descriptor_deltas") or {}
    score_parts = {
        "base": 48.0,
        "feasibility": float(feasibility["score"]) * 20.0,
        "priority": {"high": 10.0, "medium": 6.0, "low": 2.0}.get(analog.get("priority"), 4.0),
        "property": 0.0,
        "information": _information_gain_score(analog, descriptors),
        "alerts": 0.0,
    }

    if objectives.get("reduce_logp"):
        score_parts["property"] += max(-4.0, min(12.0, -float(deltas.get("logp") or 0) * 12.0))
    if objectives.get("improve_solubility"):
        score_parts["property"] += max(-4.0, min(8.0, float(deltas.get("tpsa") or 0) / 8.0))
    if objectives.get("improve_microsomal_stability"):
        score_parts["property"] += max(-2.0, min(8.0, -float(deltas.get("logp") or 0) * 8.0))
        score_parts["property"] += 3.0 if "methyl" in str(analog.get("title", "")).lower() else 0.0

    if descriptors.get("mol_weight") is not None:
        score_parts["property"] -= max(0.0, (float(descriptors["mol_weight"]) - 520.0) / 18.0)
    if descriptors.get("logp") is not None:
        score_parts["property"] -= max(0.0, (float(descriptors["logp"]) - 4.5) * 3.0)

    for alert in alerts:
        score_parts["alerts"] -= {"high": 14.0, "medium": 7.0, "low": 3.0}.get(alert["severity"], 4.0)

    score = round(max(1.0, min(99.0, sum(score_parts.values()))), 1)
    return score, score_parts


def _information_gain_score(analog: dict[str, Any], descriptors: dict[str, Any]) -> float:
    title = str(analog.get("title") or "").lower()
    goal = str(analog.get("property_goal") or "").lower()
    score = 0.0
    if any(keyword in goal for keyword in ("potency", "vector", "electronics", "shape", "occupancy", "exploration")):
        score += 5.0
    if "two-site" in title:
        score += 5.5
    if "cyclopropyl" in title or "sp3" in goal:
        score += 3.0
    if "trifluoromethyl" in title or "cf3" in title:
        score += 2.0
    if descriptors.get("mol_weight") is not None and float(descriptors["mol_weight"]) > 560:
        score -= 3.0
    if descriptors.get("logp") is not None and float(descriptors["logp"]) > 5.2:
        score -= 4.0
    return max(-4.0, min(10.0, score))


def _seed_molecules(
    molecules: list[dict[str, Any]],
    potency_column: str | None,
    potency_direction: str,
    max_seeds: int,
) -> list[dict[str, Any]]:
    scored = []
    for molecule in molecules:
        value = _parse_number(_property_value(molecule, potency_column)) if potency_column else None
        if potency_column and value is None:
            continue
        if value is None:
            potency_rank = 0.0
        elif potency_direction == "lower_is_better":
            potency_rank = value
        else:
            potency_rank = -value
        property_penalty = max(0.0, float(molecule.get("logp") or 0) - 4.5) + max(0.0, float(molecule.get("mol_weight") or 0) - 520) / 80
        scored.append((potency_rank + property_penalty, molecule))
    scored.sort(key=lambda item: item[0])
    return _select_diverse_seeds(scored or [(0.0, molecule) for molecule in molecules], max(1, max_seeds))


def _select_diverse_seeds(scored: list[tuple[float, dict[str, Any]]], max_seeds: int) -> list[dict[str, Any]]:
    if len(scored) <= max_seeds:
        return [molecule for _, molecule in scored]

    pool = scored[: max(max_seeds * 5, max_seeds + 8)]
    selected: list[dict[str, Any]] = []
    selected_ids: set[int] = set()
    selected_bits: list[frozenset[int]] = []
    cluster_counts: dict[int, int] = {}

    def add(molecule: dict[str, Any]) -> None:
        selected.append(molecule)
        selected_ids.add(int(molecule["id"]))
        selected_bits.append(_smiles_bits(molecule.get("smiles")))
        cluster_id = int(molecule.get("cluster_id") or -1)
        cluster_counts[cluster_id] = cluster_counts.get(cluster_id, 0) + 1

    for _, molecule in pool[: min(3, max_seeds)]:
        add(molecule)

    while len(selected) < max_seeds:
        best: dict[str, Any] | None = None
        best_value = -1_000_000.0
        for rank_index, (_, molecule) in enumerate(pool):
            if int(molecule["id"]) in selected_ids:
                continue
            bits = _smiles_bits(molecule.get("smiles"))
            nearest = max((_tanimoto_bits(bits, selected) for selected in selected_bits), default=0.0)
            cluster_id = int(molecule.get("cluster_id") or -1)
            value = (1.0 - nearest) * 9.0 - rank_index * 0.22 - cluster_counts.get(cluster_id, 0) * 2.5
            if value > best_value:
                best_value = value
                best = molecule
        if best is None:
            break
        add(best)

    return selected


def _passes_constraints(descriptors: dict[str, Any], constraints: dict[str, Any]) -> bool:
    checks = {
        "max_mw": ("mol_weight", float),
        "max_logp": ("logp", float),
        "max_tpsa": ("tpsa", float),
        "max_hbd": ("hbd", int),
        "max_hba": ("hba", int),
        "max_rotatable_bonds": ("rotatable_bonds", int),
    }
    for key, (descriptor_key, caster) in checks.items():
        if key in constraints and descriptors.get(descriptor_key) is not None:
            if caster(descriptors[descriptor_key]) > caster(constraints[key]):
                return False
    if constraints.get("avoid_hbd_increase") and int(descriptors.get("hbd") or 0) > int(constraints.get("source_hbd_limit", 5)):
        return False
    return True


def _rationale(
    analog: dict[str, Any],
    objectives: dict[str, Any],
    score_parts: dict[str, float],
    potency_column: str | None,
    potency_direction: str,
) -> str:
    parts = [analog.get("rationale") or "Conservative analog proposal."]
    if potency_column:
        direction = "lower" if potency_direction == "lower_is_better" else "higher"
        parts.append(f"Ranked for {direction} {potency_column} while preserving interpretable single-site SAR.")
    if objectives.get("reduce_logp") and (analog.get("descriptor_deltas", {}).get("logp") or 0) < 0:
        parts.append("Descriptor movement supports lower lipophilicity.")
    if score_parts.get("information", 0) > 0:
        parts.append(f"Information-gain contribution {score_parts['information']:.1f} rewards a differentiated SAR question.")
    parts.append(f"Objective fit contribution {score_parts['property']:.1f}; feasibility contribution {score_parts['feasibility']:.1f}.")
    return " ".join(parts)


def _expected_benefit(analog: dict[str, Any], objectives: dict[str, Any]) -> str:
    deltas = analog.get("descriptor_deltas") or {}
    benefits = []
    if (deltas.get("logp") or 0) < -0.05:
        benefits.append(f"LogP {float(deltas['logp']):+.2f}")
    if (deltas.get("mol_weight") or 0) < -1:
        benefits.append(f"MW {float(deltas['mol_weight']):+.1f}")
    if objectives.get("improve_solubility") and (deltas.get("tpsa") or 0) > 0:
        benefits.append(f"TPSA {float(deltas['tpsa']):+.1f}")
    goal = str(analog.get("property_goal") or "").lower()
    if not benefits and any(keyword in goal for keyword in ("potency", "vector", "electronics", "shape", "occupancy", "exploration")):
        benefits.append("High-information SAR vector")
    return "; ".join(benefits) or analog.get("property_goal") or "Focused SAR probe."


def _main_risk(alerts: list[dict[str, str]], feasibility: dict[str, Any]) -> str:
    if alerts:
        high_or_first = sorted(alerts, key=lambda item: {"high": 0, "medium": 1, "low": 2}.get(item["severity"], 3))[0]
        return high_or_first["message"]
    if feasibility["level"] != "easy":
        return feasibility["reason"]
    return "No major property or structural alert from the rule set."


def _supporting_evidence(
    seed: dict[str, Any],
    analog: dict[str, Any],
    potency_column: str | None,
    admet_columns: list[str],
) -> list[str]:
    evidence = [f"Derived from uploaded compound {seed.get('name') or seed.get('id')} using {analog.get('title')}."]
    if potency_column and (value := _property_value(seed, potency_column)) is not None:
        evidence.append(f"Source {potency_column}: {value}.")
    for column in admet_columns[:3]:
        if (value := _property_value(seed, column)) is not None:
            evidence.append(f"Source {column}: {value}.")
    evidence.append(analog.get("synthetic_note") or "Conservative single-site transform.")
    return evidence


def _seed_summary(seed: dict[str, Any], potency_column: str | None) -> dict[str, Any]:
    return {
        "id": int(seed["id"]),
        "name": seed.get("name"),
        "smiles": seed.get("smiles"),
        "potency_value": _parse_number(_property_value(seed, potency_column)) if potency_column else None,
        "properties": {
            "mol_weight": seed.get("mol_weight"),
            "logp": seed.get("logp"),
            "tpsa": seed.get("tpsa"),
        },
    }


def _candidate_cache_key(
    molecules: list[dict[str, Any]],
    potency_column: str | None,
    potency_direction: str,
    admet_columns: list[str],
    objectives: dict[str, Any],
    constraints: dict[str, Any],
    count: int,
) -> str:
    payload = {
        "molecules": [
            {
                "id": molecule.get("id"),
                "smiles": molecule.get("smiles"),
                "cluster_id": molecule.get("cluster_id"),
                "potency": _property_value(molecule, potency_column),
            }
            for molecule in molecules
        ],
        "potency_column": potency_column,
        "potency_direction": potency_direction,
        "admet_columns": admet_columns,
        "objectives": objectives,
        "constraints": constraints,
        "count": count,
    }
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _get_candidate_cache(cache_key: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]] | None:
    cached = NEXT_ROUND_CANDIDATE_CACHE.get(cache_key)
    if not cached:
        return None
    created_at, candidates, seeds = cached
    if time.time() - created_at > NEXT_ROUND_CANDIDATE_CACHE_TTL_SECONDS:
        NEXT_ROUND_CANDIDATE_CACHE.pop(cache_key, None)
        return None
    return [dict(candidate) for candidate in candidates], list(seeds)


def _set_candidate_cache(cache_key: str, candidates: list[dict[str, Any]], seeds: list[dict[str, Any]]) -> None:
    if len(NEXT_ROUND_CANDIDATE_CACHE) >= NEXT_ROUND_CANDIDATE_CACHE_MAX_KEYS:
        oldest_key = min(NEXT_ROUND_CANDIDATE_CACHE, key=lambda key: NEXT_ROUND_CANDIDATE_CACHE[key][0])
        NEXT_ROUND_CANDIDATE_CACHE.pop(oldest_key, None)
    NEXT_ROUND_CANDIDATE_CACHE[cache_key] = (time.time(), [dict(candidate) for candidate in candidates], list(seeds))


def _attach_route(candidate: dict[str, Any], detail: str = "full") -> dict[str, Any]:
    routed = {**candidate}
    route_builder = preview_retrosynthesis_route if detail == "preview" else propose_retrosynthesis_route
    routed["retrosynthesis_route"] = route_builder(
        smiles=str(candidate.get("smiles") or ""),
        source_smiles=candidate.get("source_smiles"),
        transform_title=candidate.get("transform_title"),
        synthetic_feasibility=candidate.get("synthetic_feasibility"),
    )
    return routed


def _source_similarity(smiles: str, source_smiles: str | None) -> float:
    if not source_smiles:
        return 0.0
    return _tanimoto_bits(_smiles_bits(smiles), _smiles_bits(source_smiles))


def _smiles_bits(smiles: str | None) -> frozenset[int]:
    if not smiles:
        return frozenset()
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return frozenset()
    fingerprint = Chem.RDKFingerprint(mol, fpSize=1024)
    return frozenset(fingerprint.GetOnBits())


def _tanimoto_bits(left: frozenset[int], right: frozenset[int]) -> float:
    if not left and not right:
        return 1.0
    return len(left & right) / (len(left | right) or 1)


def _scaffold_key(smiles: str) -> str:
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return "unknown"
    try:
        scaffold = MurckoScaffold.GetScaffoldForMol(mol)
        if scaffold.GetNumAtoms() > 0:
            return Chem.MolToSmiles(scaffold, canonical=True)
    except Exception:
        pass
    return Chem.MolToSmiles(mol, canonical=True)


def _design_hypothesis(analog: dict[str, Any], novelty_score: float, feasibility: dict[str, Any]) -> str:
    title = str(analog.get("title") or "analog")
    goal = str(analog.get("property_goal") or "project objective")
    novelty = "close SAR control" if novelty_score < 0.18 else "new vector probe" if novelty_score < 0.38 else "differentiated chemistry probe"
    route = "makeable now" if feasibility.get("level") == "easy" else "route-review candidate"
    return f"{title}: {goal}; {novelty}; {route}."


def _dedupe_and_rank(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    unique = {}
    for candidate in candidates:
        smiles = candidate["smiles"]
        if smiles not in unique or candidate["score"] > unique[smiles]["score"]:
            unique[smiles] = candidate
    return sorted(unique.values(), key=lambda item: item["score"], reverse=True)


def _annotate_candidate_quality(candidates: list[dict[str, Any]], refresh_token: str | None = None) -> list[dict[str, Any]]:
    annotated = []
    for candidate in candidates:
        quality_score, reasons = _quality_score(candidate)
        next_candidate = {**candidate}
        next_candidate["_fp_bits"] = _smiles_bits(candidate.get("smiles"))
        next_candidate["_scaffold_key"] = candidate.get("diversity_group") or _scaffold_key(str(candidate.get("smiles") or ""))
        next_candidate["_refresh_jitter"] = _refresh_jitter(candidate, refresh_token)
        next_candidate["quality_score"] = quality_score
        next_candidate["selection_bucket"] = _selection_bucket(next_candidate)
        next_candidate["selection_reasons"] = reasons
        annotated.append(next_candidate)
    return sorted(
        annotated,
        key=lambda item: (
            float(item["quality_score"]) + float(item.get("_refresh_jitter") or 0) * 2.8,
            float(item["score"]) + float(item.get("_refresh_jitter") or 0),
        ),
        reverse=True,
    )


def _refresh_jitter(candidate: dict[str, Any], refresh_token: str | None) -> float:
    if not refresh_token:
        return 0.0
    key = "|".join(
        [
            str(refresh_token),
            str(candidate.get("smiles") or ""),
            str(candidate.get("transform_title") or ""),
            str(candidate.get("source_molecule_id") or ""),
        ]
    )
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]
    return int(digest, 16) / float(0xFFFFFFFFFFFF)


def _canonical_smiles_values(smiles_values: list[str]) -> set[str]:
    canonical: set[str] = set()
    for smiles in smiles_values:
        mol = Chem.MolFromSmiles(str(smiles or ""))
        if mol is not None:
            canonical.add(Chem.MolToSmiles(mol, canonical=True))
    return canonical


def _exclude_previous_designs(candidates: list[dict[str, Any]], excluded_smiles: set[str]) -> list[dict[str, Any]]:
    if not excluded_smiles:
        return candidates
    fresh_candidates = []
    for candidate in candidates:
        mol = Chem.MolFromSmiles(str(candidate.get("smiles") or ""))
        if mol is None:
            continue
        canonical = Chem.MolToSmiles(mol, canonical=True)
        if canonical not in excluded_smiles:
            fresh_candidates.append(candidate)
    return fresh_candidates


def _select_recommendation_portfolio(candidates: list[dict[str, Any]], count: int) -> list[dict[str, Any]]:
    if count <= 0:
        return []
    if len(candidates) <= count:
        return candidates

    quality_pool = [candidate for candidate in candidates if candidate["quality_score"] >= 55]
    pool = quality_pool if len(quality_pool) >= min(count, 8) else candidates
    selected: list[dict[str, Any]] = []
    selected_smiles: set[str] = set()
    transform_counts: dict[str, int] = {}
    seed_counts: dict[int, int] = {}
    goal_counts: dict[str, int] = {}
    scaffold_counts: dict[str, int] = {}
    bucket_counts: dict[str, int] = {}
    transform_cap = max(1, count // 8)
    seed_cap = max(2, count // 6)
    scaffold_cap = max(3, count // 5)

    def would_exceed_caps(candidate: dict[str, Any]) -> bool:
        transform = str(candidate.get("transform_title") or "unknown")
        seed_id = int(candidate.get("source_molecule_id") or -1)
        scaffold = str(candidate.get("_scaffold_key") or candidate.get("diversity_group") or "unknown")
        return (
            transform_counts.get(transform, 0) >= transform_cap
            or seed_counts.get(seed_id, 0) >= seed_cap
            or scaffold_counts.get(scaffold, 0) >= scaffold_cap
        )

    def would_exceed_transform_cap(candidate: dict[str, Any]) -> bool:
        transform = str(candidate.get("transform_title") or "unknown")
        return transform_counts.get(transform, 0) >= transform_cap

    def add(candidate: dict[str, Any], reason: str | None = None, enforce_caps: bool = False) -> bool:
        smiles = candidate["smiles"]
        if smiles in selected_smiles:
            return False
        if enforce_caps and would_exceed_caps(candidate):
            return False
        selected_candidate = {**candidate}
        if reason:
            existing_reasons = list(selected_candidate.get("selection_reasons") or [])
            if reason not in existing_reasons:
                selected_candidate["selection_reasons"] = [reason, *existing_reasons][:4]
        selected.append(selected_candidate)
        selected_smiles.add(smiles)
        transform = str(candidate.get("transform_title") or "unknown")
        goal = str(candidate.get("property_goal") or "unknown")
        seed_id = int(candidate.get("source_molecule_id") or -1)
        scaffold = str(candidate.get("_scaffold_key") or candidate.get("diversity_group") or "unknown")
        bucket = str(candidate.get("selection_bucket") or "exploratory")
        transform_counts[transform] = transform_counts.get(transform, 0) + 1
        seed_counts[seed_id] = seed_counts.get(seed_id, 0) + 1
        goal_counts[goal] = goal_counts.get(goal, 0) + 1
        scaffold_counts[scaffold] = scaffold_counts.get(scaffold, 0) + 1
        bucket_counts[bucket] = bucket_counts.get(bucket, 0) + 1
        return True

    # Anchor the list with strongest overall ideas and one representative from each useful design bucket.
    for candidate in pool[: max(1, min(3, count // 5 or 1))]:
        add(candidate, "Top objective fit", enforce_caps=True)
        if len(selected) >= count:
            return selected

    for bucket in DIVERSITY_SELECTION_BUCKETS:
        if len(selected) >= count:
            return selected
        bucket_candidates = [
            candidate
            for candidate in pool
            if candidate["smiles"] not in selected_smiles and candidate.get("selection_bucket") == bucket
        ]
        match = max(
            bucket_candidates,
            key=lambda candidate: float(candidate.get("quality_score") or 0) + float(candidate.get("_refresh_jitter") or 0) * 6.0,
            default=None,
        )
        if match:
            add(match, f"{_bucket_reason(bucket)} representative", enforce_caps=True)

    while len(selected) < count:
        best_candidate = None
        best_value = -1_000_000.0
        for candidate in pool:
            if candidate["smiles"] in selected_smiles:
                continue
            transform = str(candidate.get("transform_title") or "unknown")
            goal = str(candidate.get("property_goal") or "unknown")
            seed_id = int(candidate.get("source_molecule_id") or -1)
            scaffold = str(candidate.get("_scaffold_key") or candidate.get("diversity_group") or "unknown")
            bucket = str(candidate.get("selection_bucket") or "exploratory")
            if transform_counts.get(transform, 0) >= transform_cap:
                continue
            if seed_counts.get(seed_id, 0) >= seed_cap:
                continue
            if scaffold_counts.get(scaffold, 0) >= scaffold_cap:
                continue
            min_distance = _min_distance_to_selected(candidate, selected)
            diversity_penalty = (
                transform_counts.get(transform, 0) * 11.0
                + seed_counts.get(seed_id, 0) * 6.0
                + goal_counts.get(goal, 0) * 3.0
                + scaffold_counts.get(scaffold, 0) * 10.0
                + bucket_counts.get(bucket, 0) * 1.5
            )
            novelty_bonus = float(candidate.get("novelty_score") or 0) * 9.0
            refresh_bonus = float(candidate.get("_refresh_jitter") or 0) * 14.0
            value = float(candidate["quality_score"]) * 0.74 + float(candidate["score"]) * 0.14 + min_distance * 30.0 + novelty_bonus + refresh_bonus - diversity_penalty
            if value > best_value:
                best_value = value
                best_candidate = candidate
        if best_candidate is None:
            break
        add(best_candidate, "Fingerprint-diverse pick")

    for candidate in candidates:
        if len(selected) >= count:
            break
        add(candidate, "Backfilled high score", enforce_caps=True)

    for candidate in candidates:
        if len(selected) >= count:
            break
        if would_exceed_transform_cap(candidate):
            continue
        add(candidate, "Backfilled transform-diverse score")

    for candidate in candidates:
        if len(selected) >= count:
            break
        add(candidate, "Backfilled high score")

    return sorted(selected, key=lambda item: (item["quality_score"], item["score"]), reverse=True)


def _quality_score(candidate: dict[str, Any]) -> tuple[float, list[str]]:
    score = float(candidate.get("score") or 0)
    quality = score * 0.48
    reasons = []

    feasibility = candidate.get("synthetic_feasibility") or {}
    feasibility_score = float(feasibility.get("score") or 0)
    quality += feasibility_score * 14.0
    if feasibility.get("level") == "easy":
        quality += 4.0
        reasons.append("Easy synthesis")
    elif feasibility_score < 0.45:
        quality -= 6.0

    prediction_bundle = candidate.get("property_predictions") or {}
    plugins = prediction_bundle.get("plugins") or []
    favorable_plugins = sum(1 for plugin in plugins if plugin.get("level") == "favorable")
    risk_plugins = sum(1 for plugin in plugins if plugin.get("level") == "risk")
    quality += favorable_plugins * 1.6
    quality -= risk_plugins * 6.0
    if prediction_bundle.get("overall_level") == "favorable":
        quality += 4.0
        reasons.append("Favorable property panel")
    elif prediction_bundle.get("overall_level") == "risk":
        quality -= 8.0

    alerts = candidate.get("alerts") or []
    high_alerts = sum(1 for alert in alerts if alert.get("severity") == "high")
    medium_alerts = sum(1 for alert in alerts if alert.get("severity") == "medium")
    quality -= high_alerts * 12.0 + medium_alerts * 5.0
    if not high_alerts and not medium_alerts:
        quality += 4.0
        reasons.append("No major alerts")

    deltas = candidate.get("descriptor_deltas") or {}
    if (deltas.get("logp") or 0) < -0.15:
        quality += 2.5
        reasons.append("Lower LogP")
    if (deltas.get("mol_weight") or 0) < -8:
        quality += 2.0
        reasons.append("Lower MW")
    if (deltas.get("tpsa") or 0) > 4:
        quality += 1.5
        reasons.append("Added polarity")
    if (deltas.get("hbd") or 0) > 0 and (deltas.get("tpsa") or 0) > 25:
        quality -= 3.0

    novelty = float(candidate.get("novelty_score") or 0)
    quality += min(7.0, novelty * 12.0)
    if novelty >= 0.32:
        reasons.append("Novel vector")

    goal = str(candidate.get("property_goal") or "").lower()
    transform = str(candidate.get("transform_title") or "").lower()
    if any(keyword in f"{goal} {transform}" for keyword in ("two-site", "shape", "electronics", "occupancy", "potency vector", "sp3")):
        quality += 3.5
        reasons.append("High-information SAR")

    preference_adjustment = float(candidate.get("preference_adjustment") or 0)
    if preference_adjustment > 0:
        reasons.append("Matches feedback")
    quality += max(-8.0, min(8.0, preference_adjustment * 0.6))

    if not reasons:
        reasons.append("Balanced score")
    return round(max(1.0, min(99.0, quality)), 1), reasons[:4]


def _selection_bucket(candidate: dict[str, Any]) -> str:
    alerts = candidate.get("alerts") or []
    has_major_alert = any(alert.get("severity") in {"high", "medium"} for alert in alerts)
    if candidate.get("preference_adjustment", 0) > 0:
        return "feedback_match"
    if _is_high_information_candidate(candidate) and not has_major_alert:
        return "novel_vector"
    if candidate.get("synthetic_feasibility", {}).get("level") == "easy" and not has_major_alert:
        return "easy_make"
    if (candidate.get("property_predictions") or {}).get("overall_level") == "favorable":
        return "low_risk"
    if _safe_float((candidate.get("descriptor_deltas") or {}).get("logp")) < -0.2:
        return "property_gain"
    return "exploratory"


def _is_high_information_candidate(candidate: dict[str, Any]) -> bool:
    novelty = float(candidate.get("novelty_score") or 0)
    text = f"{candidate.get('transform_title') or ''} {candidate.get('property_goal') or ''}".lower()
    return novelty >= 0.24 or (
        novelty >= 0.17
        and any(keyword in text for keyword in ("two-site", "cyclopropyl", "trifluoromethyl", "shape", "electronics", "potency vector", "occupancy"))
    )


def _bucket_reason(bucket: str) -> str:
    return {
        "easy_make": "Easy make",
        "low_risk": "Low risk",
        "property_gain": "Property rescue",
        "novel_vector": "Novel vector",
        "feedback_match": "Feedback match",
        "exploratory": "Exploratory",
    }.get(bucket, "Portfolio")


def _min_distance_to_selected(candidate: dict[str, Any], selected: list[dict[str, Any]]) -> float:
    if not selected:
        return 1.0
    bits = candidate.get("_fp_bits") or _smiles_bits(candidate.get("smiles"))
    nearest = max(
        (_tanimoto_bits(bits, selected_candidate.get("_fp_bits") or _smiles_bits(selected_candidate.get("smiles"))) for selected_candidate in selected),
        default=0.0,
    )
    return max(0.0, 1.0 - nearest)


def _portfolio_metrics(selected: list[dict[str, Any]]) -> dict[str, Any]:
    if not selected:
        return {
            "scaffold_count": 0,
            "avg_novelty": 0,
            "avg_pairwise_distance": 0,
        }
    scaffolds = {str(candidate.get("diversity_group") or "unknown") for candidate in selected}
    novelty_values = [float(candidate.get("novelty_score") or 0) for candidate in selected]
    pairwise_distances = []
    for index, candidate in enumerate(selected):
        bits = candidate.get("_fp_bits") or _smiles_bits(candidate.get("smiles"))
        for other in selected[index + 1 :]:
            other_bits = other.get("_fp_bits") or _smiles_bits(other.get("smiles"))
            pairwise_distances.append(1.0 - _tanimoto_bits(bits, other_bits))
    return {
        "scaffold_count": len(scaffolds),
        "avg_novelty": round(sum(novelty_values) / len(novelty_values), 3),
        "avg_pairwise_distance": round(sum(pairwise_distances) / len(pairwise_distances), 3) if pairwise_distances else 0,
    }


def _bucket_counts(selected: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for candidate in selected:
        bucket = str(candidate.get("selection_bucket") or "exploratory")
        counts[bucket] = counts.get(bucket, 0) + 1
    return counts


def _strip_internal_candidate(candidate: dict[str, Any]) -> dict[str, Any]:
    stripped = {key: value for key, value in candidate.items() if not key.startswith("_")}
    return stripped


def _safe_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _property_value(molecule: dict[str, Any], column: str | None) -> Any:
    if not column:
        return None
    properties = molecule.get("properties", {})
    if column in properties:
        return properties[column]
    lowered = {str(key).lower(): value for key, value in properties.items()}
    return lowered.get(column.lower())


def _parse_number(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        if math.isnan(value):
            return None
        return float(value)
    match = re.search(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", str(value).replace(",", ""))
    return float(match.group(0)) if match else None


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:32] or "analog"
