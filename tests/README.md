# Tests

```bash
python -m pytest -q        # from the repo root — 256 tests, ~1.5–2.5 min
```

The default suite is **offline and self-contained**: it forces `DATABASE_MODE=sqlite_demo`, writes to a temporary directory per test, and never reads your real database URLs.

## Automated suite (pytest)

| File | What it covers |
|---|---|
| `conftest.py` | Fixtures: isolated store, signed-in test client per role, fixed "today" for the rule engine, and a session-wide 1 % dataset (generated + `build_sqlite.py`). Removes `PROJECT_DATABASE_URL` so tests never reach a real database |
| `test_api.py` | Authentication, sessions, throttling, CSRF/origin/size/content-type guards, role boundaries, screening creation/persistence/snapshots/duplicates, workflow transitions, PI evidence review and approval rules, user management and session revocation, audit append-only + hash chain, AI endpoints (rules, refusals, malformed/timeout model output), password change, atomicity and rollback, Postgres SQL translation, TLS enforcement, admin dashboard aggregates |
| `test_eligibility.py` | Rule engine: age boundaries, stale/contradictory/future evidence → `UNKNOWN`, exclusion semantics, ECOG range, `lte`, per-field plausibility bounds, unconfigured protocols, traceability |
| `test_evidence.py` | Evidence adapter: age from DOB, organ-function composite (all four labs, fresh), latest-wins and future-dated records, gene results incl. indeterminate, CNS note conflicts and negation, end-to-end with the engine |
| `test_clinical_api.py` | Dataset layer and `/api/clinical/*` on a generated 1 % dataset (offline SQLite): roles and audit, keyset paging over every patient, filters vs direct computation, complete event/note history, **live evaluation = every precomputed screening**, curated outcomes, candidate-population recall on every test trial, workflow on dataset patients (CRC → PI approval, snapshots, audit chain), bad input → 4xx never 500 |
| `test_ai_stream.py` | Streaming Copilot (`/api/ai/ask/stream`) with a fake streaming Ollama: stage order, tokens = final answer, label, audit hash, cut-off marker, refusal without a model call, context-overflow 422 and outage/timeout 503 as error events, plain HTTP errors before streaming, the `rules` summary (7/7 for 90001), and the review prompt's transitions going through the normal workflow rules |
| `test_copilot_dataset.py` | Copilot on dataset patients: analyze results, no workflow side effects, context drawn from the database and ≤ 12,000 characters (also for the busiest patient), refusals/roles/503 unchanged, audited answer hash |
| `test_dataset.py` | Dataset generator at 1 % scale: exact counts, integrity/chronology (via `profile_data.py`), the 11 curated patients' expected AML-204 outcomes, byte-identical output for the same seed, different output for a different seed, sparse `NULL`-ready columns |
| `test_package.py` | Static package checks: unique HTML ids and no inline handlers, no seed data, required files and config present |
| `test_contract.py` | Every API route is documented in `docs/API.md` and vice versa; the admin permissions page matches the server's transition rules |
| `test_store_pool.py` | PostgreSQL connection pool: reuse, size limit, broken connections are discarded, `SUPABASE_POOL_SIZE=0` disables it |
| `test_demo_accounts.py` | Demo-account script: creates the three accounts, never prints passwords, `--rotate` revokes sessions |
| `test_legacy_cleanup.py` | One-time removal of the old seeded demo patients/trials: backup first, dataset snapshots untouched |
| `test_pipeline_schema.py` | `--schema` handling of the pipeline scripts (load, validate, benchmark into a named schema; unsafe names refused) |
| `test_benchmarks_scale.py` | The 10K/100K/1M benchmark report: JSON and `BENCHMARKS-SCALE.md` agree; the admin endpoint is admin-only |
| `test_accuracy.py` | Accuracy evaluation: the generator's `--truth` output, cause labelling of disagreements, `ACCURACY.md` matches its JSON |
| `test_guides.py` | User guides: each role's guide exists, has screenshots that exist, a sample sign-in and no stale workflow text |
| `test_project_page.py` | Project page: every course-rubric section, generated blocks current, numbers equal their JSON sources, the published HTML opens in Chromium with the sign-ins |
| `test_launch.py` | Launcher fails closed without Supabase; port conflict message |
| `test_backup.py` | SQLite backup is created, integrity-checked, restorable, audit chain intact |

## Opt-in checks (not run by pytest)

| Script | Purpose | Needs |
|---|---|---|
| `run_browser.py` + `browser_workflows.py` | Real Chromium workflows for each role and the Copilot against a fresh synthetic workspace | `pip install -r requirements-dev.txt`, `playwright install chromium --only-shell`; Linux/macOS (`bash start.sh`) |
| `browser_copilot_slow.py` | Real-Chromium check of the Copilot panel against a fake **streaming** Ollama (about 3.5 min): the spinner and the server's stages appear in order while waiting, partial text shows before the answer is complete, and the final text equals label + answer; an answer cut at the length limit shows the marker; an answer taking 160 s (longer than the 150 s general request limit, shorter than `OLLAMA_TIMEOUT_SECONDS` 300) is still displayed; the status line states the limit. Writes `docs/evidence/browser-copilot-slow.json` | Playwright + Chromium, as above |
| `scripts/e2e_live.py` | Live browser run of every role's workflow on Supabase; refreshes the guide screenshots | `.env` with Supabase, demo accounts |
| `scripts/smoke_container.py` | API smoke test of the container or the hosted site for every role | A running site, `data/demo-sign-ins.txt` |
| `browser_dataset.py` | Real-Chromium check of the dataset UI (directory, chart, history, evaluation, candidates, start-screening, Copilot preselection, PI approval, and the rule-based review prompt: No writes nothing, Yes sends for investigator review with audited rationale, no prompt on UNKNOWN, investigator opens the dossier; switching patient mid-answer shows no prompt; a stale prompt reports the true status), 16 scenarios; it runs a fake streaming Ollama for these on its own server and a 1 % dataset; writes `docs/evidence/browser-dataset.json` + screenshots | `pip install playwright` + `python -m playwright install chromium` |
| `live_ollama.py` | Challenge set against a real Ollama binary and model | An installed official Ollama |
| `clean_install.py` | Fresh-venv install, launch, restart and persistence | Linux/macOS, network |

The recorded results of these runs are in [`docs/evidence/`](../docs/evidence/README.md).

## Not covered

- Live Supabase read/write, RLS and recovery (mocked/translated only — see [docs/SUPABASE-SETUP.md](../docs/SUPABASE-SETUP.md#5-verification-checklist)).
- The database-facing pipeline scripts (`load_postgres.py`, `validate_data.py`, `benchmark.py`) need a populated PostgreSQL database and are run manually; their recorded results are `docs/reports/benchmarks-v2.json` and the validation summary in [docs/PROJECT-PAGE.md](../docs/PROJECT-PAGE.md). The `/api/clinical/*` endpoints themselves are covered offline (SQLite) by `test_clinical_api.py`, and against Supabase by the read-only `scripts/smoke_dataset.py`.
- Live Ollama answers aren't part of pytest (the model is mocked there). They're checked by the opt-in `scripts/smoke_copilot.py` against a running Ollama; the latest result is `docs/evidence/copilot-live.json`.
- Native Windows launcher execution beyond the unit-level checks above.
