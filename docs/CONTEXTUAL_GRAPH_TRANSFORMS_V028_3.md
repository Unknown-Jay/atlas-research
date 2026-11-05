# Atlas Research v0.28.3 — Contextual Graph Transforms

## Scope

New right-click graph entity menu and accessible **Run entity transforms** inspector action. A single context launcher reuses Atlas's existing public-source lookup APIs and the explicit evidence-review dialog. No new backend endpoints, credentials, migrations or Python dependencies.

## Available actions

- **Domain:** RDAP, OTX, VirusTotal existing reports, urlscan.io existing archives; Hunter via existing credit-confirmation controls.
- **IP Address:** RIPEstat, OTX, AbuseIPDB. IPv4/IPv6 validity and private-address restrictions are enforced server-side.
- **Organization:** Wikidata research and GLEIF entity candidate search.
- **Person, Place, Event:** Wikidata research with manual identity selection.
- **Username:** Public username discovery, GitHub, GitLab, Bluesky and Mastodon public-profile checks. Matching handles are *not* identity verification.
- **Email/Phone:** Existing public-context and validation transforms; no private mailbox, carrier subscriber data, or recovery probes.
- **Dataset:** RIPEstat only when the label explicitly resembles an ASN, such as `AS3333`.
- **Website/Document/other:** The menu explicitly says no supported direct action. Websites can use the existing **Extract domain** operation in the inspector first (note that this existing operation adds a graph relation).

The menu is available by right-click on a graph node or the selected node's inspector button. Keyboard/console access: `transform selected`. It does not replace existing Research menu, analysis, map, or smart layout options.

## Safety and provenance

1. Opening the menu is local and does not perform provider requests or persist graph changes.
2. Clicking an action can query public remote data. The action is selected explicitly, and optional key/credit providers open the existing consent/configuration form before the request.
3. The existing transform review dialog shows candidate type, confidence, citation, notes and source links. Import requires an explicit click of **Import approved**. Nothing is auto-imported by the new launcher.
4. A provider hit is not automatically a validated identity, verified actor attribution, or proof of ownership. Unverified values retain their original confidence when stored.
5. Switching investigations closes the review dialog; stale data cannot be imported into another project.
6. The original user-entered entity identifiers, all graph links, and existing node layouts remain unchanged until an analyst approves findings.
7. Existing limits of 2,000 nodes and 8,000 edges remain; no extra background jobs or scan submission.

## Verification checklist

From repository root:

```sh
python3 make_frontend.py --check
python3 -m pytest -q tests
python3 tests/browser_contextual_transforms_smoke.py
python3 tests/browser_infrastructure_intel_smoke.py
git diff --check

docker compose config --quiet
docker compose up --build -d
docker compose ps
curl -fsS http://127.0.0.1:8000/api/ready
```

In a disposable local investigation: inspect an IP, domain and username; open the contextual menu with mouse right-click and inspector button; confirm key-requiring options open the provider form rather than run automatically; check a public API result is only imported after approval; switch projects during review and confirm the review is dismissed; verify Hub & Bridge, Spacetime and public username discovery still function.

No additional API registration is needed for **this** release. OTX and AbuseIPDB continue to use the server-side free keys from v0.28.2. Existing optional providers may require credentials or credits.
