# Architecture

## Overview

TrialMatch AI is a single-page application: a static HTML/JS front end talks to a FastAPI backend over JSON. The backend owns authentication, authorization, the screening workflow, the rule engine, audit logging and persistence. The browser never talks to a database.

```
┌──────────────────────────┐        JSON / HTTPS-capable         ┌─────────────────────────────────────────┐
│ Browser                  │ ◀─────────────────────────────────▶ │ FastAPI  (app/main.py)                  │
│  app/index.html          │   cookie session + CSRF header      │  • auth, sessions, throttling           │
│  app/app.js              │                                     │  • role checks (crc / pi / admin)       │
└──────────────────────────┘                                     │  • screening workflow + audit log       │
                                                                 │  • security headers, size/origin guards │
                                                                 └──┬───────────────┬──────────────┬───────┘
                                                                    │               │              │
                                             app/eligibility.py     │               │              │ app/clinical_data.py
                                             (rule engine)          ▼               ▼              ▼ (read-only)
                                                          app/store.py      Ollama (local)   PostgreSQL schema
                                                          persistence       /api/chat        trialmatch_project
                                                           │         │      loopback only     (1.83 M synthetic rows)
                                              SQLite demo ◀┘         └▶ Supabase PostgreSQL
                                              (data/demo)               schema trialmatch_app
```

There are **two independent data stores** on purpose:

| Store | Config variable | Schema | Purpose |
|---|---|---|---|
| Application store | `SUPABASE_DB_URL` (or SQLite in demo mode) | `trialmatch_app` | Users, sessions, workflow screenings and decisions, the audit log, and **snapshots** of the patients/trials that screenings refer to |
| Academic dataset | `PROJECT_DATABASE_URL` | `trialmatch_project` | The 12-table, ~1.83 M-row synthetic EHR dataset (50,011 patients with full histories) used for the data-management coursework (indexing, `EXPLAIN ANALYZE`, benchmarks) **and as the application's patient and trial source** (read-only). `PROJECT_DATABASE_URL` may also be `sqlite:///…`, an offline copy built by `data_pipeline/build_sqlite.py` |

They can point at the same Supabase project or at different ones; the schemas never overlap.

## Components

### Backend — `app/`

| File | Responsibility |
|---|---|
| `main.py` | FastAPI app: request guards middleware, auth, workflow endpoints, admin dashboard, AI endpoints, clinical dataset endpoints. Serves `index.html` and `app.js`. |
| `store.py` | Persistence layer. One `db()` context manager yields either a SQLite or a PostgreSQL connection; PostgreSQL SQL is translated from the SQLite dialect (`?`→`%s`, `json_extract`→`->>`, `rowid`→`id`). Also: password hashing (scrypt), the hash-chained `audit()` writer, first-run initialization (no seed data: every patient and trial comes from the dataset), and a small PostgreSQL connection pool (`SUPABASE_POOL_SIZE`, default 4) so requests reuse connections. |
| `eligibility.py` | The rule engine `evaluate(patient, trial, today)` → one result per criterion (`rules-2.1`). Conservative by design; see below. |
| `evidence.py` | The evidence adapter `build_evidence(dob, as_of, events, genomics, notes)` → the `{field: evidence}` the engine evaluates. Pure (no database access); shared by the data generator and `clinical_data.py`, so a precomputed screening and a live evaluation always agree. Encodes how raw rows become `age`, `diagnosis`, `ecog`, `organ_function`, gene status, CNS/transplant history, and how a conflicting note makes evidence *contradictory* |
| `clinical_data.py` | The dataset access layer: a read-only connection pool (or SQLite), patient directory (keyset paging), chart, full event/note history, trials, batched evidence, live evaluation, candidate search with an SQL pre-filter, precomputed queues, workflow snapshots and the Copilot context. See *Dataset access layer* below. |
| `index.html`, `app.js` | The UI: login screen, role-specific workspaces, Copilot panel. No inline scripts or event attributes (enforced by a test and by CSP). |

