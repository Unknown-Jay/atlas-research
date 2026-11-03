# Atlas Research v0.6 — Upgrade your existing GitHub checkout

This is a **small, read-only feature release**. The existing PostgreSQL
volume, `.env` file, Docker Compose configuration and login token are not
changed. No database migration is needed.

## Prepare a feature branch

In Terminal, open your existing `atlas-research` working directory:

```bash
git switch main
git pull --ff-only
git switch -c feature/evidence-review
```

Copy or extract the **upgrade patch** into the root of this directory (the
folder containing `compose.yaml` and `make_frontend.py`). For example, if
the ZIP is in Downloads:

```bash
unzip -o ~/Downloads/atlas_phase5_upgrade_patch_v0_6.zip -d .
```

The patch contains only source, tests and documentation. It intentionally
contains **no** `.env`, database, Docker volume, or login token.

## Verify locally

If you have a Python development environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pytest -q tests
python make_frontend.py
```

If Python dependencies aren't installed locally, GitHub Actions will run
these tests after you push the branch. For the local application:

```bash
docker compose up --build -d web
docker compose ps
curl -i http://127.0.0.1:8000/api/ready
```

Open http://127.0.0.1:8000, authenticate as usual, and click the new
**Evidence review** button. Try it on your saved Wikimedia test project.
It will flag missing sources, unverified edges, duplicate link descriptions,
provider observations without dates and disconnected entities.

The report reads the saved database graph; it does not alter it, fetch new
records, invoke AI or establish that a claim is true. It runs with the same
API authentication and localhost-only Docker binding as v0.5.

## Open your first pull request

```bash
git status
git add app/main.py app/analysis.py app/static/index.html make_frontend.py frontend_phase5_patch.py tests/test_analysis.py tests/test_api.py tests/browser_smoke.py README.md PHASE5_UPGRADE.md
git commit -m "Add read-only evidence review for research graphs"
git push -u origin feature/evidence-review
```

On GitHub open a pull request from `feature/evidence-review` to `main`.
Wait for GitHub Actions tests and Docker build to succeed, then merge the PR.
After merging locally:

```bash
git switch main
git pull --ff-only
docker compose up --build -d web
```

**Never run** `docker compose down -v` during this update. That deletes the
PostgreSQL volume. Make a routine database backup before major changes.

## New endpoint

`GET /api/projects/{id}/analysis` returns a JSON summary of citation metadata,
confidence labels, unverified links and research checks. If API-token auth is
enabled, requests must include `Authorization: Bearer <token>`.

## Limitations

- This is a **deterministic metadata audit**, not a generative AI assistant.
- A citation may be wrong; it isn't automatically verified.
- Repeated links may represent independent observations, not duplicates.
- No automated source fetches, inference of personal identity or ownership,
  or graph writes occur in the analysis endpoint.
- We verified Python tests and a mocked-provider browser smoke test.
  Docker/PostgreSQL execution of this v0.6 patch still needs to be verified
  on your computer.
