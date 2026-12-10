# `app/` — application

FastAPI backend and single-page UI. Start it with the launchers in the repo root; do not run `uvicorn` directly unless you have set the environment yourself.

| File | Role |
|---|---|
| `main.py` | App object, security middleware, auth, screening workflow, admin dashboard, AI endpoints, clinical dataset endpoints. Loads `../.env` |
| `store.py` | Persistence for SQLite (demo) and PostgreSQL (Supabase): connection management, SQL dialect translation, scrypt password hashing, hash-chained audit writer, first-run initialization/seeding |
| `eligibility.py` | `evaluate(patient, trial, today)` — conservative `PASS`/`FAIL`/`UNKNOWN` rule engine (`VERSION = "rules-2.1"`: operators `eq/gte/lte/range`, per-field plausibility bounds) |
| `evidence.py` | `build_evidence(...)` — turns a patient's raw events/genomics/notes into the engine's evidence (latest-wins, freshness, derived `organ_function`, CNS note conflicts). Pure; shared with `data_pipeline/generate_data.py` |
| `clinical_data.py` | Read-only dataset access layer for `trialmatch_project` (PostgreSQL pool or SQLite): directory, chart, history, trials, live evaluation as of `DATASET_AS_OF`, candidate search, workflow snapshots, Copilot context |
| `index.html` | UI markup, styles and the three role workspaces |
| `app.js` | UI logic (served at `/assets/app.js`); talks only to `/api/*` |
| (no seed file) | Patients and trials come only from the dataset `trialmatch_project` (plan1.1 S1). Without `PROJECT_DATABASE_URL` the clinical pages show a "not configured" notice; demo mode builds an offline 1 % copy automatically |

How the pieces interact: [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md). Endpoints: [docs/API.md](../docs/API.md). Schemas: [docs/DATABASE.md](../docs/DATABASE.md).

Rules for changes are in [docs/DEVELOPMENT.md](../docs/DEVELOPMENT.md): audit every state change, keep the rule engine conservative, no inline scripts.
