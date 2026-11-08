## Atlas v0.34.0 — Shodan/InternetDB reviewed IP enrichment

**Research → Transform Hub** now adds optional Shodan InternetDB and keyed Shodan Host Intelligence lookups for saved, public IPv4 entities. Results are bounded, source-linked **Unverified** candidate observations, never automatic graph facts; no on-demand scans, domain-wide searches or other provider changes. Existing RDAP, OTX, Hunter, VirusTotal and urlscan integrations remain unchanged. For keyed Shodan host lookups, set `ATLAS_SHODAN_API_KEY` privately on the web container and ensure your Shodan account has the required entitlement. No migration (head **`0026`**). See [the v0.34.0 guide](docs/SHODAN_INTERNETDB_V034_0.md).

## Atlas v0.32.3 — Collaborative Intelligence Reporting

Individual investigation editors can save preview-verified briefing drafts, append analyst
comments, submit for an independent second-editor decision, and publish approved work as
an immutable, provenance-linked edition. Every workflow transition is revision-checked and
audited; edits after changes requested require a fresh evidence preview. Existing one-step
issuance remains available as an **unreviewed** legacy flow, so approval is opt-in rather than
a project-wide publication mandate. See `docs/BRIEFING_COLLABORATION_V032_3.md`.

## Atlas v0.32.2 — Evidence-Linked PDF Intelligence Reports

**Cases → Briefings → Previously issued editions → Download PDF** now exports a professional A4 intelligence report directly from each existing immutable edition. The offline PDF includes a cover page, auto-generated table of contents, confidence-qualified findings with numbered citations, frozen template sections, a provenance/source register appendix and an integrity/methodology appendix. It carries the edition SHA-256 fingerprint but **is not itself digitally signed**; the digest detects changes to Atlas-stored content, not external truth. Existing HTML/Markdown exports, login controls, and case permissions remain unchanged. No schema migration; Alembic head remains **`0024`**. New dependency: `reportlab>=4.2,<5`. See [`docs/BRIEFING_PDF_EXPORT_V032_2.md`](docs/BRIEFING_PDF_EXPORT_V032_2.md).

## Atlas v0.32.1.1 — Branded Individual Sign-In

With `ATLAS_ACCESS_MODE=users`, Atlas now serves a standalone branded `/login` screen and **requires a valid individual user session before returning the investigation interface or owner/account portal HTML**. The owner sign-in remains reachable from within the authenticated workbench and continues to use separate owner credentials. A locally bundled, static cyber-world SVG keeps the login experience stable and self-contained; the earlier mouse-reactive effects were removed after causing browser instability. The root-scoped HttpOnly user session replaces the previous `/api`-scoped cookie; expect a fresh login after upgrading. **Legacy mode remains unchanged, and does not provide this UI gate.** There is no database migration (head remains `0024`). See [`docs/LOGIN_PORTAL_V032_1_1.md`](docs/LOGIN_PORTAL_V032_1_1.md).

## Atlas v0.32.1 — Executive Report Templates

**Cases → Briefings** now supports three reusable report frameworks (Executive decision brief, Investigation assessment, Monitoring situation update) and case-scoped, append-only custom templates. An analyst selects a framework, completes its required narrative sections, and previews a frozen source-checked briefing. Issued editions include the full template definition and section text inside the canonical SHA-256 snapshot; changing a later template cannot rewrite an issued report. The HTML export uses a standalone print-ready executive layout with safe HTML escaping; Markdown remains available. Custom template creation requires an individual authenticated editor and is audited. Existing v0.32.0 editions and the classic no-template workflow remain fully compatible. Migration **`0024`** requires a verified backup and isolated restore drill. See [`docs/REPORT_TEMPLATES_V032_1.md`](docs/REPORT_TEMPLATES_V032_1.md).

## Atlas v0.32.0 — Immutable Intelligence Briefings

**Cases → Briefings** lets analysts write executive summaries, evidence-linked findings with explicit confidence, and analytical limitations. The source catalog includes registered case sources, preserved evidence captures, monitoring citations and their latest analyst assessments, graph nodes/edges, and the approved graph-execution journal. Read-only previews resolve sources server-side, verify stored evidence digests, and calculate a canonical SHA-256 fingerprint. **Issuing** requires a separately authenticated investigation editor and explicit confirmation; a persisted, append-only edition freezes the project revision, findings, source metadata, and digest. HTML and Markdown exports are reproducible from that saved edition. No AI-generated claims, source authentication, automatic fact inference, or external network calls are involved. Migration **`0023`** requires backup, verification and isolated restore drill. See [`docs/INTELLIGENCE_BRIEFINGS_V032_0.md`](docs/INTELLIGENCE_BRIEFINGS_V032_0.md).

## Atlas v0.31.7 — Authorized Monitoring Evidence Graph References

**Monitoring → Graph promotions** adds an explicit preview, execution and guarded reversal for independently approved evidence-promotion proposals. Execution creates a **Document** node containing the cited observation and an **Unverified evidence-reference** edge to the approved existing entity; it does not infer ownership, identity, or any other substantive relationship. Execution requires an individual authenticated investigation editor, a current corroboration, a valid project revision, and a verified snapshot digest. A unique execution journal records provenance, prevents duplicate graph writes and supports reversal only while the graph/artifacts remain untouched. Migration **`0022`** requires a verified backup and isolated restore drill. See [v0.31.7 guide](docs/MONITOR_GRAPH_EXECUTION_V031_7.md).

## Atlas v0.31.6 — Evidence Verification & Graph Promotion Approval Gate

**Monitoring → Evidence verification** adds append-only analyst assessments, independent-reference notes, citation-digest checks, and a separately reviewed graph-promotion proposal queue. A proposal approval does **not** create graph facts or mutate nodes/edges. Migration **`0021`** requires a verified PostgreSQL backup and isolated restore drill. See [v0.31.6 guide](docs/MONITOR_VERIFICATION_PROMOTION_V031_6.md).

## Atlas v0.31.5 — Monitoring-to-Evidence Citations

