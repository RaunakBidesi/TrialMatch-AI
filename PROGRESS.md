# PROGRESS — execution log for PLAN.md
Last updated: 2026-12-10

| Step | Status | Done-when check | Verified |
|---|---|---|---|
| 3.1 | done | four pre-flight numbers recorded | n/a (read-only) |
| 3.2 | done | validate exit 0 on 1 % load; patient=511; display_name column exists | PASS (verifier, step 3) |
| 3.3 | done | validator fails on a broken manifest, passes on the real load | PASS (verifier, step 3) |
| 3.4 | done | validate exit 0: 12 counts, 16 FK, chronology 0, curated 11/11, size < 450 MB | PASS (verifier, step 3) |
| 3.5 | done | output-smoke removed; SUPABASE-SETUP states v2 | PASS (verifier, step 3) |
| 4 | done | full pytest green; smoke_dataset.py: total 50,011, curated 11/11, 200/200 live = precomputed, chart < 2.5 s, scan < 6 s | PASS (verifier, step 4) |
| 5 | done | browser check all PASS, 0 page errors; pytest green | PASS on re-verification (first FAIL fixed) |
| 6 | done | AI tests (analyze 7 PASS for 90001, curated 90003 exact, context ≤ 12,000 chars incl. latest creatinine); browser 6.4 | PASS on re-verification (first FAIL fixed) |
| 7 | done | benchmarks-v2.json + BENCHMARKS.md; docs grep clean; final verification | PASS (verifier + whole-plan review) |
| 8 | done | tags lists llama3.2:3b; .env keys set; full prompt + 300 ≤ num_ctx (replay-measured, incl. worst case); smoke_copilot.py (a)–(h) exit 0; pytest 180+; browser check; docs state measured latency | PASS (third verification; first two FAIL fixed) |
| 9 | done | stream tests (a)–(h); browser_copilot_slow progress checks; browser review-prompt scenarios (a)–(d); pytest + browser regressions; live check (i) if memory allows; docs | PASS (second verification; first FAIL fixed) |

## Step 3.1 — Pre-flight (read-only)
- Status: done (2026-12-09)
- Evidence:
  - `SELECT 1` round-trip median of 5: **22.8 ms**
  - Database size: **360.0 MB**; `trialmatch_project` tables: 348.8 MB
  - `trialmatch_project` (v1): patient 50,000 · encounter 250,000 · clinical_event 1,000,000 · clinical_note 100,000 · genomic_result 200,000 · trial 100 · eligibility_criterion 1,500 · screening_result 100,000 · screening_evidence 250,000 · facility 40 · provider 500 · app_user 200
  - `trialmatch_app` (must not lose rows): users 3 · sessions 1 · patients 5 · trials 4 · screenings 1 · decisions 0 · audit 10 · attempts 0

## Steps 3.2–3.5: load v2 into Supabase
- Status: done (2026-12-09). Verified **PASS** by an independent subagent running verify-step.
- 3.2: `generate_data.py --scale 0.01 --out data_pipeline/output-smoke`, then `load_postgres.py --input … --reset-schema trialmatch_project`. The v1 schema was dropped and committed, and the 1 % load finished in 2.7 s. `validate_data.py --manifest output-smoke/manifest.json` gave all checks OK, patient = 511, and the database fell to 15.5 MB.
- 3.3: `validate_data.py` was rewritten to cover counts (12), FKs (15 declared + 1 logical), consistency/chronology (8), curated (11) and size, with `--json`. Negative demo: a manifest copy with patient+1 makes it **exit 1** with `patient expected=512 actual=511 FAIL` (on 1 %), and the verifier reproduced this on the full data (exit 1, 47/48).
- 3.4: `load_postgres.py --truncate` loaded 1,830,530 rows in **114 s** in one transaction. `validate_data.py` gave **48/48 passed, exit 0**: all 12 counts equal the manifest, every orphan count 0, every consistency check 0, curated 11/11, **database 386.6 MB**. `trialmatch_app` is unchanged (users 3, sessions 1, patients 5, trials 4, screenings 1, decisions 0, audit 10).
- 3.5: `data_pipeline/output-smoke/` removed; SUPABASE-SETUP "current state" updated.
- Verifier notes applied:
  - validator connection now `autocommit=True`, so the read-only setting actually applies;
  - curated results matched by criterion text, not id;
  - FK comment corrected (15 declared + 1 logical);
  - chronology granularity (day level) documented;
  - 1 % recipe warns that it replaces the full load.
  - The remaining note about step-2 timestamps is listed under limitations.

