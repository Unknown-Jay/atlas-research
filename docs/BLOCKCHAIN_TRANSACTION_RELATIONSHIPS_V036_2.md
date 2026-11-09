# Atlas v0.36.2 — Bounded transaction relationship observations

This backward-compatible upgrade adds **analyst-facing transaction-side context**, not graph edges or inferred wallet ownership. It preserves the existing three Transform Hub adapters, `Dataset` findings, `Unverified` confidence, provenance, request budgets and sample caps.

- Confirmed Bitcoin address-history findings and explicit Bitcoin transaction details report a small deterministic sample (at most two per side) of other **validated mainnet addresses** appearing on transaction input/output sides. Same-transaction appearance does **not** establish that the other address is a recipient, counterparty, or wallet controlled by the same person. At most 250 provider entries on each side are scanned for the summary. No new API calls.
- Ethereum external transaction findings annotate an observed sender/recipient address adjacency. When the execution is reported failed, no completed transfer is implied. A self-address appearance is identified separately. Unvalidated provider endpoint addresses are not repeated in the adjacency note.
- No new graph schema, automated edges, migrations, secrets, frontend screens or polling. `app/version.py` changes to v0.36.2; regenerate the maintained frontend with `python make_frontend.py` and commit `app/static/index.html` to preserve build reproducibility.

## Verification

```sh
python -m pytest tests/test_blockchain_transaction_relationships_v0362.py tests/test_blockchain_activity_context_v0361.py tests/test_blockchain_intelligence_v0360.py tests/test_blockchain_hub_wiring_v0360.py -q --tb=short
python make_frontend.py
python -m pytest tests/ -q --tb=short
```

Relationship context remains optional review information in the existing `notes` field. It must not be used to automatically create address-to-address edges or infer criminal, customer or beneficial-owner identity.