**Monitoring → Capture evidence citation** lets an authorized analyst preserve an explicitly reviewed monitoring change as a case-scoped, immutable citation containing the original source URL, observed change, review revision, review note, analyst limitations, and SHA-256 snapshot digest. Citations survive monitor deletion and remain accessible from the case API. This records what the provider reported; it does **not** independently verify the change, fetch arbitrary URLs, create graph facts, or import a file into Evidence Vault. Migration **`0020`** requires a verified PostgreSQL backup and isolated restore drill. See [v0.31.5 release guide](docs/MONITORING_EVIDENCE_CITATIONS_V031_5.md).

## Atlas v0.31.4 — Analyst Collaboration & Review History

**Monitoring → Review history** adds append-only, investigation-scoped review events (review, reopen, and legacy acknowledgement) with analyst attribution, original note, timestamp, and revision. A monotonic revision enables optimistic concurrency checks even across review/reopen races. Historic v0.31.3 notes are preserved as current alert state but are **not** fabricated as past events. Migration **`0019`** requires a verified database backup and isolated restore drill. See [v0.31.4 release guide](docs/MONITORING_REVIEW_HISTORY_V031_4.md).

## Atlas v0.31.3 — Monitoring Alerts & Intelligence Dashboard

**Monitoring → Intelligence dashboard** adds per-investigation monitor health, source-change priorities, bounded alert summaries, and analyst review notes with reviewer/time metadata. Existing passive DNS and public-profile monitors retain their opt-in schedule, no-graph-write behavior, and first-check baseline. Historical alerts default to medium priority; high priority marks a removed DNS record or changed stable public profile ID for review—not threat attribution. Only case editors can review/reopen alerts; assigned viewers can inspect the dashboard. The legacy “Mark read” endpoint remains compatible. Migration **`0018`** requires a verified PostgreSQL backup and isolated restore drill before deployment. [Release guide](docs/MONITORING_ALERTS_DASHBOARD_V031_3.md).

## Atlas v0.31.2 — Advanced Search, Filters & Saved Graph Views

**Graph → Advanced Search · Saved Views** adds project-scoped, SQL-bounded entity and relationship queries with evidence-quality filters, literal text matching, read-only subgraph previews, and optimistic versioned saved filter definitions. Search does not call external providers or modify graph/evidence. Viewers can run project-scoped searches; editors can save, update, and delete views. Results are capped (with an explicit truncation warning) and tied to graph revisions. **Migration `0017`** adds the saved-view table: complete the usual verified backup and isolated restore drill before deployment. See [v0.31.2 guide](docs/ADVANCED_SEARCH_SAVED_VIEWS_V031_2.md).

## Atlas v0.31.1 — Evidence Capture & Source Preservation

**Cases → Evidence Vault · preserved sources** allows analysts to preserve exact UTF-8 text/HTML or analyst-supplied PNG/JPEG files with SHA-256 checksums, Atlas receipt timestamps, registered-source/entity links, and an exportable metadata manifest. All original bytes are stored in PostgreSQL, included in database backups, and offered only as attachment downloads—never rendered as executable HTML on Atlas's origin. An explicit integrity check and the evidence-provenance checkpoint system can detect changes to stored bytes or metadata. **Atlas does not fetch external URLs** in this release. An analyst-supplied page, screenshot or URL is not publisher-authenticated or independently timestamped. File sizes and counts are bounded. Migration **`0016`** requires a verified backup and isolated restore drill before deployment. No new credentials or Python dependencies. See [the v0.31.1 evidence guide](docs/EVIDENCE_CAPTURE_V031_1.md).

## Atlas v0.31.0 — Visual Investigation Workflow Builder

**Research → Visual Workflow Builder** now creates reusable, project-scoped multi-stage transform plans from vetted Transform Hub adapters. The connected-stage editor supports typed branches and saved versions, read-only provider execution with a strict budget, per-stage evidence provenance, review of direct findings, and a persistent execution journal. It never automatically changes the graph or turns downstream findings into direct links to the original entity. **Migration `0015`** creates two new tables and requires the usual verified backup and isolated restore drill. No OpenAI key or new dependencies are needed. See [the v0.31.0 workflow guide](docs/VISUAL_WORKFLOW_BUILDER_V031_0.md).

## Atlas v0.30.9 — Extensible Transform Hub & Provider SDK

**Research → Transform Hub** discovers 14 vetted, server-installed public/keyed/optional-paid transforms using typed entity input and output contracts. Select a saved graph entity, inspect provider availability and billing conditions, run a bounded provider lookup, and review the normalized evidence candidates before choosing what to import. The hub never accepts executable plugins, arbitrary URLs or browser-supplied API keys, and never alters graph records from a lookup alone. Individual-user mode requires an **editor** grant to execute; viewers can inspect the catalog. No new database migration (head **0014**), credentials, or dependencies are required. See [Transform Hub & SDK guide](docs/TRANSFORM_HUB_PROVIDER_SDK_V030_9.md).

## v0.30.8 — Entity Resolution & Controlled Merging

Graph Intelligence now has **Resolve entities**: bounded duplicate suggestions, analyst-reviewed preview and explicit approval, journaled and snapshot-backed merges, and safe unmerge when there have been no intervening graph/evidence changes. No automatic attribution or merges. See [v0.30.8 guide](docs/ENTITY_RESOLUTION_V030_8.md). Migration `0014` requires the usual verified backup and isolated restore drill before deployment.

## Atlas v0.30.7 — Advanced Graph Pathfinding & Relationship Exploration

The **Network analysis → Shortest path** workspace now compares up to five distinct, loop-free paths, optionally follows only recorded edge directions, filters to source-backed or strictly documented links, and avoids selected intermediaries. Each alternative preserves original edge directions and provenance; highlighting is read-only. Searches are bounded and return explicit truncation notices. The new `/api/projects/{project_id}/graph-intelligence/paths/explore` endpoint reuses existing project permission enforcement, and viewers with assigned case access can run the read-only path query with CSRF. **No new database migration** (head remains `0013`) or API key is needed. See [v0.30.7 advanced pathfinding guide](docs/ADVANCED_GRAPH_PATHFINDING_V030_7.md).

