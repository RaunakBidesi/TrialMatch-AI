# Data model specification

**Status:** decisions D1–D8 agreed. **Steps 1–7 are implemented** (9 Dec 2026): the generator, the Supabase reload, the dataset API, the UI, the Copilot on database context, and the benchmarks. Sections marked *(as built)* or listed in §13 report where the implementation differs from the original proposal; measured results are in [DATA-PROFILE.md](DATA-PROFILE.md).

**Goal:** every one of the 50,000 patients is a complete, coherent synthetic record (demographics, encounters, labs, vitals, medications, procedures, genomics, notes) that the application can **browse, screen against any trial, and hand to the Copilot** — exactly like the 5 demo patients today. The data must also meet the course brief: ≥ 1,000,000-row primary table with realistic cardinality, skew and timing, produced by a re-runnable script.

All distribution parameters below are **starting values for a synthetic dataset**, based on typical published ranges for AML. They are not clinically authoritative and are meant to be tuned.

---

## 1. Why the current data is not enough

| Gap in today's data | Consequence |
|---|---|
| Events attach to random patients through random encounters (uniform) | No skew; a patient's events don't form a story; indexes look the same for everyone (the brief names this as a failure) |
| Lab values are `uniform(0.1, 20)` for every lab, no units | Creatinine 14 mg/dL and platelets 0.3 are both "normal" |
| No ECOG, CNS disease, prior transplant, or diagnosis-date per patient | The AML-204 criteria cannot be evaluated |
| Genomic row = a random gene with a random result | A patient may have FLT3 both Positive and Negative; most have no coherent profile |
| Notes are one repeated boilerplate sentence | Nothing for the Copilot or for note-vs-structured conflicts |
| Eligibility criteria are 4 repeated templates with no thresholds that vary; `screening_result` / `screening_evidence` are random | Screening results are not computed from patient data |
| Dates are independent (events can precede birth/registration or follow death) | No chronological integrity |

## 2. Design principle: generate patient-first, derive everything else

Instead of sampling 1,000,000 independent events, the generator creates each patient's **latent profile** first and derives all rows from it:

```
patient profile (seeded RNG per patient)
 ├─ diagnosis, disease phase, diagnosis date, registration date, facility, primary provider
 ├─ "true" clinical state: ECOG trajectory, renal/hepatic function, CNS disease, prior transplant
 ├─ "true" genomics: FLT3 (ITD/TKD), NPM1, IDH1/2, TP53, CEBPA, RUNX1, DNMT3A
 └─ activity level (drives skew): how many encounters/events/notes this patient generates
        ↓
 encounters → events (labs, vitals, meds, procedures, diagnoses, ECOG) → notes → genomic reports
        ↓  (then a "data quality" layer removes / ages / contradicts some facts)
 CSV rows
```

Deterministic per patient: `Random(seed + patient_id)`, so any patient can be regenerated alone, and re-running with the same seed reproduces the dataset byte for byte. Rows stream to disk; memory stays flat. Totals are then reconciled so the primary table is exactly 1,000,000 rows.

## 3. Cohort and skew

### Patients (50,000 + curated cases, see §7)

| Attribute | Distribution |
|---|---|
| Primary diagnosis | AML 20 %, MDS 15 %, Lymphoma 18 %, Multiple myeloma 15 %, ALL 12 %, Other 20 % (from the midterm plan) |
| Age | Diagnosis-dependent: AML ~ N(65, 12) clipped 18–95 (real AML skews older); ALL bimodal (children excluded; young adults and 60+); others N(62, 14). Midterm used uniform 18–85 |
| Name | Synthetic `display_name` (first + last) from name pools matched loosely to sex and race/ethnicity; not unique (real populations share names); fictional use only |
| Sex | 52 % male / 47 % female / 1 % other-unknown |
| Race / ethnicity | White 55, Black 20, Asian 15, Other 10 / ~16 % Hispanic or Latino |
| Registration date | 2022-01-01 → data **as-of date**, weighted toward recent years (growing registry) |
| Deceased | ~1 % overall (higher for AML relapse); **no records after date of death** |
| Facility | Zipf-like: largest center ≈ 25–30 % of patients, long tail of small ones |

