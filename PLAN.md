# PLAN — make TrialMatch AI work on the full 50,011-patient dataset (steps 3–7)

This plan continues [docs/DATA-SPEC.md](docs/DATA-SPEC.md) §11. Steps 1 (spec) and 2 (generator, CSVs, profile) are done.
It is executed by the `run-plan` skill and judged by the `verify-step` skill (`.claude/skills/`). Status, evidence and decisions are kept in [PROGRESS.md](PROGRESS.md).

**Goal (user requirement):** every one of the 50,011 synthetic patients, and every part of their record, can be **browsed**, **screened against any trial** and **discussed with the Copilot** in the running app, on Supabase.

**Approval:** the user approved all steps 3–7 on 9 Dec 2026, including the destructive reload of `trialmatch_project` and writes to `trialmatch_app` (new workflow records and append-only audit rows).

## Ground rules (apply to every step)

1. Never print or commit credentials. `.env` stays git-ignored. Don't commit or push; the user handles git.
2. Never touch `trialmatch_app` DDL, and never delete audit rows: they're append-only.
3. Tests may be added. Existing tests may not be weakened, skipped or deleted. A test may only change where the behavior change is intended *and* listed in this plan, for example `/api/clinical/*` now needing a sign-in.
4. Nothing may be hard-coded to satisfy a check, such as a fixed patient list or canned evaluation results. Results must come from the database and the rule engine.
5. **Dataset as-of date.** Dataset patients are evaluated as of **2026-12-01** (`DATASET_AS_OF`, decision D4), not today's date. That keeps live results identical to the precomputed screenings and to the curated expectations.
6. Keep the rule engine conservative. Missing, stale or contradictory evidence must stay `UNKNOWN`.
7. Every new endpoint returning patient-level data needs a clinical role (`crc` or `pi`) and writes an `access` audit entry.
8. Python commands run in the scratch venv (`…/scratchpad/venv/Scripts/python.exe`), which has the pinned requirements and pytest.

## Identifiers used across steps

| Thing | Id in the dataset (`trialmatch_project`) | Id in the workflow (`trialmatch_app`) |
|---|---|---|
| Patient | `patient_id` (BIGINT, e.g. `90001`) | MRN string `TM-00090001`, stored as a patient **snapshot** row |
| Trial | `trial_id` (BIGINT) / `protocol_code` (e.g. `AML-204`) | `protocol_code`, stored as a trial snapshot row |

The legacy demo patients `p1`–`p5` and their single existing screening stay as historical workflow records. They aren't deleted.

---

## Step 3 — Load dataset v2 into Supabase

**Depends on:** step 2 (done). **Touches:** Supabase `trialmatch_project` (destructive), `data_pipeline/validate_data.py`, docs.

| # | Task | Done when |
|---|---|---|
| 3.1 | Pre-flight, read-only: record the database size, the `trialmatch_project` row counts, the `trialmatch_app` counts and a `SELECT 1` round-trip latency (median of 5) in PROGRESS.md. | The PROGRESS.md 3.1 entry has all four numbers. |
| 3.2 | Generate a 1 % dataset into `data_pipeline/output-smoke/`. Run `load_postgres.py --input data_pipeline/output-smoke --reset-schema trialmatch_project`, which drops v1. Then run `validate_data.py --manifest data_pipeline/output-smoke/manifest.json`. | `validate_data.py` exits 0. In SQL, `SELECT count(*) FROM trialmatch_project.patient` = 511 and `patient.display_name` exists. |
| 3.3 | Extend `validate_data.py` (spec §9). Orphan checks cover **every** foreign key (16). Add checks for chronology (events before registration or after death = 0), the curated outcomes, the database size, and `--json` output. | It fails on a deliberately broken manifest count (shown by a test or demo run), and passes on the real load. |
| 3.4 | Full load: `load_postgres.py --truncate`, one transaction, then `validate_data.py`. | `validate_data.py` exits 0: all 12 counts equal `output/manifest.json`, 16/16 FK orphan checks = 0, chronology = 0, curated 11/11 match `expected_outcomes.json`, database size < 450 MB. |
| 3.5 | Clean up `output-smoke/`, record the final database size and load time, and update `docs/SUPABASE-SETUP.md` ("current state" = v2 loaded). | `output-smoke/` is gone. SUPABASE-SETUP no longer says the database holds v1. |

