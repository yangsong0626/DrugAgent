# Roadmap

This roadmap converts `PROJECT_AUDIT.md` into five implementation tasks. The product target is a focused SAR Briefing Copilot: upload assay-backed compounds, validate the data, analyze SAR, produce a small honest next-round design shortlist, and export a useful briefing report.

Do not implement all tasks in one pass. Each task should be small enough for one Codex session.

## Task 1: Add Core Backend Smoke Tests

### Goal

Create a minimal safety net around the upload-to-briefing workflow before changing product behavior. The first milestone is proving that CSV parsing, curation, assay inference, SAR summary, design recommendation generation, and report generation work without network access or existing runtime state.

### Files Likely To Modify

- `backend/requirements.txt`
- `backend/tests/test_parsers.py`
- `backend/tests/test_column_inference.py`
- `backend/tests/test_sar_summary.py`
- `backend/tests/test_reports.py`
- `backend/tests/test_next_round_design.py`
- `backend/tests/conftest.py`
- `README.md`

### Exact Implementation Details

- Add `pytest` to backend dependencies.
- Create a `backend/tests/` directory.
- Use `sample_data/decoy_sar_admet_300.csv` as the primary fixture.
- Tests should call service functions directly where possible:
  - `parse_csv`
  - `curate_records`
  - `infer_assay_columns`
  - `generate_sar_summary`
  - `build_briefing_report`
  - `generate_next_round_designs`
- Use temporary upload IDs and temporary paths where needed.
- Avoid tests that depend on `backend/data/patent_sar.sqlite3`.
- Avoid tests that require PubChem, Tesseract, ASKCOS, SyntheMol, or Enamine catalogs.
- Add a README test command under the backend setup section.
- Keep tests focused on behavior, not implementation internals.

### Things Not To Touch

- Do not refactor services yet.
- Do not change frontend code.
- Do not change the database schema.
- Do not add network-based tests.
- Do not add tests for patent PDF OCR/name resolution in this task.
- Do not clean or delete `backend/data/`.

### Acceptance Criteria

- Backend tests run with one command from `backend/`.
- Tests pass in a fresh local runtime with dependencies installed.
- At least one test verifies valid compounds are parsed from the decoy CSV.
- At least one test verifies invalid or duplicate records are handled by curation logic.
- At least one test verifies `target_ic50_nm` or `target_pic50` is inferred as potency.
- At least one test verifies common ADMET columns are detected.
- At least one test verifies SAR summary output includes non-empty trend or recommendation content.
- At least one test verifies report generation returns non-empty Markdown with project-specific content.
- At least one test verifies next-round recommendations include source molecule, rationale, risk, and provenance-like metadata.

### Test Commands

```bash
cd backend
.venv/bin/python -m pytest
```

```bash
cd frontend
npm run build
```

## Task 2: Add Upload Review And Assay Column Confirmation

### Goal

Make the first user workflow auditable. After upload, the app should show what was imported, what was skipped, which assay columns were inferred, and let the user confirm potency/ADMET settings before SAR, design, or report generation.

### Files Likely To Modify

- `frontend/src/App.tsx`
- `frontend/src/pages/UploadPage.tsx`
- `frontend/src/pages/SarPage.tsx`
- `frontend/src/pages/DesignPage.tsx`
- `frontend/src/pages/ReportPage.tsx`
- `frontend/src/api/client.ts`
- `frontend/src/types/molecule.ts`
- `frontend/src/styles.css`
- Possibly `backend/app/models/schemas.py`
- Possibly `backend/app/api/routes.py`
- Possibly `backend/app/services/data_curation.py`

### Exact Implementation Details

- Add frontend state for confirmed assay settings:
  - `potencyColumn`
  - `potencyDirection`
  - `admetColumns`
  - `assaySettingsConfirmed`
- After upload completes, route the user to an upload review state instead of the broad dashboard.
- Fetch or use upload response curation data:
  - imported count
  - skipped count
  - duplicate count
  - invalid count
  - warnings or curation notes
- Call `inferAssayColumns` after upload.
- Render a compact review panel with:
  - detected potency columns
  - recommended potency column
  - lower-is-better / higher-is-better control
  - detected ADMET columns with include/exclude controls
  - curation summary
- Add a "Confirm and analyze SAR" action.
- Pass confirmed settings into SAR, design, and report pages instead of letting each page silently infer its own defaults.
- If backend curation details are too thin, add only summary fields to response models. Keep backend changes small.
- If no potency column is inferred, show a clear "select a column manually" state.

### Things Not To Touch

- Do not redesign the full dashboard in this task.
- Do not remove advanced features yet.
- Do not change parser behavior unless required to expose curation summary cleanly.
- Do not implement project reload yet.
- Do not add Ketcher or design-space changes.
- Do not change report content beyond using confirmed assay settings.

### Acceptance Criteria