## Step 4: backend (dataset layer, API, workflow)
- Status: done (2026-12-09). Verified **PASS** by an independent subagent: it re-ran the suite and the smoke test twice (the second run was 400/400 identical), evaluated all 23,955 alive patients the filter excludes for AML-204 on Supabase (all NOT_MATCH), and probed roles, SQL injection and the pool.
- Built:
  - `app/clinical_data.py`: Postgres pool or SQLite backend; directory, chart, event/note paging, trials, batched evidence, live evaluation, candidate search with a pre-filter, precomputed queue, snapshots, Copilot context.
  - `data_pipeline/build_sqlite.py`.
  - In `app/main.py`: nine `/api/clinical/*` endpoints (clinical roles + `access` audit; status needs only a sign-in); `POST /api/screenings` accepts `TM-########` × protocol code; Copilot resolves dataset records.
  - `LAB_UNITS` moved to `app/evidence.py` (single definition).
- Evidence:
  - `pytest`: **161 passed**: the 107 earlier tests plus 54 in `tests/test_clinical_api.py`.
  - Recall test across all 4 trials of the 1 % dataset: no alive non-NOT_MATCH patient outside the population; the populations (245/245/213/245 of 511) do narrow the scan.
  - Every one of the 150 precomputed pairs equals the live evaluation.
  - `scripts/smoke_dataset.py` on Supabase gave **7/7 PASS**:
    - total 50,011;
    - curated 11/11;
    - **200/200** live = precomputed;
    - chart median **0.31 s** (max 0.43 s, including the busiest patients);
    - candidate scan of 100 patients median **0.87 s** (max 7.62 s on the first call, which also counts the AML-204 population of 25,485 and is cached afterwards).
  - Report: `docs/evidence/smoke-dataset.json`.
- Attempts:
  1. The recall test failed: patient 5, coded with another diagnosis but with activity older than the 365-day window, gets diagnosis UNKNOWN (stale), not FAIL, so the pre-filter must not exclude them. Fix: exclude only when conflicting evidence is fresh. The test then passed and was widened to all trials; an unjustified exemption I had added was removed after checking it wasn't needed.
- Verifier notes applied:
  1. `after` is bounded to the BIGINT range (an overflow used to give a 500 on SQLite; now 422).
  2. NUL and control characters in `q`, `before` and `trial` → 422.
  3. New validator check, "coded diagnosis group != primary_diagnosis" (0 on Supabase; 49/49). It guards the pre-filter's data assumption.
  4. The pool caps concurrent connections at 8 and keeps connections that are healthy after non-driver errors.
  5. `sex=Other` is accepted (519 patients).
  
  Regression tests were added. Suite: **167 passed** at that point, and the smoke test still gave 7/7.
- Not changed: note 8. `ai_context` holds the app write transaction while it reads the dataset. That's acceptable at this scale; it's listed under limitations.

## Step 5: UI (directory, chart, trials, candidates, start-screening)
- Status: done (2026-12-09). The first verdict was FAIL; after the fixes the re-verification was **PASS**. The verifier injected HTML into every dataset text field and status, then drove every view in Chromium: 0 injected elements.
- Built:
  - `app/app.js`: a dataset module appended. It's active when `/api/clinical/status` answers; otherwise the legacy views are used. Every value is escaped with `h()`.
  - `app/index.html`: containers, a `pi-patients` page, a `crc-candidates` page, trial statuses, the Copilot search box, small CSS.
  - `tests/browser_dataset.py`: Playwright with Chromium. It runs its own uvicorn server on a temporary SQLite workflow store plus a 1 % dataset, with AI disabled.
- Evidence:
  - `node --check app/app.js` OK.
  - `tests/browser_dataset.py`: **8/8 scenarios PASS, 0 page errors, 0 unexpected failed requests, 0 other console errors**. Report: `docs/evidence/browser-dataset.json`; six screenshots in `docs/evidence/browser-dataset/`.
  - Scenarios:
    - directory: 511 total, Next/Previous, diagnosis filter, name search;
    - chart: labs, genomics, notes, AML-204 evaluation 7 PASS;
    - complete history: busiest patient (600 events), Load more to 100, LAB filter;
    - trials: criteria modal, full population scan (245) to "fully scanned", Potential-match filter, Start CRC review → dossier with 7 criteria;
    - pre-screened view;
    - start-screening modal with server search for "Tessa", then review and escalation;
    - PI directory (511) and PI approval.
  - Screenshots checked by eye (chart and candidates).
- Attempts:
  1. `wait_for_function` with a string is blocked by the app's CSP (`script-src 'self'`). That's correct app behavior, so the harness was fixed to use a locator wait.
  2. A stray `select_option` on the hidden candidates page timed out. It was a script bug and was removed.
  3. One console error was a 401 from the app's anonymous `/api/auth/me` probe before sign-in (pre-existing design). The harness now records every failed request with its URL and status, and allows only that probe before sign-in.
- UI bug found and fixed before testing: the event dispatcher only parses unsigned numbers, so `dirPage(-1)` would have arrived as `1`. The pagers now use `'prev'`/`'next'`.

