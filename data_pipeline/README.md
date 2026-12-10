# `data_pipeline/` — synthetic EHR dataset

Generates, loads, validates and benchmarks the 12-table, ~1.83 million-row synthetic dataset in the PostgreSQL schema **`trialmatch_project`**. It is independent of the web app's own schema (`trialmatch_app`).

> **Everything is synthetic** — patients, names, notes and trials. Trials are labelled `NCT-SYN-…`; none is a real study. Not clinically validated; do not use real patient data.

Design rationale and parameters: [docs/DATA-SPEC.md](../docs/DATA-SPEC.md). What was actually produced: [docs/DATA-PROFILE.md](../docs/DATA-PROFILE.md). Table reference: [docs/DATABASE.md](../docs/DATABASE.md).

## What you get (default scale, seed `20261111`)

| Table | Rows | | Table | Rows |
|---|---:|---|---|---:|
| facility | 40 | | genomic_result | 200,425 |
| provider | 500 | | trial | 100 |
| patient | 50,011 (50,000 + 11 curated) | | eligibility_criterion | 843 |
| encounter | 250,000 | | screening_result | 24,235 |
| **clinical_event** | **1,000,000** | | screening_evidence | 204,176 |
| clinical_note | 100,000 | | app_user | 200 |

`output/manifest.json` records the authoritative counts, seed, scale, the dataset **as-of date** (`2026-12-01`) and the rule-engine version.

## How it works

The generator is **patient-first**: for each patient it creates a latent profile and derives everything from it, so records form a coherent story.

```
profile ─ diagnosis, age, sex, name, facility, disease phase, genomic truth (FLT3, NPM1, …),
          ECOG trajectory, lab baselines, CNS disease / prior transplant, activity level
   ├─▶ encounters  (skewed counts, weekday/hour patterns, time-ordered ids)
   ├─▶ events      (labs, vitals, ECOG, medications, diagnoses, procedures — exactly 1,000,000)
   ├─▶ genomic panels (consistent per patient)
   ├─▶ notes       (text built from the patient's own facts; some conflict with structured data)
   ├─▶ data-quality layer (missing / stale / contradictory / implausible values)
   └─▶ screenings  (run through the real rule engine, app/eligibility.py, on the emitted records)
```

Key properties (all verified by `profile_data.py` and `tests/test_dataset.py`):

- **Deterministic:** same seed → byte-identical CSVs. Each patient is generated from `Random("<seed>:<patient_id>")`.
- **Skewed:** the top 1 % of patients hold ~14 % of events; ~35 % of patients have ≤ 5 events; one facility sees ~27 % of encounters.
- **Realistic timing:** 90 % of encounters on weekdays, outpatient/lab visits cluster at clinic and morning-draw hours, emergency visits run 24 h.
- **Chronologically consistent:** no event before registration, after the last encounter or after death; ids are assigned in time order, like an ingesting system.
- **Computed screenings:** `screening_result`/`screening_evidence` come from the engine, not from random draws, and point at the real source rows.
- **Curated ground truth:** 11 patients (ids 90001–90011) with hand-fixed facts and known expected AML-204 outcomes (`output/expected_outcomes.json`).

## Files

| Path | Purpose |
|---|---|
| `generate_data.py` | Main generator (CLI) |
| `datagen/reference.py` | Distribution parameters, vocabularies, column layouts, name pools |
| `datagen/trials.py` | Synthetic trials and structured eligibility criteria |
| `datagen/curated.py` | The 11 ground-truth patients and their expected outcomes |
| `datagen/notes.py` | Patient-specific note text |
| `datagen/alloc.py` | Exact-total allocation of skewed counts |
| `profile_data.py` | Audits the CSVs, writes `docs/DATA-PROFILE.md`; non-zero exit on a hard-check failure |
| `load_postgres.py` | Bulk `COPY` into Supabase/PostgreSQL |
| `build_sqlite.py` | Offline SQLite copy of the dataset (same tables and indexes) for tests and offline demos |
| `validate_data.py` | Post-load checks: counts vs manifest, all foreign keys, consistency/chronology, diagnosis-group invariant, curated outcomes, database size (`--json`) |
| `benchmark.py` | Timings + `EXPLAIN (ANALYZE, BUFFERS)` of the app's queries; `--compare-indexes` re-runs them without index access (non-destructive) |
| `schemas.py` | The schema names the pipeline may target (`trialmatch_project`, `trialmatch_scale_*`) and the safe SQL for them |
| `evaluate_accuracy.py` | Accuracy of the screening against the generator's known truth (`--truth`) → `docs/reports/accuracy.json`, [docs/ACCURACY.md](../docs/ACCURACY.md) |
| `import_clinicaltrials.py` | Optional: fetch real public AML studies as *reference text only* |
| `sql/schema.sql`, `sql/indexes.sql` | DDL and post-load indexes |
| `output/` | Generated CSVs (git-ignored) + `manifest.json` + `expected_outcomes.json` |

The rule engine and evidence adapter live in the application (`app/eligibility.py`, `app/evidence.py`) and are shared with the generator, so a screening computed at generation time is exactly what the app would compute.

## Requirements

Python 3.10+. Generation and profiling need **no packages** beyond the standard library. Loading/validation/benchmarking need `psycopg[binary]` and `python-dotenv` (installed by `requirements.txt`).

