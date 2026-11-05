# Atlas Research v0.28.5 — Relationship Evidence Correlation

**Purpose:** a read-only, source-aware way to inspect saved relationship assertions in an investigation. It is not a probabilistic confidence score, proof of corroboration, or entity-resolution/attribution engine.

## Usage

1. Open a saved investigation with relationship records.
2. Choose **Research → Advanced Investigation → Correlations**, or run `investigate correlate` in the Operations Console.
3. Review the prioritized relationship groups. Filter on **Potentially conflicting claims**, **Multiple publisher domains**, **Repeated reference**, or **Missing source reference**.
4. Expand a group to inspect the **actual saved assertions**, including their confidence labels, observation timestamps, providers, citations, notes, and original source links. The **Inspect relationship** action selects the original edge on the graph.
5. Correlation is **read-only**. Inspecting it never merges entities, changes existing links, updates confidence, or performs new provider calls. It works without API keys.

## Methodology and boundaries

Records are grouped only when their *directional source node*, *directional target node* and *relationship predicate* match. Ordinary labels are compared conservatively using normalized exact text; no semantic inference is made. A short explicit allowlist maps claims such as `controls` / `does not control`, `owns` / `does not own`, and `associated with` / `not associated with` into a **potential assertion tension** group. Differences in confidence grade, publication date, or relationship direction are **not** conflicts. Even allowlisted opposing claims may refer to different time periods or definitions: analyst review is mandatory.

- **Multiple publisher domains** means saved HTTP(S) references have different hostnames. Syndication, copying, shared source databases, and reused underlying reporting can still make them dependent. Do not interpret this as independently verified corroboration.
- **Reused reference** means multiple relationship assertions cite the same normalized URL (ignoring only a URL fragment) or the same citation text when there is no URL. Same URL from two different providers does not become two independent sources.
- **Missing source reference** flags an assertion without a valid HTTP(S) URL or any citation, regardless of its provider or confidence label. Provider strings without evidence are not independent references.
- **Multiple records, single publisher** means a group has more than one assertion but insufficient proof of multiple publishing sources; no confidence boost is implied.
- Dates and confidence values are displayed **as entered**. They are never converted to verified event dates, probabilities, or adjudications.

The endpoint `GET /api/projects/{projectId}/investigation/correlations` is authenticated, project-scoped, does not fetch remote URLs, and returns at most **80** prioritized review groups and **16** assertions per group. Summary totals remain complete; truncated results are marked. The default view omits trivial, single-referenced groups to focus the analyst's attention. Large graphs remain bounded by Atlas's existing project limits (up to 8,000 edges). All displayed source text is escaped via DOM text nodes; HTTP(S) source links open separately.

## Local verification

```bash
python3 make_frontend.py --check
python3 -m pytest -q tests/test_evidence_correlation.py tests/test_advanced_investigation.py
python3 tests/browser_correlation_smoke.py
python3 -m pytest -q tests

docker compose config --quiet
docker compose up --build -d
docker compose ps
curl -fsS http://127.0.0.1:8000/api/ready
```

For browser verification, create a disposable project with two claims about the **same directional pair**: one `controls` and one `does not control`, each with its own public source. Verify a potential tension, inspect citations, try the filters, inspect an underlying edge, and verify the original graph remains unchanged. Also verify that an unrelated shared-hosting edge is **not** interpreted as actor control.

No new credentials, database migrations, background jobs, billable lookups, or internet requests are required by this release. Preserve Docker volumes; never use `docker compose down -v` during a normal update.