## Atlas v0.30.5 — Authorization & Background-Job Security

In individual-user mode, workflow and monitoring jobs retain the initiating account and recheck its current editor grant before provider calls and before saving results. Revoking case access or disabling an account cancels affected research; monitoring pauses. Unclassified global APIs are denied by default, and project-access denials are available in the owner security audit. Docker web/worker/scheduler must share `ATLAS_ACCESS_MODE`. Database migration: `0012`. See [the v0.30.5 security guide](docs/AUTHORIZATION_BACKGROUND_JOBS_V030_5.md) for upgrade safety, legacy-job handling, and limits.

## Atlas v0.30.4 — Owner-managed User Accounts & Investigation Permissions

This release introduces **opt-in** individual user sessions, `operator`/`analyst`/`viewer` account roles, and explicit `viewer`/`editor` investigation grants controlled from `/admin`. See [USER_ACCESS_CONTROL_V030_4.md](docs/USER_ACCESS_CONTROL_V030_4.md) for safe migration, role descriptions, tests, and limitations. Default remains `ATLAS_ACCESS_MODE=legacy` until the owner provisions accounts and opts in. In `users` mode, the old shared API token does **not** bypass case permissions. Alembic migration: `0011`.

## Atlas v0.30.3 — Owner Portal & Session Security

**Optional owner portal** at `/admin`, disabled by default. Separate owner
password (generated as a salted PBKDF2 hash with `python3 -m scripts.admin_password`),
two-hour revocable database-backed cookie sessions, CSRF protection, session
revocation, owner audit events and a deployment-security overview. **Full RBAC,
multi-user accounts and per-investigation permissions are not implemented**;
existing API Bearer credentials still authorize the regular investigation APIs.
Requires new database migration **`0010`**. Back up and restore-drill before
upgrading; never commit `.env`. Detailed setup and limitations:
[`docs/OWNER_ADMIN_SESSION_SECURITY_V030_3.md`](docs/OWNER_ADMIN_SESSION_SECURITY_V030_3.md).

## Atlas v0.30.2 — Database Backup & Disaster Recovery

Operator-invoked `python3 -m scripts.backup_restore backup` creates a private,
consistent PostgreSQL custom-format archive plus SHA-256 integrity manifest
under `~/Atlas_Backups/`. `verify --archive <file.dump>` checks the saved bytes;
`drill --archive <file.dump>` restores to a **separate, disposable PostgreSQL 16
container with no network and no ports**, checks the Alembic revision and core
record counts, then removes that container and its anonymous volume. The live
Atlas database is never replaced by these commands. Do not commit or share
real backups; hashes do not encrypt evidence. The GitHub Docker job tests the
backup/restore drill using disposable CI data. No API keys, migrations,
recurring background jobs, or new Python dependencies. See
[`docs/BACKUP_RESTORE_DISASTER_RECOVERY_V030_2.md`](docs/BACKUP_RESTORE_DISASTER_RECOVERY_V030_2.md).

## Atlas v0.30.1 — Large Investigation Database Reliability

New read-only `/api/projects/{id}/graph-summary` and revision-scoped `/graph-records`
endpoints deliver counts and **bounded, keyset-paginated** entity/relationship/
transform history records without hydrating the whole graph. Case source, snapshot,
workflow, monitor and background-job list paths now avoid unnecessary full-graph
loading. Full-graph saves atomically claim the expected project revision so two
competing PostgreSQL writers cannot both commit it. Migration **`0009`** adds
three ordinal-scan indexes without rewriting evidence; **back up PostgreSQL
before updating Docker**. Run the disposable database read benchmark with
`python3 -m scripts.benchmark_project_reads --nodes 2000 --edges 5000`.
The existing graph editor and the 2,000-entity / 8,000-relationship graph save
limits are unchanged. No OpenAI API key is needed. See
[`docs/LARGE_GRAPH_DATABASE_RELIABILITY_V030_1.md`](docs/LARGE_GRAPH_DATABASE_RELIABILITY_V030_1.md).

## Atlas v0.30.0 — Reliability, Security & Performance Hardening

**Operational maintenance release:** bounded streamed API writes (default 16 MiB),
additional cross-origin response isolation, a credential-safe local Compose
preflight, versioned container image, browser-smoke CI, and portable Chromium
and screenshot handling in fourteen historical browser tests. PostgreSQL
integration tests now verify Alembic's **current head**, avoiding hardcoded
migration-revision failures. These safeguards do not change the database
schema, graph data, or optional AI/provider configuration. Before Docker
startup run `python3 -m scripts.local_preflight --env-file .env`. See
[`docs/RELIABILITY_SECURITY_PERFORMANCE_V030.md`](docs/RELIABILITY_SECURITY_PERFORMANCE_V030.md).

## Atlas v0.29.3 — Evidence Provenance & Audit Trail

**Cases → Evidence provenance** (or `case provenance`) provides project-scoped audit events, SHA-256 fingerprints for saved entities, relationships, sources and observations, and user-created integrity checkpoints linked into a locally stored hash chain. Structured `.md`, `.txt`, and `.json` report exports now include per-record hashes of original saved evidence. Checkpoints are not external signatures or certified chain of custody. Requires new **Alembic migration `0008`** (run automatically by Docker startup); back up the database before upgrading. No OpenAI API key is required. See [`docs/EVIDENCE_PROVENANCE_AUDIT_V029_3.md`](docs/EVIDENCE_PROVENANCE_AUDIT_V029_3.md).

## Atlas v0.29.2 — Investigation Reporting & Evidence Export

**Cases → Report → Structured report builder** generates version-stamped, source-referenced **Markdown (`.md`)**, **plain text (`.txt`)**, and **structured JSON (`.json`)** reports from saved investigations. Select the whole project or selected entities, choose sections, add analyst commentary, preview/edit text drafts, and optionally hide dedicated source URL fields. Each evidence tag maps to an original saved record; exports remain read-only, deterministic, and model-free. The printable HTML report and project JSON backup remain available. See [`docs/STRUCTURED_INVESTIGATION_REPORTS_V029_2.md`](docs/STRUCTURED_INVESTIGATION_REPORTS_V029_2.md). No new API keys or migrations.

