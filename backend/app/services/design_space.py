from __future__ import annotations

import math
import random
import csv
import os
import shlex
import shutil
import subprocess
import sys
from collections import defaultdict
from itertools import combinations
from pathlib import Path
from typing import Any

from rdkit import Chem, RDLogger
from rdkit.Chem import rdFingerprintGenerator

from app.config import (
    CYCLIZER_COMMAND,
    CYCLIZER_EXTRA_ARGS,
    CYCLIZER_GENERATION_DIR,
    CYCLIZER_MAX_SOURCE_MOLECULES,
    CYCLIZER_MODE,
    CYCLIZER_PROJECT_DIR,
    CYCLIZER_SCRIPTS,
    CYCLIZER_TIMEOUT_SECONDS,
    SYNTHEMOL_BUILDING_BLOCKS_SCORE_COLUMNS,
    SYNTHEMOL_CHEMICAL_SPACES,
    SYNTHEMOL_COMMAND,
    SYNTHEMOL_GENERATION_DIR,
    SYNTHEMOL_MODE,
    SYNTHEMOL_N_ROLLOUT,
    SYNTHEMOL_RL_MODEL_FINGERPRINT_TYPE,
    SYNTHEMOL_RL_MODEL_PATHS,
    SYNTHEMOL_RL_MODEL_TYPE,
    SYNTHEMOL_RL_PREDICTION_TYPES,
    SYNTHEMOL_SCORE_MODEL_PATHS,
    SYNTHEMOL_SCORE_TYPES,
    SYNTHEMOL_SEARCH_TYPE,
    SYNTHEMOL_TIMEOUT_SECONDS,
)
from app.chem.descriptors import calculate_descriptors
from app.services.design_artifacts import load_design_artifact, save_design_artifact
from app.services.rf_models import attach_rf_predictions, train_rf_models_for_design_space


RDLogger.DisableLog("rdApp.warning")

FINGERPRINT_SIZE = 256
FINGERPRINT_GENERATOR = rdFingerprintGenerator.GetMorganGenerator(radius=2, fpSize=FINGERPRINT_SIZE)
RANDOM_SEED = 17
MAX_TSNE_LANDMARKS = 1000
REAL_TSNE_LIMIT = 500
DESIGN_SPACE_METHOD_VERSION = "cyclizer_synthemol_v2"
MAX_RESERVOIR_COUNT = 45000
DESIGN_RESPONSE_POINT_LIMIT = 2500

FRAGMENT_BUCKETS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "halogen_electronics",
        (
            "[*:1]F",
            "[*:1]Cl",
            "[*:1]Br",
            "[*:1]C#N",
            "[*:1]C(F)(F)F",
            "[*:1]OC(F)(F)F",
            "[*:1]SC(F)(F)F",
        ),
    ),
    (
        "lipophilic_shape",
        (
            "[*:1]C",
            "[*:1]CC",
            "[*:1]CCC",
            "[*:1]C(C)C",
            "[*:1]C(C)(C)C",
            "[*:1]C1CC1",
            "[*:1]C1CCC1",
            "[*:1]C1CCCC1",
            "[*:1]C1CCCCC1",
        ),
    ),
    (
        "polar_caps",
        (
            "[*:1]O",
            "[*:1]OC",
            "[*:1]OCC",
            "[*:1]OCCO",
            "[*:1]OCCN",
            "[*:1]OCCOC",
            "[*:1]OCC#N",
            "[*:1]CO",
            "[*:1]COC",
            "[*:1]COCCO",
            "[*:1]C(O)C",
            "[*:1]CON",
        ),
    ),
    (
        "amide_acid_bioisostere",
        (
            "[*:1]C(=O)N",
            "[*:1]C(=O)NC",
            "[*:1]C(=O)N(C)C",
            "[*:1]C(=O)NCCO",
            "[*:1]C(=O)N1CCOCC1",
            "[*:1]C(=O)N1CCCC1",
            "[*:1]C(=O)OC",
            "[*:1]C(=O)O",
            "[*:1]C(=O)C",
            "[*:1]C(=O)CF",
        ),
    ),
    (
        "basic_solubilizer",
        (
            "[*:1]N",
            "[*:1]NC",
            "[*:1]NCC",
            "[*:1]N(C)C",
            "[*:1]CNC",
            "[*:1]CN",
            "[*:1]CN(C)C",
            "[*:1]CN1CCOCC1",
            "[*:1]CN1CCNCC1",
            "[*:1]CN1CCCC1",
            "[*:1]C1CCNCC1",
            "[*:1]C1CCN(C)CC1",
            "[*:1]C1CCOCC1",
        ),
    ),
    (
        "sulfonyl_vector",
        (
            "[*:1]S(C)(=O)=O",
            "[*:1]S(=O)(=O)N",
            "[*:1]S(=O)(=O)NC",
            "[*:1]S(=O)(=O)N(C)C",
            "[*:1]S(=O)(=O)N1CCOCC1",
            "[*:1]S(=O)(=O)O",
        ),
    ),
    (
        "aryl_heteroaryl_swap",
        (
            "[*:1]c1ccccc1",
            "[*:1]c1ccc(F)cc1",
            "[*:1]c1ccc(Cl)cc1",
            "[*:1]c1ccc(C)cc1",
            "[*:1]c1ccc(OC)cc1",
            "[*:1]c1ccc(C#N)cc1",
            "[*:1]c1ccc(C(F)(F)F)cc1",
            "[*:1]c1ccncc1",
            "[*:1]c1ncccc1",
            "[*:1]c1cnccn1",
            "[*:1]c1ccoc1",
            "[*:1]c1ccsc1",
            "[*:1]c1nccs1",
            "[*:1]c1ncco1",
            "[*:1]c1cccnc1",
            "[*:1]c1ccccn1",
            "[*:1]c1ccnc(C)c1",
        ),
    ),
    (
        "sp3_escape",
        (
            "[*:1]C1CC1",
            "[*:1]C1CCC1",
            "[*:1]C1CCOC1",
            "[*:1]C1COCC1",
            "[*:1]C1CCOCC1",
            "[*:1]C1CCNCC1",
            "[*:1]N1CCOCC1",
            "[*:1]N1CCCC1",
            "[*:1]N1CCN(C)CC1",
        ),
    ),
)

