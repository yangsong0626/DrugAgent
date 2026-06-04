# Patent-to-SAR Agent

First MVP for uploading compound CSV/SDF data or patent PDFs with text-encoded SMILES, calculating RDKit descriptors, clustering by Morgan fingerprint similarity, reviewing structures in a React table, generating analog design proposals, exporting selected compounds, and building briefing reports.

The product direction is a medicinal chemistry design cockpit: upload SAR, detect potency and ADMET signals, generate a broad design space, collapse it into practical SAR lanes, let chemists edit molecules directly, and feed those human design decisions back into the next recommendation cycle.

Patent PDF extraction imports valid SMILES found in selectable PDF text, such as examples tables or `SMILES:` fields. When patents list IUPAC or chemical names instead, the backend can resolve those names to SMILES through PubChem PUG-REST before import. For image-based PDFs, the backend falls back to OCR when Tesseract is installed and can recognize text-encoded SMILES or IUPAC/name text from rendered page images. Pure chemical drawings still need structure-image extraction before import.

The Dashboard also includes an investment readiness evidence pack. It scores validation evidence, product workflow, moat, business packaging, and execution risk from the active project, then lists likely investor objections and the next de-risking moves.

It also includes a customer pilot package generator. Instead of pitching a generic AI drug-discovery platform, the Dashboard now recommends buyer-specific pilot wedges for biotech, large pharma, and CRO/medchem consultants.

The Design tab includes a human molecule sketcher loop powered by Ketcher. Chemists can load an agent proposal, directly edit atoms/bonds in a ChemDraw-like editor, evaluate RDKit descriptors/alerts/property proxies/synthetic feasibility, and save the human design as project feedback so later recommendations learn from chemist-authored structures. The design-space workflow uses Cyclizer or SyntheMol when configured, saves generated analog libraries and RF model predictions to disk, so chemists can reload a ~10k candidate set without regenerating it.

The Design tab is optimized for weekly make/test decisions:

- SAR lanes summarize large design spaces into potency exploration, solubility rescue, clearance reduction, low-risk fast-follow, polar-vector, and diversity lanes.
- Recommendation cards include a lab-meeting brief with hypothesis, make/review decision, property risk, and suggested falsification readout.
- Feedback is structured with reasons such as synthetic pain, weak SAR rationale, permeability risk, liability motif, and strong SAR hypothesis.
- Human sketches show descriptor deltas, route confidence, property risk, and a decision readout before saving the design back to project memory.

## Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

The API runs at `http://localhost:8000`.

Optional ASKCOS retrosynthesis configuration:

```bash
export ASKCOS_API_BASE_URL="https://your-askcos-host"
export ASKCOS_TREE_SEARCH_ENDPOINT="/api/tree-search/mcts/call-sync-without-token"
```

When ASKCOS is configured, retrosynthesis routes use that service first and fall back to the local RDKit template route when ASKCOS is unavailable.

## Frontend

```bash
cd frontend
npm install
npm run dev
```

The app runs at `http://localhost:5173`.

## CSV Format

CSV uploads need a SMILES column. The parser recognizes common names such as `smiles`, `SMILES`, `canonical_smiles`, and `structure`. Optional compound name columns include `name`, `compound_id`, and `ID`.

Try `sample_data/example_compounds.csv` for a quick end-to-end check, or `sample_data/decoy_sar_admet_300.csv` for a larger 300-compound simulated SAR/ADMET demo set.

The decoy demo set includes potency (`target_ic50_nm`, `target_pic50`) plus common ADMET fields including clearance, microsomal half-life, solubility, Caco-2/PAMPA permeability, efflux ratio, hERG, CYP inhibition, plasma protein binding, LogD, BBB category, and Ames call. Values are simulated for product testing only and are not experimental measurements.

## Patent PDF Extraction

Upload a patent PDF through the same intake endpoint:

