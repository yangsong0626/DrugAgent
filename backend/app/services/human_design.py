from __future__ import annotations

from typing import Any

from app.chem.descriptors import calculate_descriptors, canonical_smiles, mol_from_smiles
from app.services.medchem_alerts import medchem_alerts
from app.services.property_predictions import predict_property_plugins
from app.services.retrosynthesis import propose_retrosynthesis_route
from app.services.synthetic_feasibility import score_synthetic_feasibility


def annotate_human_design(
    smiles: str,
    source_smiles: str | None = None,
    title: str | None = None,
    property_goal: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    mol = mol_from_smiles(smiles)
    if mol is None:
        raise ValueError("Enter a valid SMILES string before saving the human design.")

    canonical = canonical_smiles(mol)
    descriptors = calculate_descriptors(mol)
    source_descriptors = _source_descriptors(source_smiles)
    descriptor_deltas = _descriptor_deltas(descriptors, source_descriptors)
    transform_title = (title or "Human sketch").strip() or "Human sketch"
    alerts = medchem_alerts(canonical, descriptors)
    feasibility = score_synthetic_feasibility(
        smiles=canonical,
        source_smiles=source_smiles,
        transform_title=transform_title,
        descriptor_deltas=descriptor_deltas,
    )
    route = propose_retrosynthesis_route(
        smiles=canonical,
        source_smiles=source_smiles,
        transform_title=transform_title,
        synthetic_feasibility=feasibility,
    )
    predictions = predict_property_plugins(canonical, descriptors=descriptors, alerts=alerts)

    return {
        "smiles": canonical,
        "name": transform_title,
        "source": "human_sketch",
        "source_smiles": source_smiles,
        "transform_title": transform_title,
        "property_goal": property_goal or "Human medicinal chemistry hypothesis",
        "rationale": notes or "Chemist-authored design captured from the molecule sketcher.",
        "expected_benefit": _expected_benefit(property_goal, descriptor_deltas),
        "main_risk": _main_risk(alerts, feasibility),
        "synthetic_note": feasibility["reason"],
        "synthetic_feasibility": feasibility,
        "retrosynthesis_route": route,
        "property_predictions": predictions,
        "alerts": alerts,
        "predicted_descriptors": descriptors,
        "source_descriptors": source_descriptors,
        "descriptor_deltas": descriptor_deltas,
        "learning_signal": {
            "feedback": "like",
            "reason": "Human-authored design saved from sketcher.",
            "uses": [
                "Exact structure preference",
                "Descriptor direction preference",
                "Property goal preference",
                "Alert tolerance or avoidance",
            ],
        },
    }


def _source_descriptors(source_smiles: str | None) -> dict[str, Any]:
    if not source_smiles:
        return {}
    mol = mol_from_smiles(source_smiles)
    if mol is None:
        return {}
    return calculate_descriptors(mol)


def _descriptor_deltas(descriptors: dict[str, Any], source_descriptors: dict[str, Any]) -> dict[str, Any]:
    deltas = {}
    for key, value in descriptors.items():
        if key not in source_descriptors:
            continue
        try:
            deltas[key] = round(float(value) - float(source_descriptors[key]), 3)
        except (TypeError, ValueError):
            continue
    return deltas


def _expected_benefit(property_goal: str | None, descriptor_deltas: dict[str, Any]) -> str:
    goal = (property_goal or "project objective").strip()
    moves = []
    for key in ("logp", "tpsa", "mol_weight", "hbd", "hba", "rotatable_bonds"):
        if key in descriptor_deltas:
            value = float(descriptor_deltas[key])
            direction = "lower" if value < 0 else "higher" if value > 0 else "unchanged"
            moves.append(f"{direction} {key}")
    if moves:
        return f"Human design for {goal}; descriptor movement: {', '.join(moves[:4])}."
    return f"Human design for {goal}; no source structure was selected for descriptor deltas."


def _main_risk(alerts: list[dict[str, str]], feasibility: dict[str, Any]) -> str:
    high_alert = next((alert for alert in alerts if alert.get("severity") == "high"), None)
    if high_alert:
        return high_alert.get("message", "High-severity medchem alert.")
    if feasibility.get("level") == "hard":
        return feasibility.get("reason", "Higher synthesis risk.")
    first_alert = alerts[0] if alerts else None
    if first_alert:
        return first_alert.get("message", "Review medchem alert.")
    return "No major heuristic medchem alert from the current rule set."