## 1. Generate

```bash
python data_pipeline/generate_data.py                 # full dataset, ~1 minute, ~160 MB
python data_pipeline/generate_data.py --scale 0.01 --out data_pipeline/output-smoke   # 1 % smoke test
python data_pipeline/generate_data.py --force         # overwrite existing CSVs
```

Options: `--out DIR`, `--seed N`, `--scale F` (scales every row target; curated patients and a minimum of 4 trials are always included), `--force`, `--truth FILE` (also writes each patient's latent true state as JSON Lines, for the accuracy evaluation; the CSVs stay byte-identical). Without `--force` it refuses to overwrite.

## 2. Profile and verify

```bash
python data_pipeline/profile_data.py                  # reads output/, rewrites docs/DATA-PROFILE.md
```

Hard checks (counts vs manifest, foreign keys, chronology, curated outcomes) fail the run; distribution figures are printed beside their targets. Run the automated tests with `python -m pytest tests/test_dataset.py`.

## 3. Load into PostgreSQL / Supabase

Configure `PROJECT_DATABASE_URL` and `PROJECT_DATABASE_SSLMODE` in the repo-root `.env` (see [docs/SUPABASE-SETUP.md](../docs/SUPABASE-SETUP.md)).

```bash
# First load of this dataset version onto a database that still holds the v1 table layout:
python data_pipeline/load_postgres.py --reset-schema trialmatch_project    # DESTRUCTIVE: drops the schema first

# Any later reload of the same layout:
python data_pipeline/load_postgres.py --truncate
```

The loader creates the schema if needed (`sql/schema.sql`), loads parents before children with `COPY`, stores empty CSV fields as `NULL`, builds the indexes (`sql/indexes.sql`) and commits **once** at the end, so a failure leaves the database unchanged. `--reset-schema` requires the exact schema name as its argument and removes only the academic schema — never `trialmatch_app`.

## 4. Validate and benchmark

```bash
python data_pipeline/validate_data.py                 # 49 checks; exit 0 only if all pass
python data_pipeline/benchmark.py --repeats 5 --compare-indexes --json docs/reports/benchmarks-v2.json
```

`--compare-indexes` runs each query a second time inside a transaction with `SET LOCAL enable_indexscan/enable_bitmapscan/enable_indexonlyscan = off`, so nothing is dropped. Results and interpretation: [docs/BENCHMARKS.md](../docs/BENCHMARKS.md).

## 4b. Behavior at scale (10K / 100K / 1M events)

`load_postgres.py`, `validate_data.py` and `benchmark.py` take `--schema`, so smaller copies can live next to the full dataset:

```bash
python data_pipeline/generate_data.py --scale 0.01 --out data_pipeline/output-scale-1pct
python data_pipeline/load_postgres.py --input data_pipeline/output-scale-1pct --schema trialmatch_scale_1pct
python data_pipeline/validate_data.py --schema trialmatch_scale_1pct --manifest data_pipeline/output-scale-1pct/manifest.json
python data_pipeline/benchmark.py --schema trialmatch_scale_1pct --compare-indexes --json docs/reports/benchmarks-scale-1pct.json
python scripts/report_scale.py combine --run 1pct:<json>:<manifest> --run 10pct:<json>:<manifest> --run full:<json>:<manifest>
python scripts/report_scale.py render    # → docs/reports/benchmarks-scale.json → docs/BENCHMARKS-SCALE.md
```

Same with `--scale 0.1` / `trialmatch_scale_10pct`. Results: [docs/BENCHMARKS-SCALE.md](../docs/BENCHMARKS-SCALE.md) (also on the admin page *Performance at scale*).

## 4c. Accuracy evaluation

```bash
python data_pipeline/evaluate_accuracy.py --scale 1.0 --reference data_pipeline/output   # 3.0M patient × recruiting-trial pairs; several minutes
python data_pipeline/evaluate_accuracy.py --render                                       # re-render docs/ACCURACY.md from the JSON
```

Regenerates the dataset with `--truth`, checks the CSVs equal the loaded ones, evaluates every patient against every recruiting trial and compares with the truth. Every disagreement gets a named cause; the run exits 1 if any is unexplained. Results: [docs/ACCURACY.md](../docs/ACCURACY.md).

## 5. Offline copy (no PostgreSQL)

```bash
python data_pipeline/build_sqlite.py --input data_pipeline/output --out data/project.sqlite3
# then in .env:  PROJECT_DATABASE_URL=sqlite:///C:/full/path/to/data/project.sqlite3
```

The app reads it exactly like Supabase (read-only). The automated tests build one from a 1 % dataset.

## Reference-only: real ClinicalTrials.gov studies

`import_clinicaltrials.py --max-studies 100` writes `trial.csv`/`eligibility_criterion.csv` to `output-reference/`. Real protocols publish criteria as free text, which the rule engine cannot evaluate, and screenings reference the synthetic trial ids — so this output is never loaded and never overwrites `output/`. Review the text before any use.

## Scope and safety

- All patient-level data and names are fictional; any resemblance to a real person is coincidental. `app_user.password_hash` is a non-login placeholder.
- This is a coursework data-engineering implementation, not a clinical system, and establishes no HIPAA/GxP/21 CFR Part 11 compliance.
- The web app reads this dataset read-only through `app/clinical_data.py`; see [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md).