### Activity skew (cardinality)

| Quantity | Target | Shape |
|---|---|---|
| Encounters / patient | mean 5, median 3 | Lognormal, σ ≈ 1.0, AML ×2.5, cap ≈ 150 |
| Events / patient | mean 20, median ~10 | Lognormal, σ ≈ 1.1, AML mean ≈ 45; cap ≈ 600 |
| Notes / patient | mean 2 | Poisson-mixed with encounters; AML mean ≈ 4.5 |
| Provider workload | few providers see hundreds of patients | Zipf over 500 providers, specialty-matched (oncology/hematology dominate) |

**Acceptance check:** the top 1 % of patients hold ≥ 6 % of all events; ≥ 40 % of patients have ≤ 5 events; no patient has 0 encounters.

### Row-count targets

| Table | Rows | How reached |
|---|---:|---|
| facility / provider | 40 / 500 | fixed |
| patient | 50,000 (+ curated, §7) | fixed |
| encounter | 250,000 | per-patient draw, rescaled |
| **clinical_event** | **1,000,000** | per-patient draw, rescaled/trimmed to exact total |
| clinical_note | 100,000 | tied to encounters |
| genomic_result | ≈ 200,000 | AML full 8-gene panel + repeat panels, MDS 6-gene, others targeted — falls out of the model; not forced to a round number |
| trial / eligibility_criterion | 100 / ≈ 1,000 | §5 |
| screening_result / screening_evidence | ≈ 25,000 / ≈ 250,000 | **computed by the engine**, §6 (not random) |
| app_user | 200 | unchanged |

## 4. Clinical content (per patient)

### Event type mix (`clinical_event.event_type`)

