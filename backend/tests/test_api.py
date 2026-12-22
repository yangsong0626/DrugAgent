from __future__ import annotations

from pathlib import Path
import sys

import pytest
from rdkit import Chem

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import config  # noqa: E402
from app.api import routes  # noqa: E402
from app.chem.descriptors import calculate_descriptors  # noqa: E402
from app.models.schemas import (  # noqa: E402
    BriefingReportRequest,
    ExportRequest,
    HumanDesignRequest,
    SarSummaryRequest,
)
from app.services.design_ideas import _generated_analogs  # noqa: E402
from app.storage import database  # noqa: E402


@pytest.fixture()
def isolated_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data_dir = tmp_path / "data"
    upload_dir = data_dir / "uploads"
    db_path = data_dir / "test_patent_sar.sqlite3"
    upload_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(config, "DATA_DIR", data_dir)
    monkeypatch.setattr(config, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(config, "DB_PATH", db_path)
    monkeypatch.setattr(database, "DB_PATH", db_path)
    monkeypatch.setattr(routes, "UPLOAD_DIR", upload_dir)

    database.init_db()
    return tmp_path


def test_health_and_demo_catalog(isolated_storage: Path) -> None:
    health = routes.health_check()
    assert health["status"] == "ok"
    assert health["app"] == "DrugAgent"
    assert health["rdkit_version"]
    assert "chembl_mc4r" in health["demo_datasets"]

    demos = routes.list_demo_datasets()
    demo_ids = {item["id"] for item in demos}
    assert {"chembl_mc4r", "decoy_300", "sar_quick"}.issubset(demo_ids)
    for item in demos:
        assert item["compound_count"] > 0


def test_rdkit_descriptors_and_modern_medchem_transforms() -> None:
    ibuprofen = "CC(C)Cc1ccc(C(C)C(=O)O)cc1"
    mol = Chem.MolFromSmiles(ibuprofen)
    assert mol is not None
    desc = calculate_descriptors(mol)
    assert desc is not None
    assert 200.0 < desc["mol_weight"] < 215.0
    assert desc["hbd"] == 1

    analogs = _generated_analogs({"smiles": ibuprofen, **desc}, set())
    titles = {item["title"] for item in analogs}
    assert "Aza-scan (N-walk: aryl CH to pyridine N)" in titles
    assert "Fluorine scan (F-walk: aryl CH to C-F)" in titles
    assert "Magic Methyl walk (aryl CH to C-Me)" in titles
    assert "3D bioisostere: para-phenylene to BCP" in titles
    assert "Carboxylic acid to tetrazole bioisostere" in titles
    for item in analogs:
        assert Chem.MolFromSmiles(item["analog_smiles"]) is not None


def test_demo_load_sar_design_report_and_export_pipeline(isolated_storage: Path) -> None:
    loaded = routes.load_demo_dataset(dataset_id="sar_quick", project_name="Pytest SAR Run")
    assert loaded.imported_count >= 4
    assert loaded.project_id is not None
    assert len(loaded.molecules) == loaded.imported_count

    inferred = routes.infer_columns(upload_id=loaded.upload_id, project_id=None)
    assert inferred.recommended_potency_column is not None

    sar = routes.summarize_sar(
        SarSummaryRequest(
            upload_id=loaded.upload_id,
            potency_column=inferred.recommended_potency_column,
            admet_columns=inferred.recommended_admet_columns[:1],
            min_fold_change=2.0,
        )
    )
    assert sar.compound_count == loaded.imported_count
    assert sar.potency_column == inferred.recommended_potency_column

    first_mol_id = loaded.molecules[0].id
    ideas = routes.get_compound_design_ideas(first_mol_id)
    assert ideas.molecule_id == first_mol_id
    assert len(ideas.analog_proposals) > 0

    human = routes.annotate_human_sketch(
        HumanDesignRequest(
            smiles="CC(C)Cc1ccc(C(C)C(=O)O)cn1",
            source_smiles="CC(C)Cc1ccc(C(C)C(=O)O)cc1",
            title="Aza-ibuprofen sketch",
            property_goal="Lower cLogP",
        )
    )
    assert human.smiles == "CC(C)Cc1ccc(C(C)C(=O)O)cn1"
    assert "mol_weight" in human.predicted_descriptors

    report = routes.generate_briefing_report(
        BriefingReportRequest(
            upload_id=loaded.upload_id,
            project_name="Pytest SAR Run",
            potency_column=inferred.recommended_potency_column,
            admet_columns=inferred.recommended_admet_columns[:1],
        )
    )
    assert "Pytest SAR Run" in report.markdown

    md_resp = routes.export_briefing_report(
        BriefingReportRequest(
            upload_id=loaded.upload_id,
            project_name="Pytest SAR Run",
            potency_column=inferred.recommended_potency_column,
        ),
        format="markdown",
    )
    assert md_resp.status_code == 200
    assert b"Pytest SAR Run" in md_resp.body

    docx_resp = routes.export_briefing_report(
        BriefingReportRequest(
            upload_id=loaded.upload_id,
            project_name="Pytest SAR Run",
            potency_column=inferred.recommended_potency_column,
        ),
        format="docx",
    )
    assert docx_resp.status_code == 200
    assert docx_resp.body[:2] == b"PK"

    csv_resp = routes.export_compounds(ExportRequest(molecule_ids=[first_mol_id], format="csv"))
    assert csv_resp.status_code == 200
    assert b"smiles" in csv_resp.body.lower()


def test_optional_testclient_http_health(isolated_storage: Path) -> None:
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