### Rule engine — `app/eligibility.py`

For each criterion on the trial, the engine looks up `patient.evidence[criterion.field]` and returns `UNKNOWN` unless **all** of these hold:

1. the evidence has a source and an `observed_at` date,
2. it is not flagged contradictory, not future-dated, and not older than the criterion's `max_age_days`,
3. the value's type and range are valid for the operator (`eq`, `gte`, `range`).

Only then is it `PASS` or `FAIL`. Operators are `eq`, `gte`, `lte`, `range`; plausibility bounds are per field (e.g. ECOG 0–4, platelets 1–3000) and anything outside is a data error, not a result. A trial with no configured protocol criteria yields a single `UNKNOWN` ("Approved protocol eligibility criteria unavailable"). Only **AML-204** has configured (illustrative) criteria. The engine never interprets free text.

Each screening stores a **snapshot** of the patient and the evaluated criteria, plus the engine version (`rules-2.1`) and protocol version, so a decision can always be traced to the exact evidence used.

### Workflow & concurrency

- Every screening carries a `version`. State changes must send the version they saw; a mismatch returns `409` ("Record changed; refresh").
- Writes take a database transaction; on PostgreSQL they also take an advisory lock (`pg_advisory_xact_lock`) so concurrent writers are serialized.
- `UNIQUE(patient, trial)` makes duplicate screenings impossible even under concurrent requests.

### AI Copilot

- `POST /api/ai/analyze` — **no AI**. Runs the rule engine and returns criterion-level reasoning.
- `POST /api/ai/ask` — sends the selected patient/trial context to a **local** Ollama model (`temperature 0`, fixed seed). A refusal filter blocks prompts about enrolling, prescribing, dosing, contacting patients or overriding instructions. The answer is prefixed `UNVERIFIED AI-GENERATED TEXT`, its SHA-256 is audited, and it never mutates any record.
- Only a loopback `http://` Ollama host is accepted. Failures return HTTP 503 with an explicit message — there is no fake fallback answer.
- `POST /api/ai/ask/stream` — the same pipeline as `/api/ai/ask`, as NDJSON: `stage` events at each real step (`rules`, `chart`, `model_reading`, `model_writing`), `token` events while the model writes (Ollama `stream: true`), then a `done` event identical to the `/api/ai/ask` result, or an `error` event with `status` and `detail`. Errors before streaming starts (role, validation, rate limit, unknown patient) are ordinary HTTP errors.
- **Review prompt (UI).** When every criterion passes, the Copilot offers the next step: a coordinator can mark the case *ready for outreach*, an investigator can open a pending dossier. The offer is based on the rule engine's results (`rules` on Ask, the criteria on Analyze), never the model text. The action calls the existing `/api/screenings` and `/transition` endpoints, so role checks, version checks and audit entries are unchanged.
- **No silent truncation.** Requests use `truncate: false` with `num_ctx` = `OLLAMA_NUM_CTX` (default 8192): a prompt longer than the window gets HTTP 422 (shorten the question) instead of being cut. An answer that hits the 300-token limit is returned with `answer_truncated: true` and a visible marker.

### Dataset access layer — `app/clinical_data.py`

- **One definition of evidence.** For a patient it fetches events, genomic results and notes (one query per table, batched for many patients) and calls `evidence.build_evidence(...)` **as of `DATASET_AS_OF`** (default 2026-12-01), then `eligibility.evaluate(...)`. That's exactly what the generator did, so live results equal the precomputed `screening_result` rows. The smoke test checks this on 200 random pairs, and the tests check every pair of the 1 % dataset.
- **Candidate search** = SQL pre-filter + engine. The pre-filter drops only patients the engine would certainly FAIL: a coded diagnosis of another group with recent activity, or an age outside the range. Patients with missing or stale diagnosis evidence stay in as *review required*. The population count is cached per trial; each request evaluates the next 1–250 patients (keyset on `patient_id`). Tests check the pre-filter's recall on every test trial.
- **Workflow link.** `trialmatch_app` stays the workflow store. Starting a screening on dataset patient `TM-…` writes a patient snapshot (evidence frozen at that moment) and the dataset trial definition, so the existing workflow, foreign keys and audit work unchanged. No DDL is needed.
- **Copilot context** is built per request from the database and trimmed to ≤ 12,000 JSON characters.