## Atlas v0.29.1 — AI-Ready Investigation Analysis

**Research → Advanced Investigation → Analysis** (or `investigate analyze`) generates a deterministic, evidence-linked overview, saved-claim review observations and follow-up research questions. The view is read-only, displays source-edge references, and requires **no** OpenAI API key or external model. It explicitly distinguishes saved graph assertions from verified facts. The existing optional OpenAI/Ollama assistant is unchanged and **not invoked by this workspace**. See [`docs/AI_READY_ANALYSIS_V029_1.md`](docs/AI_READY_ANALYSIS_V029_1.md).

## Atlas v0.29.0 — Source-linked Investigation Briefing

Open **Research → Advanced Investigation → Briefing** (or `investigate brief`) to review central graph anchors, low-degree structural connectors, saved-evidence correlation signals, and targeted metadata/research gaps. The briefing is read-only, local, bounded and reproducible: no automatic conclusions, merges, network lookups, or AI calls. It never treats multiple publisher domains as independent verification or network position as evidence of ownership. See [Investigation Briefing v0.29](docs/INVESTIGATION_BRIEFING_V029.md). No new API keys, dependencies or migrations.

## Atlas v0.28.5 — Investigation Correlation & Relationship Evidence Review

Research → Advanced Investigation → **Correlations** (or `investigate correlate`) now compares *saved* relationship assertions for explicitly opposing directional claims, repeated citations, references from separate publisher domains, and missing source references. Click through to inspect the original relationship and its evidence. This is a **read-only** analytical review, not a confidence probability, attribution proof, or a new identity link. No API keys, migrations, or network calls are needed. See [v0.28.5 relationship evidence correlation](docs/RELATIONSHIP_EVIDENCE_CORRELATION_V028_5.md).

## Atlas v0.27.2 — Hub & Bridge Network Layout

The investigation graph includes a new **Hub & bridge network** layout. Atlas detects structurally distinct hubs using unique neighbor connectivity, separates their neighborhoods, and positions low-degree bridge entities between the hub networks. The algorithm uses relationship topology only, not entity type, actor attribution, or confidence. All original nodes and links remain present; **this is a visualization, not evidence that a network is coordinated**. Choose **Layout → Hub & bridge network** for automatic anchors or select an entity and choose **Hub & bridge (selected anchor)**. Console: `graph layout hubs` or `graph layout hubs focus`. Repositioning uses existing Save/Undo/Redo behavior. No API changes, migrations, or new mapping services. See [Hub & Bridge Layout v0.27.2](docs/HUB_BRIDGE_LAYOUT_V027_2.md).

## Atlas v0.27.1 — Offline Spacetime Map Navigation

The **Spacetime → Geospatial map** view now supports `+`/`−` zoom, mouse wheel or trackpad zoom, double-click zoom, drag-to-pan, touch pinch/pan, keyboard navigation, **Reset** and **Fit points** for the currently filtered mapped observations. Pin selection and citations are retained; pin inspection now also shows original observation notes and geographical caveats. All mapping stays offline. Zooming enlarges the existing world outline; no new street or satellite detail is supplied. No backend API, database migration or third-party map services are required. See [Map Navigation v0.27.1](docs/MAP_NAVIGATION_V027_1.md) for usage and safe patch deployment.

## Atlas v0.27 — Private staging and deployment

Atlas now includes an **isolated staging stack** (`deploy/compose.staging.yaml`), a local build override, a staging credential preflight, a staging backup/restore drill, and **manually dispatched** GHCR publication and SSH deployment workflows. Staging binds web access to `127.0.0.1:18080` and never publishes PostgreSQL; its scheduled external research and paid lookups are disabled. No new database migration is required. The existing local Compose environment remains unchanged.

See [docs/PRIVATE_STAGING_V027.md](docs/PRIVATE_STAGING_V027.md) for safe local startup, private SSH access, image publishing, restore drills and migration/rollback limitations.

## Atlas v0.26 — Advanced Investigation

Read-only **cross-source case search**, conservative duplicate/identity candidates, **evidence metadata audit**, and a bounded four-entity **public-source bulk preview** are now available under Research → Advanced Investigation or `investigate search|resolve|evidence|bulk`. Findings still require individual analyst approval before graph import. See [Advanced Investigation guide](docs/ADVANCED_INVESTIGATION_V026.md). No new API keys or database migration.

## Atlas v0.25 — Intelligence Sources II

Optional source-backed enrichment through **Hunter professional email discovery**, **Twilio Basic phone lookup** (paid line type separately gated), **VirusTotal domain metadata**, and **urlscan.io historical public scans**. Server-side credentials; review-before-import; no fresh scans or automatic account attribution. **No account purchase is required to install or run tests.** See [v0.25 setup and safeguards](docs/INTELLIGENCE_SOURCES_V025.md).

## Atlas v0.24 — Intelligence Sources I

New passive RIPEstat, GLEIF, Bluesky and Mastodon adapters share the existing Research → Intelligence Sources dialog, evidence review and graph import. Four fixed, public HTTPS sources; no API keys or payments needed for the initial integrations. Use `enrich <provider> <value>` in the Operations Console. No database migration. See [Intelligence Sources I](docs/INTELLIGENCE_SOURCES_V024.md).

## Atlas v0.23.2 — Persistent Focus & Project Picker Hotfix

Focused graph inspection remains pinned while clicking empty canvas, panning, or making an empty selection rectangle. It ends only when the user unchecks **Focus selection** or activates **Clear selection**. Long project names wrap in the native-project-picker shell, and its status/help text remains inside the left sidebar on narrow screens. The original v0.23.1 zoom, graph toolbar and spacing improvements remain intact. No database migration. See [v0.23.2 Usability Fixes](docs/GRAPH_USABILITY_V023_2.md).

## Atlas v0.23.1 — Graph & Workspace Usability

Maintenance patch for v0.23: fixes spacing around the Network analysis launcher, project selection/status, and Entity types filter; expands zoom-out and full-extent Fit graph for large networks; and makes Focus selection exit on a blank-canvas click, Clear, or empty marquee. No database migration. See [Graph Usability](docs/GRAPH_USABILITY_V023_1.md).

