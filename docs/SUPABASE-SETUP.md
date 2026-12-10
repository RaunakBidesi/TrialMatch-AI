# Connecting to Supabase

Supabase PostgreSQL is the intended production backend. The code, schemas and configuration are in place; **live connectivity has not been verified yet** (see [Verification checklist](#5-verification-checklist)). This guide covers the two things to connect:

| Part | Config variable | Schema | Required? |
|---|---|---|---|
| A. Web application store | `SUPABASE_DB_URL` | `trialmatch_app` | Yes, to run without `--demo` |
| B. Million-row academic dataset | `PROJECT_DATABASE_URL` | `trialmatch_project` | Yes, for the data-management deliverables (indexes, `EXPLAIN ANALYZE`) |

They may use the same Supabase project or two different ones. The app **does not use Supabase Auth, the REST API, or any anon/service API key** — only a direct PostgreSQL connection from the backend. Project URL and API keys alone are not enough; you need the database connection string.

---

## 1. Get the connection string

1. Supabase dashboard → your project → **Connect**.
2. Choose **Session pooler** (port `5432`). Avoid the transaction pooler: the app relies on session behavior (`SET search_path`, advisory locks).
3. Copy the URI: `postgresql://postgres.<project-ref>:<PASSWORD>@aws-…pooler.supabase.com:5432/postgres`.
4. **URL-encode special characters in the password** (`@` → `%40`, `#` → `%23`, `/` → `%2F`, `:` → `%3A`, `%` → `%25`). An unencoded `@` is the most common cause of "could not translate host name" errors.
5. If you forgot the password: Project Settings → Database → *Reset database password*.

## 2. Part A — the web application

### 2.1 Create the schema

Supabase dashboard → **SQL Editor** → paste the contents of [`supabase/schema.sql`](../supabase/schema.sql) → **Run**. It is idempotent (`IF NOT EXISTS`, `CREATE OR REPLACE`).

This creates the private schema `trialmatch_app` (8 tables, an append-only audit trigger, row-level security, privileges revoked from `anon`/`authenticated`). **Do not** add `trialmatch_app` to Supabase's *Exposed schemas* (Settings → API) — that would publish it over the REST API.

### 2.2 Configure `.env`

```env
DATABASE_MODE=supabase
SUPABASE_DB_URL=postgresql://postgres.<project-ref>:<ENCODED_PASSWORD>@aws-…pooler.supabase.com:5432/postgres
SUPABASE_SSLMODE=require
```

`DATABASE_MODE` defaults to `supabase`, so it may be omitted. For certificate validation use `SUPABASE_SSLMODE=verify-full` with `sslrootcert=/path/to/ca.crt` appended to the URL (CA certificate from Supabase → Database settings). TLS cannot be turned off — `disable`/`allow`/`prefer` are rejected.

### 2.3 Start the app

```bash
start.bat            # Windows
bash start.sh        # macOS / Linux
```

On first start the launcher connects, checks that `users` exists, and — because the table is empty — creates three accounts (`crc`, `pi`, `admin`) with random passwords (no patients or trials are seeded; they come from the dataset), and writes the audit genesis entry. The passwords are written **once** to `data/initial-accounts.txt` (override the folder with `TRIALMATCH_DATA_DIR`).

1. Sign in to each role with its generated password.
2. Change each password (top bar → *Change password*).
3. Delete `data/initial-accounts.txt`.

If startup prints `Database startup failed … Error type: <X>`, the type names the problem: `OperationalError` (network/credentials/TLS), `UndefinedTable` (schema not applied), `RuntimeError` (URL missing or driver not installed). The driver message is hidden on purpose so passwords never reach logs.

> The same Supabase database can be shared by several app instances, but initial credentials are only written by the instance that initializes the empty database.

## 3. Part B — the million-row dataset

```env
PROJECT_DATABASE_URL=postgresql://postgres.<project-ref>:<ENCODED_PASSWORD>@aws-…pooler.supabase.com:5432/postgres
PROJECT_DATABASE_SSLMODE=require
```

Use a dedicated database/schema and, ideally, a least-privilege role.

**Current state of this project (10 Dec 2026):** `trialmatch_project` holds **dataset v2**: 50,011 patients, 1,830,530 rows, loaded in 114 s and validated by `validate_data.py` (48/48 checks at load time; 49/49 since the diagnosis-group check was added). The same 49 checks pass on the 10K and 100K copies (`trialmatch_scale_1pct`, `trialmatch_scale_10pct`, kept for the scale demo). The whole database is 425 MB of the plan's 500 MB. The workflow store `trialmatch_app` holds the three demo accounts (`scripts/create_demo_accounts.py`) and the hosted site https://trialmatch-ai-um3m.onrender.com uses both. The older v1 data (uniform random, no names) was replaced. `trialmatch_app` (users, workflow, audit) was not touched by the reload.

To rebuild it from scratch (or on another project):

```bash
# from the repo root, inside the project virtual environment (.venv\Scripts\python.exe on Windows, .venv/bin/python elsewhere)

# 1. Generate the v2 CSVs  (already done in this repo: data_pipeline/output/, ~160 MB, deterministic)
python data_pipeline/generate_data.py --force

# 2. Check them offline (writes docs/DATA-PROFILE.md; exits non-zero if an integrity check fails)
python data_pipeline/profile_data.py

# 3. DESTRUCTIVE: drop and recreate the schema (needed once when coming from v1), then load.
#    The drop is committed first; the load itself is one transaction.
python data_pipeline/load_postgres.py --reset-schema trialmatch_project
#    (any later reload of the same layout:)  python data_pipeline/load_postgres.py --truncate

# 4. Verify: counts vs manifest, all 16 foreign keys, consistency/chronology, the 11 curated outcomes, size < 480 MB
python data_pipeline/validate_data.py            # add --json for a machine-readable report

# 5. Timings + EXPLAIN (ANALYZE, BUFFERS) for the report
python data_pipeline/benchmark.py --repeats 5
```

Notes:

- `--reset-schema` removes only `trialmatch_project` (it requires that exact name as its argument) and never touches `trialmatch_app`. The drop is committed before loading, so old and new data never coexist (that keeps peak disk use inside the 500 MB plan). The load itself is one transaction: a failure part-way leaves empty tables. Re-run the load from the local CSVs.
- **Size:** `trialmatch_project` measures **375 MB** with its indexes (`docs/reports/table-sizes.json`); with the 10K and 100K benchmark copies (`trialmatch_scale_1pct`, `trialmatch_scale_10pct`, 38 MB together) the whole database is **425 MB** of the free plan's 500 MB. Don't add large indexes casually. A 1 % trial load is cheap, but **on a database that already holds the full dataset it replaces it**; use a separate project, and reload the full CSVs afterwards: `generate_data.py --scale 0.01 --out data_pipeline/output-smoke`, `load_postgres.py --input data_pipeline/output-smoke --reset-schema trialmatch_project`, `validate_data.py --manifest data_pipeline/output-smoke/manifest.json`.
- **Time:** about 2 minutes for the full `COPY` and index build over the session pooler; validation takes about 50 s.
- Later reloads of the same layout use `--truncate` instead (only on a dedicated coursework database; it empties the 12 tables).
- The optional `import_clinicaltrials.py` produces *reference text* in `output-reference/` and is not loaded (see [data_pipeline/README.md](../data_pipeline/README.md)).

## 4. Optional — reconcile the two parts

Once `PROJECT_DATABASE_URL` is set, the web UI reads patients and trials from `trialmatch_project`: the directory, charts, candidate search and Copilot. Workflow records stay in `trialmatch_app`. All dataset endpoints need a sign-in and are audited (see [API.md](API.md)). Check the connection end to end, read-only, with `python scripts/smoke_dataset.py`.

## 5. Verification checklist

Nothing below has been executed against a live Supabase project yet. Treat this as the acceptance test for the connection.

- [ ] `start.bat` prints the URL (no `Database startup failed`).
- [ ] `data/initial-accounts.txt` exists; all three roles can sign in.
- [ ] Admin → Overview: service health shows the database connected (mode `supabase`) and the audit chain valid.
- [ ] CRC: start a screening (e.g. Olivia Chen × AML-204) → mark reviewed → escalate.
- [ ] PI: resolve an `UNKNOWN` criterion with evidence → approve or exclude.
- [ ] Admin: audit log shows every step, chain still valid; screening list ordering is sensible (see the `rowid` note in [DATABASE.md](DATABASE.md#known-differences-to-check-when-going-live-on-supabase)).
- [ ] Stop and restart the app — records persist.
- [ ] Supabase table editor: `trialmatch_app` tables exist and are **not** listed under exposed API schemas.
- [ ] `python data_pipeline/validate_data.py` reports every table `OK` and zero orphan rows (Part B).
- [ ] `python scripts/smoke_dataset.py` reports 7/7 checks passed: directory total, curated outcomes, live = precomputed, latency (Part B).
- [ ] Signed in as a coordinator, **Patients** shows "of 50,011 patients".
- [ ] `python scripts/backup.py <new-file>` works (needs `pg_dump` installed).
- [ ] Rotate/delete the initial-credentials file.

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| `could not translate host name` / password errors | Special characters in the password not URL-encoded; copied the wrong pooler region host |
| `password authentication failed` | Wrong database password (not your Supabase account password); reset it in Project Settings → Database |
| `Tenant or user not found` | Pooler username must be `postgres.<project-ref>`, not plain `postgres` |
| Hangs then times out | Network blocks port 5432; try another network |
| `relation "users" does not exist` | `supabase/schema.sql` not applied to this project, or applied to a different one |
| `SSL` errors with `verify-full` | Missing/incorrect `sslrootcert` path |
| Never paste the URL into chat or commit `.env` | `.env` is git-ignored; keep it that way |
