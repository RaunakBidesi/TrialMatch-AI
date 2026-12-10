# TrialMatch AI

Explainable clinical-trial prescreening for Acute Myeloid Leukemia (AML). TrialMatch AI helps a research team find patients who may be eligible for a trial, shows the evidence behind every criterion, and keeps licensed physicians in charge of every medical decision.

> **Synthetic data only.** This is an academic/evaluation application. It is not clinically validated, not certified for HIPAA, GxP or 21 CFR Part 11, and must not be used for patient care, recruitment, outreach or enrollment. See [docs/SECURITY.md](docs/SECURITY.md).

Course project for *Data Management for Advanced Data Science Applications* (Rutgers, Fall 2026). The assignment brief is in [requirements/](requirements/).

**Live site:** https://trialmatch-ai-um3m.onrender.com (free plan: the first load after 15 idle minutes takes about a minute; the AI Copilot is off on the hosted site). Sample sign-ins for each role are on the project page submitted for the course. **Project page:** [docs/PROJECT-PAGE.md](docs/PROJECT-PAGE.md).

---

## What it does

| Idea | How it works |
|---|---|
| **Three-valued screening** | Every trial criterion is evaluated as `PASS`, `FAIL` or `UNKNOWN`. Missing, stale, contradictory or unsourced evidence is always `UNKNOWN` — never silently treated as a failure or a match. |
| **Deterministic rules decide** | Exact checks (age, ECOG, FLT3 status, labs) are done by a rule engine, not a language model. |
| **AI assists, never decides** | An optional local LLM (Ollama) answers questions about the selected patient/trial. Its text is labeled *unverified* and can never change a screening state. |
| **Two-stage human review** | A Clinical Research Coordinator (CRC) triages; a Principal Investigator (PI) makes the medical call. |
| **Full audit trail** | Every action is written to an append-only, hash-chained audit log. |

Screening lifecycle:

```
AUTOMATED_MATCH ──CRC──▶ CRC_REVIEWED ─┬─▶ NOT_ELIGIBLE            (needs a documented FAIL)
                                       ├─▶ READY_FOR_OUTREACH      (every criterion PASS) ─┐
                                       └─▶ PENDING_MD_REVIEW ◀─────────────────────────────┘
                                              │ PI
                                              ├─▶ APPROVED_FOR_CONTACT   (every criterion PASS)
                                              └─▶ MEDICALLY_EXCLUDED
```

## Quick start

