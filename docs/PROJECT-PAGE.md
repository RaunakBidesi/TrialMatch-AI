# TrialMatch AI: project page

**Clinical-trial prescreening for acute myeloid leukemia (AML), with every eligibility criterion backed by a visible record.**
Rutgers Data Management, Fall 2026. All patient data is synthetic.

<!-- BEGIN:live -->
**Live site:** TBD after deploy (Render; see [DEPLOY.md](DEPLOY.md)).
<!-- END:live -->

## Sample sign-ins

<!-- BEGIN:signins -->
| User type | Email | Password | Guide |
|---|---|---|---|
| Coordinator (CRC) | `demo.crc@trialmatch.demo` | on the published project page (Canvas), not in the public repo | [GUIDE-COORDINATOR.md](guides/GUIDE-COORDINATOR.md) |
| Investigator (PI / Sub-I) | `demo.pi@trialmatch.demo` | on the published project page (Canvas), not in the public repo | [GUIDE-INVESTIGATOR.md](guides/GUIDE-INVESTIGATOR.md) |
| Administrator | `demo.admin@trialmatch.demo` | on the published project page (Canvas), not in the public repo | [GUIDE-ADMIN.md](guides/GUIDE-ADMIN.md) |

These are demo accounts created for the class (synthetic data only); the passwords are generated and used nowhere else.
<!-- END:signins -->

On the free hosting plan the site sleeps after 15 minutes without visitors: the first page load can take about a minute.

## Value proposition

**Who uses it.** The research team of a hospital's leukemia program: clinical research coordinators (CRCs) who look for patients for open trials, the principal investigator (PI) who holds medical authority over eligibility, and an administrator who manages access.

**What it does for them.** A coordinator picks a recruiting trial; TrialMatch AI evaluates each patient against every structured criterion (age, diagnosis, FLT3 status, organ function, ECOG, transplant history, CNS disease…) from the patient's own records, and shows for each criterion PASS, FAIL or UNKNOWN with the source record and its date. Clear passes can be marked ready for outreach, clear failures closed, and everything uncertain goes to the investigator with the evidence attached. Every decision is recorded with a rationale in a tamper-evident audit log.

**Why instead of what they do now.** Today prescreening means reading charts one patient at a time against a PDF protocol. Eligible patients are missed and the reasoning is rarely written down. TrialMatch AI scans a trial's whole candidate population in pages of 100 and never hides why a patient passed or failed. It also keeps UNKNOWN separate from FAIL, so missing or stale data sends a patient to review instead of silently excluding them.

![A coordinator evaluates a patient against AML-204: every criterion with its source record](images/guide/crc-02-chart-evaluation.png)

## Users and what each does

| User | Comes to | Can do that others cannot | Guide |
|---|---|---|---|
| Coordinator (CRC) | find candidates and triage them | start screenings; mark CRC reviewed, not eligible (needs a FAIL), ready for outreach (needs every criterion PASS); escalate | [GUIDE-COORDINATOR.md](guides/GUIDE-COORDINATOR.md) |
| Investigator (PI / Sub-I) | decide escalated cases | record evidence reviews; approve for contact (every criterion PASS) or medically exclude, always with a rationale | [GUIDE-INVESTIGATOR.md](guides/GUIDE-INVESTIGATOR.md) |
| Administrator | manage access and oversight | create, change and deactivate accounts; full audit log and system health; **no** access to patient records | [GUIDE-ADMIN.md](guides/GUIDE-ADMIN.md) |

The rules are enforced on the server, not only in the page. Every API route checks the session's role (`roles('crc')`, `roles('pi')`, `admin`), and every workflow transition is checked against an allowed-transition map with version checks. Patient-level reads need a clinical role and are audited. A page reached by editing the URL still calls the same protected API. The workflow statuses are `AUTOMATED_MATCH → CRC_REVIEWED → NOT_ELIGIBLE | READY_FOR_OUTREACH | PENDING_MD_REVIEW → APPROVED_FOR_CONTACT | MEDICALLY_EXCLUDED`.

## Final schema

Two stores in one Supabase PostgreSQL database (design decision below).

