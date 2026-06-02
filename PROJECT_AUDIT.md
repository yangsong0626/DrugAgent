# Project Audit

Date: 2026-06-02

Scope: repository audit only. No application source code was changed. I reviewed the README, backend routes/models/storage/services, frontend pages/API/types, package files, sample data, local generated data, and ran smoke checks where safe.

Smoke checks:

- Frontend `npm run build` passed.
- Build warning: one generated JS chunk is about 24 MB minified / 7.1 MB gzip, which is far too large for an MVP.
- Backend imports successfully from `backend/.venv`.
- There are no test or spec files in the repository.

## 1. What The Project Is Currently Trying To Be

This project is trying to be a medicinal chemistry decision cockpit:

- Upload compound data from CSV/SDF/patent PDFs.
- Normalize structures, calculate RDKit descriptors, cluster compounds.
- Infer potency and ADMET columns.
- Produce SAR summaries and reports.
- Generate next-round analog designs.
- Enumerate large design spaces with SyntheMol or a fallback generator.
- Let chemists edit molecules through Ketcher.
- Score synthetic feasibility and retrosynthesis routes.
- Search commercial analog catalogs.
- Generate investor readiness, validation benchmark, and customer pilot packages.

The honest read: it is not one product yet. It is several product pitches living in the same codebase. The strongest product hiding inside it is:

> "Upload a medchem SAR table and get a credible lab-meeting brief: structures, assay-column detection, SAR trends, property risks, next-round analog hypotheses, and an exportable report."

That is a real MVP. The rest is mostly speculative surface area around it.

## 2. What Is Overcomplicated

The app is overcomplicated in both product scope and implementation shape.

### Too many products at once

The current app tries to serve:

- Bench medicinal chemists.
- Startup founders.
- Investors.
- Business-development users.
- Platform-validation reviewers.
- Commercial analog sourcing.
- Patent-mining workflows.
- Generative design workflows.

Those users do not need the same first screen. The Dashboard currently mixes scientific workflow, customer-pilot packaging, fundraising readiness, validation scoring, Enamine catalog status, timeline history, and project readiness. That makes the product feel less trustworthy because it is claiming maturity before the core workflow is excellent.

### Design workflow is doing too much

The Design tab has at least three separate jobs:

- Generate next-round recommendations from existing SAR.
- Enumerate a 1k-15k molecule design space.
- Let users sketch/edit molecules with Ketcher and save feedback.

Each of these could be its own product feature. Combined, they create a large, fragile UI and a huge frontend bundle. Ketcher is loaded into the main app bundle instead of being isolated behind a lazy-loaded editor path.

### Fallbacks make claims fuzzy

Several features have "real integration if configured, heuristic fallback otherwise" behavior:

- SyntheMol design-space generation.
- ASKCOS retrosynthesis.
- Patent PDF OCR/name resolution.
- RF assay prediction models.

Fallbacks are useful for demos, but here they blur the line between validated capability and placeholder logic. A chemist will quickly ask: "Did the agent actually use SyntheMol/ASKCOS, or did it invent a plausible-looking result?" The product needs to answer that visibly and honestly.

### Backend service layer is too broad

`backend/app/api/routes.py` imports and wires almost everything in one router. The service directory has more than 8,000 lines spread across many ambitious modules. Some individual services are very large:

- `backend/app/services/design_space.py`: 1,089 lines.
- `backend/app/services/next_round_design.py`: 901 lines.
- `backend/app/services/report_generator.py`: 689 lines.
- `backend/app/services/design_ideas.py`: 643 lines.
- `backend/app/services/data_curation.py`: 517 lines.
- `backend/app/services/retrosynthesis.py`: 510 lines.

That is too much logic without tests, clear product boundaries, or stable contracts.

### Runtime data is noisy

`backend/data/` is ignored by git, but the local workspace contains about 202 MB of generated uploads, SQLite data, and design artifacts. That is not a source-control issue right now, but it makes local repo work noisy and hides what is actually source versus generated state.

## 3. What Is Missing For A Usable MVP

The MVP is missing focus, not code volume.

### A clear first-use workflow

A new user should land on a short path:

1. Upload SAR CSV/SDF.
2. Confirm structure/name/potency/ADMET columns.
3. Review compounds and outliers.
4. Generate SAR brief.
5. Generate a small next-round recommendation set.
6. Export report.

