# plan1.1 — finish TrialMatch AI up to "only deployment is left"

Written 2026-12-10. Execution log: [progress1.1.md](progress1.1.md). Earlier plan (steps 3–9, all done): [PLAN.md](PLAN.md) / [PROGRESS.md](PROGRESS.md).

**Goal.** Remove every inconsistency between the midterm report, the code, the database and the docs. Keep the frontend and backend in sync, working live on Supabase with the stack we specified (FastAPI + vanilla JS + PostgreSQL on Supabase, Ollama Copilot unchanged). Finish with a container that runs against Supabase, so the only step left is "create the Render service and paste the environment variables".

**Out of scope.** The AI and Ollama Copilot stay exactly as they are (user, 2026-12-10). The only exception is S5.3: the Copilot must degrade cleanly when AI is disabled on a host. Actual deployment to Render or Hugging Face is also out of scope: that's the next plan.

---

## How to use this plan (read first, especially in a new session)

1. This plan is executed with the project skills `.claude/skills/run-plan` and `.claude/skills/verify-step`. **Wherever those skills say `PLAN.md`/`PROGRESS.md`, read `plan1.1.md`/`progress1.1.md`.**
2. **Resume:** open `progress1.1.md`. Its status table says which step is next; the step's section says what was already done and what's in progress. Never redo a `done` step.
3. Each step: write or confirm the concrete "done when" in progress1.1.md → set `in_progress` → do the work → paste evidence → run verify-step in a **fresh subagent** (it must not grade its own author's work) → `done` only on PASS. On failure: up to 3 *different* fixes, each logged; then `blocked`, and continue with independent steps.
4. Ambiguity: pick the most reversible option and log it in progress1.1.md → Decisions. Stop and ask only where this plan says **ASK**.
5. After the last step, update every affected `.md` file so a fresh reader sees the true state (S12).

## Environment (facts a new session needs)

| Thing | Value |
|---|---|
| Repo root | `C:\Users\rauna\Documents\raunak's stuff\Rutgers\Masters\Semester2\DataManagement\MidProject` (contains an apostrophe: always quote it) |
| Shells | Git Bash (POSIX) and PowerShell 5.1 are both available |
| Python | `C:/Users/rauna/AppData/Local/Temp/claude/s/131868838499/scratchpad/venv/Scripts/python.exe` (has requirements-dev + Playwright Chromium). If it's gone (scratchpad cleared): `python -m venv <dir>` → `<dir>/Scripts/python -m pip install -r requirements-dev.txt` → `<dir>/Scripts/python -m playwright install chromium`, then record the new path in progress1.1.md |
| Windows console | Scripts that print non-ASCII need `sys.stdout.reconfigure(encoding="utf-8")` (cp1252 crash otherwise). `python -I` ignores `PYTHONIOENCODING` |
| Docker | Docker 29.9.3 is installed (used in S5) |
| `.env` (git-ignored, **never print it**) | Keys: `DATABASE_MODE=supabase`, `SUPABASE_DB_URL`, `SUPABASE_SSLMODE`, `PROJECT_DATABASE_URL`, `PROJECT_DATABASE_SSLMODE`, `DATASET_AS_OF=2026-12-01`, `AI_PROVIDER=ollama`, `OLLAMA_MODEL=llama3.2:3b`, `OLLAMA_TIMEOUT_SECONDS=300`, … |
| Supabase | Free plan, 500 MB. Schema `trialmatch_project` = read-only dataset (1,830,530 rows, 386.6 MB at load). Schema `trialmatch_app` = workflow store (users, sessions, patients/trials snapshots, screenings, decisions, append-only hash-chained `audit`, `attempts`) |
| Read-only DB checks | After connecting run `SET default_transaction_read_only = on`. The Supabase pooler **ignores** the `options=-c default_transaction_read_only=on` connect option |
| Test commands | `python -m pytest -q` (offline, about 60 s; baseline 198 passed) · `python tests/browser_dataset.py` (Chromium, 1 % offline dataset, baseline 16/16) · `python tests/browser_copilot_slow.py` (baseline 6/6, about 3.5 min) · `node --check app/app.js` |
| Memory | 16 GB, CPU only. Don't run Ollama alongside browser tests. If Claude Code kills a background command for low memory, don't restart it automatically: log it and run it later in the foreground |

## Ground rules (every step)

1. Never print, paste or commit credentials (DB URLs, passwords). Generated passwords go only to git-ignored files under `data/`. **Never commit or push**; the user handles git.
2. Never change `trialmatch_app` DDL. Never update or delete `audit` rows (append-only; a trigger enforces it).
3. Writes to Supabase only where a step lists them under **Supabase writes**. Those are covered by the approvals below. Immediately before any **delete/drop**, state the exact action and target in the conversation and get a fresh "yes" (user's standing rule).
4. Tests may be added. Existing tests may not be weakened, skipped or deleted. A test may change only where this plan lists the behavior change (S1 legacy removal, S3 outreach). Moved tests keep every assertion, and the number of `def test_` functions never goes down.
5. Nothing hard-coded to pass a check. Results come from the database and the rule engine.
6. The rule engine stays conservative: missing, stale or contradictory evidence stays `UNKNOWN`. Dataset patients are evaluated as of `DATASET_AS_OF` (2026-12-01).
7. Every endpoint returning patient-level data needs a clinical role (`crc`/`pi`) and writes an `access` audit entry. Admin-only data needs `admin`.
8. Every value interpolated into HTML is escaped (`h()`/`escapeHTML`). The CSP stays strict (no inline scripts).

## Approvals and user decisions (2026-12-10)

| # | Topic | Decision |
|---|---|---|
| U1 | Legacy demo duplicates (`p1`–`p5`: Eleanor Brooks, Olivia Chen, Noah Williams, James Wilson, Amara Patel; they also exist as dataset patients 90007–90011) | **Remove** them: from `app/seed.json`, the UI and the tests (S1), and from Supabase `trialmatch_app` (S2; user said "yes") |
| U2 | `READY_FOR_OUTREACH` | **Follow the report**: a coordinator may mark a *fully eligible* case (every criterion PASS) ready for coordinator outreach instead of sending it to the investigator. The Copilot's all-PASS prompt offers this instead of "send for investigator review" (S3) |
| U3 | Two stores (dataset read-only, workflow in `trialmatch_app`) | Keep. Document it as the design decision with an alternative considered (S11) |
| U4 | Copilot when hosted | Hosted builds run with `AI_PROVIDER=disabled`; the panel says so clearly; the Copilot is demoed from the laptop (S5.3) |
| U5 | Hosting target | Render first; the Dockerfile must also run on Hugging Face Spaces (port from `$PORT`, default 7860 there). Ship `Dockerfile`, `.dockerignore`, `render.yaml`, `docs/DEPLOY.md`; test the container locally against Supabase (S5) |
| U6 | Scale benchmark | Load 1 % and 10 % copies (10K and 100K `clinical_event` rows) into **temporary** Supabase schemas, benchmark them with the full schema, save static results, drop the temporary schemas. Show results on an admin "Performance at scale" page (S7) |
| U7 | Supabase writes for demo accounts and live end-to-end runs | **Approved**: 3 dedicated demo accounts, plus live E2E runs that create screenings and append audit rows (S6, S9) |
| U8 | Demo passwords | The script **generates** them; they're stored only in git-ignored `data/demo-sign-ins.txt`; the user may rotate them later (S6) |
| U9 | Project page | `docs/PROJECT-PAGE.md` + generated HTML for Canvas/PDF (S11) |
| U10 | Extras: accuracy evaluation; CRC operational notes | **ASK. Awaiting the user's decision** (explained to the user 2026-12-10). S8 runs only the parts the user approves; record the answer in progress1.1.md |

---

## Dependency graph

```
S0 ─► S1 ─► S2
      S1 ─► S3 ─► S4 ─► S5 ─► S6
S0 ─► S7 (S7.5 needs S4)
S3 ─► S8 (only approved parts)
S2,S3,S5,S6,S7 ─► S9 ─► S10 ─► S11 ─► S12
```

---

## S0 — Baseline (read-only)

| # | Task | Done when |
|---|---|---|
| 0.1 | Run pytest, `browser_dataset.py`, `node --check`; record the counts | progress1.1.md S0 shows pytest = 198 passed, browser 16/16 (or the real numbers, with any failure explained) |
| 0.2 | Read-only on Supabase: `trialmatch_app` counts (users, sessions, patients, trials, screenings, decisions, audit), the ids of patients/trials/screenings, the audit chain validity (`store.audit_integrity`), `pg_database_size`, per-schema size | All values are recorded in progress1.1.md. Expected at planning time: patients 6 (`p1`–`p5`, `TM-00090001`), trials 4 (`AML-077`, `AML-118`, `AML-204`, `HEM-032`), screenings 2, decisions 0, audit 56 |
| 0.3 | Count the `def test_` functions per test file (used by ground rule 4) | Counts recorded |

## S1 — Remove the legacy demo data from the code (U1)

**Why.** `app/seed.json` seeds 5 demo patients and 4 one-criterion demo trials. The same 5 people exist in the dataset (90007–90011), and the 4 trial codes exist in the dataset with full criteria. The duplicates confused users ("Invalid input" on Eleanor Brooks MRN-008421) and contradict the "one dataset" story.

**Touches:** `app/seed.json`, `app/store.py` (`initialize`), `app/main.py` (`dataset_records` legacy fallback), `app/app.js` (legacy directory/selector fallbacks: `legacyFns`, `legacyDirectory`), `app/index.html` (legacy directory markup if unused), `scripts/launch.py` (demo mode), `tests/*`, docs.

| # | Task | Done when |
|---|---|---|
| 1.1 | `initialize()` no longer inserts patients/trials. `seed.json` is deleted. Remove any code path that reads it | `grep -rn "seed.json\|MRN-00842" app scripts` returns nothing |
| 1.2 | Backend: screenings, evaluation and Copilot work only with dataset patients (`TM-########` / numeric id) and dataset trials. Existing workflow rows still load (the queue shows any snapshot patient), so `TM-00090001`'s screening keeps working. With the dataset not configured, clinical endpoints return a clear 503 `Patient dataset not configured` instead of falling back to seed data | New tests: (a) with the dataset unconfigured, `POST /api/screenings` → 503 with that message; (b) `p1` → 404; (c) a screening on `TM-00090001` still loads |
| 1.3 | Frontend: remove the legacy directory and seeded-patient views and selectors. When `/api/clinical/status` says not configured, CRC/PI pages show one banner ("Patient dataset not configured: set PROJECT_DATABASE_URL") instead of empty or legacy lists. Keep the legacy *functions* that still implement shared parts (queue, dossier) | Browser check: no element lists `Eleanor Brooks MRN-008421`; with the dataset configured, all 16 existing scenarios pass |
| 1.4 | Demo mode (`start-demo.bat`, `Start-Demo.command`, `launch.py --demo`): on first run, build the offline 1 % dataset (`generate_data.py --scale 0.01 --out data/demo/dataset-csv` → `build_sqlite.py --out data/demo/dataset.sqlite3`) and set `PROJECT_DATABASE_URL=sqlite:///…` for the process. Skip the build if the file exists | Running the demo launcher's setup function in a temp `TRIALMATCH_DATA_DIR` creates a dataset whose patient count is 511 (new test, generator output cached by the session fixture) |
| 1.5 | Migrate the tests that use `p1`–`p5` or the seed trials to dataset patients with the same role in the test. Use the curated patients from `expected_outcomes.json`: 90001 clear eligible, 90002 boundary, 90003 missing lab (UNKNOWN), 90004 conflicting note, 90005 exclusion FAIL, 90006 biomarker FAIL. Log the mapping in progress1.1.md | pytest passes. Per-file `def test_` counts ≥ S0.3. No assertion removed (diff reviewed by the verifier) |

## S2 — Remove the legacy rows from Supabase (U1, destructive, approved)

**Supabase writes:** delete from `trialmatch_app`: screening `sdebe4d0fcd6bb9f7` (`p1` × `AML-204`, status `AUTOMATED_MATCH`, never reviewed, 0 decisions), patients `p1`–`p5`, trials `AML-077`, `AML-118`, `HEM-032` (one-criterion seed definitions referenced by nothing). Append one audit row. **Keep** `TM-00090001`, trial `AML-204` (already the dataset snapshot, 7 criteria) and screening `sfa8c1c173ed7d7c4`.

| # | Task | Done when |
|---|---|---|
| 2.1 | New `scripts/remove_legacy_demo.py`: `--dry-run` (default) prints what would be deleted; `--apply` does it in **one transaction**. Before deleting, it writes a JSON backup of every affected row to git-ignored `data/backups/legacy-demo-<timestamp>.json`. It refuses unless each row matches the expected ids **and** is a seed definition (patient ids `p1`–`p5`; trials without `source=trialmatch_project`; the screening's status is `AUTOMATED_MATCH` with 0 decisions). It appends the audit event `Legacy demo records removed` with the ids. Offline test on SQLite | Test: the dry run changes nothing; the apply removes exactly these rows; it refuses when a guard fails; the audit chain stays valid |
| 2.2 | Dry run on Supabase → show the output → **confirm with the user** → `--apply` | Read-only recount: patients 1, trials 1, screenings 1, audit = S0 + 1, chain valid; the backup file exists |

## S3 — `READY_FOR_OUTREACH` as in the report (U2)

**Rule.** `CRC_REVIEWED → READY_FOR_OUTREACH` is allowed for a **crc** only when the screening has ≥ 1 criterion and **every** criterion is `PASS` (after any investigator resolutions), with a rationale ≥ 10 characters and the current version. Otherwise 409, "Every criterion must PASS; escalate for medical review". Also allow `READY_FOR_OUTREACH → PENDING_MD_REVIEW` (crc changes their mind and escalates). `READY_FOR_OUTREACH` is otherwise terminal in the app; outreach itself happens outside it. Investigators can see these cases read-only.

| # | Task | Done when |
|---|---|---|
| 3.1 | Backend `transition()`: implement the rule; keep every other check | New tests: all-PASS → 200 and audited; any FAIL → 409; any UNKNOWN → 409; pi → 403; wrong version → 409; READY → PENDING_MD_REVIEW by crc → 200. The old assertion "READY_FOR_OUTREACH → 409" in `test_api.py` is replaced by the all-PASS/not-all-PASS pair (listed behavior change) |
| 3.2 | Frontend: CRC dossier shows a **Ready for outreach** action only when every criterion passes (with the rationale field, like the other actions). The reference table text becomes "Clear pass; coordinator outreach". The CRC home and queue show a "Ready for outreach" count and list. The PI views list them read-only | Browser scenario: all-PASS case → button visible → click → status pill "Ready for outreach"; a case with an UNKNOWN → no button |
| 3.3 | Copilot all-PASS prompt (rule-based, not AI): the CRC text becomes "All N criteria pass on the structured rules (engine). Mark Name (MRN) ready for coordinator outreach on TRIAL?", with buttons "Yes, mark ready for outreach" / "No". Yes → create the screening if needed → CRC_REVIEWED → READY_FOR_OUTREACH, rationale "All N/N criteria pass on the structured rules (engine, as of DATE). Confirmed by the coordinator via the Copilot prompt; marked ready for outreach." "Done" only if the final status is READY_FOR_OUTREACH. Keep the stale-state and selection-changed guards. The PI prompt is unchanged | `browser_dataset.py` 9.3b now expects READY_FOR_OUTREACH and the new audit text; 9.3a/c/d/e/f still pass; pytest green |

## S4 — Frontend ↔ backend contract check

| # | Task | Done when |
|---|---|---|
| 4.1 | New `tests/test_contract.py` (static): (a) every `/api/...` path called in `app/app.js` matches a route in `app/main.py`; (b) every route is documented in `docs/API.md`; (c) every workflow status in the backend's `Transition` literal and the 7 lifecycle states have a label in `statusLabels` and a row in the reference table; (d) every role page in `navConfig` is in `allowed`; (e) the `/api/system` `pipeline` text matches reality (no claim of features that don't exist) | The test passes after fixing any drift it finds; the fixes are logged |

## S5 — Ready to host (U4, U5)

| # | Task | Done when |
|---|---|---|
| 5.1 | Configurable bind and proxy: the container runs `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips="*"`. The local launcher keeps `127.0.0.1`. Document `PUBLIC_ORIGIN=https://<service>.onrender.com` and `COOKIE_SECURE=true` for hosting. Rate limits must see the real client IP behind the proxy (from `X-Forwarded-For` via uvicorn's proxy headers) | Test: with proxy headers, two clients with different forwarded IPs get separate IP rate-limit buckets |
| 5.2 | Reuse Supabase connections for the workflow store: a small thread-safe pool in `store.py` (same pattern as `clinical_data.py`), with `search_path` set per checkout, broken connections discarded, and the advisory lock kept per write transaction. Measure the median of 20 `GET /api/state` calls against Supabase before and after | After ≤ 50 % of before, or the reason is documented; pytest green; no connection leak (open count stable over 200 requests) |
| 5.3 | `AI_PROVIDER=disabled`: the Copilot panel shows "The AI Copilot is not available on this server. Rule-based results are shown." Analyze still shows the rule results; Ask is disabled with that message; no 5xx in the logs | Test (API) + browser check with AI disabled |
| 5.4 | `Dockerfile` (python:3.12-slim, non-root user, `requirements.txt` only, copies `app/`, `scripts/` needed at runtime, `docs/reports/*.json`; `HEALTHCHECK` on `/api/health`). `.dockerignore` excludes `.env*`, `data/`, `data_pipeline/output*`, `tests/`, `.claude/`, `docs/evidence/`, venvs. `render.yaml` (Docker runtime, `healthCheckPath: /api/health`, env vars with `sync: false` for secrets). `docs/DEPLOY.md`: Render steps, the Hugging Face Spaces variant (`app_port: 7860`), the full env-var table | `docker build` succeeds; `docker run --rm <img> sh -c 'test ! -e /app/.env && ls /app'` passes; image size recorded |
| 5.5 | Run the container locally against Supabase (`--env-file .env`, overrides `AI_PROVIDER=disabled`, `COOKIE_SECURE=false`, `PORT=8080`). Smoke script `scripts/smoke_container.py`: health; sign in as each demo account (S6); `/api/state`; directory search; chart; evaluate; candidates; admin dashboard; Performance page (after S7.5) | The smoke script exits 0 with every check listed in `docs/evidence/container-smoke.json` |

## S6 — Demo sign-in accounts (U7, U8)

**Supabase writes:** 3 users + their audit rows.

| # | Task | Done when |
|---|---|---|
| 6.1 | `scripts/create_demo_accounts.py`: creates `demo.crc@trialmatch.demo` (Demo Coordinator, crc), `demo.pi@trialmatch.demo` (Demo Investigator, pi) and `demo.admin@trialmatch.demo` (Demo Administrator, admin) with generated 20-character passwords (`secrets`). Writes `role: email | password` lines to `data/demo-sign-ins.txt` (mode 600, git-ignored), never to stdout. Existing account → skipped unless `--rotate`, which sets a new password and revokes that user's sessions. Each create/rotate is audited (no password in the audit). Offline test on SQLite | Test: create, skip, rotate, sessions revoked, file written, stdout contains no password |
| 6.2 | Run it on Supabase. Sign in with each account through the API, reading the file **without echoing it** | Three sign-ins return 200 with the right role; progress1.1.md records the emails only |

## S7 — Behavior at scale: 10K / 100K / 1M (U6)

**Supabase writes:** create, load and then drop schemas `trialmatch_scale_1pct` and `trialmatch_scale_10pct`. `trialmatch_project` is never written.

| # | Task | Done when |
|---|---|---|
| 7.1 | Add `--schema` to `load_postgres.py`, `validate_data.py` and `benchmark.py`. The default stays `trialmatch_project`. Any other value must match `^trialmatch_scale_[a-z0-9_]+$` (no accidental writes elsewhere). `--reset-schema` keeps its exact-name confirmation | Tests: a bad schema name is refused; the default is unchanged |
| 7.2 | Generate `--scale 0.01` and `--scale 0.1` into `data_pipeline/output-scale-1pct/` and `-10pct/` (git-ignored). Pre-check: DB size + estimate (1 %: about 4 MB, 10 %: about 40 MB) < 470 MB, else stop. Load, then validate each | `validate_data.py --schema …` exits 0 for both; clinical_event = 10,000 and 100,000 |
| 7.3 | `benchmark.py --compare-indexes --repeats 5` on all three schemas → `docs/reports/benchmarks-scale.json`. `scripts/report_scale.py` → `docs/BENCHMARKS-SCALE.md`: per query, server ms with and without indexes at 10K/100K/1M, the growth factor, the plan node at each size, and an interpretation (which queries stay flat via index seeks, which grow with the data, what we changed: indexes, candidate-count cache, keyset paging). If a query has no parameter at a scale, show n/a and say why | Every number in the .md comes from the JSON (checked by a test) |
| 7.4 | **Changed by the user (2026-12-10, U6b):** keep both scale schemas (`trialmatch_scale_1pct` 10K, `trialmatch_scale_10pct` 100K) on Supabase through the final presentation so growth can be shown live; drop after the course. Keep the local scale CSVs (git-ignored) for one-command reloads. Raise the `validate_data.py` size guard to 480 MB; BENCHMARKS-SCALE.md must say the copies are kept | Read-only: both schemas present with 10,000 / 100,000 events; DB size < 480 MB; `validate_data.py` size check passes; no "dropped" claim in the docs |
| 7.5 | `GET /api/admin/benchmarks` (admin only; returns the JSON) + admin nav page "Performance at scale": a table per query × size, a bar per size, and the plan summary. Every value escaped | Tests: crc/pi → 403; admin → the payload equals the file. Browser check: the page renders the table |

## S8 — Report extras (U10: ASK; only what the user approves)

- **8a Accuracy evaluation** (report §12). `data_pipeline/evaluate_accuracy.py` re-derives each patient's latent "true" profile with the generator's per-patient seed (`Random(seed + patient_id)`). It computes true eligibility for each recruiting trial from the latent values and compares that with the rule engine on the observed records. It reports agreement, false negatives (truly eligible but FAIL/UNKNOWN), false positives, Precision@K of the candidate ordering, and UNKNOWN rate, overall and per criterion. Output: `docs/reports/accuracy.json` + `docs/ACCURACY.md`. Done when: it runs on the 1 % dataset in tests (deterministic), the full run's numbers are recorded, and any engine false positive is investigated (the engine must never PASS a truly ineligible patient without a data-quality cause).
- **8b CRC operational notes** (report §8.4, §10). `POST /api/screenings/{id}/notes` (crc and pi; 3–1000 characters) appends `{author, role, time, text}` to the screening payload (no DDL) with a version check and an audit entry. Shown in the dossier timeline. Done when: API tests (roles, version conflict, escaping) and a browser check pass.

## S9 — Live end-to-end on Supabase (U7)

**Supabase writes:** new screenings on dataset patients, transitions, audit rows. Every rationale starts with `[E2E test 2026-12-10]`.

| # | Task | Done when |
|---|---|---|
| 9.1 | `scripts/e2e_live.py` (Playwright, Chromium) against the local server on Supabase, signed in with the demo accounts. **CRC:** directory search, chart, full history page, evaluate on AML-204, candidates on a recruiting trial; start a screening on an all-PASS candidate (found from the candidate API, not hard-coded) → CRC_REVIEWED → READY_FOR_OUTREACH; start one with an UNKNOWN → PENDING_MD_REVIEW. **PI:** sees both (READY read-only), resolves or decides the pending one (APPROVED_FOR_CONTACT or MEDICALLY_EXCLUDED, as the rules allow). **Admin:** dashboard, users list, Performance at scale. Captures screenshots for S10 into `docs/images/guide/`. Afterwards it checks that the audit chain is valid. Writes `docs/evidence/e2e-live.json` | Exit 0; every step listed PASS; 0 page errors; audit chain valid; the new rows are listed in the evidence |

## S10 — User guides per role

| # | Task | Done when |
|---|---|---|
| 10.1 | `docs/guides/GUIDE-COORDINATOR.md`, `GUIDE-INVESTIGATOR.md`, `GUIDE-ADMIN.md`, about one page each: who they are and why they come; numbered steps with screenshots from S9; what only this role can do; the sample sign-in (email in the repo; password shown as `see project page`, because the repo is public) | Each guide has ≥ 3 images that exist on disk, a "Sign in" section, a "Only this role" section; links resolve (test) |
| 10.2 | `docs/USER-GUIDE.md` becomes an index to the three guides plus shared concepts. No stale text (legacy patients, "send for investigator review" on all-PASS) | grep for stale strings is empty |

## S11 — Project page (final write-up; U3, U9)

| # | Task | Done when |
|---|---|---|
| 11.1 | Read-only Supabase: per-table row count, table size, index size, total (`pg_relation_size`, `pg_indexes_size`, `pg_total_relation_size`) for `trialmatch_project` and `trialmatch_app` → `docs/reports/table-sizes.json` (script `scripts/table_sizes.py`) | JSON exists; the totals match `pg_database_size` within the catalog overhead |
| 11.2 | `docs/PROJECT-PAGE.md` with these sections: Value proposition · Users and what each does · Live site (placeholder `TBD after deploy`) and sample sign-ins (emails; passwords filled in only in the generated HTML) · Final schema (both schemas; the ER diagram updated to v2 if `docs/images/er-diagram.png` is stale; Mermaid allowed) · Row counts and sizes (from 11.1) and load time (114 s for 1,830,530 rows) · Working with the data (sources: generated, curated, ClinicalTrials.gov reference-only; how it was generated, loaded and validated; what changed v1 → v2) · Behavior at scale (from S7, with plans and timings) · Engineering difficulties, including things that did not work (the v1 random data was unusable; the Supabase pooler ignoring the read-only option; the Postgres ambiguous-column bug that SQLite hid; silent prompt truncation; the free-plan size limit) · Design decision with an alternative (two stores, U3; normalization) · Sustainability (hosting, costs, backups, growth, maintenance) · Given more time · **Changes since the midterm report** (AI scope as built; ClinicalTrials.gov reference-only; outreach rule; legacy records removed; anything else found) · Links to the guides | A checklist test asserts every rubric section heading exists, and that every number quoted matches its JSON source |
| 11.3 | `scripts/build_project_page.py` → git-ignored `publish/project-page.html` (styled, self-contained, images embedded) with the sign-ins filled in from `data/demo-sign-ins.txt`, for pasting into Canvas or printing to PDF. Add `publish/` to `.gitignore` | The HTML opens in Chromium without errors (Playwright check) and contains the 3 emails |

## S12 — Docs sync and final regression

| # | Task | Done when |
|---|---|---|
| 12.1 | Update README (status table), ARCHITECTURE (workflow states, no seed, pool, container), API.md, OPERATIONS (env vars, demo mode, accounts script), SECURITY (proxy headers, demo accounts), DEVELOPMENT + tests/README (new tests and counts), scripts/README, data_pipeline/README (`--schema`), CHANGELOG (plan1.1 entry), SUPABASE-SETUP (current row counts) | grep for stale strings (`p1`, `MRN-0084`, `send for investigator review` as the all-PASS action, `Legacy state; transition blocked`, `198 tests`) is empty outside history files (CHANGELOG, PROGRESS.md, progress1.1.md) |
| 12.2 | Full regression: pytest, `browser_dataset.py`, `browser_copilot_slow.py`, `node --check`, the contract test, `docker build` + `smoke_container.py` | All pass; counts recorded |
| 12.3 | progress1.1.md Summary: what works, what's blocked, and the **deploy checklist** (create the Render service from `render.yaml`, set env vars, set `PUBLIC_ORIGIN`, test the link from another machine, post the link and sign-ins on the project page) | The summary exists and an independent verifier gives a final PASS for the whole plan |