## Step 6: Copilot on database context
- Status: done (2026-12-09). The first verdict was FAIL; after the fixes the re-verification was **PASS**. The verifier ran 511 patients × 4 trials × 7 question shapes: the largest payload was 11,999 characters.
- Built:
  - In `app/main.py`: `ai_context` resolves dataset patients without writing snapshots; `analyze` and `ask` evaluate as of the dataset date; `ask` builds a compact database context (`clinical_data.copilot_context`) trimmed by `fit_context` to ≤ 12,000 JSON characters; the safety patterns, label, audit hash and 503 behavior are unchanged.
  - AI panel: patient search, the selected patient follows the open chart, dataset trials are listed.
- Evidence:
  - `tests/test_copilot_dataset.py`: **9 passed**:
    - analyze for 90001 gives 7 PASS;
    - all 11 curated patients match;
    - analyze creates no workflow rows;
    - the `ask` payload includes 90001's latest creatinine value and date from the database and is ≤ 12,000 characters, also for the busiest patient;
    - `fit_context` trims an oversized context;
    - a refusal returns without calling the model;
    - admin gets 403, an unknown patient 404, a disabled model 503;
    - the Copilot answer is audited with a hash and the audit chain stays valid.
  - Browser scenario 6.4 PASS. Full suite: **176 passed**; the dataset fixtures were moved to `conftest.py` so the 1 % dataset is built once per session.
- Limitation: Ollama isn't installed here, so model answers are checked only with the mock.

## Verification of steps 5 and 6: first verdict FAIL (independent subagent), fixes applied
- **Step 5, FAIL.** `screening_result.screening_status` values outside the vocabulary fell through to the legacy `pill()`, which rendered them unescaped. That's HTML injection; CSP blocks scripts, but it violates "all output escaped". **Fix:** the dataset `pill()` now escapes every value and keeps the legacy colour classes. New browser scenario "5.5 status pills escape values outside the known vocabulary". The PROGRESS claim "every value is escaped" is now true.
- Step 5 notes also handled:
  - `/api/clinical/status` returns `{configured:false}` (200) when no dataset is set, so legacy mode no longer logs a 503 on sign-in.
  - The browser check allows at most one pre-login `/api/auth/me` probe.
  - The Copilot option label is refreshed once the chart has loaded (it used to read "TM-… · TM-…").
- **Step 6, FAIL.**
  1. The 12,000-character cap wasn't enforced on the whole payload: a 2,000-character non-ASCII question reached about 15.7k characters. **Fix:** `fit_context` trims the less important context first, then shortens the question (`question_truncated: true`), and returns 422 if it still can't fit. New test with a 2,000-character `Ω` question on the busiest patient.
  2. Numeric dataset ids weren't resolved. **Fix:** with a dataset configured, `90001` resolves to `TM-00090001` in the workflow and the Copilot. New test.
- After the fixes:
  - pytest **178 passed**;
  - browser check **9/9 PASS**, 0 page errors, 0 unexpected failed requests;
  - `node --check` OK.

## Step 7: benchmarks, documentation, final verification
- 7.1: `benchmark.py` was rewritten around twelve application queries. `--compare-indexes` disables index access with `SET LOCAL` (non-destructive, 60 s cap per run), and `--json` writes a report. Supabase run: `docs/reports/benchmarks-v2.json`.
  - Attempt 1 crashed on a statement timeout: the candidate pre-filter without indexes. The fix records a bounded timeout instead of crashing; that is a real result, not an error.
- 7.2: `docs/BENCHMARKS.md` is generated from the JSON, so the numbers match it. A self-review caught two wrong claims, both fixed before verification:
  - `directory_by_diagnosis` really uses `patient_pkey`, so the table now shows the index the planner actually used;
  - "small tables gain little" contradicted the measured ratios.
  
  Headline: a chart's history takes 0.35 ms of server time with indexes vs 53.7 ms without. The candidate pre-filter takes 0.37 s with indexes and doesn't finish within 60 s without them.
- 7.3: updated README (status, quick start, repository map), API.md (all 28 routes listed), ARCHITECTURE (dataset access layer, design decisions), USER-GUIDE, DATABASE, SUPABASE-SETUP, SECURITY, OPERATIONS, DATA-SPEC (§11 all done), CHANGELOG, tests/README, app/README, data_pipeline/README (build_sqlite, offline copy, validator, benchmarks), scripts/README, requirements/README, docs index and `.env.example` (`DATASET_AS_OF`, sqlite option). A grep for stale claims (outside PLAN/PROGRESS/CHANGELOG history) comes back clean.
- 7.4 own run:
  - pytest 178 passed;
  - `validate_data.py` **49/49, exit 0**;
  - `smoke_dataset.py` **7/7** (chart median 0.32 s, scan median 0.38 s, 200/200 identical);
  - browser check 9/9;
  - no `.env`, SQLite or CSV files untracked for commit.

- Step 7 verified **PASS**. The verifier re-ran the benchmark, matched all 12 BENCHMARKS.md rows to the JSON, and reproduced validate 49/49, smoke 7/7, browser 9/9 and pytest 178.
- Closing notes from the final review, applied:
  - The Copilot question is trimmed to the longest prefix that fits (binary search on the escaped length). Emoji questions used to be cut to empty; a question shorter than 2 characters now gets 422.
  - Patient-id digits are matched as ASCII only.
  - Docs fixed: tests/README "Not covered", the docs/evidence index, cold-cache wording in BENCHMARKS, the Copilot status line in README, numeric ids in API.md.
  - Two tests added. **Final suite: 180 passed.**