FRAGMENT_SMILES = tuple(dict.fromkeys(fragment for _, fragments in FRAGMENT_BUCKETS for fragment in fragments))
FRAGMENT_CATEGORY_BY_SMILES = {
    fragment: category
    for category, fragments in FRAGMENT_BUCKETS
    for fragment in fragments
}
DOUBLE_FRAGMENT_SMILES = tuple(
    dict.fromkeys(
        [
            "[*:1]F",
            "[*:1]Cl",
            "[*:1]C",
            "[*:1]C#N",
            "[*:1]C(F)(F)F",
            "[*:1]OC",
            "[*:1]OCCO",
            "[*:1]CN",
            "[*:1]C(=O)N",
            "[*:1]S(C)(=O)=O",
            "[*:1]C1CC1",
            "[*:1]c1ccncc1",
            "[*:1]c1ccoc1",
        ]
    )
)


def generate_design_space(
    molecules: list[dict[str, Any]],
    upload_id: str,
    target_count: int = 10000,
    cluster_count: int | None = None,
    force_refresh: bool = False,
) -> dict[str, Any]:
    if not molecules:
        raise ValueError("Upload compounds before generating a design space.")

    target_count = max(1000, min(int(target_count), 15000))
    if not force_refresh:
        cached = load_design_artifact(upload_id, target_count, cluster_count)
        if cached and cached.get("metadata", {}).get("method_version") == DESIGN_SPACE_METHOD_VERSION:
            return _compact_design_space_response(cached)

    designed, generation_metadata = _generate_designs(molecules, upload_id, target_count)
    if not designed:
        raise ValueError("No designable aromatic vectors were found in the uploaded compounds.")

    vectors = [_fingerprint_vector(item["mol"]) for item in designed]
    coords, projection_method = _project_vectors(vectors)
    clusters = _cluster_points(coords, cluster_count)

    points: list[dict[str, Any]] = []
    for index, (item, coord, assigned_cluster) in enumerate(zip(designed, coords, clusters), start=1):
        properties = {
            **item["descriptors"],
            "design_strategy": item.get("fragment_category"),
            "substitution_mode": item.get("substitution_mode"),
            "source_similarity": item.get("source_similarity"),
            "generation_engine": item.get("generation_engine"),
            "synthemol_reaction": item.get("synthemol_reaction"),
            "synthemol_building_blocks": item.get("synthemol_building_blocks"),
            "synthemol_score": item.get("synthemol_score"),
        }
        point = {
            "id": index,
            "name": f"D{index:05d}",
            "smiles": item["smiles"],
            "source_molecule_id": item["source_molecule_id"],
            "source_molecule_name": item["source_molecule_name"],
            "x": round(float(coord[0]), 5),
            "y": round(float(coord[1]), 5),
            "cluster_id": int(assigned_cluster),
            "score": _score_design(item["descriptors"]),
            "properties": properties,
        }
        points.append(point)

    rf_bundle = train_rf_models_for_design_space(molecules, upload_id)
    points = attach_rf_predictions(points, rf_bundle)
    cluster_summaries = _summarize_clusters(points)

    design_space = {
        "upload_id": upload_id,
        "requested_count": target_count,
        "generated_count": len(points),
        "projection_method": projection_method,
        "cluster_count": len(cluster_summaries),
        "clusters": cluster_summaries,
        "points": points,
        "metadata": {
            "source_compound_count": len(molecules),
            "fragment_count": len(FRAGMENT_SMILES),
            "method": (
                "Designs are generated with the local Cyclizer project when CYCLIZER_PROJECT_DIR points at scripts "
                "that return valid SDF products. If Cyclizer is unavailable, the service tries SyntheMol when a "
                "configured SyntheMol CLI and score model are available. Otherwise it uses a reaction-constrained fallback over medicinal chemistry "
                "building-block classes, deduplicates by canonical SMILES, embeds Morgan fingerprints, clusters the "
                "projected space, then scores with any trained RF assay models."
            ),
            "model_predictions": rf_bundle["metadata"],
            "method_version": DESIGN_SPACE_METHOD_VERSION,
            "reservoir_count": designed[0].get("reservoir_count", len(designed)) if designed else 0,
            "fragment_categories": [category for category, _ in FRAGMENT_BUCKETS],
            **generation_metadata,
        },
    }
    save_design_artifact(upload_id, target_count, cluster_count, design_space)
    return _compact_design_space_response(design_space)


def _compact_design_space_response(design_space: dict[str, Any]) -> dict[str, Any]:
    points = list(design_space.get("points") or [])
    if len(points) <= DESIGN_RESPONSE_POINT_LIMIT:
        metadata = {**(design_space.get("metadata") or {}), "response_point_count": len(points)}
        return {**design_space, "metadata": metadata}

    sampled_points = _sample_response_points(points, DESIGN_RESPONSE_POINT_LIMIT)
    metadata = {
        **(design_space.get("metadata") or {}),
        "response_point_count": len(sampled_points),
        "stored_point_count": len(points),
        "response_compacted": True,
    }
    return {**design_space, "points": sampled_points, "metadata": metadata}


