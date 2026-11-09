# Atlas v0.36.1 — Blockchain activity context and evidence wording

This additive, read-only refinement preserves all three v0.36.0 Transform Hub adapters and the existing Dataset review workflow. It does not add network requests, API keys, database tables, Alembic migrations, or browser routes.

- Bitcoin confirmed address-history candidates now indicate whether the searched address appeared in transaction **inputs**, **outputs**, or **both**. These are UTXO-level appearances, not a net transfer direction, clustering assertion, or attribution of ownership.
- Ethereum external transaction candidates now indicate whether the searched account was the **sender**, **recipient**, or **both**. This is address-level role information only, not identity attribution. Failed transactions explicitly avoid implying a successful value transfer.
- Findings remain `Unverified` and require analyst review through the existing Transform Hub. Identifiers, evidence URLs, provider limitations, and capped transaction samples remain unchanged.

## Verification

From repository root:

```sh
python -m pytest tests/test_blockchain_activity_context_v0361.py tests/test_blockchain_intelligence_v0360.py tests/test_blockchain_hub_wiring_v0360.py -q
python -m pytest tests/ -q --tb=short
```

No database migration or new environment variables are needed.