LAB 50 %, VITAL 15 %, MEDICATION 14 %, DIAGNOSIS 8 %, PROCEDURE 7 %, ASSESSMENT 6 %. (The midterm's `ENCOUNTER` event type is dropped — that is what the `encounter` table already is.) No new columns: the code goes in `lab_code` (labs, vitals, ECOG), `diagnosis_code`, `medication_code`, `procedure_code`; units come from a reference dictionary (`data_pipeline/reference/codes.json`) keyed by code.

### Lab / vital / assessment distributions

Baseline parameters are from the midterm spec; AML shifts are added.

| Code | Unit | Distribution (all patients) | AML shift |
|---|---|---|---|
| CREATININE | mg/dL | lognormal(ln 1.1, 0.35); +0.1 per 10 y over 60 | +10 % |
| BILIRUBIN | mg/dL | lognormal(ln 1.0, 0.5) | — |
| AST, ALT | U/L | lognormal(ln 30, 0.6), AST/ALT correlated (r ≈ 0.7) | — |
| LDH | U/L | lognormal(ln 200, 0.5) | ×1.8 at presentation |
| HEMOGLOBIN | g/dL | normal(10.5, 2.0), floor 4 | −1.0 |
| WBC | K/µL | lognormal(ln 8, 0.7) | **bimodal**: 35 % leukocytosis (median ≈ 40), 40 % leukopenia (≈ 2) |
| PLATELETS | K/µL | lognormal(ln 150, 0.5) | median ≈ 55 |
| ECOG | score 0–4 | 0: 20 %, 1: 40 %, 2: 25 %, 3: 10 %, 4: 5 % — a per-patient trajectory (changes by ≤ 1 between visits, worsens near relapse/death) | — |
| BP_SYS / BP_DIA / HR / TEMP | mmHg / bpm / °F | N(125,18) / N(78,10) / N(78,12) / N(98.2,1.2) | — |

Each patient has a stable personal baseline (labs repeat around it with visit-to-visit noise) rather than fresh random draws, so patient timelines look continuous. Values are generated at visits, not arbitrary seconds.

### Diagnoses, medications, procedures

- ICD-10-style codes per diagnosis group (AML `C92.0x`, ALL `C91.0x`, MDS `D46.x`, lymphoma `C81–C85`, myeloma `C90.0x`) plus comorbidities (`I10`, `E11.9`, `D64.9`, …). The diagnosis event is dated at the patient's diagnosis date.
- **CNS disease** = a diagnosis event (`C79.31`) in a small share of AML patients (~3 %). **Prior allogeneic transplant** = a procedure event (`PROC-ALLO-HSCT`) in ~8 % of AML patients, dated after diagnosis.
- Medications follow the disease phase (e.g. induction → azacitidine/venetoclax or 7+3; relapse → gilteritinib if FLT3+). Procedures: bone-marrow biopsy, lumbar puncture, transfusion, etc.

### Genomics (`genomic_result`) — one coherent truth per patient

Per-gene prevalence among **AML** patients (approximate, tunable): FLT3 ≈ 30 % (ITD ≈ 24 %, TKD ≈ 6 %), NPM1 ≈ 30 %, DNMT3A ≈ 25 %, RUNX1 ≈ 10 %, IDH2 ≈ 12 %, TP53 ≈ 9 %, CEBPA ≈ 8 %, IDH1 ≈ 8 %; lower rates in other diagnoses. Rules:

- The same patient never has contradictory results for the same gene (unless a deliberate data-quality case, §4 below). A patient's `result` is `Positive`/`Negative`/`Indeterminate` with a consistent `variant` (`FLT3-ITD`, `FLT3-TKD D835Y`, `NPM1 type A`, …).
- AML patients get a full 8-gene panel near diagnosis; ~40 % get one or two repeat panels (relapse/MRD).
- Test date is on/after diagnosis date; lab/method (NGS / PCR / FISH) vary by gene.

### Clinical notes

Templated narrative generated **from the patient's own facts** (≈ 30 templates across the existing note types: Progress Note, Consultation, Discharge Summary, Oncology Note), ~250–450 characters. A note can mention ECOG, CNS symptoms, FLT3 status, transplant history, symptoms. Notes are the only free text, in their own table (brief: keep the large table narrow).

### Data-quality layer (so UNKNOWN is a real outcome, not rare)

Applied after the clean profile is built:

| Defect | Rate (AML patients) | Effect on screening |
|---|---:|---|
| Required lab never recorded | 10–12 % per lab | `UNKNOWN` (missing) |
| Key lab older than the criterion's window | ~15 % | `UNKNOWN` (stale) |
| Structured value says one thing, a note says another (e.g. CNS = false vs. "possible CNS disease") | ~2 % | `UNKNOWN` (contradictory) |
| FLT3 never tested | ~10 % | `UNKNOWN` |
| Negated mention ("no evidence of CNS disease") | ~5 % of notes | tests that negation ≠ positive |
| Implausible value (typo, unit error) | ~0.2 % | engine plausibility guard → `UNKNOWN` |

Chronology rules (checked by the validator): birth < registration ≤ first encounter ≤ events/notes ≤ date of death; genomics ≥ diagnosis date; no event dated after the dataset as-of date.

### Timing

- **Day of week:** outpatient/lab activity Mon–Fri ≈ 88 %, weekends ≈ 12 %; emergency and inpatient 24/7.
- **Hour of day:** outpatient 08:00–17:00 with a late-morning peak; labs drawn 06:00–10:00 peak; very little 00:00–05:00 except emergency (brief: "quiet at 4 a.m.").
- **Seasonality/growth:** mild winter bump in encounters; yearly volume grows with the registry.
- **As-of date:** the dataset gets a fixed `as_of` date (e.g. 2026-12-01) stored in the manifest; see decision D4.

## 5. Trials and eligibility criteria

100 trials, synthetic and clearly labelled (fake `NCT-SYN-…` ids). Condition mix mostly AML (≈ 70) with MDS/ALL/other. ≈ 6–12 **structured** criteria per trial, drawn from a catalog and given varied, realistic thresholds:

| Field | Examples |
|---|---|
| age | ≥ 18; ≥ 18 and ≤ 75 |
| diagnosis | AML / relapsed or refractory AML / newly diagnosed |
| ECOG | ≤ 1 or ≤ 2 |
| creatinine, bilirubin, AST/ALT | ≤ 1.5 mg/dL; ≤ 1.5 × ULN equivalents |
| platelets, WBC | ≥ 50 K/µL; ≤ 25 K/µL |
| FLT3 / NPM1 / IDH1 / IDH2 / TP53 | Positive, or Negative (exclusion) |
| CNS disease | Absent (exclusion) |
| prior allogeneic transplant | Absent (exclusion) |

Each criterion row: `criterion_type` (INCLUSION/EXCLUSION), human-readable `criterion_text`, `structured_field`, `operator` (`eq, gte, lte, range`), `value`, `unit`, plus the evidence-freshness window (`max_age_days`: e.g. 30 d labs, 90 d ECOG, 365 d genomics). The 4 demo trials and AML-204's seven criteria are carried over exactly (D6).

Real ClinicalTrials.gov studies only provide free-text criteria, which cannot be machine-evaluated, so they are **not** used as the evaluation set (the optional importer remains available for reference text).

## 6. Screening results are computed, not generated

The engine (`app/eligibility.py`) runs against real patient evidence:

1. A trial's structured criteria → indexed SQL pre-filter (age, diagnosis, FLT3, …) to find candidates.
2. For each candidate × criterion, an **evidence adapter** pulls the latest relevant record (value, date, source = event/encounter/note/genomic id) from the database and feeds `evaluate()`.
3. The result per criterion (`PASS`/`FAIL`/`UNKNOWN`, evidence text, source pointer) is stored in `screening_evidence`; the roll-up in `screening_result`.

The generator pre-computes ≈ 25,000 screenings through this same engine so queues exist at load time; no random statuses. Engine changes required: operators `lte`; per-field plausibility ranges (today's hard-coded `0–5` bound would wrongly reject platelets); unit awareness; `as_of` date parameter.

Sanity targets for a typical AML trial over AML patients: ≈ 3–8 % all-`PASS`, ≈ 55–65 % at least one `FAIL`, remainder `UNKNOWN`-only. A trial for FLT3+ patients should match ~30 % on the biomarker criterion alone.

## 7. Curated "ground-truth" patients

Kept inside the dataset, never randomized:

- the 6 midterm benchmark cases (clear eligible, boundary eligible, missing lab, conflicting note vs structured, exclusion failure, biomarker failure) — `patient_id` 90001–90006;
- the 5 existing demo patients (Eleanor Brooks, Olivia Chen, Noah Williams, James Wilson, Amara Patel) — 90007–90011.

They have full histories like everyone else and an `expected_outcomes.json` (expected `PASS/FAIL/UNKNOWN` per AML-204 criterion) that automated tests assert against.

## 8. Schema and application changes this implies

**Schema (`trialmatch_project`) — small, additive:**

| Change | Reason |
|---|---|
| `patient.primary_diagnosis VARCHAR(50)` + index | Cohort filtering/browse without scanning 1 M events |
| `patient.display_name VARCHAR(80)` (D2) | Patient names in the browser, chart, queue and Copilot |
| `eligibility_criterion.max_age_days INT` | Per-criterion freshness window |
| index on `patient(mrn text_pattern_ops)`, `genomic_result(gene, result)` | MRN prefix search; biomarker cohort queries |
| `screening_result.engine_version`, `as_of` | Reproducibility |

The existing 8 indexes stay; every added index is measured with `EXPLAIN ANALYZE` and reported.

**Application (`trialmatch_app` keeps workflow only):** users, sessions, audit, attempts, decisions, and the screening **snapshot** record. `patients`/`trials` seed tables go away; their foreign keys become plain ids referencing the project schema. The screening snapshot (patient evidence frozen at the time) is preserved so past decisions stay traceable.

**API/UI:**

- Patient browser — keyset-paginated, search by MRN/diagnosis/age/sex/facility; patient chart with encounter timeline, lab trends, medications, genomics, notes.
- Trial search → "find candidates" (pre-filter + engine) with paged results and criterion-level evidence.
- Copilot — context built per request from the database (latest labs/genomics, last notes, criterion results), capped at 12,000 JSON characters, which fits the model window (`OLLAMA_NUM_CTX`, default 8,192 tokens; over-long prompts are rejected, never cut); unchanged safety rules.
- The `/api/clinical/*` endpoints sit behind clinical roles with audit entries (done; see [API.md](API.md)).

## 9. Validation (`validate_data.py` extended)

Automated checks after load, plus a generated `docs/DATA-PROFILE.md` with the actual numbers:

- Row counts vs manifest; foreign keys; no orphan rows.
- Chronology violations = 0; no events after death.
- Skew: top-1 % share, share of patients ≤ 5 events, per-provider and per-facility histograms.
- Prevalence of each gene/diagnosis/ECOG level within ±1.5 points of target.
- Lab distribution summaries (median, p5/p95) per code.
- Data-quality defect rates within tolerance.
- Hour-of-day and day-of-week histograms.
- Curated patients produce exactly their expected outcomes.
- Index impact: the three benchmark queries (plus new cohort/candidate queries) before/after.

## 10. Size budget (Supabase free plan: 500 MB database)

Measured on the current Supabase database (read-only query, 9 Dec 2026):

| Item | MB |
|---|---:|
| `trialmatch_project` total (tables + indexes) | 349 |
| Supabase system schemas (catalog, auth, storage, …) + `trialmatch_app` | ≈ 11 |
| **Total** | **360** |
| `clinical_event` alone | 95 table + 95 index |

Working budget: stay **≤ 440 MB**, leaving ~60 MB for temporary space, vacuum and growth (the free plan makes the database read-only when the limit is hit).

Expected change:

| Change | MB |
|---|---:|
| Longer, patient-specific notes (~375 chars vs ~170) | + 30 |
| `display_name`, `primary_diagnosis`, new columns | + 4 |
| New indexes (MRN prefix, gene/result, patient diagnosis) | + 5 |
| Load absent values as `NULL`, not `''` (the loader currently stores empty text as `''`), and make the diagnosis index **partial** (`WHERE diagnosis_code IS NOT NULL`; only ~8 % of events carry a code) | − 15 to − 25 |
| **Projected total** | **≈ 375–385** |

*(As built: the v2 CSVs total 161 MB — the same as v1, because notes average ≈ 180 characters like v1's — so the +30 MB note estimate above did not materialize. The projected database is ≈ 350 MB or less, comfortably under the working budget.)*

The old data is removed first (`TRUNCATE` frees the space immediately), so old and new data are never held together. If the projection exceeds the budget while generating, the first levers are shorter notes, then dropping the low-value `idx_event_type_date`. The brief's 256 MB figure is a recommendation, not a graded limit.

## 11. Delivery plan

| Step | Output | Gate |
|---|---|---|
| 1 | This spec approved with decisions below | you |
| 2 | New generator, run locally at 1 % scale, then 100 % to CSV; `DATA-PROFILE.md` | **done** — you review the profile |
| 3 | Schema migration + reload of `trialmatch_project` on Supabase (**destructive**: replaced the v1 rows; `load_postgres.py --reset-schema`) | **done** (approved 9 Dec 2026; 1,830,530 rows, 49/49 validation checks) |
| 4 | Engine adapter + API (candidate search, patient chart, auth on dataset endpoints) | **done**: tests + live smoke test |
| 5 | UI: patient browser, chart, trial search | **done**: Playwright browser check |
| 6 | Copilot on database context | **done**: tests with the model mocked; live answers verified on 10 Dec with `llama3.2:3b` (PLAN step 8) |
| 7 | Tests, benchmarks, docs updated | **done**: [BENCHMARKS.md](BENCHMARKS.md) |

## 12. Decisions needed

| # | Question | Recommendation |
|---|---|---|
| D1 | Diagnosis mix: midterm mix (AML 20 %) or AML-only? | Midterm mix — gives non-AML negatives for realistic screening and matches the pitch |
| D2 | Patient names? | **Decided: yes.** `patient.display_name`, synthetic. The 5 demo patients keep their names; the 6 benchmark cases get names too |
| D3 | Curated ids 90001–90011 | **Agreed.** 11 hand-written test patients kept inside the 50,000 (§7) |
| D4 | Screening "today": real current date or a fixed dataset as-of date? | Fixed `as_of` date in the manifest (otherwise all evidence goes stale and everything becomes UNKNOWN over time) |
| D5 | Screenings: 25 k computed (≈ 250 k evidence rows), or 100 k? | 25 k — keeps evidence rows at 250 k |
| D6 | Replace the 4 demo trials/5 demo patients with the generated ones? | Yes; keep AML-204's criteria as trial #1 |
| D7 | Trial criteria: synthetic structured (recommended) or real ClinicalTrials.gov text? | Synthetic structured, clearly labelled |
| D8 | Supabase plan / storage limit? | **Free plan, 500 MB** — budget in §10 |

---

## 13. As built — differences from the proposal

| Topic | Proposal | As built | Why |
|---|---|---|---|
| Row counts | genomic ≈ 200 k; criteria ≈ 1,000; screenings ≈ 25 k / evidence ≈ 250 k | 200,425; 843; 24,235 / 204,176 | These counts fall out of the model rather than being forced; the three exact totals (events, encounters, notes) are exact |
| Evidence freshness for `diagnosis` / `disease_status` | evidence dated at the diagnosis event | confirmed as of the patient's **latest documented activity** | A coded diagnosis stays on the problem list until changed; dating it at first entry would make almost every patient "stale" |
| Missing labs | each lab missing for ≈ 10 % of patients, independently | missingness by **panel**: 6 % of patients lack the whole metabolic panel, plus 3 % per single lab (≈ 9 % lack any given lab) | Independent dropping made half of all patients incomplete — unrealistic |
| Criterion field names | `flt3_itd` etc. | `<gene>_mutated`, `diagnosis`, `organ_function`, `active_cns_disease`, `prior_allogeneic_transplant` | One consistent naming scheme; the original seven AML-204 criteria keep their wording and thresholds |
| `organ_function` | one criterion | derived from creatinine ≤ 1.5, bilirubin ≤ 1.5, AST ≤ 100, ALT ≤ 100; one failing component is enough for FAIL, PASS needs all four, fresh | Matches how the original composite criterion was meant |
| Engine | `lte`, plausibility ranges, as-of date | rules-2.1 adds `lte`, per-field plausibility bounds, and a shared evidence adapter (`app/evidence.py`) | Needed to evaluate labs such as platelets (the old bound was 0–5) |
| Weekend share | outpatient 88 % weekdays | outpatient/lab/telehealth keep 32 % of weekend-drawn visits → ≈ 90 % of all encounters on weekdays | Matches the spec's overall target |
| Names | pools by race/ethnicity | + random middle initial for 70 % of patients | Fewer collisions (names still repeat) |
| Trials 2–4 | carried over | the three original demo trials keep id, title and sponsor but get generated structured criteria (the demo versions had none configured) | Makes every trial evaluable |
| Importer | optional replacement of trial rows | writes to `output-reference/` and is never loaded | Real criteria are free text; screenings reference synthetic ids |

Open items for later steps are unchanged: schema reload (step 3), engine/DB adapter and API (4), UI (5), Copilot (6).
