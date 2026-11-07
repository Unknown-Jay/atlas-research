# Atlas Research v0.32.0 — Intelligence Reporting & Briefings

## Scope

The existing printable case report and structured report builder are unchanged. A new **Cases → Briefings** tab provides human-authored, case-scoped, immutable intelligence editions. Each edition is a bounded document with an executive summary, 1–25 source-backed findings, low/moderate/high **analytical** confidence, explicit limitations, and up to 100 unique registered evidence references. The UI requires at least one saved source per finding.

Supported references (case-scoped; checked on the server):

- `source:<id>` — registered case sources; their source metadata is fingerprinted at issue.
- `capture:<id>` — preserved evidence vault captures, re-verified using both content and metadata SHA-256.
- `citation:<id>` — immutable monitoring observations; original SHA-256 and latest analyst verification decision are frozen. Tampered citations or mismatched verification digests are refused.
- `node:<id>` and `edge:<id>` — current graph entries with content digests, explicitly labeled analyst records rather than proof.
- `execution:<id>` — graph-promotion execution journal and its current executed/undone state.

The source catalog is bounded for UI convenience. The API resolves explicitly supplied IDs regardless of the catalog's display limit. No evidence is fetched from third parties when composing a briefing.

## Workflow

1. Select an investigation and review saved evidence in Atlas.
2. Open **Cases → Briefings**; write a title, summary, limitations, and one or more analyst findings.
3. Attach source references to each finding and set human analytical confidence.
4. Click **Preview current draft**; the server verifies stored citations and capture digests, checks the graph revision, and returns a deterministic SHA-256 of the proposed snapshot **without writing**.
5. An individually authenticated investigation editor confirms **Issue immutable briefing**. The server re-resolves every reference and requires an identical digest. It atomically records an edition with an immutable source snapshot, issuer identity and audit event.
6. Download a frozen Markdown or HTML edition. To correct a prior edition, **issue a new edition**; prior editions remain available. The export digest is a database integrity fingerprint, not a signature or external validation.

### REST contract

| Verb | Path suffix after `/api/projects/{project_id}` | Authorization |
| --- | --- | --- |
| GET | `/briefings/sources` | Project reader/editor |
| POST | `/briefings/preview` | Project reader/editor; CSRF in user mode; read-only |
| POST | `/briefings/issue` | **Individual user-mode project editor**; CSRF + explicit confirmation |
| GET | `/briefings` | Project reader/editor |
| GET | `/briefings/{edition_id}` | Project reader/editor |
| GET | `/briefings/{edition_id}/export?format=markdown` | Project reader/editor; frozen export JSON |

Legacy shared-token deployments may preview and review but **cannot issue** a user-attributed edition. The server enforces this independently of the frontend. Existing owner administration and user-mode configuration must already be operational.

### Integrity and revocation boundaries

- Each edition is an immutable JSON snapshot with canonical SHA-256. Reading/listing/exporting fails closed on digest mismatch. Stored metadata stays readable after original sources change or are removed, **as long as the edition record itself survives**.
- The snapshot contains text, source metadata and fingerprints, **not raw preserved evidence file bytes**.
- Source authenticity, source independence, identity, attribution, analyst correctness and legally binding custody are **not** certified. Verification decisions are stored as human assessments.
- No public sharing, redact-and-publish workflow, electronic signatures, AI generation, automated fact extraction, or direct PDF generation are included in v0.32.0. Exported HTML can be printed to PDF locally after human review.
- Project deletion cascades to editions; back them up before deletion. Restoring a graph snapshot does not rewrite historical editions.
- `clientRequestId` is a per-investigation idempotency key. Retry with the same actor/content returns the prior edition; changed content/actor is rejected.

### Release and recovery

This version advances `app.version.VERSION` to **0.32.0** and database Alembic head from **`0022` → `0023`**. Before deployment, create a verified PostgreSQL backup and complete the isolated restore drill. Apply the patch, regenerate the generated frontend using `python3 make_frontend.py` and verify `--check`, run the focused + full test suites, deploy Docker, verify health and revision, run the Case Management browser smoke, and commit only release files.

Downgrading `0023` **drops the briefing edition table and is destructive**. In an incident, restore the verified database archive rather than downgrading production. Never rerun older v0.31.x patches.
