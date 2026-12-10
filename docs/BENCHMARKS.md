# Query benchmarks — dataset v2 on Supabase

Generated from [`reports/benchmarks-v2.json`](reports/benchmarks-v2.json), which `python data_pipeline/benchmark.py --repeats 5 --compare-indexes --json docs/reports/benchmarks-v2.json` produced on 2026-12-09 (PostgreSQL 17.11, Supabase free plan, session pooler, dataset of 50,011 patients and 1,000,000 events). Re-run the command to refresh this page's data.

## Method

- **Queries:** the twelve queries the application issues: chart history, evidence batches for candidate scans, the candidate pre-filter (taken from `app/clinical_data.py`), directory searches, cohort counts, queues and dossiers. Parameter values come from the data, for example the busiest patient (600 events) and trial `AML-204`.
- **Timing:** one untimed warm-up, then 5 timed runs. *Wall* is the median client-side time, including about 20 ms of network round-trip to the database. *Server* is the `EXPLAIN (ANALYZE, BUFFERS)` execution time, which doesn't depend on the network. Index impact is judged on the server time.
- **"Without indexes" is non-destructive.** Nothing is dropped. The same query runs in a transaction with `SET LOCAL enable_indexscan = off, enable_bitmapscan = off, enable_indexonlyscan = off`, so the planner can't use any index, primary keys included. Each run has a 60 s limit.
- **Read-only:** the session is `default_transaction_read_only = on`.

## Results