Requires **Python 3.10+**. Optional: [Ollama](https://ollama.com/download) for the AI Copilot.

**Run locally without a database (synthetic demo mode):**

| OS | Command |
|---|---|
| Windows | `start.bat --demo` |
| macOS / Linux | `bash start.sh --demo` |

Add `--setup-ai` (or use `start-demo.bat` / `Start-Demo.command`, which include it) to also start Ollama and download the configured model on first run. It requires `AI_PROVIDER=ollama` in `.env` and Ollama installed.

Open <http://127.0.0.1:8000>. The three sign-in accounts and their generated passwords are written to `data/demo/initial-accounts.txt`.

**Run against Supabase PostgreSQL (the intended production backend):** follow [docs/SUPABASE-SETUP.md](docs/SUPABASE-SETUP.md), then run `start.bat` / `bash start.sh`.

**Patient data.** The patient directory, charts, candidate search and Copilot read the 50,011-patient dataset from `PROJECT_DATABASE_URL`. That works in both modes, so the demo (SQLite workflow store) also browses the Supabase dataset when `.env` sets that variable. For fully offline use, build a local copy with `python data_pipeline/build_sqlite.py` and set `PROJECT_DATABASE_URL=sqlite:///<absolute path to data/project.sqlite3>`. There are no seeded patients: without the variable the clinical pages show a "dataset not configured" notice, and `--demo` builds an offline 1 % copy of the dataset on first run.

## Repository map

```
.
├── app/                  FastAPI backend + single-page web UI            → app/README.md
├── supabase/             PostgreSQL schema for the web app (trialmatch_app) → supabase/README.md
├── data_pipeline/        1.83 M-row synthetic EHR dataset: generate, profile, load, validate, benchmark
│   ├── datagen/          Patient-first generator modules                  → data_pipeline/README.md
│   ├── sql/              Schema (trialmatch_project) and indexes
│   └── output/           Generated CSVs (git-ignored) + manifest.json
├── scripts/              Launchers, backup, dataset smoke test, public-share tunnel → scripts/README.md
├── tests/                250+ automated tests (API, dataset API, Copilot, rules, evidence, generator, security) → tests/README.md
├── docs/                 Architecture, database, API, security, guides, audit reports → docs/README.md
├── requirements/         The course assignment brief
├── data/                 Runtime state (demo SQLite DB, initial accounts) — git-ignored → data/README.md
├── start.bat | start.sh | start-demo.bat | Start-*.command    one-step launchers
├── .env.example          Configuration template (copy to .env)
├── requirements.txt      Pinned runtime dependencies
├── requirements-dev.txt  + pytest, playwright, pip-audit
├── requirements-lock.txt Full tested dev environment
└── CHANGELOG.md
```

## Documentation

| Read this | If you want to… |
|---|---|
| [docs/PROJECT-PAGE.md](docs/PROJECT-PAGE.md) | Read the project overview: value, schema, data, behavior at scale, accuracy |
| [docs/USER-GUIDE.md](docs/USER-GUIDE.md) | Use the application as a coordinator, investigator or administrator |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Understand how the pieces fit together |
| [docs/DATABASE.md](docs/DATABASE.md) | See both database schemas, the ER diagram and indexing strategy |
| [docs/DATA-SPEC.md](docs/DATA-SPEC.md) · [docs/DATA-PROFILE.md](docs/DATA-PROFILE.md) | Understand the synthetic data: how it is designed and what was measured |
| [docs/BENCHMARKS.md](docs/BENCHMARKS.md) | See query timings with and without indexes on Supabase |
| [docs/API.md](docs/API.md) | Call or extend the HTTP API |
| [docs/BENCHMARKS-SCALE.md](docs/BENCHMARKS-SCALE.md) · [docs/ACCURACY.md](docs/ACCURACY.md) | See how queries change from 10K to 1M events, and how accurate the screening is |
| [docs/DEPLOY.md](docs/DEPLOY.md) | Deploy the container to Render |
| [docs/SUPABASE-SETUP.md](docs/SUPABASE-SETUP.md) | Connect the app to Supabase |
| [docs/OPERATIONS.md](docs/OPERATIONS.md) | Configure, run, back up and troubleshoot |
| [docs/SECURITY.md](docs/SECURITY.md) | Review the security model and its limits |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | Run tests and contribute |
| [CHANGELOG.md](CHANGELOG.md) | See what changed in release 2.0 |

## Status

| Area | State |
|---|---|
| Web app, auth, RBAC, screening workflow, case notes, audit log | Working; 256 automated tests (SQLite demo mode), browser suites, and a live end-to-end run on Supabase |
| Local AI Copilot (Ollama) | Working, with live answers on the 50,011-patient dataset verified with `llama3.2:3b` (`scripts/smoke_copilot.py`, 9/9). Answers are grounded in the records, and unsafe requests are refused. The model always reads the whole prompt: a prompt too long for the window is rejected, never cut. An answer cut off at the 300-token length limit is labelled as cut. CPU-only latency on a cold start is about 42–92 s per answer, and about 3.8 min in the worst case. The panel shows the server's real progress stages and streams the answer as it is written; when the rule engine passes every criterion, it offers to send the case for investigator review (see [OPERATIONS](docs/OPERATIONS.md#ai-copilot-ollama)). `llama3.1:8b` was tested on Linux/CPU in the 6 Nov audit |
| Synthetic dataset v2 (50,011 patients, 1,000,000 events, computed screenings) | Generated, profiled and **loaded into Supabase** (1,830,530 rows, 375 MB with indexes); `validate_data.py` 49/49 checks |
| Web UI on the full dataset | **Working.** Patient directory over all 50,011 patients, a complete chart with full event/note history, live eligibility evaluation, candidate search over any of the 100 trials, CRC → PI workflow on dataset patients, and a Copilot grounded in database records. Verified by API tests, a Playwright browser check and a live Supabase smoke test (`scripts/smoke_dataset.py`) |
| Query performance | Measured on Supabase with and without indexes ([docs/BENCHMARKS.md](docs/BENCHMARKS.md)), and at 10K / 100K / 1M events ([docs/BENCHMARKS-SCALE.md](docs/BENCHMARKS-SCALE.md)) |
| Screening accuracy | Evaluated against the generator's known truth over 3.0M patient × trial pairs; every disagreement explained ([docs/ACCURACY.md](docs/ACCURACY.md)) |
| Hosting | **Live on Render** (Docker, `render.yaml`) with both stores on Supabase; the hosted smoke test passes 23/23 ([docs/DEPLOY.md](docs/DEPLOY.md)) |

Third-party licenses must be reviewed before any distribution — see [LICENSE-NOTICE.txt](LICENSE-NOTICE.txt).
