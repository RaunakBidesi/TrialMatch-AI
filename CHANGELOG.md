# TrialMatch AI — Change log

## Final release: hosted site, scale, accuracy — 10 December 2026
- **Hosted on Render** from one Docker image (`Dockerfile`, `render.yaml`, [docs/DEPLOY.md](docs/DEPLOY.md)): https://trialmatch-ai-um3m.onrender.com. The hosted build runs with `AI_PROVIDER=disabled` (the Copilot panel says so; rule results still show), secure cookies, and the client IP taken from one trusted proxy hop (`TRUSTED_PROXY_HOPS`) for sign-in throttling.
- **Demo accounts** for each role (`scripts/create_demo_accounts.py`); passwords are generated and kept out of the repository.
- **Outreach rule as in the midterm report:** a coordinator can mark a case *ready for outreach* when every criterion is `PASS` (`CRC_REVIEWED → READY_FOR_OUTREACH`), and send a ready case to the investigator. The investigator's *Approve* button appears only when every criterion passes.
- **Removed the seeded demo data:** the five hand-made patients and three one-criterion trials are gone; every patient and trial comes from the dataset (`scripts/remove_legacy_demo.py` cleaned existing stores, with a backup).
- **Case notes** on a screening (`POST /api/screenings/{id}/notes`), audited.
- **Behavior at scale:** the dataset loaded at 10K, 100K and 1M events (`--schema` on the pipeline scripts), benchmarked with and without indexes ([docs/BENCHMARKS-SCALE.md](docs/BENCHMARKS-SCALE.md)) and shown on a new admin page, *Performance at scale*.
- **Accuracy evaluation** against the generator's latent truth (`generate_data.py --truth`, `data_pipeline/evaluate_accuracy.py`, [docs/ACCURACY.md](docs/ACCURACY.md)).
- **Faster store access:** a PostgreSQL connection pool (`SUPABASE_POOL_SIZE`) cut per-request store overhead from about 255 to 96 ms.
- **Fixed:** "Load more" stayed visible after all events were shown ("Showing 90 of 45 events"); found by the live end-to-end run.
- **Docs:** [project page](docs/PROJECT-PAGE.md), user guides per role ([docs/guides/](docs/guides/)), table sizes and load times, final ER diagrams.
- **Checks:** pytest 198 → 256; hosted smoke test 23/23; live end-to-end run on Supabase 9/9.

## Copilot progress and the review prompt — 10 December 2026
- **Live progress while the Copilot works.** "Ask AI" now uses `POST /api/ai/ask/stream`, which sends the server's real processing stages as they happen: running the criteria; reading the chart; the model reading N characters; the model writing. The answer text appears as the model writes it. The panel shows a spinner, a checklist of the stages, an elapsed-seconds counter and "Done in N s". Safety, the label, the audit hash and the cut-off marker are the same as for `/api/ai/ask`.
- **Rule-based "send for investigator review" prompt.** After Ask or Analyze, when the **rule engine** (not the AI text) passes every criterion for the selected patient × trial, a coordinator is asked "Send <patient> for investigator review on <trial>?". **Yes** creates the screening if needed and moves it to pending MD review through the existing audited steps, with a rationale naming the basis. **No** changes nothing. An investigator with such a pending case is offered "Open the screening dossier"; approval stays a separate dossier decision. There is no prompt when any criterion is FAIL or UNKNOWN.
- **Ask responses include `rules`** (pass/fail/unknown/total, engine).
- **Fixed:** an invisible toast kept blocking clicks on the Copilot button after any long message (it stayed on top at zero opacity). Toasts no longer intercept clicks.
- **The prompt names the patient the server evaluated, with the MRN.** If the selection changes while an answer is being prepared, no prompt is shown. If the screening was advanced elsewhere in the meantime, Yes reports its true status and changes nothing. Ask is disabled while an answer is in progress. A model stream that ends without its final chunk counts as an error.
- **Checks:** pytest 186 → 198 (`tests/test_ai_stream.py`); `browser_dataset.py` 9 → 16 scenarios (incl. switching patient mid-answer, and acting on stale state); `browser_copilot_slow.py` 3 → 6; `smoke_copilot.py` 8 → 9 checks (streaming on the live model). Live cold latency now 42 / 92 / 229 s.