**Verification for step 3:** re-run `validate_data.py` (exit 0). Independently count `patient`, `clinical_event` and `screening_result` in SQL and compare them with the manifest. Check that `trialmatch_app` counts are unchanged from 3.1.

---

## Step 4 — Backend: dataset access layer, API, workflow integration

**Depends on:** 3 for the live checks. The offline parts only need step 2. **Touches:** `app/clinical_data.py` (rewrite), `app/evidence.py` (lab units), `app/main.py`, new `data_pipeline/build_sqlite.py`, new tests.

### 4.1 Dataset access layer (`app/clinical_data.py`)
- The backend comes from `PROJECT_DATABASE_URL`: `postgresql://…` (Supabase) or `sqlite:///<path>` (offline tests and demos). For Postgres, a small thread-safe pool of read-only connections (`default_transaction_read_only`, `search_path=trialmatch_project`, broken connections discarded). Rows are normalized to plain Python types (str timestamps, float values, bool flags).
- Functions:
  - `status()`
  - `list_patients(q, diagnosis, sex, age_min, age_max, after, limit)` → `{patients, total, next_after}`: keyset pagination on `patient_id`. `q` matches name (case-insensitive), MRN prefix or exact id.
  - `patient_chart(pid)`: demographics, counts, computed evidence, latest labs with units, lab trends (last 12 per lab), medications, diagnoses, procedures, genomics, last 25 encounters (with facility and provider names), last 10 notes, precomputed screenings.
  - `patient_events(pid, type, before, limit)` and `patient_notes(pid, before, limit)`: page through the **entire** history.
  - `list_trials(q, status)` and `trial(code)`: trial plus structured criteria.
  - `evidence_for(pids)`: batched (one query per table), using `app/evidence.build_evidence` at `DATASET_AS_OF`.
  - `evaluate(pid, code)`: per-criterion results with source table and id.
  - `candidates(code, after, scan, outcome, include_deceased)`: the population is the patients whose `primary_diagnosis` and age (from date of birth) can satisfy the trial's diagnosis and age criteria, deceased excluded by default. Keyset scan of `scan` patients (max 250), each evaluated live, filtered by outcome, returns `{rows, scanned, population, next_after}`.
  - `precomputed(code, status, after, limit)`: rows from `screening_result`.
- **Done when:** the unit tests in 4.4 pass.

### 4.2 Offline dataset backend: `data_pipeline/build_sqlite.py`
- Builds a SQLite copy of `trialmatch_project` from any CSV directory (same tables and columns, empty → NULL, the same indexes), so tests and offline demos run on real generated data.
- **Done when:** `python data_pipeline/build_sqlite.py --input <1% dir> --out <file>` creates a database whose 12 table counts equal that manifest. This is asserted in a test.

### 4.3 API (`app/main.py`)

| Method & path | Role | Audit |
|---|---|---|
| `GET /api/clinical/status` | any signed-in user | — |
| `GET /api/clinical/patients` | crc, pi | `Dataset directory searched` |
| `GET /api/clinical/patients/{id}` | crc, pi | `Dataset patient chart accessed` |
| `GET /api/clinical/patients/{id}/events`, `/notes` | crc, pi | `Dataset patient history accessed` |
| `GET /api/clinical/patients/{id}/evaluate?trial=CODE` | crc, pi | `Dataset eligibility evaluated` |
| `GET /api/clinical/trials`, `/trials/{code}` | crc, pi | — (no patient data) |
| `GET /api/clinical/trials/{code}/candidates` | crc, pi | `Dataset candidate search` |
| `GET /api/clinical/trials/{code}/screenings` | crc, pi | `Dataset screening queue accessed` |

- All query parameters are bounded: `limit` ≤ 200, `scan` ≤ 250, `q` ≤ 80 characters. Unknown ids → 404. Dataset not configured → 503 with a clear message.
- **Workflow integration:** `POST /api/screenings` also accepts `{patient: "TM-000xxxxx", trial: "<protocol_code>"}` for dataset records. It writes a patient snapshot (evidence frozen at creation) and the dataset trial definition into `trialmatch_app`, then evaluates at `DATASET_AS_OF`. When a dataset trial replaces a legacy trial payload with the same code (for example `AML-204`), it writes an audit entry recording the previous `protocol_version`. The rest of the workflow (CRC review → escalation → PI decision, the evidence resolution, the hash-chained audit) is unchanged.
- `/api/health` and `/api/state` keep their behavior.