The **dataset** (`trialmatch_project`, 12 normalized tables) is read-only for the app:

```mermaid
erDiagram
    FACILITY ||--o{ PROVIDER : employs
    FACILITY ||--o{ ENCOUNTER : hosts
    FACILITY ||--o{ APP_USER : "has staff"
    PROVIDER ||--o{ ENCOUNTER : sees
    PROVIDER ||--o{ CLINICAL_EVENT : records
    PATIENT ||--o{ ENCOUNTER : has
    PATIENT ||--o{ CLINICAL_EVENT : has
    PATIENT ||--o{ CLINICAL_NOTE : has
    PATIENT ||--o{ GENOMIC_RESULT : has
    PATIENT ||--o{ SCREENING_RESULT : "screened in"
    ENCOUNTER ||--o{ CLINICAL_EVENT : contains
    TRIAL ||--o{ ELIGIBILITY_CRITERION : defines
    TRIAL ||--o{ SCREENING_RESULT : "screens for"
    SCREENING_RESULT ||--o{ SCREENING_EVIDENCE : "backed by"
    ELIGIBILITY_CRITERION ||--o{ SCREENING_EVIDENCE : "evaluated in"
```

The **workflow store** (`trialmatch_app`) holds users, sessions, the screenings the team works on, PI decisions and the hash-chained audit log:

```mermaid
erDiagram
    USERS ||--o{ SESSIONS : "signs in"
    PATIENTS ||--o{ SCREENINGS : "screened in"
    TRIALS ||--o{ SCREENINGS : "screens for"
    SCREENINGS ||--o{ DECISIONS : "decided by PI"
```

Full diagrams with columns: [images/er-diagram-v2.mmd](images/er-diagram-v2.mmd), [images/er-diagram-app.mmd](images/er-diagram-app.mmd). Every table, column, type and key, generated from the SQL files:

<!-- BEGIN:schema -->
**Dataset `trialmatch_project` (read-only for the app)**

