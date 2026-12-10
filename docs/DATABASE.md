# Database

TrialMatch AI uses PostgreSQL (Supabase) with **two separate schemas**, plus a SQLite stand-in for the application schema in demo mode.

| Schema | DDL file | Used by | Rows |
|---|---|---|---|
| `trialmatch_app` | [`supabase/schema.sql`](../supabase/schema.sql) | The web application (`app/store.py`) | Handful (users, 5 patients, 4 trials, screenings, audit) |
| `trialmatch_project` | [`data_pipeline/sql/schema.sql`](../data_pipeline/sql/schema.sql) | Data pipeline, benchmarks, `/api/clinical/*` | ~1.83 million synthetic |

---

## 1. Academic dataset — `trialmatch_project`

The normalized relational design from the midterm, implemented as 12 tables (layout **v2**; v1 lacked names, protocol codes and freshness windows). How the rows are generated: [`../data_pipeline/README.md`](../data_pipeline/README.md); the actual figures: [DATA-PROFILE.md](DATA-PROFILE.md); the design rationale: [DATA-SPEC.md](DATA-SPEC.md).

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

    FACILITY {
        bigint facility_id PK
        varchar name
        varchar facility_type
        varchar state
    }
    PROVIDER {
        bigint provider_id PK
        bigint facility_id FK
        varchar specialty
        varchar npi
    }
    PATIENT {
        bigint patient_id PK
        varchar mrn "TM-00000000"
        varchar display_name
        date date_of_birth
        varchar sex
        boolean deceased_flag
        varchar primary_diagnosis "AML MDS ALL ..."
    }
    ENCOUNTER {
        bigint encounter_id PK
        bigint patient_id FK
        timestamp encounter_date
        varchar encounter_type
        bigint facility_id FK
        bigint provider_id FK
    }
    CLINICAL_EVENT {
        bigint event_id PK
        bigint patient_id FK
        timestamp event_date
        varchar event_type "DIAGNOSIS LAB VITAL ..."
        varchar diagnosis_code
        varchar lab_code
        decimal lab_value
        varchar medication_code
        varchar procedure_code
        bigint encounter_id FK
    }
    CLINICAL_NOTE {
        bigint note_id PK
        bigint patient_id FK
        timestamp note_date
        varchar note_type
        text note_text
    }
    GENOMIC_RESULT {
        bigint genomic_id PK
        bigint patient_id FK
        timestamp test_date
        varchar gene
        varchar variant
        varchar result
    }
    TRIAL {
        bigint trial_id PK
        varchar nct_id
        varchar protocol_code "AML-204"
        varchar phase
        varchar condition
        varchar status
    }
    ELIGIBILITY_CRITERION {
        bigint criterion_id PK
        bigint trial_id FK
        varchar criterion_type
        varchar structured_field
        varchar operator
        varchar value
        int max_age_days "freshness window"
    }
    SCREENING_RESULT {
        bigint screening_id PK
        bigint patient_id FK
        bigint trial_id FK
        decimal match_score
        varchar screening_status
        varchar engine_version
        date as_of
    }
    SCREENING_EVIDENCE {
        bigint evidence_id PK
        bigint screening_id FK
        bigint criterion_id FK
        varchar result "PASS FAIL UNKNOWN"
        varchar source_type
        bigint source_id
    }
    APP_USER {
        bigint user_id PK
        bigint facility_id FK
        varchar role
    }