### 4.4 Tests (`tests/test_clinical_api.py`, session fixture = 1 % dataset generated and built with `build_sqlite.py`)
1. Anonymous → 401 on every `/api/clinical/*`. Admin → 403 on patient-level endpoints. Admin → 200 on status.
2. Pagination: walking every page with `after` returns each of the 511 patients exactly once, and `total` = 511. Filters (diagnosis, sex, age range, name, MRN prefix) return only matching rows, checked against a direct SQL count.
3. The chart for a curated patient contains non-empty labs, encounters, notes, genomics and evidence. `events` paging returns exactly the patient's event count from the CSV.
4. **Consistency:** for **every** precomputed `(patient, trial)` pair in the 1 % dataset, the live `evaluate` statuses equal the `screening_evidence` rows. All 11 curated patients equal `expected_outcomes.json`.
5. **Candidate-population recall:** for AML-204, an engine run over all 511 patients finds no `POTENTIAL_MATCH` or `REVIEW_REQUIRED` patient (alive) outside the candidate population. Scanning the whole population returns consistent statuses.
6. Workflow: a CRC creates a screening for `TM-00090001` × `AML-204`. Then a snapshot exists, the statuses are all PASS, the audit chain stays valid, and the full CRC → PI → `APPROVED_FOR_CONTACT` path works. A duplicate gives 409.
7. Bad input: `limit=0/201`, an over-long `q`, an unknown id or code, and SQL-looking text in `q` (treated as plain text) → 422, 404 or an empty result. Never a 500.
8. Audit entries are written for each audited endpoint.

**Done when:** the full `pytest` suite passes (new and existing tests). On **Supabase**, the read-only script `scripts/smoke_dataset.py` reports:
- `total` = 50,011;
- 11/11 curated outcomes match;
- live evaluation equals the precomputed results for a random sample of 200 pairs (100 %);
- median chart latency < 2.5 s and median candidate scan (100 patients) latency < 6 s over 5 runs.

---

## Step 5 — UI: patient browser, full chart, trial search and candidates

**Depends on:** 4. **Touches:** `app/index.html`, `app/app.js` (CSP stays strict: no inline handlers, all output escaped).

| # | Task | Done when |
|---|---|---|
| 5.1 | **Patients page** (CRC, plus a PI patient search on the PI chart page): server-paged directory over the dataset. It has a search (name, MRN, id), diagnosis, sex and age filters, a "N of 50,011" counter, and Previous/Next paging. The search runs on Enter or button click, not on every keystroke. If no dataset is configured, it falls back to the legacy list. | In the browser check, the counter shows the total, and searching a curated name finds that patient. |
| 5.2 | **Patient chart** (dataset): a header with name, MRN, age, sex, diagnosis and deceased badge; an evidence summary (as-of date); latest labs with units and dates; lab trends; medications; diagnoses; procedures; genomics; encounters; notes; **Load more** for the full event and note history; precomputed screenings; and an "Evaluate against trial…" selector showing per-criterion results with sources. Workflow patients (`TM-…`) open the same chart. | In the browser check, the chart for 90001 shows labs, genomics, notes and an all-PASS evaluation against AML-204. Load more appends events. |
| 5.3 | **Trials page**: the 100 dataset trials (search, status filter) and a criteria modal. **Find candidates** view: population size, "Scan next 100", an outcome filter, ranked rows with pass/fail/unknown counts, and a "Start CRC review" button that calls `POST /api/screenings`. Also a **Pre-screened** tab from `screening_result`. | In the browser check, AML-204 → scan → rows appear. "Start CRC review" for a POTENTIAL_MATCH row creates a queue entry, and the dossier opens with criteria and evidence. |
| 5.4 | **Start-screening modal**: the patient picker becomes a server search over the dataset; the trial picker lists dataset trials. | In the browser check, the modal finds a patient by name and creates a screening. |
| 5.5 | Static and package checks. | `test_package.py` passes (unique ids, no inline handlers), `node --check app/app.js` passes, and there are no console errors in the browser check. |

**Browser check:** `tests/browser_dataset.py` (Playwright, Chromium) runs the app locally in `sqlite_demo` workflow mode against a 1 % SQLite dataset. It drives 5.1–5.4 as CRC, then signs in as PI to approve, and writes a JSON report plus screenshots to `docs/evidence/`. If Playwright can't be installed, the fallback is the same flow at the HTTP level plus `node --check`, and that's recorded as a limitation.

