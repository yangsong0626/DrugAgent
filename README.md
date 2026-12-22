# DrugAgent

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![CI](https://github.com/yangsong0626/DrugAgent/actions/workflows/ci.yml/badge.svg)](https://github.com/yangsong0626/DrugAgent/actions/workflows/ci.yml)
[![Python 3.8+](https://img.shields.io/badge/Python-3.8%2B-3776AB.svg)](backend/requirements.txt)
[![RDKit](https://img.shields.io/badge/RDKit-2D%20Cheminformatics-0F766E.svg)](backend/requirements.txt)

English | [中文文档](README_CN.md)

DrugAgent is a local medicinal chemistry workspace that turns compound CSV files, SDF libraries, and patent PDFs into SAR analyses, analog design proposals, and briefing reports.

![DrugAgent Dashboard with ChEMBL MC4R Demo](docs/screenshots/dashboard.png)

## What DrugAgent does

DrugAgent runs a FastAPI and RDKit backend alongside a React and Ketcher frontend.

- **Ingest compounds from CSV, SDF, or patent PDFs.** The parser extracts SMILES from selectable text, resolves IUPAC names through PubChem PUG-REST when SMILES are absent, and falls back to Tesseract OCR for scanned pages.
- **Compute descriptors and series clusters.** Every imported structure receives RDKit descriptors (`MW`, `LogP`, `HBD`, `HBA`, `TPSA`, `RotB`) and Morgan fingerprint clusters.
- **Infer assay columns and analyze SAR.** The backend detects potency and ADMET columns, builds matched molecular pair evidence, and highlights high-leverage R-group shifts.
- **Generate medicinal chemistry analogs.** The design engine runs 26 RDKit transforms, including aza-scans (N-walk), fluorine scans (F-walk), Magic Methyl walks, para-phenylene to BCP, piperidine to morpholine, gem-dimethyl to oxetane, and carboxylic acid to tetrazole bioisosteres.
- **Edit molecules in Ketcher with human feedback.** Chemists load a proposal into Ketcher, edit atoms and bonds directly, inspect descriptor deltas and synthetic feasibility, and save feedback to project memory.
- **Export briefings and compounds.** Export structured SAR briefings and design proposals as Markdown or Word (`.docx`), and export selected compounds as CSV or SDF.
- **Load bundled demo projects in one click.** Try the workspace immediately with the 42-compound ChEMBL MC4R and CYP3A4 series or the 300-compound simulated SAR and ADMET benchmark.

## Architecture

```mermaid
flowchart LR
    A["CSV / SDF / Patent PDF"] --> B["FastAPI + RDKit Intake"]
    B --> C["SQLite Project Store"]
    C --> D["SAR & Matched Pairs"]
    C --> E["Analog & Design Space Engine"]
    E --> F["Ketcher Human Sketch Loop"]
    F --> C
    D --> G["Markdown / DOCX Briefings"]
    E --> G
```

## Quick start

### Option 1: Docker Compose

Run the full backend and frontend stack in one command.

```bash
docker compose up --build
```

Open `http://localhost:5173` in your browser and click **Load ChEMBL MC4R Demo** on the Dashboard.

### Option 2: Local development with Make

Install backend and frontend dependencies once, then start both servers.

```bash
python3 -m venv backend/.venv
source backend/.venv/bin/activate
pip install -r backend/requirements.txt

cd frontend && npm ci --legacy-peer-deps && cd ..
make dev
```

The API listens on `http://localhost:8000` (health check at `GET /api/health`) and the UI listens on `http://localhost:5173`.

## Bundled sample datasets

| Dataset ID | File | Compounds | Contents |
| :--- | :--- | ---: | :--- |
| `chembl_mc4r` | `sample_data/chembl_mc4r_cyp3a4_sar_admet.csv` | 42 | ChEMBL MC4R potency and CYP3A4 ADMET series |
| `decoy_300` | `sample_data/decoy_sar_admet_300.csv` | 300 | Simulated potency, CLint, solubility, Caco-2, hERG, CYP3A4, and Ames fields for testing only |
| `sar_quick` | `sample_data/sar_example_compounds.csv` | 6 | Small matched-pair set for quick SAR checks |

Simulated values in `decoy_sar_admet_300.csv` are synthetic test data, not experimental measurements.

## Core API endpoints

| Method | Path | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Service status, RDKit version, and available demo IDs |
| `GET` | `/api/demo/datasets` | List bundled demo datasets |
| `POST` | `/api/demo/load?dataset_id=chembl_mc4r` | Create a project and load a bundled dataset |
| `POST` | `/api/uploads/csv-sdf` | Ingest a CSV, SDF, or patent PDF file |
| `POST` | `/api/sar/summary` | Compute matched-pair SAR trends and scaffold groups |
| `GET` | `/api/molecules/{id}/design-ideas` | Generate RDKit analog proposals and descriptor deltas |
| `POST` | `/api/design/space` | Enumerate up to 10k analogs, cluster, and score with RF models |
| `POST` | `/api/design/human` | Evaluate a chemist-edited Ketcher SMILES sketch |
| `POST` | `/api/reports/briefing/export?format=docx` | Export a briefing report as Markdown or DOCX |

## Optional ASKCOS retrosynthesis

Set these environment variables before starting the backend to query an ASKCOS server before falling back to local RDKit routes.

```bash
export ASKCOS_API_BASE_URL="https://your-askcos-host"
export ASKCOS_TREE_SEARCH_ENDPOINT="/api/tree-search/mcts/call-sync-without-token"
```

## Tests

Run the backend test suite and frontend production build to verify local changes.

```bash
make test
make build
```

## Related projects

- [medchem-design-skills](https://github.com/yangsong0626/medchem-design-skills): standalone RDKit skills for N-walk, F-walk, bioisosteres, cyclization, BRICS fragment hopping, ring morphing, and linker optimization.

## License

MIT. See [LICENSE](LICENSE).