## Live local Copilot model — 10 December 2026
- **Ollama connected** with `llama3.2:3b`, chosen because the laptop has no supported GPU. Verified end to end on the Supabase dataset by the new `scripts/smoke_copilot.py`, 8/8 (`docs/evidence/copilot-live.json`). Latency: 45 s for a short question, 90 s for the busiest patient with a long question, 216 s for the worst case (cold).
- **Fixed silent prompt truncation.** Large prompts were cut silently: a long non-ASCII question made the request 6,848 tokens, and with `num_ctx` 4096 Ollama dropped about two thirds of the prompt without an error. The app now sends `truncate: false` and uses `OLLAMA_NUM_CTX` (default 8192). A prompt that still doesn't fit gets HTTP 422 "shorten the question" instead of a misleading 503.
- **Cut-off answers are labelled.** If the model stops at the 300-token answer limit (`done_reason: length`), the answer ends with a visible "[Answer cut off at the model length limit…]" marker, and the response has `answer_truncated: true`.
- **The browser waits as long as the server.** The Copilot panel used to abort every request after 150 s, so answers that took 150–300 s were generated and audited but never shown. The server now reports `ai_timeout_seconds` at sign-in, and "Ask AI" waits that long plus 60 s. The status line states the limit. Checked with the new opt-in `tests/browser_copilot_slow.py`: a 160 s answer is displayed.
- **Fixed a crash on Supabase.** "Ask AI" always returned "Unexpected server error", and a wrong-password sign-in would too. The rate-limit upserts used column names that PostgreSQL rejects as ambiguous (`ON CONFLICT … DO UPDATE` with a bare `until`); SQLite accepted them, so the tests never noticed. The columns are now qualified with the table name.
- **"Ask AI" with no patient selected** now asks you to select one, instead of showing "Invalid input".
- **Tests:** 180 → 186 (Postgres-safe upserts; repeated failed sign-ins; truncate flag and configured window; context-overflow 422 with no "response generated" audit entry; cut-off answers labelled; AI timeout reported to the browser).

## The app on the full dataset — 9 December 2026

Every step was independently verified by a reviewer that had not done the work.

- **Supabase holds dataset v2:** 1,830,530 rows, 386.6 MB, loaded in 114 s. `validate_data.py` now checks counts, all foreign keys, consistency/chronology, the diagnosis-group invariant, curated outcomes and size: 49/49 checks.
- **Dataset access layer** (`app/clinical_data.py`): pooled read-only PostgreSQL or an offline SQLite copy (new `data_pipeline/build_sqlite.py`). It provides the directory, full chart and history, live evaluation as of the dataset date, candidate search (SQL pre-filter + engine, with recall tested), precomputed queues, workflow snapshots and the Copilot context.
- **API:** nine `/api/clinical/*` endpoints. They need a clinical role (status: any signed-in user) and patient-level reads are audited. *Breaking:* these endpoints were previously open; `/api/clinical/patients` now uses `q/after/limit` instead of `search/offset`. `POST /api/screenings` and the Copilot accept dataset MRNs (`TM-########`).
- **UI:**
  - a patient directory over all 50,011 patients;
  - a complete chart with event and note history paging, trends and live evaluation;
  - trial criteria and a candidate search page;
  - a server-side patient search in the start-screening modal;
  - a PI patient directory;
  - a Copilot patient search, with the panel following the open chart.
- **Copilot** answers from database records (≤ 12,000-character context); its safety rules are unchanged.
- **Benchmarks:** twelve application queries measured on Supabase with and without index access ([docs/BENCHMARKS.md](docs/BENCHMARKS.md)). The candidate pre-filter only completes with indexes (> 60 s without).
- **Tests:** 107 → 180. New: `test_clinical_api.py` and `test_copilot_dataset.py` on a generated 1 % dataset, the browser check `tests/browser_dataset.py` (Playwright) and the live smoke test `scripts/smoke_dataset.py`.

## Dataset v2 and rule engine 2.1 — 9 December 2026

- **New synthetic dataset (v2).** `data_pipeline/generate_data.py` rewritten patient-first: 50,011 patients (50,000 + 11 curated ground-truth patients) with names, coherent histories, skewed activity, realistic lab/genomic distributions, weekday/hour timing, a data-quality layer (missing/stale/contradictory/implausible), time-ordered ids, and exactly 1,000,000 events / 250,000 encounters / 100,000 notes. Deterministic (seed `20261111`). Design: `docs/DATA-SPEC.md`; measured results: `docs/DATA-PROFILE.md`.
- **Screenings are computed**, not random: 24,235 screenings (204,176 evidence rows) produced by the real rule engine over each patient's emitted records, with source pointers to the real event/genomic/note rows.
- **Rule engine 2.1** (`app/eligibility.py`): `lte` operator and per-field plausibility bounds (the old 0–5 cap would have rejected platelets and WBC). **New** `app/evidence.py` adapter shared by the generator and the future database layer.
- **Schema v2** (`data_pipeline/sql/schema.sql`): `patient.display_name/primary_diagnosis`, `trial.protocol_code`, `eligibility_criterion.max_age_days`, `screening_result.engine_version/as_of`; partial diagnosis index and new cohort indexes. Loader stores empty values as `NULL` and gains a guarded `--reset-schema`.
- `profile_data.py` audits the CSVs and writes `docs/DATA-PROFILE.md`; `import_clinicaltrials.py` now writes reference-only output to `output-reference/`.
- Tests: 75 → 107 (`test_evidence.py`, `test_dataset.py`, new engine cases).
- Loading v2 into Supabase and the application changes followed in the next release (above).