| Query | Purpose | Index intended | Index the planner used | Server ms (indexes) | Server ms (no indexes) | Server speed-up | Wall ms (indexes) | Wall ms (no indexes) | Rows |
|---|---|---|---|---:|---:|---:|---:|---:|---:|
| `patient_event_history` | Latest 100 events of the busiest patient (chart history page) | idx_event_patient_date | idx_event_patient_date | 0.35 | 53.73 | **151.4×** | 24.11 | 75.62 | 100 |
| `chart_all_events` | Every event of one patient up to the as-of date (chart + evidence) | idx_event_patient_date | idx_event_patient_date | 0.68 | 75.01 | **109.8×** | 25.41 | 84.43 | 600 |
| `evidence_batch_100` | Events of 100 patients in one query (candidate scan page) | idx_event_patient_date | idx_event_patient_date | 8.08 | 84.22 | **10.4×** | 84.09 | 134.48 | 6,258 |
| `event_type_date` | Count of LAB events since 2025-01-01 (operational reporting) | idx_event_type_date | idx_event_type_date | 46.17 | 93.14 | **2.0×** | 59.90 | 98.09 | 1 |
| `diagnosis_cohort` | Patients with an AML diagnosis code (cohort selection) | idx_event_diagnosis (partial) | idx_event_diagnosis | 10.28 | 59.70 | **5.8×** | 30.96 | 79.05 | 1 |
| `candidate_population` | AML-204 candidate population size (the app's pre-filter SQL) | idx_patient_dx, idx_event_patient_date, idx_event_diagnosis | idx_event_diagnosis, idx_event_patient_date | 366.98 | > 60 s (timeout) | **> 163×** | 282.40 | — | 1 |
| `directory_by_diagnosis` | Directory page filtered by diagnosis | idx_patient_dx | patient_pkey | 0.13 | 10.46 | **78.7×** | 21.52 | 33.32 | 51 |
| `directory_mrn_prefix` | Directory search by MRN prefix | idx_patient_mrn (text_pattern_ops) | idx_patient_mrn | 0.69 | 6.16 | **8.9×** | 23.06 | 27.61 | 11 |
| `directory_name_search` | Directory search by name substring (no index can serve a leading wildcard) | none (sequential scan expected) | patient_pkey | 44.99 | 37.88 | **0.8×** | 65.75 | 57.98 | 1 |
| `genomic_cohort` | Patients with a positive FLT3 result (biomarker cohort) | idx_genomic_gene_result | idx_genomic_gene_result | 5.88 | 21.66 | **3.7×** | 24.98 | 44.34 | 1 |
| `trial_screening_queue` | Top 100 REVIEW_REQUIRED screenings of a trial by score | idx_screening_trial_status | idx_screening_trial_status | 0.28 | 2.40 | **8.4×** | 22.52 | 22.98 | 100 |
| `screening_dossier_evidence` | Criterion evidence of one screening | idx_evidence_screening | idx_evidence_screening | 0.04 | 18.52 | **451.8×** | 19.74 | 41.12 | 7 |

## Plans (top nodes)

| Query | With indexes | Without indexes |
|---|---|---|
| `patient_event_history` | Limit → Incremental Sort → Index Scan using idx_event_patient_date on clinical_event | Limit → Gather Merge → Sort |
| `chart_all_events` | Incremental Sort → Index Scan using idx_event_patient_date on clinical_event | Gather Merge → Sort → Seq Scan on clinical_event |
| `evidence_batch_100` | Incremental Sort → Index Scan using idx_event_patient_date on clinical_event | Gather Merge → Sort → Seq Scan on clinical_event |
| `event_type_date` | Aggregate → Gather → Aggregate → Index Only Scan using idx_event_type_date on clinical_event | Aggregate → Gather → Aggregate |
| `diagnosis_cohort` | Aggregate → Sort → Index Scan using idx_event_diagnosis on clinical_event | Aggregate → Gather Merge → Sort |
| `candidate_population` | Aggregate → Seq Scan on patient → Bitmap Heap Scan on clinical_event → Bitmap Index Scan using idx_event_diagnosis | (did not finish within the limit) |
| `directory_by_diagnosis` | Limit → Index Scan using patient_pkey on patient | Limit → Sort → Seq Scan on patient |
| `directory_mrn_prefix` | Limit → Sort → Bitmap Heap Scan on patient → Bitmap Index Scan using idx_patient_mrn | Limit → Sort → Seq Scan on patient |
| `directory_name_search` | Limit → Index Scan using patient_pkey on patient | Limit → Sort → Seq Scan on patient |
| `genomic_cohort` | Aggregate → Sort → Bitmap Heap Scan on genomic_result → Bitmap Index Scan using idx_genomic_gene_result | Aggregate → Gather Merge → Sort |
| `trial_screening_queue` | Limit → Sort → Bitmap Heap Scan on screening_result → Bitmap Index Scan using idx_screening_trial_status | Limit → Sort → Seq Scan on screening_result |
| `screening_dossier_evidence` | Index Scan using idx_evidence_screening on screening_evidence | Seq Scan on screening_evidence |

## Interpretation

- **The patient-centric index `idx_event_patient_date` (patient_id, event_date) carries the app.** Opening a chart, paging the complete history and building evidence for a 100-patient scan page are all index range scans on the 1 M-row table. Without it each one becomes a full sequential scan: tens of milliseconds on the server for every call, and far more under concurrent use.
- **The candidate pre-filter only works with indexes.** For each patient it checks for a fresh coded diagnosis with `NOT EXISTS` subqueries, which become cheap index probes on `idx_event_diagnosis` (partial) and `idx_event_patient_date`. Without indexes every probe scans the event table, and the query doesn't finish within 60 s. This is the strongest argument in the project for indexing the primary table.
- **The partial index `idx_event_diagnosis`** (only the ~8 % of events that carry a diagnosis code) serves cohort selection at a fraction of a full index's size. That matters on the 500 MB plan.
- **Small tables: big ratios, small absolute gains.** The directory, trial queue and dossier queries touch 50 k patients, 24 k screenings or 204 k evidence rows. Their server-side speed-ups are large (up to about 450× for a dossier's evidence), but the times saved are 2–20 ms, less than one network round trip. Their indexes matter under concurrency and keep the access paths stable as the data grows.
- **The planner doesn't always pick the intended index.** For the directory filtered by diagnosis it reads `patient_pkey` in order and filters, which is cheaper than `idx_patient_dx` for a 51-row page of a common diagnosis. `idx_patient_dx` pays off for rare diagnoses and for counts. The table lists the index each plan actually used.
- **Name substring search can't use a B-tree.** `LIKE '%webb%'` can't seek on any index. The planner walks the primary key and filters every row (about 45 ms on the server), and without indexes it does a sequential scan, which is no slower. A trigram index (`pg_trgm`) would fix that, but it costs storage we're keeping in reserve on the free plan, so it's documented rather than added.
- **The candidate pre-filter population count** (about 0.3 s of wall time when the cache is warm; the first, cold count for a trial can take several seconds on the free plan, up to about 8 s in the smoke tests, and an independent re-run right after the no-index runs measured 2.4–27.6 s; `EXPLAIN ANALYZE`'s per-row instrumentation makes its server figure higher than the wall time) is cached per trial by the app. Live candidate scans then cost about 0.4–0.9 s per 100 patients end to end (`docs/evidence/smoke-dataset.json`).
