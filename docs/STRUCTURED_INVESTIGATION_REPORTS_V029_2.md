# Atlas v0.29.2 — Structured Investigation Reports & Evidence Export

## Purpose

**Cases → Report → Structured report builder** produces portable, text-first investigation reports from the **currently saved database revision**. It builds on the existing printable HTML case report; it does not replace HTML or the separate project JSON backup.

| Format | Extension | Use |
| --- | --- | --- |
| Markdown report | `.md` | Human-readable report with headings, evidence references and editable prose |
| Plain text report | `.txt` | Readable UTF-8 file without Markdown software |
| Structured evidence report | `.json` | Schema-marked, machine-readable normalized register (`atlas-report/1`) |
| Existing printable case report | `.html` | Browser printing and PDF via the browser; unchanged by this release |

### Report sections

The generated report includes a version-stamped header, executive coverage summary, optional deterministic analytical observations and research questions, chronology of saved observation dates, entity register, relationship evidence register, registered case sources, optional analyst commentary, and explicit methodology/privacy limitations.

Evidence tags `[N0001]`, `[E0001]` and `[S0001]` identify entities, saved directed relationships, and registered case sources **within that export**. Every JSON register entry also includes its original Atlas ID. Reference numbers can change if a report is regenerated with different selections; original IDs retain identity across exports.

Source coverage is the share of saved relationships with a citation or URL, *not* a verification score. Multiple publishers do not guarantee independent corroboration. Graph connectivity, matched names or provider references do not establish shared ownership, identity or wrongdoing. Review all original sources before publishing.

### Scope and editing

- Entire saved investigation (default), or **only selected graph entities**. The scoped report includes edges only when **both endpoints** are selected. Registered case sources must link to at least one selected entity; unlinked project-wide source entries are deliberately omitted in this mode. Analysis is recomputed from the scoped graph, not copied from a full-project summary.
- Individual sections may be included or omitted. Disabling the source register also omits source-register chronology entries. Section selection controls presentation, **not complete sensitive-data sanitization**: for example, the deterministic analysis can still describe relationships when the detailed relationship register is disabled.
- Analyst notes can be supplied before generation. For `.md` and `.txt`, the preview is editable when its content is at most 120,000 characters; manual edits go only into the downloaded draft and are **not saved** to Atlas or revalidated as source-grounded facts. JSON previews are read-only. Larger reports show a truncated preview and download the full generated content.
- Optionally omit dedicated source URL fields from all report formats. **This does not redact identifiers, free-text notes, citations, titles, or URL text embedded in other fields.** Inspect the file before sharing; this is not an anonymization tool.
- A dated chronology is formed from saved relationship and case-source observation fields; parseable ISO timestamps sort chronologically, while nonstandard saved date strings are listed afterward. Atlas does not independently validate those timestamps.

### Limits, integrity and privacy

The server enforces a maximum of **2,000 included entities, 5,000 included relationships and 2,000 included case sources** per export. Oversized reports receive an explicit validation error; narrow the scope with graph selection. Deterministic analysis has its own documented findings/reference caps and marks truncated output.

`POST /api/projects/{project_id}/reports/structured` accepts `projectVersion` and one of `format: markdown | text | json`, optional selected entity IDs, section controls, `redactSourceUrls`, and `analystNotes` (3,000 characters max). The server rejects stale project revisions (HTTP 409), unknown entity selections and invalid formats (HTTP 422). Authentication is the same as the project's other endpoints. The endpoint is **read-only**: no audit events, graph writes, external services or model calls. An existing `.env` and AI configuration are not needed for these exports.

This **report JSON** is not a substitute for **Export JSON backup**: the latter retains the application's complete project import structure and should be used for backups. Reports are analyst-facing snapshots, not forensic chain-of-custody certificates.

### Manual verification

1. Run `python3 make_frontend.py --check` and `python3 -m pytest -q tests`.
2. Run `python3 tests/browser_structured_reports_smoke.py`. It uses a disposable SQLite case, mocked web requests and Chromium; no external API keys.
3. Rebuild Docker with `docker compose config --quiet && docker compose up --build -d`.
4. Open **Cases → Generate report**, choose **Markdown (.md)** and click **Generate report preview**; inspect the evidence tags and chronology, then download.
5. Repeat with **Plain text** and **Structured JSON**, verify source-URL redaction and the optional selected-entities scope. Check the saved investigation remains unchanged.
6. Review the existing **Download printable HTML report** button and the evidence-based Analysis, Briefing and Correlations workspaces.