## Repository reorganization — 9 December 2026

- Consolidated the repository into the single final application: removed the midterm Streamlit prototype, its notebooks, sample data, pitch/submission documents and mock-ups (kept the ER diagram, now `docs/images/er-diagram.png`, and the course brief in `requirements/`).
- Flattened the former `FinalProject/TrialMatch-AI-Company-Package/` nesting to the repository root; removed macOS archive metadata, a Mac/Linux `.venv` and bytecode caches.
- Moved install guide to `docs/guides/`, reports to `docs/reports/`, audit evidence JSON into `docs/evidence/`, and this log to the repository root.
- Added project documentation: root README, `docs/` (architecture, database, API, Supabase setup, operations, security, development, user guide, Windows install guide) and a README in each folder.
- Fixed `.env.example` (stray literal `\n` text), the pipeline README (a non-existent `--schema-only` flag), and `.gitignore` (secrets, runtime state, generated CSVs).
- Made two tests portable to Windows (explicit UTF-8 reads; close SQLite connection before renaming). Application code unchanged; 75 tests pass.

## 2.0.0 — 6 November 2026

- Replaced the published shared password and browser-side authentication with backend accounts, salted scrypt password verification, session hashes, expiration, HttpOnly/SameSite cookies, CSRF checks, throttling and password changes.
- Enforced backend CRC/PI/admin permissions, role-change session revocation, administrator self-demotion protection and controlled workflow transitions.
- Added Supabase PostgreSQL as the default persistent backend via a private schema and parameterized driver. No silent fallback. The initial project's Supabase URL/API-key connectivity probe was not a persistence integration. Existing public starter tables remain untouched; migration of any external records is not performed.
- Added explicitly selected SQLite synthetic test mode with foreign keys, transaction rollback and atomic uniqueness checks; tests do not certify the unconnected Supabase project.
- Persisted screening and protocol snapshots, deterministic results, human evidence reviews, version-controlled state transitions, rationale and reviewer identity, decisions and append-only hash-linked audit records.
- Replaced patient-ID-based copied criteria and permissive prose matching with conservative per-patient structured evidence checks. Unsupported trial protocols, missing fields, stale/future/contradictory evidence stay UNKNOWN. Original seed statuses were reinitialized because their evidence and readiness claims were inconsistent; the uploaded ZIP contained no user-entered persistent records.
- Retained the original seven illustrative AML-204 criteria. Other sample protocols now disclose unavailable criteria instead of presenting copied AML-204 rules. Preserved all five synthetic patients and all four synthetic trial entries.
- Blocked coordinator outreach authorization and PI approval with unresolved FAIL/UNKNOWN results. Added PI source-evidence review with before/after history. Human review remains an unverified assertion until independently qualified.
- Fixed Copilot functions nested in logout. Copilot selectors track chart/dossier context; model answers remain unverified text. Offline, disabled or malformed model output produces explicit HTTP 503. Deterministic analysis is labeled separately. Clinical Copilot is denied to administrators on the backend and hidden across admin pages.
- Removed backend source exposure through the `/static` mount, published patient seed data from frontend assets, inline event execution, raw HTML interpolation of server strings, arbitrary model context submission and raw exception responses. Added CSP, security headers, JSON/body limits and formula-safe audit CSV export.
- Corrected synthetic patient timelines, fabricated candidate counts, empty search/dossier states, criterion completeness denominator, misleading service indicators and pipeline checks.
- Replaced automatic privileged installers/public sharing with loopback foreground startup, generated private accounts, pinned dependencies and clear startup errors. Preserved optional Cloudflare sharing as an explicit synthetic-only script. Added executable Mac Finder launcher and a permission-independent Terminal command.
- Added automated clinical/API/security/concurrency/backup tests, Chromium workflow/Copilot checks, dependency advisories scan, reports, inventory, setup and recovery guidance. Original test claims are preserved as historical documentation only.

Live Supabase access and recovery, clinical model quality validation, Quick Tunnel sharing and native macOS/Windows execution remain unverified. No compliance certification or production release approval is asserted.

- Executed official Ollama 0.40.15 and the configured Llama 3.1 8B model. Reproduced real 45-second timeouts; reduced duplicated context, raised/configured timeouts, and verified real Copilot responses on all 11 clinical pages. Added installed-service startup and explicit `--setup-ai` model download.
- Added the requested interactive administrator dashboard using persisted counts, date and activity filters, daily drilldowns, role filters, health cards and optional refresh. Fixed a mobile layout defect exposed by real-browser testing.

- Added an explicit --demo launcher and Start-Demo.command so Supabase configuration can be deferred without silently changing the intended database backend.