## v0.22 — Background Services & Durable Research Jobs

This version separates research workflow execution and monitoring scheduling from FastAPI. Docker Compose now starts `db`, `web`, `worker`, and `scheduler`. Workflow results still require explicit analyst approval; no background job silently changes graph relationships. See [Background Services](docs/BACKGROUND_SERVICES.md). Use `docker compose up --build -d` (all services), and verify service health with `python -m scripts.check_background` after supplying your normal token.

## Atlas v0.19 — Temporal & Geospatial Intelligence

Open **Spacetime** in the menu or run `time timeline`, `geo map`, `time add`, or `time compare` in the Operations Console. v0.19 introduces explicit dated observations, a bundled offline world map for manually entered latitude/longitude, timeline aggregation from graph/source/transform records, and historical comparison of saved graph snapshots. The graph's screen coordinates are never interpreted as geographic locations. See [Temporal & Geospatial Intelligence](docs/TEMPORAL_GEOSPATIAL.md).

**Migration:** Alembic `0005_temporal_observations`. Back up PostgreSQL before upgrading; your existing graph, cases, workflows and credentials remain unchanged. Source-linked findings remain observations, not verified real-world facts.

---

## Atlas v0.17 — Case Management

- **Delete investigation:** `Investigation → Delete investigation…` (requires exact project name and revision confirmation). Export a backup first.
- **Delete multiple nodes:** select a group using the existing graph selection tools, then click **Delete selected**. Atlas saves an automatic pre-deletion snapshot and removes connected relationships.
- **Cases menu:** named graph snapshots, saved node collections, a source register, and printable source-linked HTML reports (browser Print → Save as PDF).
- **Command console:** `case open`, `case snapshots`, `case collections`, `case sources`, `case report`, `case delete`, `graph delete selected`.
- **Migration:** Alembic `0004_case_management`. Back up PostgreSQL before upgrading; credentials and existing project IDs do not change.

See [Case Management documentation](docs/CASE_MANAGEMENT.md).

---

## Atlas v0.15 — Graph Intelligence

New, read-only network analysis: shortest paths, shared neighbors, connected components, structural clusters, top-connected entities and provenance-backed research leads. Open **Network analysis** on the graph, use **Graph → Graph intelligence**, or run `intel overview`, `intel path`, `intel shared`, `intel clusters`, `intel candidates` in the Operations Console. Results never auto-create links and cannot establish identity or ownership. See [Graph Intelligence](docs/GRAPH_INTELLIGENCE.md).

## Atlas v0.14 — Social Intelligence

Exact public GitHub and GitLab username transforms now return reviewable Website/profile findings linked to Username entities. The Operations Console supports `social github <username>` and `social gitlab <username>`, and the Research menu and Username inspector provide matching actions. Platform matches are **not** verified person identities or cross-platform attribution. See [Social Intelligence](docs/SOCIAL_INTELLIGENCE.md).

# Atlas Research v0.9 — Refined Intelligence Workstation

An evidence-first, locally hosted OSINT graph research application.

**v0.9 UI update:** The professional cyan/violet interface provides real-data analytics, a sidebar minimap, source-focused inspector tabs, and a confirmed radial/grid/hierarchical graph layout selector. No schema migration or new runtime dependencies. See [docs/PREMIUM_UI.md](docs/PREMIUM_UI.md). Phase 4
provides token-based access control, monitoring, backups, Docker, and CI.
Version 0.6 added a **read-only Evidence review** panel and a private analysis
API that flag missing citations, unverified relationships, duplicate graph
links and disconnected entities. That report remains deterministic.
Version **0.7 adds an optional, read-only AI assistant**, configured to use
OpenAI or a local Ollama model. It answers questions from bounded, saved graph
records and displays record references; it never silently creates new facts.
AI is **off by default**. Read [docs/AI_ASSISTANT.md](docs/AI_ASSISTANT.md)
for provider selection, privacy cautions, Docker configuration, and a safe
GitHub feature-branch upgrade workflow.

**Scope:** a single-operator research workstation and learning project. This is
**not** a hardened, internet-facing, multi-tenant OSINT service: it does not
have user accounts, RBAC, TLS termination, a CSP that forbids inline scripts,
or a managed secret store. Never publish port 8000 to the internet.

## What's new in v0.7

Click **AI assistant** beside **Evidence review** to analyze the current saved
investigation after configuring a model provider in `.env`. It cites graph
relationship IDs and source references when available, distinguishes uncertain
links and sends nothing to any model while the provider is off. This is
assistance with **existing evidence**, not new autonomous OSINT collection.
No database schema migration is required. The assistant does not save chat
histories or modify graph data. See [AI assistant setup](docs/AI_ASSISTANT.md).

## What's new in the Phase 5 pilot

Click **Evidence review** in the top bar of an open project. Atlas first saves
pending edits, then inspects the persisted graph. It reports metadata counts,
research checks, and specific edges/entities to revisit. The analysis has
important limitations: presence of a citation is not proof of truth,
identically named links may deliberately contain separate evidence, and a
relationship does not establish identity, ownership, or wrongdoing.

The read-only API endpoint is `GET /api/projects/{project_id}/analysis`. Like
all other project endpoints, it requires the bearer token when authentication
is configured. No database migrations or third-party AI credentials are needed.

If upgrading your existing v0.6 GitHub project, see
[PHASE5_UPGRADE.md](PHASE5_UPGRADE.md).

## Get started on macOS, Linux or WSL (SQLite, no Docker)

