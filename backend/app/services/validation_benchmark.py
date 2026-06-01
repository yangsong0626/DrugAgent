from __future__ import annotations

from collections import Counter
from typing import Any

from app.services.column_inference import infer_assay_columns
from app.services.sar_summary import generate_sar_summary


def build_validation_benchmark(
    molecules: list[dict[str, Any]],
    timeline: list[dict[str, Any]] | None = None,
    feedback: list[dict[str, Any]] | None = None,
    commercial_catalogs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    timeline = timeline or []
    feedback = feedback or []
    commercial_catalogs = commercial_catalogs or []

    columns = infer_assay_columns(molecules) if molecules else {}
    potency_column = columns.get("recommended_potency_column")
    admet_columns = columns.get("recommended_admet_columns", [])
    potency_count = _numeric_coverage_count(molecules, potency_column)
    potency_coverage = potency_count / len(molecules) if molecules else 0.0
    admet_coverage = _average_column_coverage(molecules, admet_columns)
    cluster_sizes = Counter(molecule.get("cluster_id") for molecule in molecules if molecule.get("cluster_id") is not None)
    dense_cluster_count = sum(1 for cluster_id, size in cluster_sizes.items() if cluster_id is not None and size >= 6)
    sar = _sar_snapshot(molecules, potency_column, admet_columns)
    matched_pair_count = int(sar.get("matched_pair_count") or 0)
    report_count = sum(1 for entry in timeline if _looks_like_report(entry))
    recommendation_count = _recommendation_count(timeline)
    feedback_count = len(feedback)
    commercial_compound_count = sum(int(catalog.get("compound_count") or 0) for catalog in commercial_catalogs)

    context = {
        "compound_count": len(molecules),
        "potency_column": potency_column,
        "potency_count": potency_count,
        "potency_coverage": potency_coverage,
        "admet_columns": admet_columns,
        "admet_coverage": admet_coverage,
        "cluster_count": len(cluster_sizes),
        "dense_cluster_count": dense_cluster_count,
        "matched_pair_count": matched_pair_count,
        "report_count": report_count,
        "recommendation_count": recommendation_count,
        "feedback_count": feedback_count,
        "commercial_catalog_count": len(commercial_catalogs),
        "commercial_compound_count": commercial_compound_count,
    }

    protocols = [
        _retrospective_holdout_protocol(context),
        _matched_pair_protocol(context),
        _developability_protocol(context),
        _human_feedback_protocol(context),
        _make_buy_protocol(context),
    ]
    score = round(sum(protocol["score"] for protocol in protocols) / len(protocols)) if protocols else 0

    return {
        "score": score,
        "level": _level(score),
        "summary": _summary(score, context),
        "protocols": protocols,
        "current_claims": _current_claims(context),
        "blocked_claims": _blocked_claims(context),
        "next_actions": _next_actions(protocols, context),
        "benchmark_plan": _benchmark_plan(context),
        "metadata": {
            "method": (
                "Validation readiness score for a medchem recommendation product. It checks whether the current "
                "project can support retrospective holdout tests, matched-pair directionality checks, ADMET trade-off "
                "analysis, human preference calibration, and make/buy grounding."
            ),
            **context,
        },
    }


def _retrospective_holdout_protocol(context: dict[str, Any]) -> dict[str, Any]:
    score = 0
    evidence = []
    gaps = []
    actions = []
    if context["potency_column"]:
        score += min(30, round(context["potency_coverage"] * 30))
        evidence.append(f"{context['potency_count']} compounds have numeric {context['potency_column']} values.")
    else:
        gaps.append("No potency endpoint is available for a retrospective holdout.")
        actions.append("Map or upload a measured potency column.")

    if context["potency_count"] >= 30:
        score += 30
        evidence.append("Enough potency rows exist for a first top-k recovery benchmark.")
    else:
        gaps.append("Fewer than 30 potency-backed compounds are available.")
        actions.append("Add historical analogs until at least 30 compounds have measured potency.")

    if context["dense_cluster_count"] >= 2:
        score += 25
        evidence.append(f"{context['dense_cluster_count']} dense chemical series can support within-series holdouts.")
    elif context["cluster_count"]:
        score += 10
        gaps.append("Series are present, but most are too sparse for fair leave-series evaluation.")
        actions.append("Add more analogs per scaffold or benchmark only the densest series.")
    else:
        gaps.append("No clustered chemical series are available.")

    if context["report_count"]:
        score += 15
        evidence.append("A generated report can capture benchmark assumptions and results.")
    else:
        actions.append("Generate a benchmark report once the holdout run is complete.")

    return _protocol(
        "retrospective_holdout",
        "Retrospective holdout",
        score,
        evidence,
        gaps,
        actions,
        "30 potency rows and at least 2 dense series.",
    )


def _matched_pair_protocol(context: dict[str, Any]) -> dict[str, Any]:
    score = min(70, context["matched_pair_count"] * 8)
    evidence = []
    gaps = []
    actions = []
    if context["matched_pair_count"]:
        evidence.append(f"{context['matched_pair_count']} matched-pair SAR rows can test whether recommendations follow observed SAR.")
    else:
        gaps.append("No matched-pair evidence is available.")
        actions.append("Run SAR on a denser analog series or lower the exploratory fold-change threshold.")
    if context["matched_pair_count"] >= 8:
        score += 30
        evidence.append("Matched-pair evidence is dense enough for a directionality sanity check.")
    else:
        gaps.append("Matched-pair count is below the target of 8.")
    return _protocol(
        "matched_pair_directionality",
        "Matched-pair directionality",
        score,
        evidence,
        gaps,
        actions,
        "8 matched-pair rows with measured potency.",
    )


def _developability_protocol(context: dict[str, Any]) -> dict[str, Any]:
    score = 0
    evidence = []
    gaps = []
    actions = []
    if context["admet_columns"]:
        score += min(45, 15 + len(context["admet_columns"]) * 10)
        evidence.append(f"{len(context['admet_columns'])} ADMET/developability column(s) detected.")
        if len(context["admet_columns"]) < 2:
            gaps.append("Only one measured ADMET endpoint is available.")
            actions.append("Add at least one orthogonal developability endpoint such as solubility, permeability, hERG, or logD.")
    else:
        gaps.append("No measured ADMET endpoint is available.")
        actions.append("Add clearance, solubility, permeability, hERG, or logD data.")
    if context["admet_coverage"] >= 0.6:
        score += 35
        evidence.append(f"Average ADMET coverage is {round(context['admet_coverage'] * 100)}%.")
    elif context["admet_columns"]:
        score += round(context["admet_coverage"] * 25)
        gaps.append("ADMET columns are present but sparse.")
        actions.append("Backfill ADMET values for the main analog series.")
    if context["matched_pair_count"]:
        score += 20
        evidence.append("Matched pairs can connect potency gains to developability trade-offs.")
    if len(context["admet_columns"]) < 2:
        score = min(score, 70)
    return _protocol(
        "developability_tradeoff",
        "Developability trade-off",
        score,
        evidence,
        gaps,
        actions,
        "At least 2 ADMET columns with 60% average coverage.",
    )


def _human_feedback_protocol(context: dict[str, Any]) -> dict[str, Any]:
    score = min(55, context["feedback_count"] * 10) + min(25, context["recommendation_count"] // 2)
    evidence = []
    gaps = []
    actions = []
    if context["recommendation_count"]:
        evidence.append(f"{context['recommendation_count']} recommendation(s) are captured in project history.")
    else:
        gaps.append("No recommendation set has been logged.")
        actions.append("Generate next-round designs and save the proposal to the project timeline.")
    if context["feedback_count"]:
        evidence.append(f"{context['feedback_count']} chemist feedback signal(s) can calibrate preference fit.")
    else:
        gaps.append("No like/reject feedback exists yet.")
        actions.append("Have a chemist accept or reject at least 5 recommendations.")
    if context["feedback_count"] >= 5:
        score += 20
    return _protocol(
        "human_preference_calibration",
        "Human preference calibration",
        score,
        evidence,
        gaps,
        actions,
        "One saved recommendation set and 5 chemist feedback signals.",
    )


def _make_buy_protocol(context: dict[str, Any]) -> dict[str, Any]:
    score = 0
    evidence = []
    gaps = []
    actions = []
    if context["commercial_catalog_count"]:
        score += 40
        evidence.append(f"{context['commercial_catalog_count']} commercial catalog(s) are connected.")
    else:
        gaps.append("No commercial catalog is connected.")
        actions.append("Upload an Enamine REAL or vendor SMILES/CXSMILES catalog.")
    if context["commercial_compound_count"]:
        score += min(45, 15 + context["commercial_compound_count"] // 1000)
        evidence.append(f"{context['commercial_compound_count']:,} purchasable compounds are searchable.")
    if context["recommendation_count"]:
        score += 15
        evidence.append("Recommendations can be audited against purchasable analog alternatives.")
    return _protocol(
        "make_buy_grounding",
        "Make/buy grounding",
        score,
        evidence,
        gaps,
        actions,
        "A vendor catalog plus a saved next-round recommendation set.",
    )


def _protocol(
    protocol_id: str,
    label: str,
    score: int,
    evidence: list[str],
    gaps: list[str],
    actions: list[str],
    minimum_to_pass: str,
) -> dict[str, Any]:
    clipped = max(0, min(100, round(score)))
    status = "ready" if clipped >= 75 else "partial" if clipped >= 40 else "blocked"
    return {
        "id": protocol_id,
        "label": label,
        "status": status,
        "score": clipped,
        "minimum_to_pass": minimum_to_pass,
        "evidence": evidence,
        "gaps": gaps,
        "actions": actions,
    }


def _sar_snapshot(molecules: list[dict[str, Any]], potency_column: str | None, admet_columns: list[str]) -> dict[str, Any]:
    if not potency_column:
        return {}
    try:
        return generate_sar_summary(
            molecules=molecules,
            potency_column=potency_column,
            potency_direction="lower_is_better",
            admet_columns=admet_columns,
            min_fold_change=2.0,
        )
    except ValueError:
        return {}


def _current_claims(context: dict[str, Any]) -> list[str]:
    claims = [
        "Transparent RDKit descriptor, alert, and heuristic property triage is available for uploaded structures.",
    ]
    if context["potency_column"]:
        claims.append(f"The workspace can run assay-backed SAR around {context['potency_column']}.")
    if context["matched_pair_count"]:
        claims.append(f"{context['matched_pair_count']} observed matched-pair SAR examples can ground design rationale.")
    if context["commercial_compound_count"]:
        claims.append("Recommendations can be compared with purchasable commercial analogs.")
    if context["feedback_count"]:
        claims.append("Project-specific chemist feedback is captured and can influence future recommendations.")
    return claims


def _blocked_claims(context: dict[str, Any]) -> list[str]:
    blocked = []
    if context["potency_count"] < 30 or context["dense_cluster_count"] < 2:
        blocked.append("Do not claim predictive superiority over medicinal chemists until a retrospective holdout benchmark is run.")
    if len(context["admet_columns"]) < 2 or context["admet_coverage"] < 0.6:
        blocked.append("Do not claim validated ADMET optimization until measured developability endpoints are sufficiently covered.")
    if context["feedback_count"] < 5:
        blocked.append("Do not claim preference learning until multiple chemist decisions are captured.")
    blocked.append("Do not claim FEP, docking, or target-aware design without an explicit external modeling integration.")
    return blocked


def _next_actions(protocols: list[dict[str, Any]], context: dict[str, Any]) -> list[str]:
    actions = []
    for protocol in sorted(protocols, key=lambda item: item["score"]):
        for action in protocol["actions"]:
            if action not in actions:
                actions.append(action)
        if len(actions) >= 5:
            break
    if context["potency_count"] >= 30 and context["dense_cluster_count"] >= 2:
        actions.insert(0, "Run a time- or series-split holdout: hide the strongest compounds, generate recommendations from earlier analogs, then measure top-k recovery.")
    return actions[:6]


def _benchmark_plan(context: dict[str, Any]) -> list[str]:
    return [
        "Freeze a historical dataset with structures, potency, and available ADMET endpoints.",
        "Split by time when synthesis dates exist; otherwise use leave-series or leave-cluster splits.",
        "Generate next-round recommendations using only the training subset.",
        "Compare top-k recovery, matched-pair directionality, novelty, synthetic feasibility, and purchasable analog coverage against similarity and property-filter baselines.",
        "Export the run as a project report with assumptions, failures, and examples a chemist can audit.",
    ]


def _summary(score: int, context: dict[str, Any]) -> str:
    if score >= 75:
        return "This project has enough assay, SAR, feedback, and make/buy evidence to support a credible benchmark story."
    if score >= 45:
        return "This project can support a pilot validation narrative, but needs denser assay or feedback evidence before making strong predictive claims."
    if context["compound_count"]:
        return "This project is useful for triage demos, but the validation evidence is still too thin for strong buyer or investor claims."
    return "Upload a historical SAR dataset to start building validation evidence."


def _level(score: int) -> str:
    if score >= 75:
        return "benchmark-ready"
    if score >= 45:
        return "pilot-validation-ready"
    return "evidence-thin"


def _numeric_coverage_count(molecules: list[dict[str, Any]], column: str | None) -> int:
    if not column:
        return 0
    return sum(1 for molecule in molecules if _parse_number(_property_value(molecule, column)) is not None)


def _average_column_coverage(molecules: list[dict[str, Any]], columns: list[str]) -> float:
    if not molecules or not columns:
        return 0.0
    counts = [_numeric_coverage_count(molecules, column) / len(molecules) for column in columns]
    return sum(counts) / len(counts)


def _property_value(molecule: dict[str, Any], column: str | None) -> Any:
    if not column:
        return None
    properties = molecule.get("properties") or {}
    return properties.get(column, molecule.get(column))


def _parse_number(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _looks_like_report(entry: dict[str, Any]) -> bool:
    text = f"{entry.get('entry_type', '')} {entry.get('title', '')}".lower()
    return any(token in text for token in ("report", "briefing", "proposal"))


def _recommendation_count(timeline: list[dict[str, Any]]) -> int:
    count = 0
    for entry in timeline:
        body = entry.get("body") or {}
        if isinstance(body, dict):
            if isinstance(body.get("recommendations"), list):
                count += len(body["recommendations"])
            elif isinstance(body.get("recommendation_count"), int):
                count += int(body["recommendation_count"])
    return count
