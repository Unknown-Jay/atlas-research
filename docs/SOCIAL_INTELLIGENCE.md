# Atlas Research v0.14 — Social Intelligence

This release adds exact, **public** user-profile lookups for GitHub and GitLab. It extends the existing, authenticated FastAPI transforms and reviewed graph import flow. No database migration is required.

## Using it

- **Research → Social Intelligence**: choose GitHub or GitLab, enter the exact username, select the returned finding, and click **Import selected findings**.
- **Username node inspector**: select an existing `Username` entity and choose **Inspect GitHub** or **Inspect GitLab**.
- **Operations Console**: `social github SomeUser`, `social gitlab SomeUser`, or `social inspect [github|gitlab]` when a Username entity is selected.
- **REST API**: `POST /api/transforms/social/username` with JSON body `{"username":"SomeUser", "platform":"github"}` or `"gitlab"`. Requires Atlas API authentication.

## Graph semantics and provenance

A username string becomes a `Username` entity. An approved public account becomes a **separate Website entity**, linked by the relationship `public GitHub profile` or `public GitLab profile`. Atlas stores the official public profile URL, provider-specific numeric account ID, API citation, observation time and caveats. Importing is never automatic. Existing-source deduplication avoids repeating the same profile link.

**A matching username does not establish that two accounts have the same owner** or identify a person. Display names and bios are self-declared profile metadata, not verified identity attributes. No public email/phone lookup is performed from the social profile.

## Provider limitations

- GitHub: `GET https://api.github.com/users/{username}` — exact public account lookup.
- GitLab: `GET https://gitlab.com/api/v4/users?username=...&per_page=1` — exact username filter, with returned-handle cross-check.
- Public endpoints can apply rate limits, access restrictions or availability limits. `not_found` means no matching public result was returned at observation time, not proof an account is absent.
- Network access and terms can change. Atlas caps response size, rejects redirects, never accepts user-provided service URLs, rate-limits transforms, and returns errors without claiming an account is absent.
- Does **not** use private APIs, login recovery workflows, bulk enumeration, cross-network correlation, hidden profile endpoints, or unauthorized scraping.

## Local setup and tests

No new third-party Python packages are required beyond the existing `httpx`/FastAPI stack. From your Atlas repository, after applying the v0.14 Git patch:

```bash
python3 make_frontend.py
python3 -m pytest -q tests
# Optional Chromium test with mocked third-party results:
python3 tests/browser_social_smoke.py
docker compose up --build -d web
```

Your existing `.env`, API token, Docker volume and PostgreSQL database are retained. **Do not run** `docker compose down -v`.

The unit and browser tests use simulated provider responses; live GitHub and GitLab API access must be verified on your own installation. Data is saved through Atlas's normal project API after you approve selected findings.