The current UI starts at a dashboard with many advanced panels and empty states. It feels like a product trying to prove it has many features, not one product guiding the user to value.

### Project selection and reload

Upload creates a project, but there is no obvious project browser or saved-project reload workflow in the frontend. Persistence exists in SQLite, but the user experience still feels session-based.

### Trust-building data validation

The app needs a strong "what did we import and infer?" step:

- Which column was used as SMILES?
- Which compounds were skipped and why?
- Which duplicates were removed?
- Which potency column was inferred?
- What direction and units were assumed?
- Which ADMET columns were included?
- Which values could not be parsed?

Without this, the downstream SAR/design output is not auditable.

### A credible SAR workbench

The backend has SAR summary/workbench services, but the MVP needs one sharp frontend experience:

- Ranked compounds by potency/property balance.
- Cluster/series grouping.
- Matched-pair or nearest-neighbor evidence.
- Clear property-risk flags.
- A small set of "what changed, what happened, what to try next" conclusions.

This should be the product center. Everything else should orbit it.

### Recommendation confidence and provenance

Next-round analog cards need to say exactly why they exist:

- Source compound.
- Structural change.
- Expected benefit.
- Supporting SAR evidence.
- Property tradeoff.
- Makeability confidence.
- Known caveat.
- Whether this came from a real configured engine or local heuristic logic.

The app has many of these fields internally, but the product needs to make provenance impossible to miss.

### Tests

There are no test files. For a chemistry workflow, this is a serious gap. The MVP needs at minimum:

- CSV parsing tests.
- SDF parsing tests.
- Invalid SMILES tests.
- Deduplication/curation tests.
- Column inference tests.
- SAR summary tests on sample data.
- Report generation smoke tests.
- API route smoke tests.

### Deployment/run reliability

README setup is basic, but there is no single command, health check, seed demo, or backend/frontend integration smoke script. A 7-day MVP needs a reproducible demo path.

## 4. Code Likely Fragile Or Messy

### `backend/app/api/routes.py`

This file is a broad integration point for upload, projects, molecules, commercial catalogs, insights, design, exports, SAR, reports, and placeholders. It is readable enough, but it has become a product router rather than a coherent API boundary. Any schema change risks touching many features.

Fragility risk: high.

### `backend/app/chem/parsers.py`

The CSV/SDF path is reasonable. The patent PDF path is fragile:

- Regex extraction of SMILES from arbitrary patent text.
- Optional OCR via system Tesseract.
- Optional name-to-SMILES resolution via PubChem network calls.
- Candidate heuristics that can misidentify text as chemistry.

This is okay as experimental tooling, but it should not be a core MVP promise unless heavily tested.

Fragility risk: high for PDF, medium for CSV/SDF.

### `backend/app/storage/database.py`

SQLite is fine for MVP. The issue is schema lifecycle:

- Manual `CREATE TABLE IF NOT EXISTS`.
- A few ad hoc `ALTER TABLE` migrations.
- JSON blobs for important bodies/designs/properties.
- No migration framework.
- No explicit indexes for common project/upload lookups.

This is acceptable for a prototype, but fragile as soon as project history and feedback matter.

Fragility risk: medium.

### `backend/app/services/design_space.py`

This is too large and too ambitious. It mixes design generation, SyntheMol invocation, fallback enumeration, projection, clustering, scoring, RF prediction attachment, artifact caching, and response compaction.

Fragility risk: high.

### `backend/app/services/next_round_design.py`

This is the most promising feature area, but it is also full of heuristic scoring, global caching, analog generation, preference adjustment, route attachment, and portfolio selection in one place. It needs tests and clearer provenance.

Fragility risk: high, but worth salvaging.

### `backend/app/services/report_generator.py` and `design_proposal_report.py`

Useful, but they risk becoming "pretty narrative generators" unless tightly tied to validated SAR evidence. Reports should be the final expression of the workflow, not a separate claim engine.

Fragility risk: medium.

### `frontend/src/pages/DashboardPage.tsx`

The dashboard is product-strategy heavy and user-workflow light. Investor readiness, validation, and customer pilot panels are impressive-looking but distract from the medchem workflow.

Fragility risk: medium. Product-confusion risk: high.

### `frontend/src/pages/DesignPage.tsx`

This page is doing too much. It carries recommendation generation, enumeration, commercial analog upload/search, Ketcher sketching, feedback, route viewing, filters, and modes. It also pulls Ketcher into the app bundle.