### Launchers — `scripts/`, `start.*`

The root `start.bat` / `start.sh` / `*.command` files delegate to `scripts/start_windows.bat` or `scripts/start_mac_linux.sh`, which create `.venv`, install pinned requirements, copy `.env.example` to `.env` if needed, and run `scripts/launch.py`. The launcher checks the port, initializes the database (failing closed if Supabase is selected but unreachable), optionally starts/pulls Ollama, then runs `uvicorn` bound to `127.0.0.1`.

### Data pipeline — `data_pipeline/`

Command-line tools: `generate_data.py` → patient-first synthetic CSVs (with screenings computed by the same `eligibility.py`/`evidence.py` the app uses), `profile_data.py` → audit + [DATA-PROFILE.md](DATA-PROFILE.md), `load_postgres.py` → `COPY` into Postgres, `build_sqlite.py` → offline SQLite copy, `validate_data.py` → counts, all foreign keys, consistency/chronology, curated outcomes and size, `benchmark.py` → the app's queries with `EXPLAIN (ANALYZE, BUFFERS)` and a non-destructive with/without-index comparison ([BENCHMARKS.md](BENCHMARKS.md)), and optional `import_clinicaltrials.py` → real public AML study text as reference only. Details in [data_pipeline/README.md](../data_pipeline/README.md); design in [DATA-SPEC.md](DATA-SPEC.md).

## Request lifecycle

1. **Middleware** (`guards`): for mutating requests, checks `Origin`/`Sec-Fetch-Site`, enforces a 32 KB body limit (including chunked bodies) and requires `application/json`. Adds CSP and other security headers to every response and converts unexpected exceptions into a generic 500.
2. **Dependency** (`identity`): hashes the session cookie, looks up the session, rejects inactive users/expired sessions, and requires a matching `X-CSRF-Token` on non-GET requests.
3. **Role dependency** (`roles(...)`): `clinical` = CRC or PI; `admin` = administrator; denials are audited.
4. **Handler**: runs in a single store transaction, mutates state, and writes an audit entry in the same transaction.

## Design decisions

| Decision | Reason |
|---|---|
| One Docker container (`Dockerfile`, `render.yaml`), no state on the web host | Both stores are on Supabase, so the host can sleep, restart or redeploy without losing data; the hosted build runs with `AI_PROVIDER=disabled` and trusts one proxy hop (`TRUSTED_PROXY_HOPS=1`) for the client IP. See [DEPLOY.md](DEPLOY.md) |
| Backend owns the database connection; no Supabase Auth, no browser REST access | One enforcement point for RBAC; no database credentials or API keys in the browser |
| Rules, not an LLM, decide eligibility | Exact checks must be reproducible and explainable |
| `UNKNOWN` as a first-class result | Absent data must never be mistaken for a negative finding |
| Snapshot-on-screen | Later patient-record changes cannot silently rewrite a past decision |
| Hash-chained, append-only audit log | Tampering with retained entries is detectable |
| SQLite demo mode behind the same code path | Lets the full workflow be tested and demoed without credentials, without pretending to validate Supabase |
| JSON `payload` columns for patients/trials/screenings | Keeps the evaluation app schema small; the normalized, indexed relational design lives in `trialmatch_project` |
| Dataset is read-only; the workflow stores snapshots | 50 k patients aren't copied into the app schema. Only patients and trials that enter the workflow get snapshot rows, so past decisions stay traceable even if the dataset is regenerated |
| Evaluate as of the dataset date | Keeps live evaluation, precomputed screenings and curated expectations identical and reproducible; changed by one setting (`DATASET_AS_OF`) |