| Table | Columns (type; keys) |
|---|---|
| `facility` | `facility_id` BIGINT (PK); `name` VARCHAR(150); `facility_type` VARCHAR(50); `city` VARCHAR(100); `state` VARCHAR(2); `zip_code` VARCHAR(10); `created_at` TIMESTAMP |
| `provider` | `provider_id` BIGINT (PK); `facility_id` BIGINT (FK → facility.facility_id); `name` VARCHAR(150); `specialty` VARCHAR(100); `npi` VARCHAR(20); `created_at` TIMESTAMP |
| `patient` | `patient_id` BIGINT (PK); `mrn` VARCHAR(30); `display_name` VARCHAR(80); `date_of_birth` DATE; `sex` VARCHAR(20); `race` VARCHAR(50); `ethnicity` VARCHAR(50); `zip_code` VARCHAR(10); `deceased_flag` BOOLEAN; `primary_diagnosis` VARCHAR(50); `created_at` TIMESTAMP |
| `encounter` | `encounter_id` BIGINT (PK); `patient_id` BIGINT (FK → patient.patient_id, not null); `encounter_date` TIMESTAMP; `encounter_type` VARCHAR(50); `admission_source` VARCHAR(50); `discharge_status` VARCHAR(50); `facility_id` BIGINT (FK → facility.facility_id); `provider_id` BIGINT (FK → provider.provider_id); `created_at` TIMESTAMP |
| `clinical_event` | `event_id` BIGINT (PK); `patient_id` BIGINT (FK → patient.patient_id, not null); `event_date` TIMESTAMP; `event_type` VARCHAR(50); `diagnosis_code` VARCHAR(30); `lab_code` VARCHAR(30); `lab_value` DECIMAL(12,4); `medication_code` VARCHAR(50); `procedure_code` VARCHAR(50); `provider_id` BIGINT (FK → provider.provider_id); `encounter_id` BIGINT (FK → encounter.encounter_id) |
| `clinical_note` | `note_id` BIGINT (PK); `patient_id` BIGINT (FK → patient.patient_id, not null); `note_date` TIMESTAMP; `note_type` VARCHAR(50); `note_text` TEXT; `created_at` TIMESTAMP |
| `genomic_result` | `genomic_id` BIGINT (PK); `patient_id` BIGINT (FK → patient.patient_id, not null); `test_date` TIMESTAMP; `gene` VARCHAR(50); `variant` VARCHAR(100); `result` VARCHAR(100); `test_type` VARCHAR(100); `lab_name` VARCHAR(150); `created_at` TIMESTAMP |
| `trial` | `trial_id` BIGINT (PK); `nct_id` VARCHAR(30); `protocol_code` VARCHAR(30); `title` TEXT; `phase` VARCHAR(30); `condition` VARCHAR(150); `sponsor` VARCHAR(150); `start_date` DATE; `end_date` DATE; `status` VARCHAR(50); `created_at` TIMESTAMP |
| `eligibility_criterion` | `criterion_id` BIGINT (PK); `trial_id` BIGINT (FK → trial.trial_id, not null); `criterion_type` VARCHAR(30); `criterion_text` TEXT; `structured_field` VARCHAR(100); `operator` VARCHAR(20); `value` VARCHAR(100); `unit` VARCHAR(30); `max_age_days` INTEGER; `created_at` TIMESTAMP |
| `screening_result` | `screening_id` BIGINT (PK); `patient_id` BIGINT (FK → patient.patient_id, not null); `trial_id` BIGINT (FK → trial.trial_id, not null); `match_score` DECIMAL(5,2); `screening_status` VARCHAR(30); `screened_at` TIMESTAMP; `created_at` TIMESTAMP; `engine_version` VARCHAR(30); `as_of` DATE; UNIQUE(patient_id, trial_id) |
| `screening_evidence` | `evidence_id` BIGINT (PK); `screening_id` BIGINT (FK → screening_result.screening_id, not null); `criterion_id` BIGINT (FK → eligibility_criterion.criterion_id, not null); `result` VARCHAR(20); `evidence_text` TEXT; `source_type` VARCHAR(50); `source_id` BIGINT; `created_at` TIMESTAMP |
| `app_user` | `user_id` BIGINT (PK); `facility_id` BIGINT (FK → facility.facility_id); `name` VARCHAR(150); `email` VARCHAR(150); `password_hash` VARCHAR(255); `role` VARCHAR(30); `created_at` TIMESTAMP |

**Workflow store `trialmatch_app` (read/write)**

| Table | Columns (type; keys) |
|---|---|
| `users` | `id` TEXT (PK); `email` TEXT (unique, not null); `name` TEXT (not null); `role` TEXT (not null); `active` INTEGER (not null); `hash` TEXT (not null); `last` TEXT |
| `sessions` | `token` TEXT (PK); `user_id` TEXT (FK → users.id, not null); `expires` DOUBLE (not null); `csrf` TEXT (not null) |
| `patients` | `id` TEXT (PK); `payload` TEXT (not null) |
| `trials` | `id` TEXT (PK); `payload` TEXT (not null) |
| `screenings` | `id` TEXT (PK); `patient` TEXT (FK → patients.id, not null); `trial` TEXT (FK → trials.id, not null); `payload` TEXT (not null); UNIQUE(patient,trial) |
| `decisions` | `id` BIGSERIAL (PK); `screening` TEXT (FK → screenings.id, not null); `payload` TEXT (not null) |
| `audit` | `id` BIGSERIAL (PK); `payload` TEXT (not null); `prev` TEXT (not null); `hash` TEXT (not null) |
| `attempts` | `key` TEXT (PK); `count` INTEGER (not null); `until` DOUBLE (not null) |
<!-- END:schema -->

Indexes (on `trialmatch_project`): `idx_event_patient_date` (patient_id, event_date), `idx_event_type_date`, a partial `idx_event_diagnosis`, `idx_patient_dx`, `idx_patient_mrn` (text_pattern_ops), `idx_genomic_gene_result`, `idx_screening_trial_status`, `idx_screening_patient`, `idx_evidence_screening`, `idx_criterion_trial_type`, and per-patient date indexes on encounters, notes and genomics (13 in total); see `data_pipeline/sql/indexes.sql`.