Fragility risk: high.

### `frontend/src/api/client.ts`

The client probes several possible backend URLs and treats some 404s as backend mismatch. That is friendly during local iteration, but it can mask configuration problems and make debugging confusing.

Fragility risk: medium.

### Generated/runtime state

The local `backend/data/` directory contains many uploaded files and design-space JSON artifacts. It is ignored by git, but the volume suggests the app is doing expensive work synchronously and relying on local artifact state.

Fragility risk: medium.

## 5. What Should Be Deleted Or Postponed

Do not delete source immediately unless the team is ready to narrow the product. But for the MVP, these should be removed from the primary UI or explicitly marked experimental.

### Postpone from MVP

- Investment readiness scoring.
- Customer pilot package generator.
- Validation benchmark panel.
- 10k design-space enumeration map.
- SyntheMol integration as a headline feature.
- ASKCOS retrosynthesis as a headline feature.
- Ketcher human sketching loop.
- Patent PDF OCR/name-resolution workflow.
- Commercial catalog upload/search.
- RF model predictions from tiny uploaded SAR tables.
- Project decision timeline beyond simple report/design history.

### Keep, but simplify

- CSV/SDF upload.
- RDKit descriptors and structure rendering.
- Curation/deduplication report.
- Column inference.
- Molecule table.
- Cluster/series summaries.
- SAR summary/workbench.
- Small next-round recommendation set.
- Briefing report export.

### Delete or hide from first-run UI

- Dashboard panels that talk about fundraising, investor objections, business packaging, and pilot pricing.
- "Enumerate" as a top-level tab.
- Any claim that fallback-generated designs are equivalent to SyntheMol output.
- Any UI that suggests the system has learned from chemist feedback before feedback has materially changed recommendations.

## 6. Smallest Impressive MVP To Ship In 7 Days

Ship this:

> A SAR Briefing Copilot for medicinal chemists.

The 7-day MVP should do one thing extremely well:

1. User uploads a CSV/SDF SAR table.
2. App validates compounds, deduplicates, and shows exactly what it imported.
3. App infers potency and ADMET columns, then asks the user to confirm.
4. App shows a compound table with structures, descriptors, assay values, clusters, and risk flags.
5. App generates a concise SAR brief:
   - best compounds,
   - major series/clusters,
   - potency/property tradeoffs,
   - matched or nearest-neighbor SAR evidence,
   - liability patterns,
   - next experiments.
6. App proposes 8-12 next-round analogs with source compound, structural change, rationale, predicted descriptor deltas, makeability note, and confidence/provenance.
7. User exports a Markdown/DOCX briefing report.

Why this is impressive:

- It turns a messy medchem table into a lab-meeting-ready brief.
- It feels useful even with a small dataset.
- It can be demoed with the included decoy SAR/ADMET data.
- It is honest about what is inferred versus known.
- It does not require external SyntheMol, ASKCOS, PubChem, OCR, or commercial catalog setup.

The MVP should not claim to discover drugs. It should claim to accelerate SAR triage and next-round planning.

## 7. Next 5 Implementation Tasks

Each task is intentionally sized for one Codex session.

### Task 1: Add MVP Smoke Tests Around The Core Backend

Goal: prove the core workflow works before adding or reshaping UI.

Implementation scope:

- Add tests for CSV upload parsing using `sample_data/decoy_sar_admet_300.csv`.
- Test descriptor calculation and invalid SMILES handling.
- Test curation deduplication/skipped count behavior.
- Test assay column inference.
- Test SAR summary generation.
- Test briefing report generation.
- Add a simple command in README or package tooling to run backend tests.

Acceptance criteria:

- A fresh backend venv can run the tests with one command.
- Tests do not require network access.
- Tests do not depend on existing `backend/data/` runtime state.
- At least one test verifies `target_ic50_nm` or `target_pic50` is inferred as potency.
- At least one test verifies common ADMET columns are detected.
- At least one test verifies report generation returns non-empty Markdown with project-specific content.

### Task 2: Build A Real Upload Review And Column Confirmation Step

Goal: make the first value moment auditable.

Implementation scope:

- After upload, show imported count, skipped count, duplicate count, invalid count, and warnings.
- Show inferred SMILES/name/potency/ADMET columns.
- Let the user confirm potency column and direction.
- Let the user include/exclude ADMET columns.
- Store the confirmed selection in frontend state for SAR/design/report calls.

