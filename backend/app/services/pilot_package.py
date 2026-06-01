from __future__ import annotations

from typing import Any

from app.services.column_inference import infer_assay_columns


def build_pilot_package(
    molecules: list[dict[str, Any]],
    timeline: list[dict[str, Any]] | None = None,
    feedback: list[dict[str, Any]] | None = None,
    commercial_catalogs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    timeline = timeline or []
    feedback = feedback or []
    commercial_catalogs = commercial_catalogs or []
    inferred = infer_assay_columns(molecules) if molecules else {}
    context = {
        "compound_count": len(molecules),
        "series_count": len({molecule.get("cluster_id") for molecule in molecules if molecule.get("cluster_id") is not None}),
        "potency_column": inferred.get("recommended_potency_column"),
        "admet_columns": inferred.get("recommended_admet_columns", []),
        "decision_count": len(timeline),
        "feedback_count": len(feedback),
        "report_count": sum(1 for entry in timeline if _looks_like_report(entry)),
        "commercial_compound_count": sum(int(catalog.get("compound_count") or 0) for catalog in commercial_catalogs),
    }
    packages = [_biotech_package(context), _pharma_package(context), _cro_package(context)]
    recommended = max(packages, key=lambda item: item["fit_score"])
    return {
        "recommended_package_id": recommended["id"],
        "recommended_wedge": recommended["wedge"],
        "positioning": _positioning(context, recommended),
        "packages": packages,
        "red_flags": _red_flags(context),
        "discovery_questions": _discovery_questions(),
        "metadata": context,
    }


def _biotech_package(context: dict[str, Any]) -> dict[str, Any]:
    score = 45
    if context["potency_column"]:
        score += 12
    if context["admet_columns"]:
        score += 8
    if context["commercial_compound_count"]:
        score += 10
    if context["report_count"]:
        score += 10
    if context["compound_count"] < 25:
        score -= 8
    return _package(
        identifier="biotech_next_round",
        buyer="Biotech",
        wedge="48-hour next-round design package",
        fit_score=score,
        pain="Lean teams need a better next make/test decision, not another platform to manage.",
        promise="Turn the current SAR into a ranked synthesis and buyable-analog package that can be reviewed in one project meeting.",
        deliverables=[
            "Ranked 15-30 analog make/test list with SAR rationale",
            "Commercially available close analogs for fast buy-versus-make decisions",
            "Route and feasibility notes for each top design",
            "One-page investor or board update explaining the next experiment",
        ],
        success_metrics=[
            "Cuts next-round design meeting prep from days to hours",
            "At least 5 designs accepted by the project chemist",
            "At least 3 buyable analogs identified for immediate testing",
            "Clear go/no-go experiment list for the next assay cycle",
        ],
        buyer_objection="We already have a medchem consultant or CRO doing this.",
        counter="Position it as an acceleration package for that consultant/CRO, with a concrete output they can edit.",
        price_test="$5k-$25k per project pilot",
    )


def _pharma_package(context: dict[str, Any]) -> dict[str, Any]:
    score = 35
    if context["compound_count"] >= 50:
        score += 12
    if context["series_count"] >= 3:
        score += 8
    if context["report_count"]:
        score += 8
    if context["feedback_count"]:
        score += 6
    return _package(
        identifier="pharma_patent_sar",
        buyer="Large pharma",
        wedge="Patent-to-SAR competitive intelligence",
        fit_score=score,
        pain="Large pharma has internal modeling tools, but patent/example extraction and competitor SAR triage are still tedious.",
        promise="Convert competitor patents, public compounds, and internal assay snippets into a clean SAR intelligence brief.",
        deliverables=[
            "Patent or competitor compound extraction into a normalized SAR table",
            "Scaffold and matched-pair summary with evidence rows",
            "Competitor design-space and liability map",
            "Exportable Markdown/DOCX brief for project and BD teams",
        ],
        success_metrics=[
            "Reduces patent triage time on one target family by 50% or more",
            "Recovers key SAR trends a human reviewer agrees with",
            "Fits existing review workflow without touching sensitive registry data",
            "Produces a reusable intelligence brief for project leadership",
        ],
        buyer_objection="We already have CADD and informatics teams.",
        counter="Do not pitch general AI discovery. Pitch a narrow intelligence workflow that makes their existing teams faster.",
        price_test="$25k-$75k evaluation for one patent family or target program",
    )


def _cro_package(context: dict[str, Any]) -> dict[str, Any]:
    score = 40
    if context["commercial_compound_count"]:
        score += 10
    if context["report_count"]:
        score += 8
    if context["feedback_count"]:
        score += 8
    if context["admet_columns"]:
        score += 6
    return _package(
        identifier="cro_delivery_copilot",
        buyer="CRO or medchem consultant",
        wedge="MedChem delivery copilot",
        fit_score=score,
        pain="Service teams need to deliver sharper design rationales and reports faster across many client projects.",
        promise="Generate editable design packages, buyable analog lists, and client-ready rationale drafts for consultants.",
        deliverables=[
            "Client-ready next-round recommendation draft",
            "Analog prioritization table with feasibility and property risk",
            "Commercial analog search summary",
            "Reusable report template for recurring client updates",
        ],
        success_metrics=[
            "Saves 3-6 hours per client update",
            "Improves consistency of SAR rationale across project teams",
            "Adds buyable analog options to every design review",
            "Increases consultant throughput without changing client data systems",
        ],
        buyer_objection="Our scientific judgment is the product, not software.",
        counter="Pitch it as draft generation and evidence organization, keeping the consultant as the final scientific owner.",
        price_test="$500-$2k per seat per month or project-based bundled pricing",
    )


def _package(
    identifier: str,
    buyer: str,
    wedge: str,
    fit_score: int,
    pain: str,
    promise: str,
    deliverables: list[str],
    success_metrics: list[str],
    buyer_objection: str,
    counter: str,
    price_test: str,
) -> dict[str, Any]:
    return {
        "id": identifier,
        "buyer": buyer,
        "wedge": wedge,
        "fit_score": max(0, min(100, fit_score)),
        "pain": pain,
        "promise": promise,
        "deliverables": deliverables,
        "success_metrics": success_metrics,
        "buyer_objection": buyer_objection,
        "counter": counter,
        "price_test": price_test,
        "sales_motion": _sales_motion(identifier),
    }


def _sales_motion(identifier: str) -> list[str]:
    if identifier == "pharma_patent_sar":
        return [
            "Ask for one public patent family or non-confidential target area.",
            "Run the workflow offline and return a de-identified intelligence brief.",
            "Only discuss internal data integration after the first reviewer says the brief is useful.",
        ]
    if identifier == "cro_delivery_copilot":
        return [
            "Start with one recently delivered client update.",
            "Recreate the update with the tool and compare time, completeness, and edit burden.",
            "Offer a workflow license only after the consultant sees repeatable drafting value.",
        ]
    return [
        "Ask for one stalled or upcoming next-round design decision.",
        "Deliver a package in 48 hours with no platform onboarding.",
        "Use chemist acceptance of recommendations as the first success metric.",
    ]


def _positioning(context: dict[str, Any], recommended: dict[str, Any]) -> str:
    endpoint = context["potency_column"] or "the selected potency endpoint"
    if recommended["id"] == "pharma_patent_sar":
        return (
            "Lead with a narrow intelligence workflow, not an AI discovery platform. "
            f"Use {endpoint}, scaffold evidence, and exportable reports to prove reviewer time saved."
        )
    if recommended["id"] == "cro_delivery_copilot":
        return (
            "Lead with faster client deliverables. The user keeps scientific ownership while the tool prepares "
            "tables, rationale, analog options, and report drafts."
        )
    return (
        "Lead with a concrete next experiment. Sell the 48-hour package first, then convert repeated projects "
        "into software usage once the team trusts the recommendations."
    )


def _red_flags(context: dict[str, Any]) -> list[str]:
    flags = [
        "Do not pitch this as a broad end-to-end AI drug discovery platform.",
        "Do not ask small biotechs to onboard a new system before they see a project deliverable.",
        "Do not lead large pharma conversations with generic molecule generation.",
    ]
    if not context["potency_column"]:
        flags.append("Do not claim SAR prioritization until a measured potency endpoint is attached.")
    if not context["commercial_compound_count"]:
        flags.append("Do not promise immediate buyable analog optionality until a vendor catalog is uploaded.")
    if not context["report_count"]:
        flags.append("Do not rely on live demo screens alone; generate a shareable report before customer calls.")
    return flags


def _discovery_questions() -> list[str]:
    return [
        "What was the last next-round design decision that took longer than expected?",
        "Which part was slowest: data cleanup, SAR interpretation, analog ideation, synthesis feasibility, or report writing?",
        "Who needs to approve the next make/test list, and what evidence changes their mind?",
        "How many analogs did you actually synthesize or buy in the last cycle?",
        "What would make a 48-hour external design package obviously worth paying for?",
        "Which systems would this eventually need to read from or export into?",
    ]


def _looks_like_report(entry: dict[str, Any]) -> bool:
    text = f"{entry.get('entry_type', '')} {entry.get('title', '')}".lower()
    return any(token in text for token in ("report", "briefing", "proposal"))