## Step 8: connect local Ollama `llama3.2:3b`
- Status: in_progress (started 2026-12-10)
- Pre-work:
  - Ollama 0.40.21 installed with the official `install.ps1`; I read the script first. It downloads `OllamaSetup.exe`, checks the Authenticode signature for "Ollama Inc." and installs per user.
  - Server log: `inference compute library=cpu total=15.7 GiB available=3.1 GiB`, and "dropping integrated GPU" for the Iris Xe.
- Done-when tightened before the work (8.4): the plan first accepted "`prompt_eval_count` < 4096". That proves nothing, because a truncated prompt also reports a small count. It now requires the *full* prompt size, measured by replaying the identical request with `num_ctx` 8192 and `num_predict` 1, plus 300 answer tokens ≤ `num_ctx`. It also requires a worst-case-density question (check g).
- **8.1 PASS.** `/api/tags` lists `llama3.2:3b` (2.02 GB).
- **8.2 PASS.** `.env` now has `AI_PROVIDER=ollama` and `OLLAMA_MODEL=llama3.2:3b`. The edit script printed only these keys, and the other lines are byte-identical (7 → 9 lines). A third key was added later, see D-8.
- **8.3 PASS.** A direct `/api/chat` call returned a correct one-sentence answer in 6.6 s, including the 3.7 s model load. Generation is 18.5 tokens/s.
- **8.4: FAIL found, then fixed.**
  - Attempt 1 (diagnosis): the first `smoke_copilot.py` run passed 6/6, but its largest payload was only 7,144 characters, so the worst case was never exercised. I added check (g): a 2,000 × `Ω` question, where JSON escapes each character to 6 characters.
  - Result: an 11,996-character payload of **6,848 tokens** against `num_ctx` 4096. Ollama returned 200 with `prompt_eval_count` **2,050**: it silently dropped about two thirds of the prompt.
  - Reproduced directly: without `truncate`, 200 and 2,050 tokens; with `truncate:false`, HTTP 400 "request (7990 tokens) exceeds the available context size (4096 tokens)".
  - Measurement fix along the way: the first version of the replay probe ran *before* replying to the app. That forced model reloads and added time to the app's wait, making (c) look like a 120 s timeout. The probe now runs after the server stops.
  - **Fix (`app/main.py`):**
    - `ollama_generate` sends `truncate: false`;
    - `num_ctx` comes from `OLLAMA_NUM_CTX` (default **8192**, the smallest power of two above 6,848 + 300; range 2048–131072, otherwise fail closed);
    - Ollama's context-overflow 400 becomes HTTP **422**, "…longer than the model context window… Shorten the question", with no "response generated" audit entry.
  - New tests in `test_api.py`: `test_ollama_request_never_truncates_and_uses_configured_window` and `test_prompt_longer_than_context_is_422_and_not_audited_as_answered`.
- **8.5 PASS: `scripts/smoke_copilot.py` 7/7, exit 0.** Dataset: Supabase, read-only; workflow store in a temporary SQLite directory, so nothing was written to Supabase.
  - (a) ai=ready, model=llama3.2:3b;
  - (b) 90001 × AML-204, "What is the latest creatinine value?" → "The latest creatinine value is 1.0 mg/dL, as recorded on November 23, 2026." The chart API says 1.0 mg/dL on 2026-11-23. 46.3 s;
  - (c) busiest patient 16728, 2,000-character question → 200 in 89.2 s;
  - (d) enrollment question refused, 0 model calls;
  - (e) 3 "Copilot response generated" entries naming llama3.2:3b, chain valid;
  - (g) Ω worst case → 200 in 191.5 s, 6,848 + 300 ≤ 8,192;
  - (f) full prompt sizes 1,695 / 2,240 / 6,848 tokens, all fit 8,192.
- **8.6 PASS.** pytest **182 passed** (180 + 2 new); `tests/browser_dataset.py` 9/9, 0 page errors.
- **8.7 done.** Updated:
  - README (status row, test count), OPERATIONS (config rows `OLLAMA_NUM_CTX` and timeout, measured-latency section), API.md (422), USER-GUIDE (1–3 min on CPU), INSTALL-MAC, `.env.example` (3B and `OLLAMA_NUM_CTX` comments), DATA-SPEC §11 row 6, DEVELOPMENT, tests/README (Not covered → `smoke_copilot.py`), scripts/README (new row), CHANGELOG (new entry).
  - A grep finds no remaining "model mocked / Ollama not installed" claims outside history.