**Done when:** the browser check report shows every scenario as PASS with zero page errors, and the full pytest suite passes.

---

## Step 6 — Copilot on database context

**Depends on:** 4 (API) and 5 (panel UI). **Touches:** `app/main.py` (`ai_context`, `analyze`, `ask`), `app/app.js` (AI panel).

| # | Task | Done when |
|---|---|---|
| 6.1 | `ai_context` resolves dataset patients (`TM-…` or a numeric id) and dataset trials without writing snapshots. Rate limit and audit are unchanged. | Test: `/api/ai/analyze` for 90001 × AML-204 returns 7 PASS. For curated 90003 it returns exactly its expected statuses. |
| 6.2 | Compact context builder: demographics, diagnosis, the latest value and date for each lab, ECOG, genomics, the top medications, the last 3 notes (truncated) and the criterion results, capped at 12,000 JSON characters (≈ 3k tokens, which fits `num_ctx` 4096). | Test, with the model mocked: the payload sent to `ollama_generate` includes the patient's latest creatinine value and stays ≤ 12,000 characters, for the busiest patient as well. |
| 6.3 | Safety unchanged: the refusal patterns, the "UNVERIFIED AI-GENERATED TEXT" label, the audit hash of the answer, admin 403, and 503 when Ollama is unavailable. | The existing AI tests pass unchanged. A new refusal test uses a dataset patient. |
| 6.4 | AI panel UI: the patient selector follows the open chart or dossier and has a search box (server search). The trial selector lists dataset trials. | In the browser check, opening the chart of 90001 preselects it in the panel, and Analyze shows 7 PASS. |

**Done when:** pytest passes and the step 5 browser check (extended with 6.4) passes. Ollama isn't installed on this machine, so live model answers are verified only with the mock. That's recorded as a limitation.

---

## Step 7 — Benchmarks, documentation, final verification

**Depends on:** 3–6.

| # | Task | Done when |
|---|---|---|
| 7.1 | Extend `benchmark.py` with the app's real queries: directory name search, MRN prefix, patient chart events, candidate population scan, evidence batch fetch, a genomic cohort and the precomputed screening queue. Add a `--compare-indexes` mode that re-runs each query in the same session with `enable_indexscan/enable_bitmapscan/enable_indexonlyscan = off`. It's non-destructive: no index is dropped. Add `--json` output. | Running it on Supabase writes `docs/reports/benchmarks-v2.json`, and every query shows median times with and without indexes. |
| 7.2 | Write `docs/BENCHMARKS.md`: the method, a results table, plan excerpts and an interpretation. | The file exists and its numbers match the JSON. |
| 7.3 | Documentation: README (status table, run instructions), ARCHITECTURE (data flow, dataset layer), API.md (new endpoints), USER-GUIDE (browser, chart, candidates, Copilot), DATABASE, SUPABASE-SETUP, SECURITY (dataset endpoints authenticated and audited), DATA-SPEC §11 (steps done), tests/README, app/README, data_pipeline/README (build_sqlite), CHANGELOG, `.env.example` (`DATASET_AS_OF`, the sqlite URL option). | `grep` finds no stale claims ("not wired", "unauthenticated", "1.95 M", "holds v1"). Every endpoint in `main.py` appears in API.md. |
| 7.4 | Final verification: full pytest; `validate_data.py`; `smoke_dataset.py`; the browser check; a fresh-subagent review of the whole plan against PROGRESS.md. | Everything passes, and every step in PROGRESS.md is `done` (or `blocked` with a reason). |

---

## Step 8 — Connect a local Ollama model (`llama3.2:3b`) to the Copilot

**Added 2026-12-10 at the user's request.** Ollama 0.40.21 is now installed. The laptop runs models on the CPU only (i7-1260P, 16 GB RAM; Ollama ignores the Iris Xe integrated GPU), so the 3B model is used instead of the 8B default.

**Depends on:** 6. **Touches:**
- `.env`: only `AI_PROVIDER` and `OLLAMA_MODEL`; the file is never printed.
- a new `scripts/smoke_copilot.py`;
- `app/main.py`, only if a check below fails and a fix is needed;
- docs.

