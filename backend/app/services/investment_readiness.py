from __future__ import annotations

from collections import Counter
from typing import Any

from app.services.column_inference import infer_assay_columns
from app.services.sar_summary import generate_sar_summary


def build_investment_readiness(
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
    potency_coverage = _column_coverage(molecules, potency_column)
    matched_pair_count = _matched_pair_count(molecules, potency_column, admet_columns)
    cluster_count = len({molecule.get("cluster_id") for molecule in molecules if molecule.get("cluster_id") is not None})
    report_count = sum(1 for entry in timeline if _looks_like_report(entry))
    proposal_count = _proposal_recommendation_count(timeline)
    feedback_counts = Counter(str(item.get("feedback", "")).lower() for item in feedback)
    commercial_count = sum(int(catalog.get("compound_count") or 0) for catalog in commercial_catalogs)
    clean_property_fraction = _clean_property_fraction(molecules)

    context = {
        "molecule_count": len(molecules),
        "cluster_count": cluster_count,
        "potency_column": potency_column,
        "potency_coverage": potency_coverage,
        "admet_columns": admet_columns,
        "matched_pair_count": matched_pair_count,
        "report_count": report_count,
        "proposal_count": proposal_count,
        "feedback_count": len(feedback),
        "like_count": feedback_counts.get("like", 0),
        "dislike_count": feedback_counts.get("dislike", 0),
        "commercial_catalog_count": len(commercial_catalogs),
        "commercial_compound_count": commercial_count,
        "decision_count": len(timeline),
        "clean_property_fraction": clean_property_fraction,
    }

    dimensions = [
        _validation_dimension(context),
        _product_dimension(context),
        _moat_dimension(context),
        _business_dimension(context),
        _execution_dimension(context),
    ]
    score = round(sum(item["score"] for item in dimensions) / len(dimensions)) if dimensions else 0

    return {
        "score": score,
        "stage": _stage(score),
        "summary": _summary(score, context),
        "dimensions": dimensions,
        "investor_objections": _investor_objections(context),
        "next_actions": _next_actions(dimensions, context),
        "evidence_assets": _evidence_assets(context),
        "metadata": {
            "method": (
                "Rule-based investment readiness score across validation evidence, workflow completeness, moat, "
                "business packaging, and execution risk. It uses uploaded assay coverage, SAR signal, project memory, "
                "design feedback, commercial analog catalogs, and report artifacts."
            ),
            **context,
        },
    }


def _validation_dimension(context: dict[str, Any]) -> dict[str, Any]:
    score = 0
    evidence = []
    gaps = []
    actions = []
    if context["potency_column"]:
        score += min(35, round(context["potency_coverage"] * 35))
        evidence.append(f"{context['potency_column']} detected with {round(context['potency_coverage'] * 100)}% compound coverage.")
    else:
        gaps.append("No potency endpoint is locked.")
        actions.append("Upload measured potency values or map the correct assay column.")
    if context["admet_columns"]:
        score += min(15, 5 + len(context["admet_columns"]) * 3)
        evidence.append(f"{len(context['admet_columns'])} ADMET/developability column(s) detected.")
    else:
        gaps.append("No ADMET trade-off evidence is attached.")
        actions.append("Add clearance, solubility, permeability, hERG, or logD measurements.")
    if context["matched_pair_count"]:
        score += min(30, 10 + context["matched_pair_count"] * 3)
        evidence.append(f"{context['matched_pair_count']} matched-pair SAR evidence row(s) generated.")
    else:
        gaps.append("No matched-pair SAR trend has been demonstrated yet.")
        actions.append("Run SAR on a denser analog series or lower the fold-change threshold for exploratory review.")
    if context["report_count"]:
        score += 15
        evidence.append(f"{context['report_count']} briefing/proposal artifact(s) recorded.")
    else:
        gaps.append("No investor-readable evidence artifact has been generated.")
        actions.append("Generate the briefing and next-round design proposal reports.")
    return _dimension("validation", "Validation evidence", score, evidence, gaps, actions)


def _product_dimension(context: dict[str, Any]) -> dict[str, Any]:
    score = 0
    evidence = []
    gaps = []
    actions = []
    if context["molecule_count"]:
        score += min(20, 5 + context["molecule_count"] // 5)
        evidence.append(f"{context['molecule_count']} compounds loaded into a repeatable project workspace.")
    else:
        gaps.append("No compounds are loaded.")
        actions.append("Create a project and import a seed SAR dataset.")
    if context["cluster_count"]:
        score += min(15, 5 + context["cluster_count"] * 2)
        evidence.append(f"{context['cluster_count']} chemical series/cluster(s) are mapped.")
    else:
        gaps.append("Chemical series structure is not visible.")
        actions.append("Cluster uploaded compounds and review series representatives.")
    if context["potency_column"]:
        score += 15
    if context["proposal_count"]:
        score += min(20, 10 + context["proposal_count"] // 4)
        evidence.append(f"{context['proposal_count']} next-round make/test recommendation(s) have been packaged.")
    else:
        gaps.append("No prioritized make/test list has been packaged.")
        actions.append("Generate next-round designs with explicit objectives and constraints.")
    if context["commercial_catalog_count"]:
        score += 15
        evidence.append(f"{context['commercial_catalog_count']} commercial catalog(s) connected for buyable analog search.")
    else:
        gaps.append("Make/buy optionality is not proven.")
        actions.append("Upload an Enamine REAL or vendor catalog and search close analogs.")
    if context["feedback_count"]:
        score += 15
        evidence.append(f"{context['feedback_count']} chemist feedback signal(s) are feeding the design loop.")
    else:
        gaps.append("The agent has not learned from project-specific choices.")
        actions.append("Like/reject recommendations to create a preference trail.")
    return _dimension("product", "Product workflow", score, evidence, gaps, actions)


def _moat_dimension(context: dict[str, Any]) -> dict[str, Any]:
    score = 0
    evidence = []
    gaps = []
    actions = []
    if context["molecule_count"] >= 50:
        score += 20
        evidence.append("Dataset size is large enough to show portfolio-level triage.")
    elif context["molecule_count"]:
        score += 8
        gaps.append("Dataset is still small for a defensible benchmark.")
        actions.append("Add competitor, patent, or internal project compounds to increase evidence density.")
    if context["feedback_count"]:
        score += min(25, 10 + context["feedback_count"] * 3)
        evidence.append("Preference memory creates project-specific behavior that is harder to copy.")
    else:
        gaps.append("No proprietary preference memory exists yet.")
    if context["commercial_compound_count"]:
        score += min(20, 8 + context["commercial_compound_count"] // 5000)
        evidence.append(f"{context['commercial_compound_count']:,} vendor compounds are searchable for analog optionality.")
    else:
        gaps.append("No external purchasable analog corpus is connected.")
    if context["matched_pair_count"]:
        score += min(20, 8 + context["matched_pair_count"] * 2)
        evidence.append("Matched-pair evidence links recommendations to observed SAR.")
    else:
        gaps.append("Recommendations are not yet tied to enough observed SAR deltas.")
    if context["decision_count"]:
        score += min(15, 5 + context["decision_count"] * 2)
        evidence.append("Decision logs preserve project-specific know-how.")
    else:
        gaps.append("Project decisions are not yet accumulating as an asset.")
    actions.append("Benchmark one historical program against a manual medchem workflow and record time saved.")
    return _dimension("moat", "Differentiation and moat", score, evidence, gaps, actions)


def _business_dimension(context: dict[str, Any]) -> dict[str, Any]:
    score = 0
    evidence = []
    gaps = []
    actions = []
    if context["report_count"]:
        score += 30
        evidence.append("Briefing/proposal outputs can support pharma pilot conversations.")
    else:
        gaps.append("Outputs are not yet packaged for buyers or investors.")
    if context["proposal_count"]:
        score += 25
        evidence.append("The tool produces a concrete next-round deliverable rather than only analysis.")
    else:
        gaps.append("The business value is not converted into a make/test deliverable.")
    if context["decision_count"] >= 3:
        score += 20
        evidence.append("Multiple project decisions show repeat usage and workflow pull.")
    elif context["decision_count"]:
        score += 10
    else:
        gaps.append("No usage history is visible.")
    if context["commercial_catalog_count"]:
        score += 15
        evidence.append("Commercial analog search supports a clear buy-versus-make workflow.")
    else:
        gaps.append("Procurement path is not visible.")
    if context["potency_column"] and context["admet_columns"]:
        score += 10
    actions.append("Convert one project into a pilot case study with baseline time, agent time, and validated outcome.")
    return _dimension("business", "Business readiness", score, evidence, gaps, actions)


def _execution_dimension(context: dict[str, Any]) -> dict[str, Any]:
    score = 0
    evidence = []
    gaps = []
    actions = []
    if context["clean_property_fraction"] >= 0.4:
        score += 25
        evidence.append(f"{round(context['clean_property_fraction'] * 100)}% of compounds sit inside core property comfort zones.")
    elif context["molecule_count"]:
        score += 10
        gaps.append("Many compounds carry property liabilities.")
        actions.append("Prioritize low-risk or easy-make recommendation views before broad exploration.")
    if context["admet_columns"]:
        score += 20
    else:
        gaps.append("Developability risk is only estimated by descriptors.")
    if context["proposal_count"]:
        score += 25
        evidence.append("Next-round designs include route and feasibility annotations.")
    else:
        gaps.append("Synthetic execution risk has not been turned into a route-backed plan.")
    if context["commercial_compound_count"]:
        score += 15
    if context["feedback_count"]:
        score += 15
    actions.append("Track selected designs through synthesis, assay, and result import as a closed loop.")
    return _dimension("execution", "Execution risk", score, evidence, gaps, actions)


def _dimension(
    identifier: str,
    label: str,
    score: int,
    evidence: list[str],
    gaps: list[str],
    actions: list[str],
) -> dict[str, Any]:
    normalized = max(0, min(100, score))
    return {
        "id": identifier,
        "label": label,
        "score": normalized,
        "level": _level(normalized),
        "evidence": evidence[:4],
        "gaps": gaps[:4],
        "actions": _dedupe(actions)[:3],
    }


def _matched_pair_count(molecules: list[dict[str, Any]], potency_column: str | None, admet_columns: list[str]) -> int:
    if not molecules or not potency_column:
        return 0
    try:
        summary = generate_sar_summary(
            molecules=molecules,
            potency_column=potency_column,
            potency_direction="lower_is_better",
            admet_columns=admet_columns,
            min_fold_change=3.0,
        )
    except (KeyError, ValueError):
        return 0
    return int(summary.get("matched_pair_count") or 0)


def _column_coverage(molecules: list[dict[str, Any]], column: str | None) -> float:
    if not molecules or not column:
        return 0.0
    covered = sum(1 for molecule in molecules if _property_value(molecule, column) is not None)
    return covered / len(molecules)


def _property_value(molecule: dict[str, Any], column: str) -> Any:
    properties = molecule.get("properties", {})
    if column in properties:
        return properties[column]
    lowered = {str(key).lower(): value for key, value in properties.items()}
    return lowered.get(column.lower())


def _proposal_recommendation_count(timeline: list[dict[str, Any]]) -> int:
    counts = []
    for entry in timeline:
        body = entry.get("body") or {}
        if isinstance(body, dict) and body.get("recommendation_count") is not None:
            counts.append(int(body.get("recommendation_count") or 0))
    return max(counts) if counts else 0


def _looks_like_report(entry: dict[str, Any]) -> bool:
    text = f"{entry.get('entry_type', '')} {entry.get('title', '')}".lower()
    return any(token in text for token in ("report", "briefing", "proposal"))


def _clean_property_fraction(molecules: list[dict[str, Any]]) -> float:
    if not molecules:
        return 0.0
    clean = 0
    for molecule in molecules:
        if (
            float(molecule.get("mol_weight") or 0) <= 500
            and float(molecule.get("logp") or 0) <= 5
            and float(molecule.get("hbd") or 0) <= 5
            and float(molecule.get("hba") or 0) <= 10
            and float(molecule.get("tpsa") or 0) <= 140
            and float(molecule.get("rotatable_bonds") or 0) <= 10
        ):
            clean += 1
    return clean / len(molecules)


def _investor_objections(context: dict[str, Any]) -> list[str]:
    objections = []
    if not context["potency_column"] or context["potency_coverage"] < 0.5:
        objections.append("Validation risk: the dataset does not yet show enough measured potency coverage.")
    if not context["matched_pair_count"]:
        objections.append("Scientific proof risk: recommendations need stronger observed SAR evidence.")
    if not context["feedback_count"]:
        objections.append("Moat risk: the agent has no project-specific preference memory yet.")
    if not context["commercial_compound_count"]:
        objections.append("Execution risk: make/buy optionality is not demonstrated with a vendor catalog.")
    if not context["report_count"]:
        objections.append("Sales risk: the workflow is not packaged into a buyer-ready evidence artifact.")
    if context["molecule_count"] < 25:
        objections.append("Benchmark risk: the demo dataset may be too small to prove repeatability.")
    return objections[:5] or ["Primary objection is now likely external validation: import wet-lab results from the next make/test cycle."]


def _next_actions(dimensions: list[dict[str, Any]], context: dict[str, Any]) -> list[str]:
    actions = []
    for dimension in sorted(dimensions, key=lambda item: item["score"]):
        actions.extend(dimension["actions"])
    if context["proposal_count"] and context["matched_pair_count"]:
        actions.append("Package the generated proposal with one measured before/after result as a pilot case study.")
    return _dedupe(actions)[:6]


def _evidence_assets(context: dict[str, Any]) -> list[str]:
    assets = []
    if context["potency_column"]:
        assets.append("Endpoint inference and potency coverage summary")
    if context["matched_pair_count"]:
        assets.append("Matched-pair SAR evidence table")
    if context["proposal_count"]:
        assets.append("Ranked next-round make/test proposal")
    if context["commercial_compound_count"]:
        assets.append("Commercial analog search corpus")
    if context["feedback_count"]:
        assets.append("Chemist feedback preference memory")
    if context["report_count"]:
        assets.append("Exportable Markdown/DOCX investor briefing")
    return assets or ["Upload assay-backed compounds to create the first evidence asset."]


def _summary(score: int, context: dict[str, Any]) -> str:
    if score >= 80:
        return "Strong pilot-ready evidence pack; focus the next ask on external validation and repeatability."
    if score >= 60:
        return "Promising workflow proof; add tighter validation and a packaged customer pilot story."
    if score >= 40:
        return "Useful technical demo; investor concerns will likely center on validation, moat, and buyer pull."
    if context["molecule_count"]:
        return "Early project workspace; load assay evidence and generate reports before fundraising conversations."
    return "No active evidence pack yet; start by importing a measured SAR dataset."


def _stage(score: int) -> str:
    if score >= 80:
        return "Pilot-ready"
    if score >= 60:
        return "Investor demo"
    if score >= 40:
        return "Technical proof"
    return "Data setup"


def _level(score: int) -> str:
    if score >= 75:
        return "strong"
    if score >= 50:
        return "developing"
    if score >= 25:
        return "thin"
    return "missing"


def _dedupe(items: list[str]) -> list[str]:
    seen = set()
    output = []
    for item in items:
        if item not in seen:
            output.append(item)
            seen.add(item)
    return output
