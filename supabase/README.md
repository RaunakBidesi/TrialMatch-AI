# `supabase/` — web application schema

`schema.sql` creates the private PostgreSQL schema **`trialmatch_app`** used by the web application.

**Apply it:** Supabase dashboard → SQL Editor → paste `schema.sql` → Run. It is idempotent.

What it sets up:

- 8 tables: `users`, `sessions`, `patients`, `trials`, `screenings`, `decisions`, `audit`, `attempts`
- CHECK constraints (roles; `active` 0/1), foreign keys, `UNIQUE(patient, trial)` on screenings
- An `audit_no_mutation` trigger that makes the audit table append-only
- Row-level security enabled on every table, and all privileges revoked from `PUBLIC`, `anon` and `authenticated`

**Do not** add `trialmatch_app` to Supabase's *Exposed schemas*. The backend connects with a PostgreSQL URL (`SUPABASE_DB_URL`) — no Supabase Auth, REST API or browser keys are used.

The first app start seeds the users, patients and trials; nothing in this file inserts data.

The separate million-row academic schema (`trialmatch_project`) is in [`../data_pipeline/sql/`](../data_pipeline/sql). Full connection steps: [docs/SUPABASE-SETUP.md](../docs/SUPABASE-SETUP.md). Table reference: [docs/DATABASE.md](../docs/DATABASE.md).