- Uploading `sample_data/decoy_sar_admet_300.csv` lands on a review/confirmation experience.
- The review shows imported and skipped counts.
- The review shows duplicate/invalid summary if available.
- The review recommends `target_ic50_nm` or `target_pic50`.
- The user can choose potency direction.
- The user can include or exclude ADMET columns.
- SAR generation uses the confirmed potency column, direction, and ADMET columns.
- Report generation uses the confirmed potency column, direction, and ADMET columns.
- If no potency column is detected, the app does not show misleading empty SAR panels.

### Test Commands

```bash
cd backend
.venv/bin/python -m pytest
```

```bash
cd frontend
npm run build
```

Manual smoke test:

```bash
cd backend
.venv/bin/python -m uvicorn app.main:app --reload
```

```bash
cd frontend
npm run dev
```

Then upload `sample_data/decoy_sar_admet_300.csv` and confirm assay settings.

## Task 3: Replace The Dashboard With A Focused MVP Workflow Home

### Goal

Remove product confusion from the first screen. The home experience should guide users through Upload, Review Columns, Analyze SAR, Generate Recommendations, and Export Report. Advanced business, fundraising, validation, commercial catalog, and enumeration concepts should be hidden from the MVP path.

### Files Likely To Modify

- `frontend/src/App.tsx`
- `frontend/src/pages/DashboardPage.tsx`
- `frontend/src/pages/UploadPage.tsx`
- `frontend/src/api/client.ts`
- `frontend/src/types/molecule.ts`
- `frontend/src/styles.css`
- Possibly `backend/app/api/routes.py`
- Possibly `backend/app/models/schemas.py`

### Exact Implementation Details

- Rename or reshape the dashboard into an MVP workflow home.
- Remove or hide these panels from the primary screen:
  - investment readiness
  - validation benchmark
  - customer pilot package
  - fundraising/business positioning
  - Enamine/commercial catalog readiness
- Remove `Enumerate` from top-level navigation for the MVP path.
- Keep `Design` focused on next-round recommendations only.
- Add a recent projects/uploads section:
  - Use existing `/api/projects` if sufficient.
  - If needed, add minimal frontend client functions to list projects and load project molecules.
- Add workflow status cards:
  - Upload data
  - Review assay settings
  - Analyze SAR
  - Generate recommendations
  - Export report
- Make each card action-oriented and route to the next useful page.
- Empty state should point to upload, not business claims.
- Keep styling dense and operational.

### Things Not To Touch

- Do not delete backend endpoints for postponed features.
- Do not remove service files.
- Do not implement new design generation logic.
- Do not add project collaboration, auth, or permissions.
- Do not redesign the molecule table in this task.
- Do not change chemistry calculations.

### Acceptance Criteria

- A new user sees a clear workflow and obvious upload action.
- No primary MVP home copy mentions fundraising readiness, investor objections, customer pilot packages, validation benchmark, or pilot pricing.
- `Enumerate` is not a top-level MVP navigation tab.
- Existing projects/uploads can be reopened or at least listed with clear next action.
- Empty states lead users to the next core workflow step.
- The page remains useful with no active upload and with an active upload.
- Frontend build passes.

### Test Commands

```bash
cd frontend
npm run build
```

```bash
cd backend
.venv/bin/python -m pytest
```

Manual smoke test:

```bash
cd backend
.venv/bin/python -m uvicorn app.main:app --reload
```

```bash
cd frontend
npm run dev
```

Then verify the first screen before upload, after upload, and after reopening an existing project/upload.

## Task 4: Tighten SAR Workbench Into A Lab-Meeting View

### Goal

Make the SAR page the scientific center of the MVP. It should be credible enough to screenshot for a lab meeting: best compounds, series/clusters, measured assay context, calculated property risks, and evidence-backed trends.

### Files Likely To Modify

- `frontend/src/pages/SarPage.tsx`
- `frontend/src/components/MoleculeTable.tsx`
- `frontend/src/api/client.ts`
- `frontend/src/types/molecule.ts`
- `frontend/src/styles.css`
- Possibly `backend/app/services/sar_workbench.py`
- Possibly `backend/app/services/sar_summary.py`
- Possibly `backend/app/models/schemas.py`
- Possibly `backend/app/api/routes.py`

### Exact Implementation Details

- Use confirmed assay settings from Task 2.
- Call `/api/sar/workbench` as the primary data source if it already returns enough structure.
- If response fields are insufficient, extend `sar_workbench.py` response minimally.
- The page should include:
  - assay settings summary
  - best compounds ranked by potency/property balance
  - cluster or series summaries with representative structures
  - property-risk summary using measured ADMET and calculated descriptors
  - SAR trends with named compounds or cluster references
  - next experiment suggestions grounded in observed data
- Clearly distinguish measured assay columns from calculated descriptors.
- Add links/actions from SAR sections to relevant molecule rows where feasible.
- Avoid generic advice. Every trend should reference source compounds, property values, or clusters.

### Things Not To Touch