def _sample_response_points(points: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    grouped: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for point in points:
        grouped[int(point.get("cluster_id") or 0)].append(point)

    selected: list[dict[str, Any]] = []
    seen_ids: set[int] = set()
    per_cluster = max(12, limit // max(1, len(grouped)))
    for cluster_points in grouped.values():
        cluster_points.sort(key=lambda point: float(point.get("score") or 0), reverse=True)
        for point in cluster_points[:per_cluster]:
            point_id = int(point.get("id") or 0)
            if point_id in seen_ids:
                continue
            selected.append(point)
            seen_ids.add(point_id)

    if len(selected) < limit:
        remaining = [point for point in points if int(point.get("id") or 0) not in seen_ids]
        remaining.sort(key=lambda point: float(point.get("score") or 0), reverse=True)
        for point in remaining:
            selected.append(point)
            if len(selected) >= limit:
                break

    selected.sort(key=lambda point: int(point.get("id") or 0))
    return selected[:limit]


def _generate_designs(
    molecules: list[dict[str, Any]],
    upload_id: str,
    target_count: int,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    cyclizer_designs, cyclizer_metadata = _try_generate_with_cyclizer(molecules, upload_id, target_count)
    if cyclizer_designs:
        combined = list(cyclizer_designs)
        if len(combined) < target_count:
            combined = _merge_design_sets(combined, _enumerate_designs(molecules, target_count))
        return _select_diverse_designs(combined, target_count), cyclizer_metadata

    if CYCLIZER_MODE in {"required", "force", "true"}:
        raise ValueError(cyclizer_metadata.get("cyclizer_status") or "Cyclizer generation was required but unavailable.")

    synthemol_designs, synthemol_metadata = _try_generate_with_synthemol(molecules, upload_id, target_count)
    if synthemol_designs:
        combined = list(synthemol_designs)
        if len(combined) < target_count:
            combined = _merge_design_sets(combined, _enumerate_designs(molecules, target_count))
        return _select_diverse_designs(combined, target_count), {**cyclizer_metadata, **synthemol_metadata}

    if SYNTHEMOL_MODE in {"required", "force", "true"}:
        raise ValueError(synthemol_metadata.get("synthemol_status") or "SyntheMol generation was required but unavailable.")

    fallback_designs = _enumerate_designs(molecules, target_count)
    return fallback_designs, {
        **cyclizer_metadata,
        **synthemol_metadata,
        "generation_engine": "reaction-constrained-fallback",
        "synthemol_status": synthemol_metadata.get("synthemol_status") or "SyntheMol CLI/model not configured; used reaction-constrained fallback.",
    }


def _try_generate_with_cyclizer(
    molecules: list[dict[str, Any]],
    upload_id: str,
    target_count: int,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if CYCLIZER_MODE in {"off", "disabled", "false"}:
        return [], {"generation_engine": "cyclizer-disabled", "cyclizer_status": "Cyclizer is disabled by CYCLIZER_MODE."}

    local_designs, local_metadata = _try_generate_with_local_cyclizer_project(molecules, upload_id, target_count)
    if local_designs or CYCLIZER_MODE in {"project", "local"}:
        return local_designs, local_metadata

    command = shlex.split(CYCLIZER_COMMAND) or ["cyclizer"]
    if not _command_exists(command[0]):
        return [], {
            "generation_engine": "cyclizer-unavailable",
            "cyclizer_status": local_metadata.get("cyclizer_status") or f"Cyclizer command '{command[0]}' was not found.",
        }

    save_dir = CYCLIZER_GENERATION_DIR / _safe_path_name(upload_id) / f"target_{target_count}"
    save_dir.mkdir(parents=True, exist_ok=True)
    input_path = save_dir / "source_molecules.csv"
    output_path = save_dir / "cyclizer_designs.csv"
    _write_generator_input_csv(input_path, molecules)

    args = _cyclizer_args(command, input_path, output_path, save_dir, target_count)
    try:
        completed = subprocess.run(
            args,
            check=False,
            capture_output=True,
            text=True,
            timeout=float(CYCLIZER_TIMEOUT_SECONDS),
        )
    except Exception as exc:
        return [], {
            "generation_engine": "cyclizer-error",
            "cyclizer_status": f"Cyclizer did not run: {exc}",
            "cyclizer_save_dir": str(save_dir),
        }

    if completed.returncode != 0:
        return [], {
            "generation_engine": "cyclizer-error",
            "cyclizer_status": f"Cyclizer exited with code {completed.returncode}: {completed.stderr[-300:]}",
            "cyclizer_save_dir": str(save_dir),
        }

    rows, detected_output_path = _load_generator_output(save_dir, output_path)
    designs = _materialize_generator_designs(
        rows=rows,
        molecules=molecules,
        target_count=target_count,
        generation_engine="cyclizer-cli",
        fallback_category="cyclizer_macrocycle",
        substitution_mode="cyclizer-design",
    )
    return designs, {
        "generation_engine": "cyclizer-cli",
        "cyclizer_status": "Generated with Cyclizer CLI.",
        "cyclizer_save_dir": str(save_dir),
        "cyclizer_input_path": str(input_path),
        "cyclizer_output_path": str(detected_output_path) if detected_output_path else "",
        "cyclizer_row_count": len(rows),
        "cyclizer_design_count": len(designs),
    }


def _try_generate_with_local_cyclizer_project(
    molecules: list[dict[str, Any]],
    upload_id: str,
    target_count: int,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    project_dir = Path(CYCLIZER_PROJECT_DIR).expanduser()
    if not project_dir.exists():
        return [], {
            "generation_engine": "cyclizer-project-unavailable",
            "cyclizer_status": f"Cyclizer project directory '{project_dir}' was not found.",
        }

    scripts = [script for script in _split_config_values(CYCLIZER_SCRIPTS) if (project_dir / script).exists()]
    if not scripts:
        return [], {
            "generation_engine": "cyclizer-project-unconfigured",
            "cyclizer_status": f"No configured Cyclizer scripts were found in '{project_dir}'.",
            "cyclizer_project_dir": str(project_dir),
        }

    save_dir = CYCLIZER_GENERATION_DIR / _safe_path_name(upload_id) / f"target_{target_count}"
    save_dir.mkdir(parents=True, exist_ok=True)
    source_records = _valid_source_records(molecules)[: max(1, int(CYCLIZER_MAX_SOURCE_MOLECULES))]
    tested = _canonical_smiles_set(molecules)
    seen = set(tested)
    designs: list[dict[str, Any]] = []
    script_runs = 0
    failures: list[str] = []
    output_paths: list[str] = []
    reservoir_target = max(target_count * 2, target_count + 250)

    for source_index, source in enumerate(source_records, start=1):
        source_record = source["record"]
        source_smiles = str(source_record.get("smiles") or "").strip()
        if not source_smiles:
            continue
        for script in scripts:
            output_path = save_dir / f"source_{source_index:03d}_{Path(script).stem}.sdf"
            args = _local_cyclizer_script_args(script, source_smiles, output_path)
            completed = _run_local_cyclizer_script(project_dir, args)
            script_runs += 1
            if completed.returncode != 0:
                failures.append(f"{script}: {completed.stderr[-180:] or completed.stdout[-180:]}")
                continue
            output_paths.append(str(output_path))
            _append_sdf_designs(
                output_path=output_path,
                source_record=source_record,
                source_mol=source["mol"],
                seen=seen,
                designs=designs,
                script_name=script,
                reservoir_target=reservoir_target,
            )
            if len(designs) >= reservoir_target:
                break
        if len(designs) >= reservoir_target:
            break

    selected = _select_diverse_designs(designs, target_count)
    status = (
        f"Generated {len(selected)} designs with local Cyclizer project."
        if selected
        else "Local Cyclizer project ran but did not return valid new designs."
    )
    return selected, {
        "generation_engine": "cyclizer-local-project" if selected else "cyclizer-project-empty",
        "cyclizer_status": status,
        "cyclizer_project_dir": str(project_dir),
        "cyclizer_save_dir": str(save_dir),
        "cyclizer_scripts": scripts,
        "cyclizer_script_runs": script_runs,
        "cyclizer_output_paths": output_paths[:20],
        "cyclizer_failure_count": len(failures),
        "cyclizer_failures": failures[:5],
        "cyclizer_design_count": len(selected),
        "cyclizer_reservoir_count": len(designs),
    }


def _local_cyclizer_script_args(script: str, source_smiles: str, output_path: Path) -> list[str]:
    args = [sys.executable, str(Path(script)), source_smiles, "-o", str(output_path)]
    if script == "fragment_replace.py":
        args.extend(["--max-replacements-per-fragment", "12"])
    elif script == "rotatable_fragment_swap.py":
        args.extend(["--max-replacements-per-side", "12"])
    elif script == "rotatable_middle_replace.py":
        args.extend(["--max-replacements-per-cut", "12"])
    elif script == "decorator.py":
        args.extend(["--max-products-per-site", "8"])
    return args


def _run_local_cyclizer_script(project_dir: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run(
        args,
        cwd=str(project_dir),
        env=env,
        check=False,
        capture_output=True,
        text=True,
        timeout=float(CYCLIZER_TIMEOUT_SECONDS),
    )


def _append_sdf_designs(
    output_path: Path,
    source_record: dict[str, Any],
    source_mol: Chem.Mol,
    seen: set[str],
    designs: list[dict[str, Any]],
    script_name: str,
    reservoir_target: int,
) -> None:
    if not output_path.exists():
        return
    supplier = Chem.SDMolSupplier(str(output_path), removeHs=False)
    for mol in supplier:
        if mol is None:
            continue
        canonical = Chem.MolToSmiles(mol, canonical=True)
        if canonical in seen:
            continue
        seen.add(canonical)
        descriptors = calculate_descriptors(mol)
        if not _passes_design_filters(descriptors):
            continue
        designs.append(
            {
                "smiles": canonical,
                "mol": mol,
                "descriptors": descriptors,
                "source_molecule_id": int(source_record["id"]),
                "source_molecule_name": source_record.get("name"),
                "fragment_category": _cyclizer_sdf_category(mol, script_name),
                "substitution_mode": "cyclizer-local",
                "source_similarity": round(_fingerprint_similarity(mol, source_mol), 3),
                "generation_engine": "cyclizer-local-project",
                "synthemol_reaction": _cyclizer_sdf_category(mol, script_name),
                "synthemol_building_blocks": _cyclizer_sdf_building_blocks(mol),
                "synthemol_score": None,
            }
        )
        if len(designs) >= reservoir_target:
            return


def _try_generate_with_synthemol(
    molecules: list[dict[str, Any]],
    upload_id: str,
    target_count: int,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if SYNTHEMOL_MODE in {"off", "disabled", "false"}:
        return [], {"generation_engine": "synthemol-disabled", "synthemol_status": "SyntheMol is disabled by SYNTHEMOL_MODE."}

    score_model_paths = _split_config_values(SYNTHEMOL_SCORE_MODEL_PATHS)
    score_types = _split_config_values(SYNTHEMOL_SCORE_TYPES)
    building_block_score_columns = _split_config_values(SYNTHEMOL_BUILDING_BLOCKS_SCORE_COLUMNS)
    chemical_spaces = _split_config_values(SYNTHEMOL_CHEMICAL_SPACES)
    rl_model_paths = _split_config_values(SYNTHEMOL_RL_MODEL_PATHS)
    command = shlex.split(SYNTHEMOL_COMMAND) or ["synthemol"]

    if not _command_exists(command[0]):
        return [], {
            "generation_engine": "synthemol-unavailable",
            "synthemol_status": f"SyntheMol command '{command[0]}' was not found.",
        }
    if not score_model_paths:
        return [], {
            "generation_engine": "synthemol-unconfigured",
            "synthemol_status": "Set SYNTHEMOL_SCORE_MODEL_PATHS to run the real SyntheMol generator.",
        }
    if not building_block_score_columns:
        return [], {
            "generation_engine": "synthemol-unconfigured",
            "synthemol_status": "Set SYNTHEMOL_BUILDING_BLOCKS_SCORE_COLUMNS to match the building-block score column.",
        }
    if SYNTHEMOL_SEARCH_TYPE == "rl" and not rl_model_paths:
        return [], {
            "generation_engine": "synthemol-unconfigured",
            "synthemol_status": "Set SYNTHEMOL_RL_MODEL_PATHS or use SYNTHEMOL_SEARCH_TYPE=mcts.",
        }

    save_dir = SYNTHEMOL_GENERATION_DIR / _safe_path_name(upload_id) / f"target_{target_count}"
    save_dir.mkdir(parents=True, exist_ok=True)
    args = [
        *command,
        "--score_model_paths",
        *score_model_paths,
        "--score_types",
        *score_types,
        "--chemical_spaces",
        *chemical_spaces,
        "--building_blocks_score_columns",
        *building_block_score_columns,
        "--save_dir",
        str(save_dir),
        "--n_rollout",
        str(max(int(SYNTHEMOL_N_ROLLOUT), target_count)),
        "--search_type",
        SYNTHEMOL_SEARCH_TYPE,
    ]
    if SYNTHEMOL_SEARCH_TYPE == "rl":
        args.extend(
            [
                "--rl_model_type",
                SYNTHEMOL_RL_MODEL_TYPE,
                "--rl_model_fingerprint_type",
                SYNTHEMOL_RL_MODEL_FINGERPRINT_TYPE,
                "--rl_model_paths",
                *rl_model_paths,
                "--rl_prediction_types",
                *(_split_config_values(SYNTHEMOL_RL_PREDICTION_TYPES) or ["regression"]),
            ]
        )

    try:
        completed = subprocess.run(
            args,
            check=False,
            capture_output=True,
            text=True,
            timeout=float(SYNTHEMOL_TIMEOUT_SECONDS),
        )
    except Exception as exc:
        return [], {
            "generation_engine": "synthemol-error",
            "synthemol_status": f"SyntheMol did not run: {exc}",
            "synthemol_save_dir": str(save_dir),
        }

    if completed.returncode != 0:
        return [], {
            "generation_engine": "synthemol-error",
            "synthemol_status": f"SyntheMol exited with code {completed.returncode}: {completed.stderr[-300:]}",
            "synthemol_save_dir": str(save_dir),
        }

    rows, output_path = _load_synthemol_output(save_dir)
    designs = _materialize_generator_designs(
        rows=rows,
        molecules=molecules,
        target_count=target_count,
        generation_engine="synthemol-cli",
        fallback_category="synthemol_reaction",
        substitution_mode="synthemol-reaction",
    )
    return designs, {
        "generation_engine": "synthemol-cli",
        "synthemol_status": "Generated with SyntheMol CLI.",
        "synthemol_save_dir": str(save_dir),
        "synthemol_output_path": str(output_path) if output_path else "",
        "synthemol_row_count": len(rows),
        "synthemol_design_count": len(designs),
        "synthemol_chemical_spaces": chemical_spaces,
        "synthemol_search_type": SYNTHEMOL_SEARCH_TYPE,
    }


def _enumerate_designs(molecules: list[dict[str, Any]], target_count: int) -> list[dict[str, Any]]:
    tested = _canonical_smiles_set(molecules)
    seen = set(tested)
    reservoir: list[dict[str, Any]] = []
    reservoir_target = min(MAX_RESERVOIR_COUNT, max(int(target_count * 1.8), target_count + 2000))
    prepared = []

    for molecule in molecules:
        mol = Chem.MolFromSmiles(molecule.get("smiles", ""))
        if mol is None:
            continue
        positions = _aromatic_h_positions(mol)
        if not positions:
            continue
        prepared.append({"record": molecule, "mol": mol, "positions": positions})

    single_tasks = []
    for source in prepared:
        for atom_idx in source["positions"]:
            for category, fragments in FRAGMENT_BUCKETS:
                for fragment_smiles in fragments:
                    single_tasks.append((category, source, atom_idx, fragment_smiles))

    single_reservoir_target = min(reservoir_target, max(int(target_count * 1.25), int(reservoir_target * 0.6)))
    for category, source, atom_idx, fragment_smiles in _interleave_single_tasks(single_tasks):
        product = _attach_fragment(source["mol"], atom_idx, fragment_smiles)
        _append_design(
            product=product,
            source=source["record"],
            seen=seen,
            designs=reservoir,
            source_mol=source["mol"],
            fragment_category=category,
            substitution_mode="single-vector",
        )
        if len(reservoir) >= single_reservoir_target:
            break

    _append_double_substitution_reservoir(prepared, seen, reservoir, reservoir_target)
    return _select_diverse_designs(reservoir, target_count)


def _cyclizer_args(
    command: list[str],
    input_path: Path,
    output_path: Path,
    save_dir: Path,
    target_count: int,
) -> list[str]:
    replacements = {
        "input": str(input_path),
        "output": str(output_path),
        "save_dir": str(save_dir),
        "target_count": str(target_count),
    }
    joined = " ".join(command)
    extra_args = _split_template_args(CYCLIZER_EXTRA_ARGS, replacements)
    if any(f"{{{key}}}" in joined for key in replacements):
        return [part.format(**replacements) for part in command] + extra_args
    return [
        *command,
        "--input",
        str(input_path),
        "--output",
        str(output_path),
        "--output-dir",
        str(save_dir),
        "--target-count",
        str(target_count),
        *extra_args,
    ]


def _split_template_args(value: str, replacements: dict[str, str]) -> list[str]:
    if not value:
        return []
    return [part.format(**replacements) for part in shlex.split(value)]


def _write_generator_input_csv(path: Path, molecules: list[dict[str, Any]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["id", "name", "smiles"])
        writer.writeheader()
        for molecule in molecules:
            smiles = str(molecule.get("smiles") or "").strip()
            if not smiles:
                continue
            writer.writerow(
                {
                    "id": molecule.get("id"),
                    "name": molecule.get("name") or molecule.get("compound_id") or molecule.get("id"),
                    "smiles": smiles,
                }
            )


def _interleave_single_tasks(tasks: list[tuple[str, dict[str, Any], int, str]]) -> list[tuple[str, dict[str, Any], int, str]]:
    rng = random.Random(RANDOM_SEED)
    grouped: dict[tuple[str, int], list[tuple[str, dict[str, Any], int, str]]] = defaultdict(list)
    for task in tasks:
        category, source, _, _ = task
        grouped[(category, int(source["record"]["id"]))].append(task)

    for bucket in grouped.values():
        rng.shuffle(bucket)
    keys = list(grouped.keys())
    rng.shuffle(keys)

    ordered = []
    while keys:
        next_keys = []
        for key in keys:
            bucket = grouped[key]
            if bucket:
                ordered.append(bucket.pop())
            if bucket:
                next_keys.append(key)
        keys = next_keys
    return ordered


def _append_double_substitution_reservoir(
    prepared: list[dict[str, Any]],
    seen: set[str],
    reservoir: list[dict[str, Any]],
    reservoir_target: int,
) -> None:
    double_pairs = [
        (left, right)
        for left_index, left in enumerate(DOUBLE_FRAGMENT_SMILES)
        for right_index, right in enumerate(DOUBLE_FRAGMENT_SMILES)
        if left_index <= right_index
    ]
    rng = random.Random(RANDOM_SEED + 1)
    rng.shuffle(double_pairs)

    source_order = list(prepared)
    rng.shuffle(source_order)
    for source in source_order:
        position_pairs = list(combinations(source["positions"], 2))
        rng.shuffle(position_pairs)
        for left_idx, right_idx in position_pairs[:6]:
            for left_fragment, right_fragment in double_pairs[:70]:
                first = _attach_fragment(source["mol"], left_idx, left_fragment)
                if first is None:
                    continue
                product = _attach_fragment(first, right_idx, right_fragment)
                category = _combined_fragment_category(left_fragment, right_fragment)
                _append_design(
                    product=product,
                    source=source["record"],
                    seen=seen,
                    designs=reservoir,
                    source_mol=source["mol"],
                    fragment_category=category,
                    substitution_mode="double-vector",
                )
                if len(reservoir) >= reservoir_target:
                    return


def _append_design(
    product: Chem.Mol | None,
    source: dict[str, Any],
    seen: set[str],
    designs: list[dict[str, Any]],
    source_mol: Chem.Mol,
    fragment_category: str,
    substitution_mode: str,
    generation_engine: str = "reaction-constrained-fallback",
    synthemol_reaction: str | None = None,
    synthemol_building_blocks: str | None = None,
    synthemol_score: float | None = None,
) -> None:
    if product is None:
        return
    smiles = Chem.MolToSmiles(product, canonical=True)
    if smiles in seen:
        return
    seen.add(smiles)
    descriptors = calculate_descriptors(product)
    if not _passes_design_filters(descriptors):
        return
    source_similarity = _fingerprint_similarity(product, source_mol)
    designs.append(
        {
            "smiles": smiles,
            "mol": product,
            "descriptors": descriptors,
            "source_molecule_id": int(source["id"]),
            "source_molecule_name": source.get("name"),
            "fragment_category": fragment_category,
            "substitution_mode": substitution_mode,
            "source_similarity": round(source_similarity, 3),
            "generation_engine": generation_engine,
            "synthemol_reaction": synthemol_reaction or _fallback_reaction_name(fragment_category, substitution_mode),
            "synthemol_building_blocks": synthemol_building_blocks,
            "synthemol_score": synthemol_score,
        }
    )


def _materialize_generator_designs(
    rows: list[dict[str, str]],
    molecules: list[dict[str, Any]],
    target_count: int,
    generation_engine: str,
    fallback_category: str,
    substitution_mode: str,
) -> list[dict[str, Any]]:
    source_records = _valid_source_records(molecules)
    tested = _canonical_smiles_set(molecules)
    seen = set(tested)
    designs: list[dict[str, Any]] = []

    sorted_rows = sorted(rows, key=_generator_row_score, reverse=True)
    for row in sorted_rows:
        smiles = _row_value(
            row,
            (
                "smiles",
                "SMILES",
                "molecule",
                "Molecule",
                "product_smiles",
                "Product SMILES",
                "generated_smiles",
                "cyclized_smiles",
                "macrocycle_smiles",
            ),
        )
        if not smiles:
            continue
        mol = Chem.MolFromSmiles(smiles)
        if mol is None:
            continue
        canonical = Chem.MolToSmiles(mol, canonical=True)
        if canonical in seen:
            continue
        seen.add(canonical)
        descriptors = calculate_descriptors(mol)
        if not _passes_design_filters(descriptors):
            continue
        source_record, source_similarity = _nearest_source_record(mol, source_records)
        reaction_name = _row_value(row, ("reaction", "Reaction", "reaction_name", "reaction_type", "linker", "cyclization"))
        designs.append(
            {
                "smiles": canonical,
                "mol": mol,
                "descriptors": descriptors,
                "source_molecule_id": int(source_record["id"]) if source_record else 0,
                "source_molecule_name": source_record.get("name") if source_record else None,
                "fragment_category": reaction_name or fallback_category,
                "substitution_mode": substitution_mode,
                "source_similarity": round(source_similarity, 3),
                "generation_engine": generation_engine,
                "synthemol_reaction": reaction_name,
                "synthemol_building_blocks": _row_building_blocks(row),
                "synthemol_score": _generator_row_score(row),
            }
        )
        if len(designs) >= max(target_count * 2, target_count + 250):
            break

    return _select_diverse_designs(designs, target_count)


def _load_generator_output(save_dir: Path, preferred_output_path: Path | None = None) -> tuple[list[dict[str, str]], Path | None]:
    preferred = [preferred_output_path] if preferred_output_path else []
    preferred.extend(
        [
            save_dir / "designs.csv",
            save_dir / "molecules.csv",
            save_dir / "products.csv",
            save_dir / "generated.csv",
            save_dir / "macrocycles.csv",
        ]
    )
    candidates = [path for path in preferred if path and path.exists()]
    if not candidates:
        candidates = sorted(save_dir.glob("*.csv"), key=lambda path: path.stat().st_mtime, reverse=True)
    for path in candidates:
        rows = _read_csv_rows(path)
        if rows and any(
            _row_value(
                row,
                (
                    "smiles",
                    "SMILES",
                    "molecule",
                    "Molecule",
                    "product_smiles",
                    "generated_smiles",
                    "cyclized_smiles",
                    "macrocycle_smiles",
                ),
            )
            for row in rows[:20]
        ):
            return rows, path
    return [], candidates[0] if candidates else None


def _load_synthemol_output(save_dir: Path) -> tuple[list[dict[str, str]], Path | None]:
    preferred = [
        save_dir / "molecules_novel_bioactive_diverse.csv",
        save_dir / "molecules_novel_bioactive.csv",
        save_dir / "molecules_novel.csv",
        save_dir / "molecules.csv",
    ]
    candidates = [path for path in preferred if path.exists()]
    if not candidates:
        candidates = sorted(save_dir.glob("*.csv"), key=lambda path: path.stat().st_mtime, reverse=True)
    for path in candidates:
        rows = _read_csv_rows(path)
        if rows and any(_row_value(row, ("smiles", "SMILES", "molecule", "Molecule")) for row in rows[:20]):
            return rows, path
    return [], candidates[0] if candidates else None


def _read_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def _valid_source_records(molecules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    records = []
    for molecule in molecules:
        mol = Chem.MolFromSmiles(molecule.get("smiles", ""))
        if mol is not None:
            records.append({"record": molecule, "mol": mol, "fp_bits": _fingerprint_bits(mol)})
    return records


def _nearest_source_record(mol: Chem.Mol, source_records: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, float]:
    if not source_records:
        return None, 0.0
    bits = _fingerprint_bits(mol)
    best = max(source_records, key=lambda source: _tanimoto_bits(bits, source["fp_bits"]))
    return best["record"], _tanimoto_bits(bits, best["fp_bits"])


def _merge_design_sets(left: list[dict[str, Any]], right: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen = set()
    merged = []
    for design in [*left, *right]:
        smiles = design.get("smiles")
        if not smiles or smiles in seen:
            continue
        seen.add(smiles)
        merged.append(design)
    return merged


def _split_config_values(value: str) -> list[str]:
    if not value:
        return []
    normalized = value.replace(",", " ")
    return [item.strip() for item in normalized.split() if item.strip()]


def _command_exists(command: str) -> bool:
    return bool(shutil.which(command) or Path(command).exists())


def _safe_path_name(value: str) -> str:
    return "".join(character if character.isalnum() or character in "-_." else "_" for character in value)[:96] or "upload"


def _row_value(row: dict[str, str], names: tuple[str, ...]) -> str:
    lower_map = {key.lower(): value for key, value in row.items()}
    for name in names:
        value = row.get(name)
        if value:
            return str(value).strip()
        value = lower_map.get(name.lower())
        if value:
            return str(value).strip()
    return ""


def _row_building_blocks(row: dict[str, str]) -> str:
    parts = []
    for key, value in row.items():
        lower_key = key.lower()
        if value and ("building" in lower_key or "reagent" in lower_key or "block" in lower_key):
            parts.append(str(value).strip())
    return " + ".join(dict.fromkeys(parts))


def _cyclizer_sdf_category(mol: Chem.Mol, script_name: str) -> str:
    script_label = Path(script_name).stem.replace("_", " ")
    for prop_name in (
        "rule",
        "bioisostere_pair",
        "functional_group",
        "replacement_name",
        "replacement",
    ):
        if mol.HasProp(prop_name):
            return f"{script_label}: {mol.GetProp(prop_name)}"
    return script_label


def _cyclizer_sdf_building_blocks(mol: Chem.Mol) -> str:
    parts = []
    for prop_name in (
        "source_fragment",
        "target_fragment",
        "replacement_fragment",
        "functional_group_smiles",
        "source_middle_fragment",
    ):
        if mol.HasProp(prop_name):
            parts.append(f"{prop_name}={mol.GetProp(prop_name)}")
    return " + ".join(parts)


def _generator_row_score(row: dict[str, str]) -> float:
    for key in ("score", "Score", "activity", "prediction", "predicted_activity", "cyclizer_score", "rank_score", "confidence"):
        value = row.get(key)
        if value is None:
            continue
        try:
            return float(value)
        except (TypeError, ValueError):
            continue
    return 0.0


def _fallback_reaction_name(fragment_category: str, substitution_mode: str) -> str:
    if substitution_mode == "double-vector":
        return "SyntheMol-style two-step aryl C-H diversification"
    if "amide" in fragment_category:
        return "SyntheMol-style amide or ester coupling"
    if "sulfonyl" in fragment_category:
        return "SyntheMol-style sulfonamide formation"
    if "aryl" in fragment_category:
        return "SyntheMol-style aryl cross-coupling"
    if "basic" in fragment_category:
        return "SyntheMol-style amination"
    if "polar" in fragment_category:
        return "SyntheMol-style ether or polar capping"
    return "SyntheMol-style building-block reaction"


def _select_diverse_designs(designs: list[dict[str, Any]], target_count: int) -> list[dict[str, Any]]:
    if len(designs) <= target_count:
        for design in designs:
            design["reservoir_count"] = len(designs)
        return designs

    for design in designs:
        design["_fp_bits"] = _fingerprint_bits(design["mol"])
        novelty_bonus = max(0.0, 1.0 - float(design.get("source_similarity") or 0.0)) * 16.0
        strategy_bonus = 5.0 if design.get("substitution_mode") == "double-vector" else 0.0
        design["_priority"] = _score_design(design["descriptors"]) + novelty_bonus + strategy_bonus

    grouped: dict[tuple[str, str, int], list[dict[str, Any]]] = defaultdict(list)
    for design in designs:
        grouped[
            (
                str(design.get("fragment_category") or "unknown"),
                str(design.get("substitution_mode") or "single-vector"),
                int(design["source_molecule_id"]),
            )
        ].append(design)

    for bucket in grouped.values():
        bucket.sort(key=lambda item: float(item.get("_priority") or 0.0), reverse=True)

    keys = sorted(grouped.keys(), key=lambda key: (key[0], key[1], key[2]))
    selected: list[dict[str, Any]] = []
    deferred: list[dict[str, Any]] = []
    landmarks: list[frozenset[int]] = []
    landmark_interval = max(4, target_count // 650)

    while keys and len(selected) < target_count:
        next_keys = []
        for key in keys:
            bucket = grouped[key]
            while bucket:
                candidate = bucket.pop(0)
                if _passes_diversity_gate(candidate["_fp_bits"], landmarks, len(selected), target_count):
                    _append_selected_design(candidate, selected, landmarks, landmark_interval, len(designs))
                    break
                deferred.append(candidate)
            if bucket:
                next_keys.append(key)
            if len(selected) >= target_count:
                break
        keys = next_keys

    for candidate in deferred:
        if len(selected) >= target_count:
            break
        _append_selected_design(candidate, selected, landmarks, landmark_interval, len(designs), force=True)

    if len(selected) < target_count:
        remaining = [item for bucket in grouped.values() for item in bucket]
        remaining.sort(key=lambda item: float(item.get("_priority") or 0.0), reverse=True)
        for candidate in remaining:
            if len(selected) >= target_count:
                break
            _append_selected_design(candidate, selected, landmarks, landmark_interval, len(designs), force=True)

    for design in selected:
        design.pop("_fp_bits", None)
        design.pop("_priority", None)
    return selected


def _append_selected_design(
    candidate: dict[str, Any],
    selected: list[dict[str, Any]],
    landmarks: list[frozenset[int]],
    landmark_interval: int,
    reservoir_count: int,
    force: bool = False,
) -> None:
    if not force and candidate in selected:
        return
    candidate["reservoir_count"] = reservoir_count
    selected.append(candidate)
    if len(selected) == 1 or len(selected) % landmark_interval == 0:
        landmarks.append(candidate["_fp_bits"])
        if len(landmarks) > 800:
            del landmarks[: len(landmarks) - 800]


def _passes_diversity_gate(
    bits: frozenset[int],
    landmarks: list[frozenset[int]],
    selected_count: int,
    target_count: int,
) -> bool:
    if not landmarks:
        return True
    threshold = 0.80 if selected_count < target_count * 0.35 else 0.86 if selected_count < target_count * 0.72 else 0.91
    return all(_tanimoto_bits(bits, landmark) <= threshold for landmark in landmarks)


def _combined_fragment_category(left_fragment: str, right_fragment: str) -> str:
    left_category = FRAGMENT_CATEGORY_BY_SMILES.get(left_fragment, "other")
    right_category = FRAGMENT_CATEGORY_BY_SMILES.get(right_fragment, "other")
    if left_category == right_category:
        return f"{left_category}_double"
    return "mixed_double_vector"


def _attach_fragment(mol: Chem.Mol, atom_idx: int, fragment_smiles: str) -> Chem.Mol | None:
    fragment = Chem.MolFromSmiles(fragment_smiles)
    if fragment is None:
        return None
    dummy_atoms = [atom for atom in fragment.GetAtoms() if atom.GetAtomicNum() == 0]
    if len(dummy_atoms) != 1:
        return None
    dummy = dummy_atoms[0]
    neighbors = list(dummy.GetNeighbors())
    if len(neighbors) != 1:
        return None

    base_atom_count = mol.GetNumAtoms()
    combo = Chem.CombineMols(mol, fragment)
    editable = Chem.RWMol(combo)
    dummy_idx = base_atom_count + dummy.GetIdx()
    neighbor_idx = base_atom_count + neighbors[0].GetIdx()
    editable.AddBond(atom_idx, neighbor_idx, Chem.BondType.SINGLE)
    editable.RemoveAtom(dummy_idx)
    product = editable.GetMol()
    try:
        Chem.SanitizeMol(product)
    except Exception:
        return None
    return product


def _aromatic_h_positions(mol: Chem.Mol) -> list[int]:
    return [
        atom.GetIdx()
        for atom in mol.GetAtoms()
        if atom.GetIsAromatic() and atom.GetAtomicNum() == 6 and atom.GetTotalNumHs() > 0
    ]


def _canonical_smiles_set(molecules: list[dict[str, Any]]) -> set[str]:
    smiles_set = set()
    for molecule in molecules:
        mol = Chem.MolFromSmiles(molecule.get("smiles", ""))
        if mol is not None:
            smiles_set.add(Chem.MolToSmiles(mol, canonical=True))
    return smiles_set


def _passes_design_filters(descriptors: dict[str, Any]) -> bool:
    return (
        120 <= float(descriptors["mol_weight"]) <= 700
        and -1.5 <= float(descriptors["logp"]) <= 7.5
        and int(descriptors["hbd"]) <= 6
        and int(descriptors["hba"]) <= 12
        and float(descriptors["tpsa"]) <= 180
        and int(descriptors["rotatable_bonds"]) <= 12
    )


def _fingerprint_vector(mol: Chem.Mol) -> list[int]:
    fingerprint = FINGERPRINT_GENERATOR.GetFingerprint(mol)
    on_bits = set(fingerprint.GetOnBits())
    return [1 if bit in on_bits else 0 for bit in range(FINGERPRINT_SIZE)]


def _fingerprint_bits(mol: Chem.Mol) -> frozenset[int]:
    return frozenset(FINGERPRINT_GENERATOR.GetFingerprint(mol).GetOnBits())


def _fingerprint_similarity(left: Chem.Mol, right: Chem.Mol) -> float:
    return _tanimoto_bits(_fingerprint_bits(left), _fingerprint_bits(right))


def _tanimoto_bits(left: frozenset[int], right: frozenset[int]) -> float:
    if not left and not right:
        return 1.0
    intersection = len(left & right)
    union = len(left | right) or 1
    return intersection / union


def _project_vectors(vectors: list[list[int]]) -> tuple[list[tuple[float, float]], str]:
    if len(vectors) == 1:
        return [(0.0, 0.0)], "single point"

    if len(vectors) > REAL_TSNE_LIMIT:
        return _random_projection(vectors), "fast t-SNE approximation"

    try:
        import numpy as np
        from sklearn.decomposition import PCA
        from sklearn.manifold import TSNE
        from sklearn.neighbors import NearestNeighbors

        matrix = np.asarray(vectors, dtype=float)
        landmark_count = min(len(vectors), MAX_TSNE_LANDMARKS)
        rng = np.random.default_rng(RANDOM_SEED)
        landmark_indices = np.sort(rng.choice(len(vectors), size=landmark_count, replace=False))
        landmarks = matrix[landmark_indices]

        pca_dims = min(32, landmarks.shape[0] - 1, landmarks.shape[1])
        reduced_landmarks = PCA(n_components=max(2, pca_dims), random_state=RANDOM_SEED).fit_transform(landmarks)
        perplexity = max(5, min(35, landmark_count // 3))
        tsne = TSNE(
            n_components=2,
            perplexity=perplexity,
            init="pca",
            learning_rate="auto",
            random_state=RANDOM_SEED,
        )
        landmark_coords = tsne.fit_transform(reduced_landmarks)

        if landmark_count == len(vectors):
            return [(float(x), float(y)) for x, y in landmark_coords], "t-SNE"

        neighbors = NearestNeighbors(n_neighbors=1, metric="jaccard").fit(landmarks)
        _, nearest = neighbors.kneighbors(matrix)
        coords = landmark_coords[nearest[:, 0]].astype(float)
        jitter = rng.normal(0, max(float(np.std(landmark_coords)) * 0.018, 0.01), size=coords.shape)
        coords = coords + jitter
        coords[landmark_indices] = landmark_coords
        return [(float(x), float(y)) for x, y in coords], "t-SNE landmarks"
    except Exception:
        return _random_projection(vectors), "fingerprint projection"


def _random_projection(vectors: list[list[int]]) -> list[tuple[float, float]]:
    rng = random.Random(RANDOM_SEED)
    weights_x = [rng.uniform(-1.0, 1.0) for _ in range(FINGERPRINT_SIZE)]
    weights_y = [rng.uniform(-1.0, 1.0) for _ in range(FINGERPRINT_SIZE)]
    coords = []
    for vector in vectors:
        active = max(sum(vector), 1)
        x = sum(bit * weight for bit, weight in zip(vector, weights_x)) / active
        y = sum(bit * weight for bit, weight in zip(vector, weights_y)) / active
        coords.append((x, y))
    return coords


def _pca_projection(vectors: list[list[int]]) -> list[tuple[float, float]]:
    try:
        import numpy as np
        from sklearn.decomposition import PCA

        matrix = np.asarray(vectors, dtype=float)
        coords = PCA(n_components=2, random_state=RANDOM_SEED).fit_transform(matrix)
        return [(float(x), float(y)) for x, y in coords]
    except Exception:
        return _random_projection(vectors)


def _cluster_points(
    coords: list[tuple[float, float]],
    cluster_count: int | None,
) -> list[int]:
    desired = cluster_count or max(8, min(36, int(math.sqrt(len(coords) / 12))))
    desired = max(2, min(desired, len(coords)))
    if len(coords) > REAL_TSNE_LIMIT:
        return _grid_clusters(coords, desired)
    try:
        import numpy as np
        from sklearn.cluster import MiniBatchKMeans

        matrix = np.asarray(coords, dtype=float)
        labels = MiniBatchKMeans(n_clusters=desired, random_state=RANDOM_SEED, n_init="auto", batch_size=512).fit_predict(matrix)
        return [int(label) + 1 for label in labels]
    except Exception:
        return _grid_clusters(coords, desired)


def _grid_clusters(coords: list[tuple[float, float]], cluster_count: int) -> list[int]:
    xs = [coord[0] for coord in coords]
    ys = [coord[1] for coord in coords]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    bins = max(2, int(math.sqrt(cluster_count)))
    labels = []
    for x, y in coords:
        x_bin = min(bins - 1, int((x - min_x) / ((max_x - min_x) or 1) * bins))
        y_bin = min(bins - 1, int((y - min_y) / ((max_y - min_y) or 1) * bins))
        labels.append(y_bin * bins + x_bin + 1)
    return labels


def _score_design(descriptors: dict[str, Any]) -> float:
    score = 100.0
    score -= abs(float(descriptors["mol_weight"]) - 420) / 12
    score -= abs(float(descriptors["logp"]) - 3.0) * 7
    score -= max(0, int(descriptors["hbd"]) - 3) * 7
    score -= max(0, int(descriptors["hba"]) - 8) * 4
    score -= max(0, float(descriptors["tpsa"]) - 120) / 3
    score -= max(0, int(descriptors["rotatable_bonds"]) - 8) * 5
    return round(max(1.0, min(99.0, score)), 1)


def _summarize_clusters(points: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for point in points:
        grouped[int(point["cluster_id"])].append(point)

    summaries = []
    for cluster_id, members in sorted(grouped.items()):
        centroid_x = sum(float(member["x"]) for member in members) / len(members)
        centroid_y = sum(float(member["y"]) for member in members) / len(members)
        representative = min(
            members,
            key=lambda member: (
                (float(member["x"]) - centroid_x) ** 2 + (float(member["y"]) - centroid_y) ** 2,
                -float(member["score"]),
            ),
        )
        summaries.append(
            {
                "cluster_id": cluster_id,
                "size": len(members),
                "centroid_x": round(centroid_x, 5),
                "centroid_y": round(centroid_y, 5),
                "avg_score": round(sum(float(member["score"]) for member in members) / len(members), 1),
                "representative": representative,
            }
        )
    return summaries
