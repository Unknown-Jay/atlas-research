# Atlas v0.38.1 · Saved scenario drafts

Open **Scenarios → Conflict scenario workbench**. **Save draft** creates a draft the first time and updates the opened draft on later saves. **Save as new draft** copies the current plan. **Open draft** lists the 100 most recently updated drafts in the investigation. Editors can save and viewers can open and preview.

Drafts preserve alternatives, drivers, evidence assignments and cross-domain hypotheses. A concurrent save returns a conflict. Reopen the updated draft or save a separate copy. If the graph revision changed, reopen the workbench to load its current evidence. Inspect the cited assertions, then choose **Use current evidence revision**. Saving validates the graph revision and all saved evidence references. Remove unavailable references before saving.

Drafts are working plans. Preview exports remain separate from draft saves. Draft changes leave the graph revision and evidence intact.

## Upgrade

Target v0.38.0 at `91c4789f625f380981618eacd911c1515800eb8d`. Migration `0028` adds the project-scoped draft table and index. Verify a PostgreSQL backup before deployment. The web container applies Alembic migrations at startup. Retain the backup and the previous deployment configuration for recovery. Alembic downgrade removes saved draft data, so use a verified restore when a rollback must preserve the pre-upgrade database.