**Extra ground rules:**
- The end-to-end check runs its own app server, with the workflow store in a temporary SQLite directory. The dataset comes from `PROJECT_DATABASE_URL` (Supabase, read-only) when it's set, otherwise from the offline 1 % copy. So the check writes **nothing** to `trialmatch_app` on Supabase.
- The model's answers are judged against values read from the database. Nothing is hard-coded.

| # | Task | Done when |
|---|---|---|
| 8.1 | `ollama pull llama3.2:3b`. | `GET http://127.0.0.1:11434/api/tags` lists `llama3.2:3b`. |
| 8.2 | Set `AI_PROVIDER=ollama` and `OLLAMA_MODEL=llama3.2:3b` in `.env`: replace the lines if present, otherwise append them. | A script that prints only those two keys shows the expected values. No other `.env` line changes: the line count before and after differs only by the lines added. |
| 8.3 | Direct model check, outside the app: one `/api/chat` call with the app's options (`temperature 0`, `num_ctx 4096`, `num_predict 300`). | Non-empty `message.content`. Latency recorded. |
| 8.4 | Context fit: the app's worst-case context (the busiest patient × AML-204, with a 2,000-character question) must fit `num_ctx`. | For every request the app sends, the **full** prompt size, measured by replaying the identical request with `num_ctx` 8192 and `num_predict` 1, **plus `num_predict` (300) ≤ 4096**. A truncated prompt also reports a small `prompt_eval_count`, so the same request's own count isn't accepted as proof. The worst-case token density is included: a 2,000-character `Ω` question, escaped to 6 JSON characters per character, on the busiest patient (check g in `smoke_copilot.py`). If it isn't, raise `num_ctx` in `ollama_generate` (smallest power of two that fits), make it configurable through `OLLAMA_NUM_CTX`, and re-check. |
| 8.5 | `scripts/smoke_copilot.py`: an end-to-end run through the real app with the live model. It writes `docs/evidence/copilot-live.json`. | All of these pass: (a) admin `/api/system` reports `ai == "ready"` and `model == "llama3.2:3b"`; (b) the coordinator's `/api/ai/ask` for curated **90001 × AML-204** ("What is the latest creatinine value?") returns 200, `mode == "ollama"`, an answer starting with `UNVERIFIED AI-GENERATED TEXT`, and the answer contains the latest creatinine value read from that patient's chart through the API; (c) the busiest patient × AML-204 returns 200 within `OLLAMA_TIMEOUT_SECONDS` (no 503); (d) a treatment-recommendation question is still refused (`mode == "safety_refusal"`, the model not called); (e) the audit log of the temporary store holds a "Copilot response generated" entry naming `llama3.2:3b`, and the audit hash chain verifies. Exits 0 only if all pass. |
| 8.6 | Regression. | Full pytest passes with the same count as before (180) plus any tests added. `tests/browser_dataset.py` passes. |
| 8.7 | Docs: README status line, OPERATIONS (AI section: the hardware finding, the 3B model, measured latency), USER-GUIDE Copilot note, `.env.example` comment, tests/README or scripts/README entry for `smoke_copilot.py`, CHANGELOG. | The docs state the measured latency from `copilot-live.json`. No doc still says live answers on dataset context are untested. |

**Done when:** 8.1–8.7 all pass, and a fresh `verify-step` subagent returns PASS.

---

## Step 9 — Copilot progress indicator and rule-based "send for investigator review" prompt

**Added 2026-12-10 at the user's request.** The user chose the safer design: the one-click prompt is triggered by the **rule engine**, never by the model's text. It leads into the existing audited workflow, and "Human review required" stays.

**Depends on:** 8 (streaming builds on the live Ollama connection). **Touches:**
- `app/main.py`: new `/api/ai/ask/stream`; shared Ask preparation; a `rules` summary on Ask responses;
- `app/app.js`: a new module appended at the end;
- `app/index.html`: CSS only;
- tests, browser checks and docs.

**Extra ground rules:**
- The stages shown to the user must be the server's real processing steps, sent as they happen. No timed or invented progress.
- The prompt never offers "enroll", and never approves anything with one click. Investigator approval stays in the dossier with its own rationale.
- `/api/ai/ask` (JSON) keeps working unchanged, apart from an added `rules` field.