## The database, loaded at scale

The primary table, `clinical_event`, has **1,000,000 rows**, produced by the submitted script `data_pipeline/generate_data.py` (seed 20261111; re-runnable and deterministic) and loaded by `data_pipeline/load_postgres.py`. The same script at `--scale 0.01` and `--scale 0.1` produced the 10K and 100K copies used to show growth.

<!-- BEGIN:sizes -->
| Schema | Table | Rows | Table (MB) | Indexes (MB) | Total (MB) |
|---|---|---:|---:|---:|---:|
| `trialmatch_project` | `clinical_event` | 1,000,000 | 94.36 | 115.15 | 209.51 |
| `trialmatch_project` | `encounter` | 250,000 | 25.78 | 15.48 | 41.26 |
| `trialmatch_project` | `screening_evidence` | 204,176 | 32.73 | 6.34 | 39.07 |
| `trialmatch_project` | `genomic_result` | 200,425 | 23.16 | 14.59 | 37.75 |
| `trialmatch_project` | `clinical_note` | 100,000 | 26.10 | 6.20 | 32.30 |
| `trialmatch_project` | `patient` | 50,011 | 6.66 | 2.94 | 9.59 |
| `trialmatch_project` | `screening_result` | 24,235 | 2.66 | 2.43 | 5.09 |
| `trialmatch_project` | `eligibility_criterion` | 843 | 0.18 | 0.07 | 0.25 |
| `trialmatch_project` | `provider` | 500 | 0.05 | 0.03 | 0.08 |
| `trialmatch_project` | `app_user` | 200 | 0.04 | 0.02 | 0.05 |
| `trialmatch_project` | `trial` | 100 | 0.03 | 0.02 | 0.05 |
| `trialmatch_project` | `facility` | 40 | 0.01 | 0.02 | 0.02 |
| `trialmatch_project` | **total** | **1,830,530** | **211.8** | **163.3** | **375.0** |
| `trialmatch_app` | `audit` | 187 | 0.13 | 0.02 | 0.15 |
| `trialmatch_app` | `screenings` | 5 | 0.10 | 0.03 | 0.13 |
| `trialmatch_app` | `users` | 6 | 0.02 | 0.03 | 0.05 |
| `trialmatch_app` | `attempts` | 1 | 0.02 | 0.02 | 0.03 |
| `trialmatch_app` | `decisions` | 2 | 0.02 | 0.02 | 0.03 |
| `trialmatch_app` | `patients` | 5 | 0.02 | 0.02 | 0.03 |
| `trialmatch_app` | `sessions` | 2 | 0.02 | 0.02 | 0.03 |
| `trialmatch_app` | `trials` | 1 | 0.02 | 0.02 | 0.03 |
| `trialmatch_app` | **total** | **209** | **0.4** | **0.2** | **0.5** |
| `trialmatch_scale_10pct` | `clinical_event` | 100,000 | 9.84 | 8.48 | 18.32 |
| `trialmatch_scale_10pct` | `encounter` | 25,000 | 2.60 | 1.32 | 3.92 |
| `trialmatch_scale_10pct` | `genomic_result` | 20,268 | 2.38 | 1.19 | 3.57 |
| `trialmatch_scale_10pct` | `screening_evidence` | 17,175 | 2.79 | 0.56 | 3.35 |
| `trialmatch_scale_10pct` | `clinical_note` | 10,000 | 2.63 | 0.55 | 3.19 |
| `trialmatch_scale_10pct` | `patient` | 5,011 | 0.66 | 0.35 | 1.02 |
| `trialmatch_scale_10pct` | `screening_result` | 2,113 | 0.25 | 0.24 | 0.49 |
| `trialmatch_scale_10pct` | `eligibility_criterion` | 81 | 0.05 | 0.03 | 0.08 |
| `trialmatch_scale_10pct` | `app_user` | 20 | 0.02 | 0.02 | 0.03 |
| `trialmatch_scale_10pct` | `trial` | 10 | 0.02 | 0.02 | 0.03 |
| `trialmatch_scale_10pct` | `facility` | 5 | 0.01 | 0.02 | 0.02 |
| `trialmatch_scale_10pct` | `provider` | 50 | 0.01 | 0.02 | 0.02 |
| `trialmatch_scale_10pct` | **total** | **179,733** | **21.3** | **12.8** | **34.0** |
| `trialmatch_scale_1pct` | `clinical_event` | 10,000 | 0.98 | 0.91 | 1.88 |
| `trialmatch_scale_1pct` | `genomic_result` | 2,126 | 0.29 | 0.17 | 0.46 |
| `trialmatch_scale_1pct` | `encounter` | 2,500 | 0.29 | 0.16 | 0.45 |
| `trialmatch_scale_1pct` | `clinical_note` | 1,000 | 0.31 | 0.09 | 0.40 |
| `trialmatch_scale_1pct` | `screening_evidence` | 1,339 | 0.26 | 0.08 | 0.34 |
| `trialmatch_scale_1pct` | `patient` | 511 | 0.09 | 0.08 | 0.17 |
| `trialmatch_scale_1pct` | `screening_result` | 150 | 0.04 | 0.06 | 0.10 |
| `trialmatch_scale_1pct` | `eligibility_criterion` | 35 | 0.02 | 0.03 | 0.05 |
| `trialmatch_scale_1pct` | `app_user` | 10 | 0.02 | 0.02 | 0.03 |
| `trialmatch_scale_1pct` | `trial` | 4 | 0.02 | 0.02 | 0.03 |
| `trialmatch_scale_1pct` | `facility` | 5 | 0.01 | 0.02 | 0.02 |
| `trialmatch_scale_1pct` | `provider` | 20 | 0.01 | 0.02 | 0.02 |
| `trialmatch_scale_1pct` | **total** | **17,700** | **2.3** | **1.7** | **4.0** |

