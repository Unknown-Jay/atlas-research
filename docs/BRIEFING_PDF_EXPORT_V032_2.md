# Atlas Research v0.32.2 — Evidence-Linked PDF Briefing Exports

## Scope

Additive, read-only export of existing **issued immutable briefing editions**. Existing Markdown and HTML exports and report templates remain unchanged. The original briefing snapshot is not modified and no new database tables, columns, or migrations are introduced. The Alembic head remains **`0024`**.

### What the PDF includes

- Atlas Research blue/cyan A4 cover; investigation, graph revision, issuing analyst, edition ID, and edition SHA-256.
- Auto-generated table of contents with page numbers.
- Frozen executive summary, confidence-qualified findings and **numbered source citations**.
- Structured analytical sections from the already-issued template, if present.
- Analytical limitations.
- **Appendix A:** ordered source and provenance register, frozen labels, assessments, origin/capture references, source-integrity SHA-256 digests, and supporting notes where recorded.
- **Appendix B:** issuance metadata, template digest where applicable, original edition digest, and the standing methodology and verification caveat.
- Page numbers and offline-safe fonts bundled with the ReportLab dependency.

### API and security

- `GET /api/projects/{project_id}/briefings/{edition_id}/export/pdf`
- Returns `Content-Type: application/pdf` and `Content-Disposition: attachment` with a UUID-derived filename; the response contains binary PDF, **not** JSON.
- `X-Atlas-Edition-SHA256` contains the **frozen edition snapshot SHA-256**, not the checksum of the generated PDF file.
- The existing API middleware checks the authenticated individual user's project grant, or legacy bearer token as applicable. Unauthorized users cannot download a different investigation's editions. This is a read-only operation; granted viewers may export, but may not issue new briefings.
- The PDF exporter calls the existing scoped `get_edition()` function first, which verifies the stored snapshot against its digest. Corrupted/tampered editions fail with HTTP 409 rather than being rendered.
- All narrative text is treated as inert text (escaped before ReportLab paragraph processing). No remote images, external fonts, URL requests, executable content or LLM calls are used.
- PDF and HTTP responses are not cached. PDF metadata uses invariant generation so repeats of one unchanged edition render deterministically.

### Limits and caveats

- SHA-256 proves consistency with **Atlas-stored** source metadata, not independent authentication of publishers, ownership, attribution or events.
- The generated PDF is **not digitally signed**, notarized or a trusted timestamp. Compare its displayed edition fingerprint to the Atlas edition details; the PDF file has a separate binary SHA-256.
- This is a presentation/export layer, not a new evidence verification or approval workflow.
- The font bundled with ReportLab covers many languages, but some specialized symbols or emoji may not display; review exports before circulating them.
- This v0.32.2 increment does **not** add organization-specific headers, legal classifications, or user-uploaded branding assets. Those should remain explicitly controlled release decisions.

## Implementation files

| File | Responsibility |
| --- | --- |
| `app/briefing_pdf.py` | Deterministic A4 PDF renderer, TOC, source citation numbering, appendices |
| `app/main.py` | Project-scoped authenticated attachment endpoint |
| `frontend/src/atlas.js` | PDF download action in Cases → Briefings → issued editions |
| `requirements.txt` | Adds `reportlab>=4.2,<5` |
| `tests/test_briefing_pdf.py` | Read-only, integrity, classic and templated edition checks |
| `tests/test_briefing_pdf_api.py` | End-to-end login/project grant and attachment-route checks |

## Smoke check

After installing the requirements and generating the frontend, run:

```bash
python3 -m pytest -q tests/test_briefing_pdf.py tests/test_briefing_pdf_api.py
python3 -m pytest -q tests
python3 tests/browser_case_smoke.py
```

Sign in as an individual user who can view an investigation. Navigate to **Cases → Briefings**, select an issued edition and click **Download PDF**. Confirm the file opens in a PDF reader, the table of contents points to valid pages, citations match Appendix A, and the edition SHA-256 agrees with the briefing summary. Repeat with a viewer, revoked user, and unrelated investigation.
