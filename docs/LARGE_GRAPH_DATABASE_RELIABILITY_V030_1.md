# Atlas v0.30.1 — Large Investigation Performance & Database Reliability

This is a **focused server-side first increment**, not a full browser graph-renderer
rewrite. It applies to v0.30.0, including its portable macOS browser tests, and
requires **Alembic migration `0009`**. No new OSINT services, credentials, or OpenAI
integration are introduced.

## Changes

1. **Avoid loading the entire graph for record lists.** Case sources, snapshots,
   workflow status, monitoring status/history/notifications, and background-job
   lists verify the project header without `selectinload` of all nodes, edges,
   and transform history. Graph-dependent routes keep their existing behavior.
2. **Bounded graph reads (new opt-in API).** A cheap summary exposes the saved
   revision and three counts. Version-checked pages return at most **500** records
   each, ordered by `(ordinal, id)` and using a keyset cursor. The API never
   combines records from unrelated projects. Page consumers must restart on a
   409 revision conflict; they must not mix results from different revisions.
3. **Atomic full-graph save revision.** The existing `PUT /api/projects/{id}`
   retains its JSON contract, but claims the expected revision through one
   conditional database `UPDATE` before replacing child rows. In PostgreSQL,
   only one full-graph writer for a given version can win; the other receives
   `409` rather than silently clobbering the first. This safeguards the full-
   graph save path; it does not yet make every separate Atlas mutation endpoint
   or multi-step user action serializable.
4. **Migration `0009`.** Three B-tree indexes over `(project_id, ordinal, id)`
   support stable pages for `nodes`, `edges`, and `transform_runs`. The migration
   creates/drops indexes only; it does not delete or rewrite saved evidence.
5. **Deterministic tests and benchmark.** CI profiles synthetic 500/1,200 records
   without absolute performance thresholds; the SQLite migration test upgrades
   from `0008` to `0009` and verifies record retention. The PostgreSQL-only job
   adds a competing full-graph save test in its disposable `atlas_test` database.

## API examples (requires your normal Atlas bearer token when enabled)

```http
GET /api/projects/{project_id}/graph-summary
```

Returns (example counts):

```json
{"projectId":"<case-id>","projectVersion":14,"nodes":1000,"edges":2400,"history":18}
```

Fetch the first page using the version from the summary:

```http
GET /api/projects/{project_id}/graph-records?kind=nodes&projectVersion=14&limit=200
```

Response fields: `projectId`, `projectVersion`, `kind`, `records`, `hasMore`,
`nextCursor`. If `hasMore` is `true`, pass the URL-encoded `nextCursor` to the
next request. Repeat for `kind=edges` or `kind=history`. The cursor combines
saved ordinal and stable record ID. Allowed limit is **1–500**; invalid kinds,
cursors, and limits produce `422`. Missing investigations produce `404`.
If the saved revision differs, Atlas returns `409`; refresh the summary and
restart pagination. Always treat the cursor as opaque and URL-encode it.

**Consistency limitations:** This version checks the revision before and after
reading each page but does not create a long-lived database snapshot across
separate HTTP requests. All writes performed by the supported Atlas graph-save
path bump the version, but direct out-of-band SQL changes may bypass it. Do not
interpret paged records as a legal chain-of-custody export; use Atlas's evidence
provenance and structured reports for documented exports.

**Compatibility:** Existing `GET /api/projects/{id}` continues returning the
whole graph, and the Atlas graph editor still uses that route. This release
improves metadata/list endpoints and enables future incremental graph loading,
but does **not** claim that the browser can now render 50,000 entities. Current
saved graph limits remain 2,000 entities and 8,000 relationships; bulk import
has its own lower per-import limits.

## Measured synthetic benchmark

Run entirely against an **ephemeral in-memory SQLite database**; it never
connects to Atlas's configured production database or an external provider:

```bash
python3 -m scripts.benchmark_project_reads --nodes 500 --edges 1200
python3 -m scripts.benchmark_project_reads --nodes 2000 --edges 5000
```

Results depend on CPU, disk, SQLite, and Python build. In the development
container (one sample, not an SLA), the 2,000/5,000 scenario measured about
**81 ms** for legacy full hydration, **5 ms** for graph summary, and **4–5 ms**
for the first 200 nodes/edges. These operations return different amounts of
data, so their ratio is *not* an equivalent full-graph speedup. The benchmark
prints observations and fails on correctness errors, not on arbitrary timing
thresholds. PostgreSQL query plans and browser frame rates must be profiled
separately on the actual target environment.

## Install, database backup, and verification

1. Ensure the v0.30.0 pull request is merged and local `main` is up to date.
2. Create `feature/large-investigation-performance-v0301` and apply the patch.
3. Before Docker startup, take a verified, nonempty backup of your PostgreSQL
   volume using your existing Atlas backup procedure. **Never use
   `docker compose down -v` on a live database.**
4. Run the usual frontend, Python, and browser regression tests and the synthetic
   database benchmark.
5. Run `docker compose config --quiet`, `docker compose up --build -d`, and
   `docker compose exec -T web python -m alembic current` (expect `0009`).
6. Verify `/api/ready`, a saved investigation, case source listing, reporting,
   and full-graph revision conflict behavior in a disposable investigation.
7. Push a reviewed feature branch; GitHub CI should pass tests, migrations,
   browser smoke, and the PostgreSQL concurrency integration check.

**No extra API keys** are needed. The deterministic Analysis workspace remains
available; planned OpenAI-backed investigation synthesis remains deferred.
