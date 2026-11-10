# Atlas v0.36.8 · GLEIF corporate structure

This patch delivers the GLEIF portion of Corporate Ownership & Financial Structures. It does not add OpenCorporates or OpenSanctions ownership data or identify beneficial owners.

## Analyst workflow

1. Verify the organization's exact Legal Entity Identifier (LEI) against its legal name, jurisdiction and registry details. The existing **GLEIF legal entities** name search can help find candidates. Save an Organization with the verified `lei:<code>` external identifier or use the LEI as its label.
2. In **Transform Hub → Companies & Organizations**, choose **GLEIF corporate structure** and select the organization. Atlas validates the LEI checksum and rejects conflicts between an LEI label and the saved LEI identifier.
3. Compare the direct and ultimate parent observations. Review the child jurisdiction, relationship and registration statuses, dates, GLEIF record identifier and linked source. A reporting exception explains a coverage gap. It does not create a parent edge.
4. Select the observations you want to import and use the existing import button. The findings start unchecked and enter the graph as unverified observations. Each edge points from the organization to the reported parent LEI. Run the transform again on a reviewed parent to investigate the next link. An ultimate parent record alone does not establish the intervening links.

GLEIF reports accounting consolidation. Its data do not establish share percentages, beneficial ownership or control beyond the provider's reporting definition. Historical or lapsed records need special care. Missing relationships, withholding and missing parent LEIs can limit coverage. Parent nodes use LEI labels and the same stable external identifiers as the GLEIF name search. The notes display the subject jurisdiction. Use the linked GLEIF record to investigate the parent jurisdiction.

See the [GLEIF API](https://www.gleif.org/en/lei-data/gleif-api/) and [Level 2 relationship record format](https://www.gleif.org/en/lei-data/access-and-use-lei-data/level-2-data-relationship-record-rr-cdf-2-1-format).

## Operation and release

No new credential, Compose overlay or migration is needed. The transform shares the existing `gleif` provider disable switch and daily request allowance. It uses one subject request and at most one request per parent scope. Each request reserves usage before contacting the provider when accounting is enabled. Atlas uses fixed HTTPS paths and does not follow provider-supplied destinations.

The patch targets `main` at `2c3dd10f0c1f9d6bf5c724cdab7da38726be0285` (v0.36.7). Follow the project handoff runbook to record the working tree, verify the full Compose configuration and services, and create and verify the PostgreSQL backup before applying the patch. Keep the file in `patches/`.

```bash
PATCH_FILE=patches/atlas_v0_36_8_gleif_corporate_structure_git.patch
git apply --check "$PATCH_FILE"
git apply "$PATCH_FILE"
git diff --check
python make_frontend.py
python make_frontend.py --check
python -m pytest tests/test_transform_hub.py -q --tb=short
python -m pytest tests/ -q --tb=short
python tests/browser_transform_hub_smoke.py
python tests/browser_visual_workflow_smoke.py
```

For deployment, use the handoff's complete Compose overlay order and SpiderFoot profile. Rebuild `web`, `worker`, `scheduler` and `spiderfoot`, then check service status and logs. Review the patch paths before any explicitly authorized staging, commit or push. Verify the exact pushed SHA in Actions before marking the release complete.
