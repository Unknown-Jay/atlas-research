# Atlas v0.36.9 · Company sanctions screening and designation history

1. Open **Transform Hub → Companies & Organizations → OpenSanctions company sanctions screening** for a saved Organization. Confirm the credit-using request. Compare the returned names, jurisdiction, and registration numbers against independent evidence. The match score estimates identity similarity. Every result remains a potential match, including results above the provider's match threshold.
2. Select and import the candidate Dataset you want to investigate. Open **OpenSanctions candidate designation history** for that Dataset and separately confirm the credit-using lookup. Atlas uses the provider record ID in the Dataset's label. Keep the imported label when you want to run the lookup.
3. Review the issuing authority, jurisdiction, program, reference and reported listing, effective, end and amendment dates. Use the linked OpenSanctions candidate page and the issuing authority's current records for verification. Missing records and dates leave the question open. Atlas does not determine whether sanctions apply to the investigated organization.
4. Select individual designation observations to import. They remain unverified and link to the candidate Dataset. Review or import does not confirm that the organization and the candidate are the same.

Each action makes one bounded request. The screen shows up to five candidates and history processes up to eight nested records for the selected candidate. No requests are sent to URLs contained in provider data. Both actions use the existing OpenSanctions API key, administrator billable switch, and shared provider quota. Person screening, independent direct authority integrations, and formal sanctions adjudication are outside this increment.

See the [OpenSanctions matching response](https://www.opensanctions.org/docs/api/response/) and [entity details](https://www.opensanctions.org/docs/api/entities/).

The patch targets v0.36.8, GitHub main at `283fa880623e7453a624b30cc3b05409d96a5e49`. Follow the Atlas handoff to verify the database backup, check and apply the patch, regenerate the frontend, and verify the full Compose overlays with SpiderFoot. No schema migration or new Compose overlay is required.

```bash
PATCH_FILE=patches/atlas_v0_36_9_company_sanctions_git.patch
git apply --check --whitespace=error "$PATCH_FILE"
git apply --whitespace=error "$PATCH_FILE"
python make_frontend.py
python make_frontend.py --check
python -m pytest tests/test_corporate_compliance_v0344.py tests/test_corporate_compliance_hub_v0344.py tests/test_transform_hub.py -q --tb=short
python -m pytest tests/ -q --tb=short
python tests/browser_transform_hub_smoke.py
```