Whole database: **425.3 MB** of the Supabase free plan's 500 MB; TrialMatch schemas 413.5 MB, the remaining 11.8 MB is system catalogs and Supabase's own schemas. Measured 2026-12-10T14:55:55 (`python scripts/table_sizes.py`; exact `COUNT(*)`, `pg_table_size`, `pg_indexes_size`).
<!-- END:sizes -->

**Load time**

<!-- BEGIN:loads -->
| Size | Schema | Rows loaded | Load time | Rows per second |
|---|---|---:|---:|---:|
| 10K events | `trialmatch_scale_1pct` | 17,700 | 14 s | 1,264 |
| 100K events | `trialmatch_scale_10pct` | 179,733 | 25 s | 7,189 |
| 1M events | `trialmatch_project` | 1,830,530 | 114 s | 16,057 |

Wall-clock time of `python data_pipeline/load_postgres.py` (COPY of all 12 tables, then the index build, in one transaction) from a laptop to the Supabase session pooler. Rows are the totals of the 12 tables.
<!-- END:loads -->

**Realistic cardinality and skew** (from `docs/DATA-PROFILE.md`): events per patient are lognormal (mean 20, median 10, max 600). The top 1 % of patients hold 14.3 % of all events, and 34.7 % of patients have 5 events or fewer. AML patients have about 2.5× the encounters. Provider workload follows a Zipf distribution over 500 specialty-matched providers. Events fall inside each patient's own encounter history and never after the dataset date.

## Working with the data