Acceptance criteria:

- Uploading the decoy dataset lands on a review screen, not a generic dashboard.
- The user can see why compounds were skipped or deduplicated at a summary level.
- The user can confirm `target_ic50_nm` as lower-is-better or `target_pic50` as higher-is-better.
- SAR and report calls use the confirmed settings.
- If no potency column is detected, the app gives a clear next action instead of showing empty panels.

### Task 3: Replace The Dashboard With A Focused MVP Workflow Home

Goal: remove product confusion and guide the user through the core workflow.

Implementation scope:

- Hide or remove first-run panels for investment readiness, pilot package, validation benchmark, and commercial catalog status.
- Present a simple workflow status: Upload, Review Columns, Analyze SAR, Generate Recommendations, Export Report.
- Add a project/upload selector or recent project list.
- Keep the screen dense and practical, not pitch-like.

Acceptance criteria:

- A new user sees exactly what to do next.
- Existing uploaded projects can be re-opened from the UI.
- No fundraising, pilot-pricing, investor-objection, or customer-wedge copy appears in the MVP home.
- Empty states point to the next core workflow action.
- Navigation has no top-level `Enumerate` tab in MVP mode.

### Task 4: Tighten The SAR Workbench Into A Lab-Meeting View

Goal: make the scientific output credible and inspectable.

Implementation scope:

- Show best compounds ranked by confirmed potency/property context.
- Show clusters/series with representative structures and key assay ranges.
- Show property-risk summaries.
- Show matched-pair or nearest-neighbor evidence where available.
- Show "recommended next experiments" as grounded SAR statements, not generic advice.

Acceptance criteria:

- With the decoy dataset, the SAR page displays at least three useful sections: best compounds, series/clusters, and evidence-backed trends.
- Each trend names the compounds or cluster involved.
- The page distinguishes measured assay data from calculated descriptors.
- The user can navigate from a trend/recommendation to the relevant molecule rows.
- The page can be screenshotted for a lab meeting without relying on the report export.

### Task 5: Make Next-Round Recommendations Small, Honest, And Exportable

Goal: turn design generation into a trustworthy shortlist.

Implementation scope:

- Generate 8-12 recommendations by default, not 24+.
- For each recommendation, show source compound, change, rationale, expected benefit, descriptor deltas, main risk, makeability note, and provenance.
- Label outputs clearly as "local heuristic recommendation" unless a configured engine was actually used.
- Let users select recommendations for the briefing report.
- Remove or hide Ketcher/editing and 10k enumeration from the primary recommendation flow.

Acceptance criteria:

- The default recommendation run completes quickly on the decoy dataset.
- Every recommendation has a source molecule and visible structural change.
- Every recommendation has at least one supporting evidence statement and one risk/caveat.
- The UI never implies SyntheMol/ASKCOS was used when fallback logic was used.
- Selected recommendations appear in exported Markdown/DOCX report.

## 8. Acceptance Criteria For The 7-Day MVP

The MVP is shippable when all of these are true:

- A fresh user can run backend and frontend from README instructions.
- Uploading `sample_data/decoy_sar_admet_300.csv` completes without manual backend setup beyond dependencies.
- The app shows a clear upload review and column confirmation step.
- The app produces a useful SAR workbench view using confirmed assay settings.
- The app generates 8-12 next-round recommendations with visible evidence, risks, and provenance.
- The app exports a Markdown or DOCX report that includes SAR findings and selected recommendations.
- The frontend production build passes.
- Backend smoke tests for upload, inference, SAR, and report generation pass.
- No primary MVP screen contains fundraising, customer-pilot, or validation-benchmark language.
- No primary MVP screen depends on SyntheMol, ASKCOS, Tesseract, PubChem, or Enamine catalog setup.

## Brutal Bottom Line

The project has enough code to look broad, but not enough proof to feel dependable. The danger is not that it lacks features. The danger is that it has too many half-believable features competing with the one valuable workflow.

The best 7-day move is to stop trying to be an autonomous drug-discovery platform and become a sharp SAR briefing copilot. Make upload-to-brief excellent, honest, fast, and demoable. Then add sketching, enumeration, commercial analogs, retrosynthesis, and investor/customer packaging only after the core medchem workflow earns trust.