```bash
curl -X POST http://localhost:8000/api/uploads/csv-sdf \
  -F "file=@patent.pdf"
```

The parser extracts selectable text page-by-page, prioritizes labeled `SMILES:` entries, validates candidates with RDKit, de-duplicates canonical structures, and stores PDF page/snippet metadata on each imported compound.

If no selectable SMILES are found, the backend looks for labeled IUPAC or chemical names such as `IUPAC name:`, `Chemical name:`, `Compound name:`, or `Example 12: 2-acetoxybenzoic acid`, then resolves those names to SMILES using PubChem PUG-REST.

If no selectable text candidates are found, the backend attempts OCR on rendered PDF page images using Tesseract plus `pytesseract`/PyMuPDF. OCR can recover text-encoded SMILES or IUPAC/name text embedded in image scans, but it does not convert structure drawings into SMILES.

## SAR Summary

After uploading a CSV/SDF with a numeric potency column, generate structured SAR JSON:

```bash
curl -X POST http://localhost:8000/api/sar/summary \
  -H "Content-Type: application/json" \
  -d '{
    "upload_id": "UPLOAD_ID",
    "potency_column": "ic50_nm",
    "potency_direction": "lower_is_better",
    "admet_columns": ["clint_ul_min_mg"],
    "min_fold_change": 3
  }'
```

The response includes key SAR trends, risky modifications, promising positions, suggested next analogs, scaffold groups, and a matched-pair evidence table.

Try `sample_data/sar_example_compounds.csv` for a quick SAR-specific check.

## Design Space

After uploading compounds, the Design tab can generate about 10k analog candidates with the local Cyclizer project when `CYCLIZER_PROJECT_DIR` points at that repo. If Cyclizer is unavailable, the backend tries SyntheMol when a SyntheMol CLI and score model are configured. If neither generator is configured, the backend uses a reaction-constrained fallback over medicinal chemistry building-block classes so the workflow remains usable. The generated library is clustered, projected into a t-SNE design map, and represented by one structure per cluster. If potency or ADMET assay columns are detected, the backend trains random forest regressors on the uploaded SAR table, saves checkpoints under `backend/data/model_checkpoints/`, and attaches predictions to the generated designs. The full design library is saved under `backend/data/design_artifacts/` and reused unless the request asks for a refresh.

Design-space results are presented as medicinal chemistry lanes rather than a raw molecule dump. Each lane exposes representative structures, descriptor movement, RF prediction confidence, makeability labels, and strategy rationale so chemists can decide which clusters deserve synthesis attention.

```bash
curl -X POST http://localhost:8000/api/design/space \
  -H "Content-Type: application/json" \
  -d '{"upload_id":"UPLOAD_ID","target_count":10000}'
```

Generator configuration:

Cyclizer:

```bash
export CYCLIZER_PROJECT_DIR="$HOME/Documents/cyclizer"
export CYCLIZER_SCRIPTS="cyclize.py bioisosteres.py fragment_replace.py rotatable_fragment_swap.py rotatable_middle_replace.py decorator.py"
export CYCLIZER_MAX_SOURCE_MOLECULES=24
export CYCLIZER_TIMEOUT_SECONDS=180
```

The local-project adapter runs each configured Cyclizer script against uploaded source SMILES and reads the generated SDF products back into DrugAgent. Cyclizer runs are stored under `backend/data/cyclizer_generations/`. Set `CYCLIZER_MODE=required` if you want `/api/design/space` to fail instead of falling back when Cyclizer is not available.

For a separate Cyclizer CLI that accepts CSV input and CSV output, configure `CYCLIZER_COMMAND`. By default, the backend runs that CLI as:

```bash
cyclizer --input INPUT_CSV --output OUTPUT_CSV --output-dir RUN_DIR --target-count TARGET_COUNT
```

If your Cyclizer build uses a different interface, put placeholders directly in `CYCLIZER_COMMAND`, for example:

```bash
export CYCLIZER_COMMAND="cyclizer run --sources {input} --out {output} --n {target_count}"
```

SyntheMol:

```bash
pip install synthemol

export SYNTHEMOL_COMMAND="synthemol"
export SYNTHEMOL_SCORE_MODEL_PATHS="models/chemprop"
export SYNTHEMOL_SCORE_TYPES="chemprop"
export SYNTHEMOL_CHEMICAL_SPACES="real wuxi"
export SYNTHEMOL_BUILDING_BLOCKS_SCORE_COLUMNS="activity"
export SYNTHEMOL_SEARCH_TYPE="rl"
export SYNTHEMOL_RL_MODEL_TYPE="chemprop"
export SYNTHEMOL_RL_MODEL_PATHS="models/chemprop/fold_0/model_0/model.pt"
export SYNTHEMOL_RL_PREDICTION_TYPES="classification"
```

Generated SyntheMol runs are stored under `backend/data/synthemol_generations/`. Set `SYNTHEMOL_MODE=required` if you want `/api/design/space` to fail instead of falling back when SyntheMol is not available.

Annotate a human-authored sketch before saving it as feedback:

```bash
curl -X POST http://localhost:8000/api/design/human \
  -H "Content-Type: application/json" \
  -d '{
    "smiles": "CC(=O)Oc1ccccc1C(=O)O",
    "source_smiles": "CCOc1ccc2nc(S(N)(=O)=O)sc2c1",
    "title": "Human sketch",
    "property_goal": "Reduce lipophilicity",
    "notes": "Chemist-authored design hypothesis."
  }'
```

## Decoy SAR/ADMET Dataset

Use the 300-compound decoy dataset when you need a richer demo than the tiny examples:

```bash
curl -X POST http://localhost:8000/api/uploads/csv-sdf \
  -F "file=@sample_data/decoy_sar_admet_300.csv"
```

Recommended columns for testing:

- Potency: `target_ic50_nm` or `target_pic50`
- ADMET: `clint_ul_min_mg`, `solubility_uM_pH7_4`, `caco2_papp_10e6_cm_s`, `herg_ic50_uM`, `cyp3a4_ic50_uM`
- Safety/category fields: `ames_call`, `bbb_category`

## Briefing Report Export

Generate a medicinal chemistry briefing report as JSON-backed Markdown:

```bash
curl -X POST http://localhost:8000/api/reports/briefing \
  -H "Content-Type: application/json" \
  -d '{
    "upload_id": "UPLOAD_ID",
    "project_name": "Patent SAR Briefing",
    "potency_column": "ic50_nm",
    "admet_columns": ["clint_ul_min_mg"],
    "min_fold_change": 3
  }'
```

Download report files:

```bash
curl -X POST "http://localhost:8000/api/reports/briefing/export?format=markdown" \
  -H "Content-Type: application/json" \
  -d '{"upload_id":"UPLOAD_ID","potency_column":"ic50_nm"}' \
  -o medchem_briefing.md

curl -X POST "http://localhost:8000/api/reports/briefing/export?format=docx" \
  -H "Content-Type: application/json" \
  -d '{"upload_id":"UPLOAD_ID","potency_column":"ic50_nm"}' \
  -o medchem_briefing.docx
```

## Investment Readiness

Score the active upload or project as a fundraising evidence pack:

```bash
curl "http://localhost:8000/api/insights/investment-readiness?upload_id=UPLOAD_ID"
```

For project-level memory, use `project_id` instead. The response includes an overall score, dimension scores, likely investor objections, evidence assets, and next actions.

## Customer Pilot Package

Generate buyer-specific wedges and pilot deliverables:

```bash
curl "http://localhost:8000/api/insights/pilot-package?upload_id=UPLOAD_ID"
```

The response recommends a wedge, then returns biotech, large-pharma, and CRO pilot packages with deliverables, success metrics, likely objections, counters, price tests, discovery questions, and red flags to avoid in customer calls.