Requires Python **3.11+** and an internet connection only for live provider
transforms. From the extracted `atlas-research-phase4` directory:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
./start.sh
```

Open **http://127.0.0.1:8000**. The local development command binds only to
127.0.0.1 and uses `atlas.db` by default. Local mode has **no API token unless
you set one**; this is convenient for a private workstation only. Configure
one explicitly to test the protected browser login:

```bash
python3 -c 'import secrets; print(secrets.token_urlsafe(32))'
# Copy the generated value into the next command, and store it safely.
export ATLAS_API_TOKEN='paste_your_generated_token_here'
export ATLAS_REQUIRE_TOKEN=1
./start.sh
```

Use the same generated token for subsequent browser logins. Do not commit it
to Git or copy it into a shared document. When a token is configured, Atlas prompts for it in the
sidebar. The token stays in **browser tab session storage** (not permanent
local storage); clearing site data or closing the tab may require signing in
again.

On Windows without WSL, run the migrations and server manually:

```powershell
python -m alembic upgrade head
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## Docker Compose with PostgreSQL (local-only)

Docker deployment requires a **database password and a separate access token**.
Copy the example environment file and replace BOTH placeholder values with
unique random values of sufficient length:

```bash
cp .env.example .env
python3 -c 'import secrets; print(secrets.token_urlsafe(32))'
# Run a second time for a different secret. Edit .env with the two values.
docker compose up --build -d
```

Open **http://127.0.0.1:8000** and enter `ATLAS_API_TOKEN` when prompted.
The container API has a non-root user, a read-only root filesystem, dropped
Linux capabilities, `no-new-privileges`, a health check, and a loopback-only
published port. PostgreSQL persists in a named volume; `docker compose down`
keeps it, whereas `docker compose down -v` **deletes it**.

The Docker setup is included **but was not run in the build environment**.
Verify it on a computer with Docker before trusting it for important research.
See [docs/OPERATIONS.md](docs/OPERATIONS.md) for threat model and production
limitations.

## Status, monitoring and audit

| Endpoint | Purpose | Needs token when configured? |
|---|---|---|
| `GET /api/health` | Process liveness / version | No |
| `GET /api/ready` | Database connection check | No |
| `GET /api/metrics` | Prometheus-format HTTP count and latency | Yes |
| `GET /api/audit` | Last 50 (max 200) project create/save events | Yes |
| `GET /api/projects` | Saved research projects | Yes |
| `GET /docs` | Interactive FastAPI API specification | No; API calls still require token |

All API routes other than the two health checks require `Authorization: Bearer
<TOKEN>` **when `ATLAS_API_TOKEN` is set**. Static HTML is publicly readable
by anyone who can reach the port, but graph data is protected by the token.
A sample token-protected request:

```bash
curl -H "Authorization: Bearer $ATLAS_API_TOKEN" http://127.0.0.1:8000/api/audit
```

The HTTP logger writes one JSON line per request (path **template**, method,
status, timing, random request ID). It deliberately avoids logging raw query
strings, entity names, or bearer tokens. Prometheus metrics are in-process:
run a single worker; a multi-process production deployment needs a different
collection design. The database audit keeps only timestamps, action types,
project IDs, counts, and version numbers; it does not log old entity content.

## Back up and restore

**SQLite backup — safe while Atlas is running:**

```bash
python scripts/backup_sqlite.py
# Saved as backups/atlas-<UTC timestamp>.sqlite3
```

The script uses SQLite's online backup API (not a raw copy), checks database
integrity, creates restrictive file permissions, and prints a SHA-256 hash.
To restore, **stop Atlas first** and preferably restore to a new file:

```bash
python scripts/restore_sqlite.py backups/atlas-YYYYMMDDTHHMMSSZ.sqlite3 recovered.db
DATABASE_URL=sqlite:///$(pwd)/recovered.db ./start.sh
```

To overwrite an existing `atlas.db`, pass `--overwrite` **only after the server
is stopped** and ensure no stale `-wal` or `-shm` sidecars exist. The restore
script refuses overwrite if it sees such sidecars. Backup files contain
research data: protect them like the main database.

**PostgreSQL Compose backup:**

```bash
bash scripts/backup_postgres.sh
# Creates backups/atlas-pg-<UTC timestamp>.dump
```

See [docs/OPERATIONS.md](docs/OPERATIONS.md) for the PostgreSQL restoration
procedure. Backups are manually initiated; **there is no scheduled backup job
or automated offsite storage** yet. Test restores periodically.

## Existing research data and transforms

- Phase 2 and 3 JSON exports still import via the **↑ Import** button.
- Existing v0.4 SQLite databases are upgraded by Alembic migration `0002`;
  **back up your existing `atlas.db` first**.
- The graph retains sources, confidence labels, observed dates, citations,
  reviewed transforms, and version-conflict protection.
- Public transform providers include Wikidata, RDAP, crt.sh certificate
  transparency and DNS-over-HTTPS. External calls are made only on explicit
  user actions. They were mocked during local tests; live provider reliability
  varies by network, provider availability and quotas.
- A technical relationship is **not proof** of identity, ownership or wrongdoing.
  Verify findings against original sources.

