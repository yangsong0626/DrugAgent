from __future__ import annotations

from typing import Any
from urllib.parse import urljoin

from app.config import ASKCOS_API_BASE_URL, ASKCOS_TIMEOUT_SECONDS, ASKCOS_TREE_SEARCH_ENDPOINT


def query_askcos_retrosynthesis(smiles: str) -> dict[str, Any] | None:
    if not ASKCOS_API_BASE_URL:
        return None

    endpoint = ASKCOS_TREE_SEARCH_ENDPOINT or "/api/tree-search/mcts/call-sync-without-token"
    url = urljoin(f"{ASKCOS_API_BASE_URL}/", endpoint.lstrip("/"))
    payload = {
        "smiles": smiles,
        "max_depth": 3,
        "max_branching": 20,
        "expansion_time": 30,
        "max_trees": 5,
    }
    try:
        import requests

        response = requests.post(url, json=payload, timeout=ASKCOS_TIMEOUT_SECONDS)
        response.raise_for_status()
        data = response.json()
    except Exception:
        return None

    route = _route_from_askcos(data, smiles, url)
    if route:
        return route
    return {
        "summary": "ASKCOS returned a response, but no route tree could be parsed into app format.",
        "route_type": "ASKCOS retrosynthesis",
        "confidence": "low",
        "starting_materials": [],
        "target_smiles": smiles,
        "path_nodes": [{"id": "target", "label": "Target", "role": "target", "smiles": smiles, "note": "Target design"}],
        "steps": [],
        "route_risks": ["Review the raw ASKCOS payload or adjust the configured endpoint/payload for this deployment."],
        "chemist_note": "ASKCOS is configured, but the response shape did not match the parser used by this app.",
        "metadata": {"engine": "askcos", "endpoint": url, "raw_keys": sorted(data.keys()) if isinstance(data, dict) else []},
    }


def _route_from_askcos(data: Any, smiles: str, url: str) -> dict[str, Any] | None:
    candidates = _candidate_routes(data)
    if not candidates:
        return None
    best = candidates[0]
    leaves = _leaf_smiles(best)
    score = _score(best)
    steps = _steps_from_route(best, smiles, leaves)
    return {
        "summary": "ASKCOS proposed a retrosynthetic route for the selected design.",
        "route_type": "ASKCOS retrosynthesis",
        "confidence": _confidence(score),
        "starting_materials": leaves,
        "target_smiles": smiles,
        "path_nodes": _path_nodes(smiles, leaves),
        "steps": steps,
        "route_risks": [
            "Confirm reagent availability, protecting group needs, and route selectivity before synthesis.",
            "ASKCOS route ranking should be reviewed by a chemist for project-specific feasibility.",
        ],
        "chemist_note": "Route is sourced from the configured ASKCOS deployment and parsed into the project route view.",
        "metadata": {
            "engine": "askcos",
            "endpoint": url,
            "score": score,
            "raw_keys": sorted(data.keys()) if isinstance(data, dict) else [],
        },
    }


def _candidate_routes(data: Any) -> list[Any]:
    if isinstance(data, list):
        return data
    if not isinstance(data, dict):
        return []
    for key in ("trees", "routes", "results", "result", "output"):
        value = data.get(key)
        if isinstance(value, list):
            return value
        if isinstance(value, dict):
            nested = _candidate_routes(value)
            if nested:
                return nested
            return [value]
    if any(key in data for key in ("children", "smiles", "is_chemical")):
        return [data]
    return []


def _leaf_smiles(route: Any) -> list[str]:
    leaves: list[str] = []

    def visit(node: Any) -> None:
        if isinstance(node, list):
            for child in node:
                visit(child)
            return
        if not isinstance(node, dict):
            return
        children = node.get("children") or node.get("precursors") or node.get("reactants") or []
        smiles = node.get("smiles") or node.get("mol") or node.get("chemical")
        if smiles and not children:
            leaves.append(str(smiles))
        visit(children)

    visit(route)
    return list(dict.fromkeys(leaves))[:12]


def _steps_from_route(route: Any, target_smiles: str, leaves: list[str]) -> list[dict[str, Any]]:
    reactions = _reaction_nodes(route)
    if not reactions:
        return [
            {
                "order": 1,
                "title": "ASKCOS route proposal",
                "operation": "Retrosynthetic disconnection selected by ASKCOS.",
                "disconnection": "ASKCOS route tree",
                "starting_materials": leaves,
                "reagent_smiles": [],
                "product_smiles": target_smiles,
                "conditions": "Review ASKCOS reaction precedent and project-specific conditions.",
                "rationale": "ASKCOS selected this route from template and/or model-based retrosynthesis search.",
            }
        ]
    steps: list[dict[str, Any]] = []
    for index, node in enumerate(reactions[:5], start=1):
        product = node.get("smiles") or node.get("product_smiles") or target_smiles
        reactants = node.get("reactants") or node.get("precursors") or node.get("children") or leaves
        reactant_smiles = _strings_from_nodes(reactants)
        steps.append(
            {
                "order": index,
                "title": node.get("template_name") or node.get("name") or f"ASKCOS disconnection {index}",
                "operation": node.get("reaction_name") or "ASKCOS retrosynthetic transform",
                "disconnection": node.get("template_set") or "ASKCOS model route",
                "starting_materials": reactant_smiles or leaves,
                "reagent_smiles": [],
                "product_smiles": str(product),
                "conditions": "Consult ASKCOS precedent and run a chemist review for exact conditions.",
                "rationale": str(node.get("plausibility") or node.get("rank") or "Recommended by ASKCOS route search."),
            }
        )
    return steps


def _reaction_nodes(route: Any) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []

    def visit(node: Any) -> None:
        if isinstance(node, list):
            for child in node:
                visit(child)
            return
        if not isinstance(node, dict):
            return
        if node.get("is_reaction") or node.get("type") == "reaction" or node.get("reaction_smiles"):
            nodes.append(node)
        visit(node.get("children") or [])

    visit(route)
    return nodes


def _strings_from_nodes(nodes: Any) -> list[str]:
    values: list[str] = []
    if isinstance(nodes, str):
        return [nodes]
    if isinstance(nodes, list):
        for node in nodes:
            if isinstance(node, str):
                values.append(node)
            elif isinstance(node, dict):
                smiles = node.get("smiles") or node.get("mol") or node.get("chemical")
                if smiles:
                    values.append(str(smiles))
    return list(dict.fromkeys(values))[:12]


def _path_nodes(target_smiles: str, leaves: list[str]) -> list[dict[str, Any]]:
    nodes = [{"id": "target", "label": "Target", "role": "target", "smiles": target_smiles, "note": "Target design"}]
    nodes.extend(
        {
            "id": f"starting-{index}",
            "label": f"Starting material {index}",
            "role": "starting_material",
            "smiles": smiles,
            "note": "ASKCOS proposed precursor",
        }
        for index, smiles in enumerate(leaves, start=1)
    )
    return nodes


def _score(route: Any) -> float | None:
    if not isinstance(route, dict):
        return None
    for key in ("score", "plausibility", "probability", "rank_score"):
        value = route.get(key)
        try:
            return float(value)
        except (TypeError, ValueError):
            continue
    return None


def _confidence(score: float | None) -> str:
    if score is None:
        return "medium"
    if score >= 0.65:
        return "high"
    if score >= 0.35:
        return "medium"
    return "low"
