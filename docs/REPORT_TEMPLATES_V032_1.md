# Atlas Research v0.32.1 — Executive Report Templates

**Release:** `0.32.1`
**Migration:** `0024_briefing_report_templates` (adds one case-scoped table; previous `0023` briefing editions remain untouched).

## Analyst workflow

1. Open **Cases → Briefings** in an investigation.
2. Select **Classic briefing**, **Executive decision brief**, **Investigation assessment**, **Monitoring situation update**, or a saved custom template.
3. Supply an executive summary, analytical limitations, and at least one saved-source-backed analyst finding.
4. When a template is selected, complete its required report sections (minimum 20 characters of substantive text per included section). Optional sections may be left blank.
5. **Preview current draft** checks the current project revision, validates each source, resolves the template inside the same investigation, and returns a SHA-256 snapshot. Preview performs no write.
6. An individually authenticated investigation **editor** can explicitly **Issue immutable briefing**. The saved edition includes the exact resolved framework, report sections, findings, and preserved source metadata. It cannot be edited or overwritten through the API.
7. Download **Markdown** or a **print-ready, offline HTML** edition. The HTML includes executive summary, source-backed findings, structured sections, provenance register, limitations, digest, and a standing caution; it escapes all analyst-authored content. Use the browser's Print action to create a local PDF if desired. The API intentionally returns HTML as JSON content for a download Blob, not inline on the application origin.

## Reusable custom templates

Under **Create a reusable case template**, provide a template name and up to ten section headings. Add `*` to the end of a heading to require that section. Creating a template requires an individually authenticated editor and explicit confirmation; the server enforces role, investigation, idempotency and length constraints. Templates are **append-only**; create a new template if the framework needs to change. Saved templates are available only inside their investigation. The library permits up to 40 custom templates per investigation.

Three built-in structures are always available and cannot be edited: executive decision, investigative assessment, and monitoring situation update.

## Data and integrity model

- Existing non-template editions use the **unchanged `atlas-intelligence-briefing/v1`** snapshot format.
- Templated editions use `atlas-intelligence-briefing/v2` with `template` (resolved definition and its fingerprint) and `reportSections` (ordered, analyst-authored content).
- A custom template row has a SHA-256 of its canonical `projectId`, `name`, `description` and section definitions. Any mismatch blocks preview and template listing.
- Edition issuance requires the exact digest from a previous preview; changes to graph version, sources, narrative, selected template, or sections force re-preview. The resolved template is frozen into the edition; subsequent changes to a template row cannot change existing editions.
- A saved template does not certify source authenticity or replace human review. Existing evidence-integrity limitations and confidence caveats remain in every report.
- The API relies on Atlas's project-scoped access middleware. `GET /briefings/templates` permits readers; `POST /briefings/templates` requires an editor and an individually authenticated actor. **Do not** add template creation to `READ_ONLY_PROJECT_POST_SUFFIXES`.
- No external services, new credentials, background tasks, or AI-generated assertions are involved.

## API

| Endpoint | Purpose |
|---|---|
| `GET /api/projects/{project_id}/briefings/templates` | List three built-in templates and case-specific immutable definitions |
| `POST /api/projects/{project_id}/briefings/templates` | Explicitly create an audited custom template (individual editor required) |
| `POST /api/projects/{project_id}/briefings/preview` | Existing preview; optionally supply `templateId` and `sections` |
| `POST /api/projects/{project_id}/briefings/issue` | Existing issue; checks template and included sections against preview fingerprint |
| `GET /api/projects/{project_id}/briefings/{edition_id}/export?format=html` | Print-ready executive report; existing Markdown export unchanged |

**Example templated draft fields** (in addition to existing `BriefingDraft` fields):

```json
{
  "templateId": "builtin:executive",
  "sections": [
    {"key": "key-judgments", "body": "The saved evidence supports a qualified observation, not confirmed attribution."},
    {"key": "implications", "body": "An independent source check is needed before operational decisions are made."}
  ]
}
```

## Release validation

1. Verified backup and detached restore drill **before any patch or migration**.
2. `git apply --check`, `python3 make_frontend.py`, `python3 make_frontend.py --check`, `node --check frontend/src/atlas.js`.
3. `python3 -m scripts.authorization_inventory` and `python3 -m pytest -q tests/test_report_templates.py tests/test_intelligence_briefings.py`.
4. `python3 -m pytest -q tests` and browser smoke `python3 tests/browser_case_smoke.py` (now exercises executive preset preview as read-only).
5. Deploy `web worker scheduler`, confirm `alembic current` is `0024 (head)` and `/api/health` reports `0.32.1`.
6. Manually verify user editor/viewer permissions, case isolation, custom template creation, preview, issued edition, HTML/Markdown, and legacy v0.32.0 editions.
7. Stage only relevant release files, commit/push, and confirm GitHub Actions (including PostgreSQL backup-and-restore drill) is green.

**Rollback warning:** Alembic downgrade `0024 → 0023` deletes reusable custom template records. Do not use downgrade to troubleshoot a deployed release. Restore a verified backup following the existing operator procedure if recovery is needed.
