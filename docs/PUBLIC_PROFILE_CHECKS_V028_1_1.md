# Atlas Research v0.28.1.1 — Active public channel verification

## Why this upgrade exists

Atlas v0.28.1 checked the exact public GitHub, GitLab and Bluesky accounts using provider APIs, but it only created unchecked Instagram, Facebook, X and Telegram links. An HTTP 200 for a public link is not evidence of a real account: login walls and error templates may return 200.

## One carefully bounded public-page lookup

The username discovery transform now makes one unauthenticated GET to `https://t.me/s/<validated-username>` for Telegram handles. It follows no redirects, sends no cookies, uses no login/recovery endpoint, validates HTML content type, caps responses at 160 KB and uses a short timeout. The provider must show both a Telegram channel-header title and an **exact matching visible public channel username** to return `found`. An HTML 200 without that evidence is `inconclusive`. An HTTP 404 is `no_public_channel_preview`, **not** a claim that there is no Telegram user, bot, or private account. HTTP access errors, anti-bot/429 and network failures are `unavailable`.

If a public channel is found it becomes an **Unverified** candidate finding in the pre-existing analyst-review dialog. The graph is not updated without approval. The matching handle never proves cross-platform identity or common control. `ATLAS_DISABLED_CONNECTORS=telegram_public_web` disables this check.

Instagram, Facebook and X remain direct **unchecked** browser links; Atlas does not automatically scrape or log in to them. Public page access is not equivalent to permission for automated collection, and the sites often return non-distinctive login, challenge or generic pages. The foundation can support future official APIs, platform-permitted public searches, and documented checks with per-provider testing.

## Browser verification

Run a public username discovery on a known public Telegram channel and then on an unrelated handle. Observe the provider-specific status and that only confirmed provider evidence is eligible for analyst review. Do not infer absence of a Telegram account from `no_public_channel_preview`. Confirm the existing graph, hub layout and map still work.

## Release gate

```bash
python3 make_frontend.py --check
python3 -m pytest -q tests
python3 tests/browser_username_discovery_smoke.py
docker compose up --build -d
```