```

The diagram is the final v2 schema (source: [images/er-diagram-v2.mmd](images/er-diagram-v2.mmd)). Compared with the midterm design ([images/er-diagram.png](images/er-diagram.png), v1), v2 adds `patient.display_name`, `patient.primary_diagnosis`, `trial.protocol_code`, `eligibility_criterion.max_age_days`, `screening_result.engine_version` and `screening_result.as_of`; the table/relationship structure is unchanged.

### Tables and sizes (default scale)

| Table | Rows | Key columns | Notes |
|---|---:|---|---|
| `facility` | 40 | `facility_id` | Hospitals / research centers; patient load is Zipf-skewed (largest ≈ 27 % of encounters) |
| `provider` | 500 | `provider_id`, FK `facility_id` | Clinicians; a few oncologists carry most of the load |
| `patient` | 50,011 | `patient_id`, `mrn`, `display_name`, `primary_diagnosis` | 50,000 generated + 11 curated ground-truth patients (ids 90001–90011). Synthetic names, DOB, sex, race, ethnicity |
| `encounter` | 250,000 | FK `patient_id`, `facility_id`, `provider_id` | Visits (Outpatient, Inpatient, Emergency, Telehealth, Lab) |
| **`clinical_event`** | **1,000,000** | FK `patient_id`, `encounter_id`, `provider_id` | Narrow primary table. `event_type`: LAB, VITAL, ASSESSMENT (ECOG), DIAGNOSIS, MEDICATION, PROCEDURE. Code in `lab_code` / `diagnosis_code` / `medication_code` / `procedure_code`; value in `lab_value`; units implied by the code |
| `clinical_note` | 100,000 | FK `patient_id` | Free text built from the patient's own facts (~180 characters); some contradict the structured record on purpose |
| `genomic_result` | 200,425 | FK `patient_id` | One row per gene per panel (FLT3, NPM1, IDH1/2, TP53, CEBPA, RUNX1, DNMT3A) with a consistent result per patient |
| `trial` | 100 | `trial_id`, `nct_id`, `protocol_code` | Synthetic (`NCT-SYN-…`); `AML-204`, `AML-118`, `HEM-032`, `AML-077` are trials 1–4 |
| `eligibility_criterion` | 843 | FK `trial_id` | Structured, machine-evaluable; `max_age_days` = how fresh evidence must be |
| `screening_result` | 24,235 | FK `patient_id`, `trial_id`; `UNIQUE(patient_id, trial_id)` | **Computed** by the rule engine; `screening_status` POTENTIAL_MATCH / REVIEW_REQUIRED / NOT_MATCH |
| `screening_evidence` | 204,176 | FK `screening_id`, `criterion_id` | Per-criterion PASS / FAIL / UNKNOWN with `source_type`/`source_id` pointing at the actual event, genomic result, note or patient |
| `app_user` | 200 | FK `facility_id` | Placeholder users; `password_hash` is **not** a valid login |

Authoritative counts: `data_pipeline/output/manifest.json`. Checked against the files by `profile_data.py` and against the database by `validate_data.py`.

### Relationships

- `facility` 1—M `provider`, `encounter`, `app_user`
- `provider` 1—M `encounter`, `clinical_event`
- `patient` 1—M `encounter`, `clinical_event`, `clinical_note`, `genomic_result`, `screening_result`
- `encounter` 1—M `clinical_event` (an event always belongs to an encounter of the same patient and same day)
- `trial` 1—M `eligibility_criterion`, `screening_result`
- `screening_result` 1—M `screening_evidence`; `eligibility_criterion` 1—M `screening_evidence`

### Eligibility criteria convention

`structured_field`, `operator` (`eq`, `gte`, `lte`, `range`) and `value` always encode the condition a patient must satisfy to **PASS**. `criterion_type` (INCLUSION / EXCLUSION) records the protocol's intent: an EXCLUSION "no prior allogeneic transplant" is stored as `prior_allogeneic_transplant eq false`. Fields available to criteria: `age`, `diagnosis`, `disease_status`, `ecog`, `organ_function`, `creatinine`, `bilirubin`, `ast`, `alt`, `platelets`, `wbc`, `hemoglobin`, `flt3_mutated`, `npm1_mutated`, `idh1_mutated`, `idh2_mutated`, `tp53_mutated`, `prior_allogeneic_transplant`, `active_cns_disease`. The mapping from raw rows to these fields is `app/evidence.py`.

### Indexes — [`data_pipeline/sql/indexes.sql`](../data_pipeline/sql/indexes.sql)

Created **after** bulk load (faster than maintaining them during `COPY`), followed by `ANALYZE`.

| Index | Serves |
|---|---|
| `idx_encounter_patient_date (patient_id, encounter_date)` | A patient's visit timeline |
| `idx_event_patient_date (patient_id, event_date)` | A patient's event history, newest first |
| `idx_event_type_date (event_type, event_date)` | Counting/filtering events by type and period |
| `idx_event_diagnosis (diagnosis_code) WHERE diagnosis_code IS NOT NULL` | Cohort selection by diagnosis code. **Partial**: only ~8 % of events carry a code, so the index is a fraction of the size of a full one |
| `idx_note_patient_date (patient_id, note_date)` | A patient's notes |
| `idx_genomic_patient_gene (patient_id, gene)` | Biomarker lookup for one patient |
| `idx_genomic_gene_result (gene, result)` | Biomarker cohorts (e.g. all FLT3-positive patients) |
| `idx_criterion_trial_type (trial_id, criterion_type)` | A trial's inclusion/exclusion rules |
| `idx_screening_trial_status (trial_id, screening_status)` | A trial's screening queue |
| `idx_screening_patient (patient_id)` | A patient's screenings |
| `idx_evidence_screening (screening_id)` | A screening's criterion evidence (dossier) |
| `idx_patient_mrn (mrn text_pattern_ops)` | MRN prefix search |
| `idx_patient_dx (primary_diagnosis)` | Cohort browse by diagnosis |

Absent values are stored as SQL `NULL` (the loader converts empty CSV fields), which is what makes the partial index effective. Because the primary table is loaded in time order, physical row order approximates ingestion order, as in a real system.

### Benchmarks — [`data_pipeline/benchmark.py`](../data_pipeline/benchmark.py)

Twelve queries the application actually issues are timed (warm-up + N runs, median/min/max) and explained with `EXPLAIN (ANALYZE, BUFFERS)`: chart history, evidence batches, the candidate pre-filter, directory searches, cohorts, queues and dossiers. `--compare-indexes` repeats each one with index access disabled for that transaction only, so no index is dropped. Results on Supabase are in [BENCHMARKS.md](BENCHMARKS.md). For example, a patient's history takes 0.35 ms of server time with `idx_event_patient_date` and 53.7 ms without it, and the candidate pre-filter doesn't finish within 60 s without indexes.

### Data realism

Generated patient-first with a fixed seed (`20261111`), so results are reproducible. Skewed activity (top 1 % of patients ≈ 14 % of events), weekday/hour timing, diagnosis-dependent age and lab distributions (lognormal creatinine, bilirubin, AST/ALT, platelets, WBC; normal hemoglobin; AML shifts), approximate gene prevalence per diagnosis, a data-quality layer (missing, stale, contradictory and implausible values), and notes that sometimes contradict structured data. All parameters are in `data_pipeline/datagen/reference.py`; measured results are in [DATA-PROFILE.md](DATA-PROFILE.md). It is synthetic and simplified — it does not claim real clinical distributions.

### Migrating a database that holds the v1 layout

The v1 tables (uniform random data, no names) are incompatible with v2's columns. Reload with `python data_pipeline/load_postgres.py --reset-schema trialmatch_project` — see [SUPABASE-SETUP.md](SUPABASE-SETUP.md).

---

## 2. Application schema — `trialmatch_app`

```mermaid
erDiagram
    USERS ||--o{ SESSIONS : "signs in"
    PATIENTS ||--o{ SCREENINGS : "screened in"
    TRIALS ||--o{ SCREENINGS : "screens for"
    SCREENINGS ||--o{ DECISIONS : "decided by PI"

    USERS {
        text id PK
        text email UK
        text role "crc pi admin"
        int active
        text hash "scrypt + salt"
    }
    SESSIONS {
        text token PK "sha256 of the cookie token"
        text user_id FK
        float expires
        text csrf
    }
    PATIENTS {
        text id PK "MRN"
        text payload "snapshot from trialmatch_project"
    }
    TRIALS {
        text id PK "protocol code"
        text payload "criteria snapshot"
    }
    SCREENINGS {
        text id PK
        text patient FK
        text trial FK
        text payload "status, criteria, version, notes"
    }
    DECISIONS {
        bigint id PK
        text screening FK
        text payload "PI decision + rationale"
    }
    AUDIT {
        bigint id PK
        text payload
        text prev "previous hash"
        text hash "sha256(prev + payload)"
    }
    ATTEMPTS {
        text key PK "email: or ip:"
        int count
        float until
    }
```

| Table | Purpose | Notes |
|---|---|---|
| `users` | Accounts | `role` ∈ `crc` / `pi` / `admin` (CHECK); `active` 0/1; `hash` = `salt:scrypt` |
| `sessions` | Server-side sessions | Primary key is the **SHA-256 of the cookie token**, never the raw token; stores CSRF token and expiry |
| `patients` | Snapshots of dataset patients that entered the workflow (evidence frozen when screened) | `id` (`TM-…`), JSON `payload` |
| `trials` | Snapshots of dataset trials and their criteria used by a screening | `id` (protocol code), JSON `payload` |
| `screenings` | One per patient/trial pair | FKs to patients/trials, `UNIQUE(patient, trial)`, JSON `payload` (criteria snapshot, status, version) |
| `decisions` | PI medical decisions | FK to screenings |
| `audit` | Append-only audit log | `payload`, `prev`, `hash`; a trigger raises on any `UPDATE`/`DELETE` |
| `attempts` | Sign-in and AI rate-limit counters | Keyed by `email:…`, `ip:…`, `ai:…` |

Security controls in the Supabase DDL: schema access revoked from `PUBLIC`, `anon` and `authenticated`; row-level security enabled on every table (no policies, so only the owner/backend role can read); an `audit_no_mutation` trigger. The backend connects with a Postgres URL (Supabase session pooler, TLS required) and sets `search_path TO trialmatch_app`.

### Audit hash chain

Each audit row stores `hash = SHA-256(prev_hash + canonical_json(event))`. `audit_integrity()` walks the chain and reports the first inconsistency; the admin dashboard shows the result. This detects edits to retained rows. It does **not** detect a privileged user truncating the tail or rewriting the whole chain — that needs external anchoring (see [SECURITY.md](SECURITY.md)).

### SQLite demo mode

`DATABASE_MODE=sqlite_demo` creates the same tables in `data/<dir>/trialmatch.sqlite3` with equivalent constraints and append-only triggers. It exists for tests and offline demos and is **not** evidence that Supabase works.

### Known differences to check when going live on Supabase

These were identified by code review; they have not been exercised against a live Supabase instance:

- `store.Postgres.execute` rewrites `ORDER BY rowid` to `ORDER BY id`. `screenings.id` is a random text key, so on PostgreSQL `/api/state` returns screenings ordered by that key rather than newest-first. Consider adding a `created_at` column/sequence and ordering by it.
- All SQL is dialect-translated by string replacement; run the full workflow once (login → screen → transition → resolve → admin dashboard) after connecting to confirm every statement is accepted.