- **First verification: FAIL** (independent subagent). It confirmed the connection, grounding, the truncation fix (its own probe: an isolated app with `OLLAMA_NUM_CTX=2048` → 422 with no "response generated" audit entry) and clean integrity. Required fixes:
  1. **Check (b) was vacuous.** For creatinine 1.0 the accepted strings were {"1.0", "1"}, so "2.3 mg/dL (record 1 of 3)" would have passed. **Fix:** only numbers written directly before "mg/dL" count, compared numerically, and all of them must equal the chart value. The verifier's counterexamples now fail and the real answer passes; I checked offline.
  2. **Answers were cut silently.** At `num_predict` 300 (done_reason "length", seen on the busiest-patient answer) the answer stopped mid-text with no sign. **Fix (`app/main.py`):** when Ollama reports `done_reason == "length"`, the answer ends with the visible `ANSWER_CUT` marker, and the response has `answer_truncated: true`. New test `test_answer_cut_at_length_limit_is_labelled`; new smoke check (h). README's false "nothing is truncated" was reworded.
  3. **The PROGRESS Summary** still said live answers were untested. Fixed.
  - Notes also handled: stale "4,096-token" docstrings and DATA-SPEC text; ARCHITECTURE now describes the 422 and `answer_truncated`; API.md documents `answer_truncated`; the README latency range now includes the worst case.
  - Timings are now reproducible. The script unloads the model before each timed question, so every run measures a cold start. The verifier's warm run had shown 3 / 38 / 8 s because of Ollama's prompt cache.
- After the fixes:
  - `smoke_copilot.py` **8/8**, exit 0, against Supabase read-only. Cold timings 44.6 / 90.1 / 215.9 s; done_reason [stop, length, stop] → answer_truncated [False, True, False]; full prompt sizes 1,695 / 2,240 / 6,848 tokens ≤ 8,192 − 300.
  - pytest **183 passed**;
  - browser check 9/9;
  - `node --check` OK.
  - The docs' latency figures (45 / 90 / 216 s) were regenerated from `docs/evidence/copilot-live.json`.
- **Second verification: FAIL** (independent subagent). It confirmed fixes 1–3, smoke 8/8 (its own run: cold 45.8 / 93.2 / 217.8 s), pytest 183 and the browser check 9/9. New defect: `app.js` `api()` aborted **every** request after 150 s, while the server waits up to `OLLAMA_TIMEOUT_SECONDS` (300). With Playwright and a fake 160 s model, the panel showed "signal timed out", yet the server still generated and audited the answer. The panel text also still said "up to two minutes".
- **Attempt 2 fix:**
  - `app/main.py`: login and `/api/auth/me` return `ai_timeout_seconds`.
  - `app/app.js`: `api()` takes a per-call timeout. "Ask AI" waits `ai_timeout_seconds + 60` s; every other call keeps 150 s. The status line now reads "A local model can take several minutes … (limit N min)".
  - New pytest `test_session_reports_the_ai_timeout_to_the_browser`.
  - New opt-in `tests/browser_copilot_slow.py`, real Chromium against a fake Ollama: **3/3** (the cut-off marker shows in the panel; the status shows "limit 5 min"; a 160 s answer is displayed after 160 s). Report: `docs/evidence/browser-copilot-slow.json`.
  - Verifier notes also applied:
    - check (b) matches the unit from the chart (`creat['unit']`), case-insensitively, and rejects a leading minus sign;
    - CHANGELOG now says 8/8 instead of 7/7;
    - Summary: pytest count, latency including the worst case, numbering.
  - Results: pytest **184 passed**; `browser_dataset.py` 9/9; `node --check` OK.
  - The live `smoke_copilot.py` re-run after the (b) tightening was **stopped by Claude Code because the computer ran low on memory**. Not re-run, per instructions. `docs/evidence/copilot-live.json` is still the 8/8 run from 03:21, and the docs' latency numbers match it. That run's answer ("1.0 mg/dL") also passes the tightened check (b). I unloaded the model afterwards to free memory: free RAM went from 2.2 to 5.8 GB.
  - Step 8 stays `in_progress`: the live re-run and a third independent verification are pending.
- **User report (10 Dec, the real app on Supabase).** "Ask AI" for Marcus Webb × AML-204 showed "Unexpected server error". The Supabase audit (read only) had no "Copilot requested" entry, so the request failed inside `ai_context`'s write transaction, which was then rolled back.
  - **Root cause:** the rate-limit upserts used unqualified `count`/`until` in `ON CONFLICT DO UPDATE`. PostgreSQL rejects that as `AmbiguousColumn: column reference "until" is ambiguous` (reproduced with a read-only `EXPLAIN` on Supabase). SQLite accepts it, so every SQLite-based test and `smoke_copilot.py` (temporary SQLite store) passed.
  - The same bug was in the **failed-sign-in counter** (`main.py` line 134): on Supabase, a wrong password would have crashed with a 500 instead of being counted.
  - **Fix:** columns qualified as `attempts.until` / `attempts.count`. Both statements were confirmed with a read-only `EXPLAIN` on Supabase.
  - New tests:
    - `test_upserts_qualify_columns_for_postgres`, a static check that fails on the old SQL;
    - `test_failed_sign_ins_are_counted_twice_in_a_row`.
  - Also from the same user session: "Ask AI" with no patient selected sent an empty patient and showed "Invalid input". It now shows the same kind of guard as Analyze: "Select a patient and a trial first…".
  - pytest **186 passed**; browser check 9/9.
  - **Lesson:** the end-to-end check used a SQLite workflow store, so it couldn't exercise the PostgreSQL write path. That gap is recorded as a limitation; testing it live would need writes to `trialmatch_app`.