## Development / CI

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q tests
python make_frontend.py
python tests/browser_smoke.py   # optional: requires Playwright and Chromium
```

The GitHub Actions workflow in `.github/workflows/ci.yml` runs Python tests on
3.11, 3.12, and 3.13, checks syntax, regenerates the frontend, tests a fresh
SQLite migration, and attempts a Docker image build. The workflow **has not
been run on GitHub**; local automated tests and the optional browser test are
separate validations.

## Project layout

```text
app/main.py                FastAPI projects, transforms, analysis, readiness, metrics, audit
app/analysis.py            Evidence quality checks (no remote provider calls)
app/security.py            Bearer authentication, response headers, request logs
app/models.py              Projects, graph entities, relationship evidence, audit
app/providers.py           Bounded passive transforms
app/static/index.html      Browser OSINT graph and single-operator login
alembic/versions/          v0.4 base migration + v0.6 audit migration
scripts/                   SQLite/PG backup and SQLite restoration helpers
.github/workflows/ci.yml   GitHub Actions quality-check pipeline
compose.yaml, Dockerfile   Local-only PostgreSQL deployment
make_frontend.py           Rebuilds UI from Phase 2 source and Phase 3/4 patches
frontend_phase4_patch.py   Browser token login patch
frontend_phase5_patch.py   Browser evidence review panel patch
legacy/                    Original v0.3 research workbench source
tests/                     API, providers, security, backups, browser smoke test
```

## Development roadmap

Atlas v0.6 does not yet include durable transform queues, worker separation, a
reverse proxy with TLS, user management, RBAC, high-availability deployment,
secure secret rotation, or independent automated backup verification. A future Phase 5 iteration could add an optional LLM-based research assistant,
but it must present citations for all claims, avoid inventing graph relationships,
and keep human review in control.


## Phase 5.3 — Neon Operations interface (v0.8)

Atlas now includes a command palette, confidence-aware graph styling, a clickable minimap, entity-type navigation filter, evidence-coverage indicator, and responsive layout refinements. The frontend build runs `frontend_phase6_ui_patch.py` after the Phase 5.2 patch. No database migrations or new services are required. See [UI guide](docs/UI_V08.md) for keyboard shortcuts, testing, and limitations.

## v0.10 — Luminous Intelligence UI

Atlas now has a graph-first, cyan/violet intelligence interface with an upgraded
Canvas 2D graph renderer, genuine node-type icons, selective glow, an inspector
with source coverage, a pinned desktop minimap, and saved-project analytics.
These UI changes do not require any database migration. Run `python3
make_frontend.py` to regenerate the bundled page, then rebuild the Docker web
service. See [Luminous UI guide](docs/LUMINOUS_UI.md) for installation,
feature details, verification, limitations, and the Git branch workflow.

## v0.11 — Operations Console and graph group editing

The application now includes a functional desktop-style menu bar, rectangular
multi-node selection, group dragging with undo/redo, and a restricted Atlas
command console with docked, floating and expanded window modes. Its command
tabs are separate sessions, not operating-system shells. New graph positions
are saved using the existing database project API. No schema migration is
needed. See [Operations Console documentation](docs/OPERATIONS_CONSOLE.md).

## Blacksite v0.12 visual skin

The v0.12 Blacksite UI keeps the complete v0.11 Operations Console while
introducing matte black panels, sharper components, muted link colors, and
selective cyan graph focus. See [`docs/BLACKSITE_UI.md`](docs/BLACKSITE_UI.md).
The build is reproducible via `python3 make_frontend.py`; no database migration
or secrets change is needed.

### v0.13 — Contact Intelligence

Atlas can now create **Phone** and **Email** investigation entities and run conservative metadata lookups through **Research → Contact Intelligence** or the Operations Console (`contact email`, `contact phone`, `contact inspect`). Results open in the existing **review findings** window, and approved domain, MX, or numbering-region relationships are added to the graph with provenance. This release does not enumerate accounts, verify mailboxes, identify phone subscribers, or infer physical location. See [Contact Intelligence documentation](docs/CONTACT_INTELLIGENCE.md).

## v0.16 Research Workflow Engine

Atlas now supports bounded batch research workflows that combine existing passive
transforms, record retry/cancellation/progress information, and **stage results for
explicit review** before writing graph relationships. Open **Workflows** in the menu
or type `workflow open` in the Operations Console. A new Alembic migration (`0003`)
persists workflow runs. See [Workflow Engine documentation](docs/WORKFLOW_ENGINE.md)
for supported templates, limits, API routes, restart behavior and security notes.

## v0.18 — Data Integration & Smart Layouts

Import local CSV entity/relationship tables or GraphML through **Data → Import CSV / GraphML**. Each import is previewed and requires explicit approval. New graph tools add **Mind map**, **Web**, and **Connected islands** layouts while retaining Radial, Grid, and Hierarchy. Connected hubs use larger symbols, and graph entity types have more distinct colors. See [Data Integration & Smart Layouts](docs/DATA_INTEGRATION_AND_LAYOUTS.md).

## Atlas v0.20 — Research Monitoring

Open **Monitoring → Research monitors** (or `monitor open` in the Operations Console) to create bounded, review-only public DNS or GitHub/GitLab profile monitors. The first check records a baseline; later source-data changes create in-app notifications with source links and dated check history. Neither checks nor notifications change graph records. Manual checks work by default; unattended checks require the explicit `ATLAS_MONITORING_ENABLED=1` setting and a running single-worker server. Back up PostgreSQL before deploying migration `0006`. Full setup, limits and privacy notes: [docs/RESEARCH_MONITORING.md](docs/RESEARCH_MONITORING.md).


## Atlas v0.21 — Platform Hardening

The frontend is now authored in `frontend/src/`, not assembled by sequential
legacy patch scripts. See [Platform Hardening](docs/PLATFORM_HARDENING.md)
for build reproducibility, synthetic performance benchmarks, PostgreSQL and
Docker integration jobs, backup verification, and deployment diagnostics.

```bash
python make_frontend.py --check
python -m pytest -q tests
python -m scripts.benchmark_graph --nodes 500 --edges 1200
```

The API version and visible UI version now share `app/version.py`.

### v0.23 — Large-Graph Performance

The graph canvas now uses indexed relationship lookup, viewport culling, animation-frame redraws, adaptive zoom detail, reduced label collisions, and a one-hop **Focus selection** view. Parallel relationships are curved and the large-network overview displays a deterministic subset of on-screen connections (with the displayed/available count visible); all graph data is retained. Choose **Detailed** or zoom in to inspect all visible connections. The six existing graph layouts remain available. See [docs/LARGE_GRAPH_PERFORMANCE.md](docs/LARGE_GRAPH_PERFORMANCE.md). This is a frontend-only release with no database migration; existing 2,000-entity / 8,000-relationship limits remain.


### v0.28.1 — Public username discovery

The Research menu includes **Public Username Discovery** and the command
`discover username <handle>`. It checks exact public GitHub, GitLab and
`.bsky.social` profile handles through the existing Atlas public adapters,
then offers analyst-reviewed candidate relationships. Instagram, Facebook,
X and Telegram links are **unchecked URL templates**, never importable findings.
No API keys are needed. See `docs/PUBLIC_USERNAME_DISCOVERY_V028_1.md` for
usage, rate limits and evidence restrictions.


### v0.28.1.1 — Public Telegram channel-preview verification

Username discovery now checks one anonymous public Telegram **channel preview** (`t.me/s/<handle>`) when the handle is valid, in addition to the existing three exact API checks. A matching public channel header is reviewable evidence; 404 means only that a public channel preview was not observed. Other responses are **inconclusive**, never proof of no account. No Telegram personal account verification, Meta/X scraping, or identity inference. See `docs/PUBLIC_PROFILE_CHECKS_V028_1_1.md`.

### v0.28.2 — Public IP and domain infrastructure intelligence

**Research → Intelligence Sources** now supports AlienVault OTX community threat-report references, AbuseIPDB reported-IP context, and expanded RDAP registration dates/status. These lookups are read-only, source-linked, bounded, and reviewed before any graph addition. OTX and AbuseIPDB require separate free API keys configured only in the server's private `.env`; RDAP needs no key. Absence of reports is not evidence of safety, and a shared IP or community report is not attribution. See `docs/INFRASTRUCTURE_INTELLIGENCE_V028_2.md` for setup, limits and tests.


### Atlas v0.28.3 — Contextual Graph Transforms

Select a graph entity, then choose **Run entity transforms** in the inspector, or **right-click** the entity on the network canvas. The menu is based on the selected entity's actual type and existing public-provider capabilities (domain, IP, username, person, organization, event, email, phone, or ASN). Choose **`transform selected`** in the operations console for keyboard-driven access. A right-click on empty canvas retains the normal browser context menu.

Atlas never runs a lookup merely because a node was selected or the menu was opened. Provider results enter the existing review dialog, displaying evidence citations, confidence, notes, and source URLs, and require deliberate approval to import. Free-key/paid providers open the configured provider dialog before making any request; Atlas does not bypass the server's key, billing or rate-limit rules. Switching investigations dismisses open review findings. The menu does **not** auto-merge accounts, infer ownership from shared infrastructure, scan targets, or create new relationships by itself.

See `docs/CONTEXTUAL_GRAPH_TRANSFORMS_V028_3.md` for supported transforms, operational limitations, and verification steps.

### Atlas v0.28.4 — Multi-step infrastructure research

From a Domain entity, run **Domain → IP → ASN / Threat** using its contextual-transform menu or the existing Workflows panel. The persisted, cancellable workflow resolves up to two *public* A/AAAA addresses per domain, investigates routing via RIPEstat and community reports via OTX/AbuseIPDB, and presents a deduplicated, evidence-linked review. IP-derived findings require approval of their DNS parent, creating accurate two-hop graph edges rather than direct domain-to-threat attribution. The workflow performs no scans, no automated imports and no inference of shared ownership; the v0.28.2 API keys remain optional. See [`docs/MULTISTEP_INFRASTRUCTURE_WORKFLOW_V028_4.md`](docs/MULTISTEP_INFRASTRUCTURE_WORKFLOW_V028_4.md).

### v0.29.1 — AI-Ready Investigation Analysis

**Research → Advanced Investigation → Analysis** (or `investigate analyze`) now generates a deterministic, evidence-linked overview, saved-claim review observations and follow-up research questions. The view is read-only, displays source-edge references, and requires **no** OpenAI API key or external model. It explicitly distinguishes saved graph assertions from verified facts. The existing optional OpenAI/Ollama assistant integration is unchanged and is **not invoked by this workspace**. See [`docs/AI_READY_ANALYSIS_V029_1.md`](docs/AI_READY_ANALYSIS_V029_1.md).

### Atlas v0.29.4 — Historical Intelligence (read-only)

Under **Spacetime → Historical intelligence** (or console `time history`), Atlas
separates source/analyst event dates from dates on which evidence was stored.
It also compares consecutive saved case snapshots and the latest snapshot with
the current graph, highlighting infrastructure relationship changes without
confusing saved-graph changes with external historical fact. All observations,
citations, and before/after fields remain analyst-reviewable. There are no new
API keys, external lookups, or database migrations. See
[`docs/HISTORICAL_INTELLIGENCE_V029_4.md`](docs/HISTORICAL_INTELLIGENCE_V029_4.md).

### Atlas v0.29.5 — Cross-Investigation Identifier Comparison

**Cases → Compare investigations** (or console `case compare`) allows an investigator to
explicitly select a second saved case and review overlapping *public domain names,
public IP addresses, and validated Wikidata Q identifiers*. Matching username text
can be included only as a weaker, optional **review candidate**, never as verified
account/identity attribution. Both sides show existing citations, source links,
and a bounded set of related relationship assertions. You can inspect each original
entity or download a structured plain-text comparison. No graph edits, automatic
merging, external provider calls, new API keys, or database migration are involved.

**Security limitation:** Atlas still uses single-operator token authentication,
not per-user/per-project access controls. Comparisons only involve the selected
pair; this is not multi-tenant isolation. See
[`docs/CROSS_INVESTIGATION_COMPARISON_V029_5.md`](docs/CROSS_INVESTIGATION_COMPARISON_V029_5.md).


### v0.30.6 — Optional authenticator MFA and Security Center

Owner accounts can enroll TOTP MFA in `/admin`, and individual users can enroll in `/account`.
See `docs/MFA_SESSION_SECURITY_V030_6.md` for deployment, recovery, and migration instructions.
MFA is opt-in; the server-side encryption key is separate from the database backup.

## v0.33.0 — Monitoring Operations & Alert Intelligence

The read-only **Monitoring → Operations & trends** tab shows investigation-scoped check reliability, overdue/stalled monitors, bounded recurring-alert groupings, seven-day trends, and worker/scheduler application heartbeats. Optional `ATLAS_MONITOR_RETRY_BACKOFF=1` reduces repeated failed checks without changing the default schedule. See [v0.33.0 operations documentation](docs/MONITOR_OPERATIONS_V033_0.md). No database migration beyond `0025` is required.

## v0.33.1 — Background Service Reliability & Recovery

Docker worker/scheduler containers use their **role-specific database heartbeats**, not a web HTTP probe. The Monitoring → Operations & trends view shows read-only queued-job, retry and expired-lease diagnostics scoped to the current investigation. Recovery actions remain operator-controlled; no jobs, alerts or graph records are automatically replayed or changed. See `docs/BACKGROUND_RELIABILITY_V033_1.md`. No database migration beyond `0025` is required.
