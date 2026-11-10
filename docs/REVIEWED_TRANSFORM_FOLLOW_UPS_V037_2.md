# Atlas v0.37.2 · Reviewed Transform Chaining & Discovery

Transform Hub previews follow-up lookups for eligible findings. This increment supports three transitions.

| Reviewed finding | Follow-up | Maximum provider requests |
| --- | --- | --- |
| GLEIF name-search result with a valid LEI | Inspect reported accounting-consolidation parents | 3 public requests |
| GLEIF-reported parent with a valid LEI | Inspect the next link in the consolidation chain | 3 public requests |
| OpenSanctions company candidate with a cited record ID | Inspect that candidate’s reported designations | 1 credit-using request |

The preview names the exact input, cites the finding that prompted the suggestion, describes the expected result, and estimates the upper bound on provider requests. Atlas shows up to five distinct eligible suggestions. It validates the candidate identifiers and source references before suggesting a follow-up. These checks leave the underlying findings unverified.

Select and import the evidence you want to retain. The resulting preview can open the installed transform with the exact saved entity selected. It waits for the save and verifies that the reviewed evidence is still linked before opening Transform Hub. Atlas reuses the normal project access, saved revision, input, provider readiness, quota and paid consent checks when you explicitly run the follow-up. Each approval runs one transform. The lookup remains read-only and its results require review before any graph import. There is no batch execution or automatic traversal.

The patch targets v0.37.1 at `7560c37768b10a6a4613ecdd813a729ac1b5512d`. Follow the handoff for the PostgreSQL backup, patch verification, frontend rebuild, test gates and deployment with all existing Compose overlays and SpiderFoot. This increment requires no schema migration or new Compose overlay.
