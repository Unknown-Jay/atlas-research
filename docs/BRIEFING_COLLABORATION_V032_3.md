# Atlas Research v0.32.3 — Collaborative Intelligence Reporting

## Purpose

Version 0.32.3 adds an **opt-in, two-person review workflow** for intelligence briefings. It does not change the existing `v0.32.0` one-step issue endpoint, immutable edition schema, source verification, case grants, or export permissions. The direct issue button is explicitly labelled **unreviewed** in the Cases interface. Organizations requiring mandatory sign-off for *all* reports must enforce it as a separate release policy; this increment does not make that claim.

## Analyst workflow

1. **Prepare and preview:** an investigation editor writes a briefing with a project revision, structured framework (optional), findings and saved source references. `POST /briefings/preview` does not write to the database.
2. **Create collaborative draft:** the editor saves the previewed payload and matching SHA-256 through `POST /briefings/reviews`, supplying a client request key. This creates revision 1 and an append-only `created` event.
3. **Comment:** granted investigation editors append revision-checked, attributed notes, without editing another analyst's report text.
4. **Submit:** the original author submits the current draft for review. The server rechecks the project revision, source integrity, template, and preview digest.
5. **Independent decision:** a *different* investigation editor records an `approve` or `request_changes` decision and a substantive review note. The original author cannot approve their own work. A request for changes enables author-only revision; revising resets any prior approval.
6. **Publish:** an authorized editor explicitly publishes an approved, still-current draft. The server rechecks all referenced evidence and commits an immutable briefing edition, review provenance, audit events, and the published draft status in **one database transaction**. Retries by the publishing actor return the same edition.
7. **Export:** approved review metadata is embedded in the frozen edition snapshot and carried into Markdown, HTML and PDF. The edition is integrity-checked before any read/export. This is an analyst decision log, **not** independent certification of a source's truth.

## State machine and concurrency

`draft -> submitted -> approved -> published`

`submitted -> changes_requested -> draft (on author revision) -> submitted`

Comments do not change the state but do increment `revision`; all mutations require the latest `expectedRevision`. A different request or reviewer cannot reuse a creation key to overwrite a draft. Published editions and review events have **no update/delete API**; later corrections require a new review and new immutable edition. A maximum of 100 collaborative drafts per case and 400 events per draft prevents unbounded growth.

## Security

- All endpoints use `/api/projects/{project_id}/briefings/reviews...` and existing user-mode project authorization; readers can view only their granted investigation. Writes require an individual editor, valid CSRF, and current revision.
- The author alone may edit or submit a draft; a **different** authorized editor makes review decisions. An editor (including the author) may explicitly publish an independently approved report.
- Legacy bearer-token mode may read drafts with existing project access but **cannot create, review, or publish** because operations require `access_user_id` from individual authentication. Production deployments must use `ATLAS_ACCESS_MODE=users`.
- Cross-investigation draft access is a non-disclosing 404. All report source references are revalidated in the current investigation before approval or publication.
- The review-event table is append-only *at the application/API level*; administrators with direct database access are outside this guarantee. Edition hashes provide integrity checks, not notarized timestamps or cryptographic signatures.

## Data and deployment

Migration `0025` creates `briefing_review_drafts` and `briefing_review_events`. Both are additive; existing editions at `0024` are not rewritten. A `publicationReview` object is included only for editions created through approved collaborative publication. Its fields are `draftId`, `reviewRevision`, `approvedBy`, `approvedAt`, `originalPreviewSha256`, and `policy`.

The version adds `app/briefing_collaboration.py`, updates `app/main.py`, `app/intelligence_briefings.py`, `app/briefing_pdf.py` and `frontend/src/atlas.js`. The generated HTML shell must be rebuilt with `python3 make_frontend.py`. Review routes are declared **before** the generic `GET /briefings/{edition_id}` route.

Test with a real user session, a second editor session, and a project viewer. Check CSRF, cross-case isolation, rejection of stale revisions, and rejection of changed source evidence. Confirm direct issue remains labelled unreviewed. Do not apply the migration until a verified backup **and isolated restore drill** succeed.
