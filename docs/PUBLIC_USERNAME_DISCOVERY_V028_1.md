# Atlas Research v0.28.1 — Public Username Discovery

## Purpose

An incremental public-OSINT transform foundation on the **v0.27.2 Hub & Bridge** baseline. The analyst starts with a single public username and requests a bounded preview. **No private account data** is accessed; none of the results identify a real-world owner.

## Scope

- `GET /api/transforms/catalog`: static, server-side transform manifest with enabled providers.
- `POST /api/transforms/username-discovery` with `{"username":"ExampleUser"}`: checks the *exact* public username via Atlas's existing GitHub and GitLab adapters and `ExampleUser.bsky.social` via the public Bluesky AppView adapter. No new external SDK, API key, crawler, redirect-following, or provider login.
- API responses are treated as candidate relationships. Even a valid platform account ID/DID **does not establish common operator identity**. Returned graph edges are explicitly `Unverified`, requiring analyst review and approval.
- Instagram, Facebook, X and Telegram links are **generated, not requested**. These are clearly labeled `not_checked`, `importable: false` and shown outside the approval UI. They never become graph edges automatically.
- Per-site statuses include `found`, `not_found`, `unavailable`, `disabled`, and `inapplicable`. A rate limit or unavailable API is never converted into a negative account claim.
- Fixed hosts, no redirects, limited response sizes, no password recovery, no reverse-phone/email-account probing, no follower harvest, no account-IP attribution. The existing Atlas API token, global rate limiting, and analyst-controlled graph commit remain in effect.
- Catalog and provider checks support `ATLAS_DISABLED_CONNECTORS`; `username_discovery` disables the entire transform, while `github`, `gitlab` or `bluesky` individually disables those checks.

## Usage

From the Atlas **Research** menu select **Public Username Discovery**, enter a username and choose **Preview public profiles**. Alternatively, select a `Username` node and choose **Discover public profiles**, or open the command center and enter `discover username <handle>`.

Review the status of each public source. Any API-returned candidate profile can be reviewed and selectively accepted using Atlas's existing Review/Import dialog. Inspect source URLs and independent evidence before accepting associations. Unchecked profile URL templates remain non-importable reference links.

## Configuration / limitations

- No registration or API key is needed.
- GitHub's unauthenticated public API is rate-limited; GitLab/Bluesky may also throttle or reject requests.
- Usernames can be reassigned, and matching handles do not prove that two platform accounts are controlled by the same person.
- Bluesky discovery checks only `<username>.bsky.social`; custom domain handles are not inferred.
- This is **not** the full Sherlock/WhatsMyName engine. Third-party rule ingestion would need independent data licensing review, per-site policies, false-positive controls, and an opt-in mechanism.
- The transform is passive and does not modify existing investigations before an analyst explicitly commits approved candidate results. The analyst-entered username lead itself is created when submitting the form, consistent with the existing Atlas enrichment UI.

## Verification

```bash
python3 make_frontend.py --check
python3 -m pytest -q tests
python3 tests/browser_username_discovery_smoke.py
python3 tests/browser_hub_bridge_smoke.py
python3 tests/browser_spacetime_smoke.py
docker compose config --quiet
docker compose up --build -d
```

Use a disposable investigation for the browser verification. Git commit / push only after testing the running Docker build in the local browser. No database migration is required.