| # | Task | Done when |
|---|---|---|
| 9.1 | `POST /api/ai/ask/stream` returns NDJSON events. `stage` events come in processing order: `rules` (criteria run), `chart` (records read for the context), `model_reading` (prompt size), `model_writing` (first token). Then `token` events carry the answer text as the model writes it, and a final `done` event has the same fields as `/api/ai/ask` plus `rules: {pass, fail, unknown, total, engine}`. Failures inside the stream become an `error` event with `status` and `detail`. Access control, rate limit, refusal filter, `truncate:false`, `OLLAMA_NUM_CTX`, the `UNVERIFIED` label, the cut-off marker and the audit hash all behave exactly as in `/api/ai/ask`. | pytest, with mocked streaming Ollama: (a) event order is stages → tokens → done; (b) `done.answer` = "UNVERIFIED AI-GENERATED TEXT\n" + the concatenated tokens (+ the marker on `done_reason: length`); (c) the audit "Copilot response generated" hash = sha256 of the un-prefixed answer; (d) a refused question gives one `done` event with `mode: safety_refusal` and no model call; (e) context overflow gives an `error` event with status 422 and no "response generated" audit; (f) Ollama unreachable gives an `error` event with status 503; (g) admin → 403 and a question under 2 characters → 422 as plain HTTP errors; (h) `rules` matches the rule engine for 90001 × AML-204 (7/0/0). All existing tests still pass. |
| 9.2 | Panel progress UI under the Ask button: a spinner, a checklist of the stages received (finished ones ticked, the current one spinning), an elapsed-seconds counter, and the answer text appearing as tokens arrive. When the stream ends, the progress block shows "Done in N s" or the error. | `tests/browser_copilot_slow.py`, real Chromium with a fake streaming Ollama, all PASS: the spinner and at least 3 distinct server stage labels are shown in server order before the answer finishes; partial answer text is visible before the `done` event; the final text equals the full answer with the label; a 160 s answer is still displayed; the cut-off marker is shown; 0 page errors. |
| 9.3 | Rule-based review prompt at the bottom of the panel, after Ask or Analyze, **only** when every criterion of the selected patient × trial is PASS on the rule engine. **Coordinator:** "All N criteria pass on the structured rules. Send <patient> for investigator review on <trial>?" **Yes** creates the screening if needed and moves it AUTOMATED_MATCH → CRC_REVIEWED → PENDING_MD_REVIEW through the existing endpoints. The generated rationale names the basis (N/N PASS, engine, as-of date, "confirmed by the coordinator via the Copilot prompt"). Before moving the screening, it re-checks that the server-computed screening criteria are all PASS. **No** dismisses it and writes nothing. There's no prompt if any criterion is FAIL or UNKNOWN, or if the screening is already at PENDING_MD_REVIEW or later. **Investigator:** for a pending screening that passes everything, "Open the screening dossier to review?", which opens `pi-evidence` for it; approval stays a separate, explicit dossier action. | Browser check (new scenarios in `tests/browser_dataset.py`): (a) coordinator, 90001 × AML-204, Analyze → prompt shown → **No** → no screening exists; (b) Analyze again → **Yes** → the queue shows it as pending investigator review, and the audit holds 2 "Workflow transition" entries whose rationale names "7/7"; (c) a patient with any UNKNOWN or FAIL on AML-204 → no prompt; (d) investigator, the same pair → prompt → opens the dossier of that screening, and nothing is approved. pytest test: transitions with the generated rationale go through the existing role and workflow rules unchanged. |
| 9.4 | Regression, live check, docs. | Full pytest passes (186 + new). `browser_dataset.py` passes (9 + new scenarios). `browser_copilot_slow.py` passes. `scripts/smoke_copilot.py` gains check (i): the stream endpoint on the live model gives ≥ 3 stage events, ≥ 2 token events, and `done.answer` = label + tokens. It is run if free memory allows (≥ 4 GB); otherwise it's recorded as not run, with the reason. Docs updated: API.md (stream endpoint, `rules`), USER-GUIDE (progress, review prompt), ARCHITECTURE, CHANGELOG, tests/README. |

**Done when:** 9.1–9.4 pass, and a fresh `verify-step` subagent returns PASS.

---

## Dependencies

```
3 ──► 4 ──► 5 ──► 6 ──► 7
                  └──► 8 (Ollama, added 2026-12-10) ──► 9 (progress + review prompt)
      └──────────────► 7.1 (needs 3 only)
```

If a step is blocked, steps that don't depend on it continue. 4's offline parts (4.1, 4.2, 4.4 on SQLite) don't need 3, and 7.1 needs only 3.