- Do not implement new external ML models.
- Do not add SyntheMol, ASKCOS, PubChem, or commercial catalog dependencies.
- Do not rebuild the report generator in this task.
- Do not add Ketcher/sketching features.
- Do not alter upload parsing unless a bug blocks SAR display.
- Do not overfit the UI only to the decoy dataset column names.

### Acceptance Criteria

- With `sample_data/decoy_sar_admet_300.csv`, SAR page displays at least:
  - best compounds
  - series/clusters
  - SAR/property trends
  - next experiments
- Each trend references compounds, clusters, or specific measured columns.
- Measured assay data and calculated descriptors are visually or textually distinct.
- If no potency column is selected, the page shows a clear configuration prompt.
- The page can be used without opening the report tab.
- Backend tests pass.
- Frontend build passes.

### Test Commands

```bash
cd backend
.venv/bin/python -m pytest
```

```bash
cd frontend
npm run build
```

Manual smoke test:

```bash
cd backend
.venv/bin/python -m uvicorn app.main:app --reload
```

```bash
cd frontend
npm run dev
```

Then upload `sample_data/decoy_sar_admet_300.csv`, confirm assay settings, and inspect SAR page.

## Task 5: Make Next-Round Recommendations Small, Honest, And Exportable

### Goal

Turn design generation into a trustworthy shortlist instead of a broad "AI design" surface. The MVP should produce 8-12 next-round analog recommendations with source compound, structural change, evidence, expected benefit, risk, descriptor deltas, makeability note, and visible provenance.

### Files Likely To Modify

- `frontend/src/pages/DesignPage.tsx`
- `frontend/src/pages/ReportPage.tsx`
- `frontend/src/api/client.ts`
- `frontend/src/types/molecule.ts`
- `frontend/src/styles.css`
- Possibly `backend/app/services/next_round_design.py`
- Possibly `backend/app/services/report_generator.py`
- Possibly `backend/app/services/design_proposal_report.py`
- Possibly `backend/app/models/schemas.py`
- Possibly `backend/app/api/routes.py`

### Exact Implementation Details

- Set default recommendation count to 8-12.
- Keep recommendation generation tied to confirmed assay settings.
- Simplify the primary Design page to recommendation review:
  - source molecule
  - proposed analog structure
  - structural change / transform title
  - rationale
  - supporting evidence
  - expected benefit
  - main risk
  - descriptor deltas
  - synthetic feasibility / makeability note
  - provenance label
- Add clear provenance copy:
  - "Local heuristic recommendation" when generated by local transform/scoring logic.
  - Only mention SyntheMol/ASKCOS if metadata proves they were used.
- Hide or move out of the MVP path:
  - 10k enumeration map
  - Ketcher human sketcher
  - commercial analog upload/search
  - broad route exploration
- Add selection state for recommendations to include in report.
- Ensure selected recommendations flow into Markdown/DOCX export. If the current report API cannot accept selected recommendations, add a minimal request field and report section.
- Keep route details as optional supporting information, not the core promise.

### Things Not To Touch

- Do not delete `design_space.py` or SyntheMol code.
- Do not remove Ketcher dependencies in this task unless it is trivial and safe. Hiding/lazy-loading is enough for MVP.
- Do not claim model-predicted potency unless there is validated assay-model support.
- Do not add commercial catalog requirements.
- Do not add new chemistry generation algorithms.
- Do not expand recommendation count beyond MVP default.

### Acceptance Criteria

- Default recommendation run returns 8-12 recommendations.
- Recommendation generation completes quickly on `sample_data/decoy_sar_admet_300.csv`.
- Every card shows source molecule, proposed analog, rationale, evidence, risk/caveat, descriptor deltas, makeability note, and provenance.
- The UI does not imply SyntheMol or ASKCOS was used when fallback/local logic was used.
- Users can select recommendations for export.
- Exported Markdown or DOCX includes selected recommendations.
- Frontend production build passes.
- Backend tests pass.
- The large Ketcher/editor workflow is not loaded or shown in the primary MVP path.

### Test Commands

```bash
cd backend
.venv/bin/python -m pytest
```

```bash
cd frontend
npm run build
```

Manual smoke test:

```bash
cd backend
.venv/bin/python -m uvicorn app.main:app --reload
```

```bash
cd frontend
npm run dev
```

Then upload `sample_data/decoy_sar_admet_300.csv`, confirm assay settings, generate recommendations, select several, and export a report.

## Overall Done State

The 5-task plan is complete when:

- Backend tests cover the core MVP workflow.
- New users are guided through upload, review, SAR, recommendations, and export.
- Advanced speculative surfaces are hidden from the primary workflow.
- SAR output is grounded in measured data and calculated descriptors.
- Recommendations are small, inspectable, and honest about provenance.
- `npm run build` passes.
- `.venv/bin/python -m pytest` passes from `backend/`.
- The demo dataset supports a reliable end-to-end walkthrough without network access.