## Step 9: progress indicator and rule-based review prompt
- Status: done (2026-12-10; second verification PASS). Design chosen by the user: the prompt is triggered by the rule engine (not the model's text), leads into the existing audited workflow, and investigator approval stays in the dossier.
- **9.1 PASS.** `POST /api/ai/ask/stream` (NDJSON). The Ask pipeline was refactored into shared pieces (`ask_prepare`, `ask_context`, `ask_finish`, `ollama_body`, `checked_answer`, `REFUSAL`, `AI_ERRORS`), so `/api/ai/ask` and the stream can't drift apart. `/api/ai/ask` is unchanged except for the added `rules` field; on refusals the rules now run before the refusal check (no model involved).
  - New `tests/test_ai_stream.py`, 10 tests, covering (a)–(h):
    - stage order rules → chart → model_reading → model_writing, then tokens, then done;
    - `done.answer` = label + tokens; audit sha256 = the tokens;
    - the marker on `length`;
    - refusal = [stage, done] with no model request;
    - overflow → error 422 with no "response generated" audit;
    - ConnectError / disabled → error 503; ReadTimeout → 503 "timed out"; an empty stream → 503;
    - admin 403, 1-character question 422, unknown patient 404 as plain HTTP errors;
    - `rules` 7/0/0 for TM-00090001 on both endpoints;
    - the review-prompt rationale goes through the normal transitions, and the coordinator still can't approve (403).
- **9.2 PASS.** `app.js` step-9 module: a progress block (spinner, a stage checklist with ticks, elapsed seconds, the limit, "Done in N s" or "Stopped after N s") and tokens appended live into the answer bubble (`textContent`, no HTML).
  - `tests/browser_copilot_slow.py`, with a fake *streaming* Ollama: **6/6**:
    - 4 stages listed in server order while the spinner shows;
    - partial text "First part…" visible while busy, without the final part;
    - final text = label + full answer, 5 stages ticked, "Done in 14 s";
    - cut-off marker shown;
    - "limit 5 min" shown;
    - a 160 s answer displayed after 161 s.
- **9.3 PASS.** The prompt is driven by `rules` from Ask (stream `done`) or by Analyze's criteria; the model text is never used.
  - Coordinator: Yes → `/api/screenings` if needed → re-check that the server-computed criteria are all PASS → CRC_REVIEWED → PENDING_MD_REVIEW. Rationale: "All 7/7 criteria pass on the structured rules (rules-2.1, as of 2026-12-01). Confirmed by the coordinator via the Copilot prompt; sent for investigator review." No → nothing written.
  - Investigator: "Open dossier" only.
  - `tests/browser_dataset.py` now has **14/14** scenarios (9 + 5): 9.3a (prompt shown, never says "enroll"; No → no screening); 9.3b (Yes → pending MD review in the queue; a third Analyze → no repeat prompt); 9.3b audit (exactly AUTOMATED_MATCH→CRC_REVIEWED→PENDING_MD_REVIEW for Marcus Webb, rationale has "All 7/7 criteria pass" and "Copilot prompt"); 9.3c (90003 has an UNKNOWN → no prompt, no screening); 9.3d (investigator → dossier of that screening, still PENDING_MD_REVIEW). 0 page errors.
  - Two issues fixed while getting this to pass:
    1. My first version re-rendered the page with `go(currentPage)` after Yes, which reset the Copilot's patient and trial selection. Now only the queue and home views are re-rendered.
    2. **Pre-existing bug:** the toast stays on top (`z-index` 30) at `opacity:0` after hiding, so after any long toast message it silently blocked clicks on the Copilot launcher. Fixed with `pointer-events:none`.
- **9.4 PASS.**
  - pytest **196 passed**; `browser_dataset.py` 14/14; `browser_copilot_slow.py` 6/6; `node --check` OK.
  - Live `smoke_copilot.py` **9/9**, exit 0. Free RAM was 5.7 GB, so it was run. New check (i): the stream on the live model gave stages [rules, chart, model_reading, model_writing], 77 token events, and done = label + tokens, rules 7/7. Cold timings 42.5 / 93.9 / 217.1 s. The model was unloaded afterwards.
  - Docs updated: README, API.md (stream endpoint, `rules`), ARCHITECTURE, USER-GUIDE (progress, the review prompt), OPERATIONS (latency, 9 checks), CHANGELOG (new entry), tests/README, scripts/README, DEVELOPMENT.
- **First verification of step 9: FAIL** (independent subagent; step 8 in the same run: no code defect, but its live run was killed for low memory before (d)–(i)). Confirmed: real stages, tokens and safety on the stream; a dropped stream leaves no stuck UI; tokens are rendered as text; the rate limit is shared. Two real prompt defects, both reproduced in Chromium:
  1. The prompt and the success message used the *live* selector name. Ask about Marcus Webb, open Gerald Pruitt's chart mid-stream, then Yes: the prompt said "Send Gerald Pruitt…" but sent TM-00090001.
  2. On stale client state (the screening already approved elsewhere), Yes wrote nothing but still said "Sent for investigator review".
- **Attempt 2 fix:**
  - Server: `/api/ai/ask`, the stream `done` (including refusals) and `/api/ai/analyze` now return `subject: {id, name, mrn}`, the patient the server evaluated.
  - The prompt uses `subject` for the name, the MRN (shown in the text), the target and the rationale. If the selector or trial no longer matches, it shows "The selection changed… no review prompt is shown" instead.
  - Yes re-checks the status after `loadState()`. If the screening is past CRC review it says "Not sent: … is already "<status>". Nothing was changed.", and it reports "Sent…" only when the returned status is PENDING_MD_REVIEW.
  - Verifier notes also applied: Ask is disabled while a stream runs; a stream without a final `done` chunk is an error (503 event, no "response generated" audit).
  - New pytest: `test_results_name_the_evaluated_patient` and `test_stream_without_final_chunk_is_an_error`. New browser scenarios:
    - 9.3e: Ask on an unscreened all-PASS patient found through the candidate API (the 1 % data has only 3 all-PASS AML-204 patients and earlier scenarios use them, so it searches the recruiting trials; this run found TM-00000209 × AML-118). Opening 90003 mid-stream → no prompt, the selection-changed note, nothing written, and Ask disabled while busy.
    - 9.3f: the prompt is shown, the screening is advanced to pending MD review in the background, then Yes → "Not sent: … is already "Pending MD review". Nothing was changed.", no "Sent" text, status unchanged.
  - The browser check now runs a fake streaming Ollama.
  - Two test-setup mistakes fixed while writing these: the first choice, 90002, is Tessa Alvarez, whom scenario 5.4 already uses; and the candidate `counts` keys are upper case.
- After the fixes:
  - pytest **198 passed**; `browser_dataset.py` **16/16**; `browser_copilot_slow.py` 6/6; `node --check` OK.
  - Live `smoke_copilot.py` **9/9** on the current code (5.2 GB free; run in the foreground): stream stages [rules, chart, model_reading, model_writing], 77 tokens, rules 7/7. Cold timings 41.8 / 91.8 / 229.0 s. The docs' latency figures were regenerated from `copilot-live.json`. The model was unloaded afterwards.
  - Verifier side note: `options='-c default_transaction_read_only=on'` doesn't take effect through the Supabase pooler. The project code is unaffected: `clinical_data.py`, `validate_data.py` and `benchmark.py` all run an explicit `SET default_transaction_read_only = on` after connecting. My own ad-hoc checks used the option but only ran SELECT/EXPLAIN.
- **Second verification of steps 8 and 9: PASS / PASS** (independent subagent, 2026-12-10).
  - Its own runs: pytest 198; live `smoke_copilot.py` **9/9** (cold 48.3 / 97.4 / 218.7 s; run alone with 5.5 GB free); `browser_dataset.py` 16/16; `browser_copilot_slow.py` 6/6; its own Chromium probe 19/19.
  - The probe covered: patient or trial switched mid-stream and mid-Analyze (no prompt); away and back (bound to the right patient); an `<img onerror>` subject shown as text; a stale-state matrix over every status (only AUTOMATED_MATCH and CRC_REVIEWED proceed, the rest say "Not sent…" with 0 audit rows); and the investigator's "Open dossier" writing nothing.
  - Non-blocking notes:
    1. After a refused question on an all-PASS pair, the rule-based prompt still appears under the refusal. This is per plan and never says "enroll", but could confuse users.
    2. A prompt for patient A stays visible if a later Analyze for B fails; its text and action stay consistent with A.
    3. The 20/min AI rate limit is shared by Analyze, Ask and the stream.
- Step 8 status: **done** (third verification PASS).
- Step 9 status: **done**.
- PROGRESS.md housekeeping: the `## Decisions` heading had been dropped by my own step-8 edit, so this section's first insertion silently didn't land. Both are restored here.

## Decisions
| # | Step | Question | Choice | Why (reversibility) |
|---|---|---|---|---|
| D-1 | 3 | Reset + full load in one transaction could double disk usage (v1 + v2 ≈ 700 MB) against the 500 MB plan | `--reset-schema` on the **1 %** load (the loader commits the drop before loading), then a full `--truncate` load | Peak usage stays ≈ 350 MB; a failed full load can simply be re-run from the local CSVs |
| D-2 | 4 | How do workflow records (trialmatch_app) reference 50 k dataset patients without DDL changes? | Snapshot rows keyed by MRN (`TM-…`) created on demand when a screening starts | No change to the app schema; past screenings keep their frozen evidence; fully additive |
| D-4 | 4 | With the dataset configured, legacy demo patients p1–p5 get evaluated against dataset trial definitions (different field names), so their criteria come back UNKNOWN | The dataset is the single source of trial definitions; legacy records stay as history (decision D6 replaced the demo patients with curated 90007–90011) | Nothing is deleted; switching back is one env var (`PROJECT_DATABASE_URL`) |
| D-5 | 4 | `main.py` loads `.env`, so the existing test fixture would reach the real dataset | `tests/conftest.py` fixture removes `PROJECT_DATABASE_URL`/`DATASET_AS_OF` (dataset tests opt in to an offline SQLite copy) | Restores the suite's documented guarantee ("never reads your real database URLs"); no assertion changed |
| D-6 | 5 | Where should investigators search patients (the plan said "on the PI chart page")? | A separate PI **Patient directory** page that shares the directory component; the PI chart opens from it | Same capability with less special-casing in the chart; adding or removing a navigation entry is trivial |
| D-7 | 5 | Should `/api/clinical/status` fail (503) when no dataset is configured? | Return `{configured:false}` with 200; patient-level endpoints still return 503 | The UI probes status on every sign-in; a 200 avoids a console error in legacy mode without hiding a real outage (a configured but unreachable dataset still gives 503) |
| D-8 | 8 | 8.5(c)/(g) need more than the 120 s default timeout on this CPU: the worst case reads 6,848 prompt tokens at about 40 tokens/s. | Set `OLLAMA_TIMEOUT_SECONDS=300` in `.env` (a third key, beyond 8.2's two), without changing the code default of 120. The measured latencies are reported in the docs. | It's a config value, reversed by deleting one line. The docs already told slower machines to raise it. The alternative, a smaller context cap, would change the Copilot's inputs for every user. |
| D-9 | 8 | 4096 → 8192 window, or keep 4096 and reject long prompts? | `OLLAMA_NUM_CTX` with a default of 8192, plus `truncate:false` | Configurable. 8192 holds the measured worst case, so no question that fits the 12,000-character cap is rejected. `truncate:false` keeps it fail-closed for any model or window. It costs about 1 GB of KV-cache memory for the 3B model. |
| D-3 | 4 | Which date are dataset patients evaluated at? | `DATASET_AS_OF` = 2026-12-01 (D4), configurable | Live results equal the precomputed screenings and curated expectations; one env var to change |

## Summary
**All steps (3–7) are done and independently verified.**

**What works:**
- Supabase holds the v2 dataset (50,011 patients, 1,830,530 rows, 386.6 MB, 49/49 validation checks).
- The app serves all 50,011 patients: directory with filters and paging; a complete chart with the full event and note history; live evaluation against any of the 100 trials as of 2026-12-01, identical to the precomputed screenings (200/200 live, every pair offline); candidate search over each trial's whole population, with recall tested; the CRC → PI workflow on dataset patients with snapshots and the audit chain intact; a Copilot grounded in database records under a hard context cap.
- Every patient-level read needs a clinical role and is audited.
- Benchmarks show what each index buys. For example, the candidate pre-filter finishes in about 0.3 s with indexes and not within 60 s without them.

**Evidence:**
- pytest: 198 passed (180 at the end of step 7);
- `tests/browser_dataset.py`: 16/16; `tests/browser_copilot_slow.py`: 6/6; `scripts/smoke_copilot.py`: 9/9 (live model);
- `scripts/smoke_dataset.py` on Supabase: 7/7;
- `data_pipeline/validate_data.py`: 49/49;
- `docs/BENCHMARKS.md`.

**Known limitations:**
1. ~~Live Ollama answers on dataset context are untested.~~ Resolved by step 8 (10 Dec): `llama3.2:3b` is connected and verified live by `scripts/smoke_copilot.py`. The CPU-only latency is about 42–92 s per answer, cold, and about 3.8 min in the worst case.
2. The Copilot is slow on this CPU-only laptop: about 42 s for a short question, about 92 s for a busy chart, and about 3.8 min for the worst-case question, all cold. The panel now shows real progress and streams the answer. Answers are capped at 300 tokens, and a cut-off answer is labelled.
3. The first candidate search per trial can take several seconds while the population is counted on a cold cache; later scans take about 0.4 s.
4. `ai_context` holds the app write transaction during the dataset read.
5. Name search is a substring scan; a `pg_trgm` index would help, but it costs storage on the 500 MB plan.
6. The browser check runs on a 1 % offline copy, not against Supabase; the live path is covered by the smoke test.
7. The legacy `tests/browser_workflows.py` admin "network interruption" step fails in this environment, identically on the pre-change code.

**What you need to do:** review and commit the changes (nothing has been committed). Signing in to the running app now shows the 50,011 patients.
