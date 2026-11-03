# Atlas Research v0.13 — Contact Intelligence

## Scope

Two explicit, review-first transforms for public/structural contact metadata:

- **Email Intelligence** validates a conventional ASCII email-address structure, extracts the domain, and requests public MX DNS records from the existing Google DNS-over-HTTPS adapter. The output does **not** verify a mailbox or social-service registration. MX lookup failures are reported as **unavailable**, never as proof that MX records do not exist.
- **Phone Intelligence** uses offline `phonenumbers`/libphonenumber metadata to normalize numbers to E.164 and classify numbering ranges. A valid numbering pattern does **not** prove that the number is assigned, active, owned by anyone, presently in that country, or used by any app. When available, a *numbering plan region* candidate can be added to the graph; it is not an asserted physical location.

There is no account enumeration, credential recovery, subscriber lookup, SMTP probing, or private-profile discovery. The user must explicitly trigger a lookup and separately approve graph imports. Avoid processing another person's personal data without an appropriate purpose and lawful basis.

## User interface

Open **Research → Contact Intelligence**. Choose Email or Phone, enter the value, and click **Create / inspect**. The source node appears in the active project as an analyst-entered lead. The transform opens the standard **review findings** window; only findings explicitly imported enter the network as new nodes and relationships.

Alternatively create a Phone or Email node with **+ Entity**, select it, and use **Inspect phone** or **Inspect email** in its inspector. For phone numbers, use the international `+` prefix, or supply a two-letter region for non-international inputs in the new-contact dialog.

The source node, imported evidence relationships and transform history are stored with the existing `PUT /api/projects/{id}` workflow. Nothing is directly written by transform endpoints.

## Operations Console

```text
contact email research@example.org
contact phone +358401234567
contact phone 0401234567 FI
contact inspect                 # Select a Phone or Email node first
```

Use `help` in the console for contact commands. The console does not execute OS shell commands.

## API

Both use the existing Atlas bearer-token middleware and per-client transform request rate limit.

```bash
curl -X POST http://127.0.0.1:8000/api/transforms/contact/email \
  -H "Authorization: Bearer $ATLAS_API_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"email":"research@example.org"}'

curl -X POST http://127.0.0.1:8000/api/transforms/contact/phone \
  -H "Authorization: Bearer $ATLAS_API_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"number":"+358401234567"}'
```

Successful responses include `provider`, `subject`, `metadata`, `findings`, and `notice`. Findings use the same review schema as Wikidata/RDAP/CT: `type`, `label`, `relation`, `sourceUrl`, `citation`, `notes`, and `externalId`.

## Installation and compatibility

Version **v0.12** is the required patch base. This release adds the `Phone` node type to the existing schema; no Alembic migration is required because node type is stored as a string.

`requirements.txt` adds `phonenumbers==9.0.40`. Rebuild the web container to install it:

```bash
python3 make_frontend.py
python3 -m pytest -q tests
docker compose up --build -d web
```

Phone parsing requires the library to be installed. If absent, the phone endpoint returns HTTP 503 rather than inventing an approximate result. The email transform requires public DNS access for MX findings; structural domain extraction remains available if the resolver is unreachable.

The optional UI test `python3 tests/browser_contact_smoke.py` mocks the external email lookup only and verifies reviewed import, graph persistence, and a console action. The `phonenumbers` library itself should be smoke-tested in your Docker build after dependency installation.

## Security and evidence handling

- Public DNS MX data describes domain routing, not individual accounts.
- Phone metadata describes numbering plans, not subscribers, locations, or current network assignments.
- Do not use source matches as identity proof. Review all findings and preserve notes/citations.
- Do not expose this single-operator Atlas deployment directly to the Internet.
- Back up PostgreSQL and keep sensitive research data out of Git.