| Table(s) | Where the data comes from |
|---|---|
| `patient`, `encounter`, `clinical_event`, `clinical_note`, `genomic_result` | Generated **patient-first**: each patient gets a latent profile (diagnosis group, genes, organ function, ECOG trajectory, transplant and CNS history), then records are written from it with realistic noise, missing tests, stale records, occasional unit slips, indeterminate genomics and conflicting notes, so that UNKNOWN is a real outcome |
| 11 curated patients (90001–90011) | Hand-specified "ground-truth" cases with known expected results on AML-204 (7 PASS, a FAIL on each kind of criterion, UNKNOWNs), used by the tests |
| `trial`, `eligibility_criterion` | Synthetic, **structured** criteria (field, operator, value, unit, freshness window): 4 curated protocols including AML-204, plus synthetic trials with criteria drawn from a realistic pool. ClinicalTrials.gov is reference-only: its criteria are free text that cannot be evaluated by machine |
| `screening_result`, `screening_evidence` | **Computed** by the same rule engine the app uses, not generated at random |
| `facility`, `provider`, `app_user` | Generated reference data; `app_user` holds placeholder hashes and is not used for sign-in (the app's accounts live in `trialmatch_app.users`) |

**How it was generated and loaded.** `generate_data.py` writes 12 CSVs (161 MB) plus a manifest and the expected curated outcomes. `load_postgres.py` loads them with PostgreSQL `COPY` (empty fields become NULL) and builds the indexes after loading, all in one transaction. `validate_data.py` then runs 49 checks: row counts against the manifest, all 16 foreign keys, chronology and consistency, curated outcomes and the database size budget. The 10K and 100K copies pass the same 49 checks.

**What we had to change along the way.** The first dataset (v1) was unusable:
- events were attached to random patients;
- every lab was `uniform(0.1, 20)` with no units;
- genomic rows contradicted each other;
- notes were one repeated sentence;
- the "screening results" were random.

It looked like a million rows, but no criterion could be evaluated and the indexes showed no skew. We rewrote the generator patient-first (dataset v2) and reloaded the schema. We also added `display_name`, `primary_diagnosis`, `protocol_code`, `max_age_days` (a per-criterion freshness window), `engine_version` and `as_of`.

## Behavior at scale

We loaded the same generator's output at three sizes and ran the app's own queries (`data_pipeline/benchmark.py --compare-indexes`) against each:

<!-- BEGIN:scale -->
| Query (what the app does) | 10K events | 100K events | 1M events | Without indexes at 1M events | Plan at 1M events |
|---|---:|---:|---:|---:|---|
| `candidate_population`: AML-204 candidate population size (the app's pre-filter SQL) | 3.48 | 29.01 | 201.11 | > 60 s (stopped) | Seq Scan on patient; Bitmap Heap Scan on clinical_event |
| `event_type_date`: Count of LAB events since 2025-01-01 (operational reporting) | 0.86 | 7.61 | 48.08 | 132.97 | Index Only Scan using idx_event_type_date on clinical_event |
| `directory_name_search`: Directory search by name substring (no index can serve a leading wildcard) | 0.46 | 3.83 | 43.62 | 38.95 | Index Scan using patient_pkey on patient |
| `diagnosis_cohort`: Patients with an AML diagnosis code (cohort selection) | 0.17 | 1.16 | 9.98 | 59.95 | Index Scan using idx_event_diagnosis on clinical_event |
| `evidence_batch_100`: Events of 100 patients in one query (candidate scan page) | 3.21 | 4.57 | 6.94 | 88.59 | Index Scan using idx_event_patient_date on clinical_event |
| `patient_event_history`: Latest 100 events of the busiest patient (chart history page) | 0.15 | 0.17 | 0.17 | 164.35 | Index Scan using idx_event_patient_date on clinical_event |
| `screening_dossier_evidence`: Criterion evidence of one screening | 0.04 | 0.04 | 0.04 | 18.86 | Index Scan using idx_evidence_screening on screening_evidence |

Server time in ms (EXPLAIN ANALYZE), with indexes unless stated. Full table for all 12 queries, plans and the reproduction steps: [BENCHMARKS-SCALE.md](BENCHMARKS-SCALE.md); also on the admin page *Performance at scale*.
<!-- END:scale -->

![The admin page Performance at scale, from the saved benchmark](images/guide/admin-03-performance.png)

**What slowed down, and what we changed:**
- **Flat as the data grows:** queries that look up one patient, one screening or one page. Examples are the chart history and the evidence of a screening, which stay well under 1 ms at every size thanks to composite indexes such as `(patient_id, event_date)`.
- **Grows with the data even with indexes:** queries that count or filter a share of the whole population.
  - The candidate population for a trial grows from 3.5 to 201 ms. **Without indexes it does not finish within 60 s at 1M events.**
  - The name search (`LIKE '%webb%'`) is a sequential scan that no B-tree index can serve.
- **Changes we made:**
  - indexes matched to each query, built after loading;
  - a cached candidate-population count;
  - keyset paging (`patient_id > last`) instead of OFFSET for the directory and the candidate scan;
  - scanning candidates in pages of 100 instead of evaluating the whole population at once;
  - batching each page's evidence into three queries;
  - reusing database connections, which cut the per-request store overhead from 255 to 96 ms.
- **Storage grows with the data too:** 4 MB → 34 MB → 375 MB, with indexes taking about 44 % of it at 1M events.
- **Live demo:** the 10K and 100K copies stay on Supabase, so the benchmark can be rerun during the presentation.

## How accurate is the screening?

Because the data is synthetic, we know each patient's true state. We re-ran the generator to recover it and compared the engine's results with it ([data_pipeline/evaluate_accuracy.py](../data_pipeline/evaluate_accuracy.py)):

<!-- BEGIN:accuracy -->
- Scope: 49,440 living patients × 61 recruiting trials = 3,015,840 pairs, 128,535 of them truly eligible.
- Truly eligible patients the engine does **not** exclude: **95.0 %** (clear match 23.5 %, the rest *review required*).
- Clear matches that are truly eligible (precision): **89.5 %**.
- Truly eligible patients hidden by the SQL pre-filter: **0**.
- Top-10 candidates that are truly eligible: **79.7 %** (random order: 10.4 %).
- Unexplained disagreements: **0**; every error traces to the record (measurement noise near a threshold, unit slips, a changed ECOG, a missing transplant record).

Full report: [ACCURACY.md](ACCURACY.md).
<!-- END:accuracy -->

The main safety limit is history that was never documented. A transplant that is missing from the records reads as "no transplant", which is why the investigator confirms the history before contact.

## Engineering difficulties

- **The first dataset did not work** (see above). It met the row count but could not support a single real criterion. We threw it away and regenerated patient-first; validation now checks that curated patients get their expected results.
- **The Supabase connection pooler ignores the read-only connect option.** Connecting with `options=-c default_transaction_read_only=on` was silently ignored by the pooler, so the "read-only" dataset connection could in principle have written. Every connection now runs `SET default_transaction_read_only = on` explicitly, and the tests check it.
- **A PostgreSQL bug that SQLite hid.** The sign-in rate-limit upsert used column names that PostgreSQL rejects as ambiguous in `ON CONFLICT … DO UPDATE`. The offline tests ran on SQLite and passed, while on Supabase every wrong password and every AI request returned "Unexpected server error". We fixed the SQL and now test the PostgreSQL dialect too.
- **Silent prompt truncation in the local AI model.** Long questions were cut to the model's context window without any error, so about two thirds of a prompt could disappear. The server now sets the window explicitly, refuses requests that don't fit (422), and labels answers that hit the length limit.
- **The free plan's 500 MB limit.** We budgeted every table before generating (`docs/DATA-SPEC.md` §10), kept indexes to the ones the app uses, and measured the result: 375 MB for the 1M dataset, 425 MB for the whole database with the 10K and 100K copies.
- **Bugs found by testing the live system.**
  - The end-to-end run on Supabase showed "Showing 90 of 45 events": a CSS rule kept the "Load more" button visible after everything had loaded. Fixed and covered by browser tests.
  - The accuracy evaluation found 14 patients whose same-day diagnosis codes contradict each other (listed under *Given more time*).

## Design decisions and alternatives

- **Two stores instead of one schema.** The clinical dataset is read-only to the app. Screenings, decisions and the audit log live in a separate workflow store, which snapshots the patient and trial it worked on.
  - *Alternative considered:* workflow tables with foreign keys into the dataset tables.
  - *Why we didn't:* the dataset can be regenerated and reloaded (it was, v1 → v2) without touching a single decision. The app's connection to the dataset can be read-only. And a decision keeps the exact evidence the investigator saw, even if the records change later.
- **One typed event table instead of one table per event type.** `clinical_event` holds diagnoses, labs, vitals, medications and procedures, with typed nullable columns.
  - *Alternative considered:* separate `lab_result`, `diagnosis`, `medication` tables.
  - *Why we didn't:* a patient's chart and the evidence builder read "all events of a patient up to a date", which is one index range scan on one table instead of five joins. The cost is sparse columns. The normalized reference tables (patient, encounter, provider, facility, trial, criterion) stay separate.
- **Computed, not stored, screening state.** The app evaluates criteria live from the records instead of trusting the stored `screening_result`. That table holds only the dataset's precomputed snapshot.

## Sustainability

- **Hosting:** one Docker container (`Dockerfile`, `render.yaml`) with no state on the web host. Both databases are on Supabase. On free plans the web service sleeps when idle; for real use it would move to a paid always-on instance and a paid database tier with daily backups and point-in-time recovery.
- **Growth:**
  - `clinical_event` grows with every visit. The per-patient queries stay flat (above), while population counts grow linearly.
  - Next steps would be partitioning `clinical_event` by date, a trigram index for name search, and a materialized candidate pool refreshed nightly.
  - At about 10× the current data the free 500 MB limit is exceeded, so a paid tier (8 GB and up) would be needed.
- **Maintenance:**
  - The rules engine is versioned (`rules-2.1`) and stored with every screening.
  - The audit log is append-only and hash-chained, and the dashboard shows whether the chain is intact.
  - Backups of the workflow store are scripted (`scripts/backup.py`).
  - Accounts are created and rotated with `scripts/create_demo_accounts.py`.
  - 250+ automated tests, two browser suites and a container smoke test guard changes.
- **Real data** would need a HIPAA-compliant host with a business associate agreement, single sign-on, and an EHR feed (FHIR) instead of the generator.

## Given more time

1. **Contradictory same-day codes as UNKNOWN.** The accuracy evaluation found single-visit patients whose initial and status AML codes were written the same day. The engine takes the later timestamp; a stricter rule would answer UNKNOWN. It needs a new rules version and recomputing the stored screenings.
2. **Hosted AI.** The Copilot's question answering runs on a local model (Ollama) and is switched off on the free host. A GPU host or a private hosted model would turn it on for everyone.
3. **Real trial criteria.** Parse ClinicalTrials.gov free-text criteria into structured criteria, with a human confirming each parsed rule.
4. **EHR integration** through FHIR instead of the generator, and per-site access rules.
5. **Faster population queries:** partitioning, a trigram name index and a nightly candidate pool (see Sustainability).

## Changes since the midterm report

- **Dataset v2.** The random v1 data was replaced by the patient-first generator (above). Screening results are computed by the rule engine.
- **Outreach rule as in the report.** A coordinator may mark a case *ready for outreach* only when every criterion passes. Anything with a FAIL or UNKNOWN goes to the investigator. An earlier build blocked this transition entirely; it now follows the report.
- **AI scope as built.** The Copilot explains the rule results and answers questions about the selected record with a local model. It never decides eligibility, and it is disabled on the hosted site. The deterministic rule engine does the screening.
- **ClinicalTrials.gov is reference-only.** Its criteria are free text, so the evaluated trials use structured synthetic criteria.
- **Removed:** the five hand-made demo patients and three one-criterion demo trials from the first build. The app now reads every patient and trial from the dataset.
- **Added:** case notes, a "Performance at scale" admin page, the accuracy evaluation, the container and deployment files, and demo accounts for the class.

## Codebase and setup

- [README.md](../README.md): quick start (local, with or without Supabase). Setup details are in [SUPABASE-SETUP.md](SUPABASE-SETUP.md), [DEPLOY.md](DEPLOY.md) and [OPERATIONS.md](OPERATIONS.md).
- `data_pipeline/`: generate → load → validate → benchmark → evaluate accuracy. `app/`: FastAPI backend and the single-page frontend.
- Architecture: [ARCHITECTURE.md](ARCHITECTURE.md). API: [API.md](API.md). Security: [SECURITY.md](SECURITY.md). Tests: [../tests/README.md](../tests/README.md).
- User guides: [USER-GUIDE.md](USER-GUIDE.md) (index) and the three guides linked above.
