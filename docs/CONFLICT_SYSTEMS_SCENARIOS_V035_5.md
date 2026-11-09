# Atlas Research v0.35.5 — Conflict Systems & Scenario Analysis

## Scope

Introduces an **analyst-authored, read-only conflict scenario workbench**, extending the v0.35 conflict, official-document, and humanitarian intelligence phase without creating another provider or weakening Atlas's source-review controls.

- **Scenarios → Conflict scenario workbench** inside a saved investigation.
- Two to five **competing alternatives**, each with a mechanism, supporting and challenging saved graph assertions, and observable warning indicators.
- Analyst-authored **causal drivers and directed links** (reinforces, counteracts, or uncertain) with rationale and optional evidence references. Causal links are **hypotheses**, not verified causal inference.
- A bounded list of project-scoped, saved graph evidence with safe source URLs. Convenient **Support A / Challenge A / Support B / Challenge B** actions populate the editable plan.
- Server-validated, reproducible **read-only preview** with an SHA-256 comparison marker. The marker is **not** a signed or approved intelligence edition.
- JSON export for later manual reuse. Drafts and previews are **not persisted by Atlas** in this first release; use the explicit export control.
- Clear warnings for missing source references, unverified saved claims, absent supporting/challenging citations, and evidence used in opposite roles across alternatives.

## API

- `GET /api/projects/{project_id}/scenarios/evidence`: first 250 saved relationship assertions, bounded metadata, project version.
- `POST /api/projects/{project_id}/scenarios/preview`: bounded analyst-provided scenario request, project-version locking, same-project edge validation, deterministic preview.

Individual access still requires a valid project grant. In users mode, scenario preview is an explicitly allowed read-only POST; **CSRF protection remains required**. Neither endpoint calls an external provider, modifies evidence, creates monitors, or writes a graph.

## Interpretation safeguards

1. **Evidence saved in Atlas ≠ a verified claim.** Provider labels, citations, and relationships remain attributable to their original sources and confidence labels.
2. **A causal mechanism is a hypothesis**, even when evidence is attached. Its direction is analyst-entered, not calculated.
3. **Warning indicators are specified, not monitored.** Analysts must configure and evaluate monitoring separately, and must not infer that absent observations prove a scenario false.
4. **No numeric probabilities or automated forecasts.** Scenario plausibility requires explicit analyst judgment and possible future calibration.
5. **Graph revision matters.** Stale requests return HTTP 409; foreign or deleted evidence IDs return HTTP 422 without exposing other projects.
6. **No automatic preservation.** Use `Export assessment JSON` if you need a copy. Audit-controlled scenario editions are a possible future enhancement.

## Installation

The Git patch intentionally adds only `app/conflict_scenarios.py`, tests, this document and the version increment. The guarded compatibility helper integrates the new router, read-only access-policy exception, and frontend menu with **no fuzzy Git hunks** in active files.

1. Verified database backup and isolated restore drill.
2. `git apply --check` and `git apply` the v0.35.5 patch.
3. Place `atlas_v0_35_5_scenario_compat.py` in `patches/` and run `--check` then `--apply`.
4. Regenerate frontend (`python3 make_frontend.py`), run tests, deployment and browser checks.
5. Commit the modified `app/main.py`, `app/access_control.py`, `frontend/src/atlas.js`, generated HTML, new module/tests/docs and `app/version.py`.

No Alembic migration, provider API key, or paid request is introduced. The database head remains `0027`.
