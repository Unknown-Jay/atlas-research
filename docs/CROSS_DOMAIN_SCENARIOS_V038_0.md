# Atlas v0.38.0 · Cross-domain evidence in scenario hypotheses

Open **Scenarios → Conflict scenario workbench**. The first cross-domain increment adds analyst domain assignments and explicit evidence hypotheses to the existing draft.

1. Assign a saved graph assertion to Corporate, Financial, Conflict, Humanitarian, Geopolitical or Infrastructure. Explain the assignment. Optionally enter the dates for which you assess it to apply. Those dates remain analyst annotations, separate from the saved observation timestamp.
2. Select two assertions assigned to different domains, choose an alternative, and explain their relationship as context, possible influence or tension. Each link remains an analyst hypothesis.
3. Attach supporting and challenging assertions using the existing evidence picker. Preview preserves each saved citation, source link, provider, observation date and confidence. It also reports coverage by assigned domain. Counts do not establish independent corroboration or a confidence score.
4. Remove assignments or hypotheses from the draft when appropriate. Removing an assignment also removes its dependent links. **Undo draft change** reverses the last button-driven draft change. Preview and export again to capture the revised content.

Earlier scenario plans still work. Exported previews include the complete plan and its content fingerprint. Drafts are held in the open workbench and can be exported as JSON. Closing the workbench discards the draft. This increment adds no persistent scenario editions, graph promotion, monitoring or provider queries.

The patch targets v0.37.2 at `08ab1d8632e2722b1869889e50d4afa8cda8ff28`. Follow the handoff's PostgreSQL backup and archive verification before applying. Rebuild the maintained frontend, run the scenario tests, full suite and `tests/browser_scenario_fusion_smoke.py`. Deploy with all existing Compose overlays and the SpiderFoot profile. No database migration or new Compose overlay is required.
