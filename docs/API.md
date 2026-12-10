# HTTP API

Base URL (local): `http://127.0.0.1:8000`. All bodies are JSON. Interactive OpenAPI docs are deliberately **disabled** (`docs_url`, `redoc_url`, `openapi_url` are `None`) — this file is the reference.

## Conventions

- **Authentication:** `POST /api/auth/login` sets an `HttpOnly`, `SameSite=Strict` cookie `trialmatch_session` and returns a CSRF token.
- **CSRF:** every non-GET request from a signed-in user must send `X-CSRF-Token: <token from login>`.
- **Mutations:** must use `Content-Type: application/json`, a body ≤ 32 KB, and a same-origin `Origin` header (or none). Otherwise `403`/`413`/`415`.
- **Roles:** `crc` (coordinator), `pi` (principal/sub-investigator), `admin`. "Clinical" below means `crc` or `pi`.
- **Unknown fields are rejected** (`extra='forbid'`) → `422`.
- **Errors:** `{"detail": "..."}` with `400/401/403/404/409/413/415/422/429/500/503`.

## Public

| Method | Path | Description |
|---|---|---|
| GET | `/` | The single-page UI (`app/index.html`) |
| GET | `/assets/app.js` | UI script. Only this allow-listed asset is served; no other source files are exposed |
| GET | `/api/health` | `{"status":"ok","version":"2.0.0","synthetic_only":true}` |

## Authentication

| Method | Path | Role | Body | Notes |
|---|---|---|---|---|
| POST | `/api/auth/login` | — | `{email, password, role}` | `role` must match the account's role. `429` after 10 failed attempts per email / 50 per IP (15-minute window). Constant-time even for unknown emails. Behind a proxy the IP is the client address from `X-Forwarded-For`, counting `TRUSTED_PROXY_HOPS` from the right |
| GET | `/api/auth/me` | any | — | Current user, CSRF token, expiry, and `ai_enabled` (whether this server offers the Copilot; also returned by login) |
| POST | `/api/auth/logout` | any | `{}` | Revokes the session |
| POST | `/api/auth/password` | any | `{current_password, new_password}` | New password ≥ 14 chars. Revokes **all** of the user's sessions |

## Workspace & screening workflow

| Method | Path | Role | Description |
|---|---|---|---|
| GET | `/api/state` | any | Snapshot for the caller's role. CRC/PI: patients, trials, screenings, decisions, screening/decision audit. Admin: users and the full audit log (**no** clinical records) |
| POST | `/api/screenings` | `crc` | `{patient, trial}` → runs the rule engine, creates a screening in `AUTOMATED_MATCH`. `404` unknown ids, `409` trial not recruiting or duplicate |
| POST | `/api/screenings/{id}/transition` | `crc`, `pi` | `{status, rationale (10–4000 chars), version}` → workflow move (below) |
| POST | `/api/screenings/{id}/notes` | `crc`, `pi` | `{text (3–1000 chars), version}`. Appends `{author, role, time, text}` to the screening's `notes`, bumps `version` (409 if stale; 409 after 200 notes) and writes a `Case note added` audit event. Notes never change eligibility |
| POST | `/api/screenings/{id}/resolve` | `pi` | `{criterion, status, evidence, source, observed_at, version}` → PI source review of one criterion. Evidence date must be within the last 30 days and not in the future. Not allowed on unconfigured protocols |

### Allowed transitions

| Role | From | To |
|---|---|---|
| `crc` | `AUTOMATED_MATCH` | `CRC_REVIEWED` |
| `crc` | `CRC_REVIEWED` | `NOT_ELIGIBLE` (requires at least one `FAIL`), `READY_FOR_OUTREACH` (every criterion must be `PASS`; otherwise `409`), `PENDING_MD_REVIEW` |
| `crc` | `READY_FOR_OUTREACH` | `PENDING_MD_REVIEW` (send a ready case to the investigator after all) |
| `pi` | `PENDING_MD_REVIEW` | `APPROVED_FOR_CONTACT` (every criterion must be `PASS`), `MEDICALLY_EXCLUDED` |

Anything else → `403 Invalid role or workflow transition`. A stale `version` → `409`. Every success increments `version` and writes an audit entry; PI transitions also write a `decisions` row.

## AI Copilot (clinical roles only)

`patient` may be a dataset MRN (`TM-########`) or a numeric dataset id (`90001`). The Copilot then reads that patient from the dataset without creating any workflow record, evaluates as of the dataset date and sends the model a compact context of at most 12,000 JSON characters (≈ 3k tokens): demographics, latest labs and ECOG, genomics, top medications, diagnoses and procedures, the last 3 notes (truncated) and the criterion results.


| Method | Path | Body | Description |
|---|---|---|---|
| POST | `/api/ai/analyze` | `{patient, trial}` | Deterministic rule analysis. `mode: "local_rules"`. No model is called |
| POST | `/api/ai/ask/stream` | `{patient, trial, question}` | Same pipeline and safety as `/api/ai/ask`, streamed as NDJSON (`application/x-ndjson`), one event per line: `{"type":"stage","stage":"rules"\|"chart"\|"model_reading"\|"model_writing","label":…,"detail":…}` at each real processing step; `{"type":"token","text":…}` while the model writes; finally `{"type":"done",…}` with the same fields as `/api/ai/ask`, or `{"type":"error","status":422\|503,"detail":…}`. Role, validation, rate-limit and unknown-patient errors are returned as plain HTTP errors before streaming starts |
| POST | `/api/ai/ask` | `{patient, trial, question}` | Local Ollama answer, `mode: "ollama"`, prefixed `UNVERIFIED AI-GENERATED TEXT`. `answer_truncated: true` (and a visible marker at the end) when the model stopped at its 300-token answer limit. `rules: {pass, fail, unknown, total, engine}` summarizes the rule engine for the same patient × trial (also on refusals). Refused prompts return `mode: "safety_refusal"`. `503` if Ollama is disabled/offline/times out; `422` if the question plus the records don't fit the model context window (`OLLAMA_NUM_CTX`); `429` after 20 AI calls per minute per user. The login and `/api/auth/me` responses include `ai_timeout_seconds` (from `OLLAMA_TIMEOUT_SECONDS`), so the browser can wait as long as the server |

## Administration (`admin` only)

| Method | Path | Description |
|---|---|---|
| POST | `/api/users` | `{name, email, role, password (≥14)}` — create a user. `409` if the email exists |
| PATCH | `/api/users/{id}` | `{role, active}` — change role/activation; revokes that user's sessions. Cannot demote/disable yourself or the last active admin |
| GET | `/api/db/status` | Database mode, connectivity check, audit-chain validity, event count |
| GET | `/api/system` | AI service status (`ready` / `model missing` / `offline`, or `disabled` when `AI_PROVIDER` is not `ollama`, as on the hosted site), configured model, database status |
| GET | `/api/admin/benchmarks` | Admin only. The saved behavior-at-scale benchmark (`docs/reports/benchmarks-scale.json`): sizes, and per query the server time with and without indexes at 10K/100K/1M clinical events, plus the plan nodes. 404 if no run is saved. Static file: needs no database |
| GET | `/api/admin/dashboard?days=7&kind=all` | Aggregates: users, screenings, pending reviews, activity per day, role counts, workflow counts, recent events. `days` 1–90; `kind` ∈ `all, access, screening, decision, system` |

## Clinical dataset (`trialmatch_project`, 50,011 patients)

Read-only, backed by `PROJECT_DATABASE_URL` (`postgresql://…` or `sqlite:///…`). Dataset patients are evaluated **as of `DATASET_AS_OF`** (default `2026-12-01`, the dataset's fixed date), so live results equal the precomputed screenings. Patient ids may be given as `90001` or as the MRN `TM-00090001`. Not configured → `503`; unknown patient or trial → `404`; out-of-range or malformed parameters → `422`.

| Method | Path | Role | Description |
|---|---|---|---|
| GET | `/api/clinical/status` | any signed-in | `{configured: false}` when no dataset is set; otherwise `configured: true`, backend kind, `as_of`, engine version and row counts for the 9 main tables |
| GET | `/api/clinical/patients?q=&diagnosis=&sex=&age_min=&age_max=&after=0&limit=50` | crc, pi | Directory with keyset pagination (`after` = last `patient_id`, response `next_after`) and `total`. `q`: name substring, MRN prefix (`TM-…`) or exact id. `diagnosis` ∈ AML, MDS, ALL, Lymphoma, Multiple Myeloma, Other; `sex` ∈ Female, Male, Other; `limit` 1–200 |
| GET | `/api/clinical/patients/{id}` | crc, pi | Full chart: demographics, counts, engine evidence (with source table/id), latest labs with units, lab trends, medications, diagnoses, procedures, genomics, last 25 encounters, last 10 notes, precomputed screenings |
| GET | `/api/clinical/patients/{id}/events?type=&before=&limit=100` | crc, pi | The complete event history, newest first; `before` is the `next_before` cursor (`"YYYY-MM-DD HH:MM:SS|event_id"`); `type` ∈ LAB, VITAL, ASSESSMENT, DIAGNOSIS, MEDICATION, PROCEDURE |
| GET | `/api/clinical/patients/{id}/notes?before=&limit=20` | crc, pi | All clinical notes, newest first, same cursor scheme |
| GET | `/api/clinical/patients/{id}/evaluate?trial=CODE` | crc, pi | Live rule-engine evaluation: `outcome` (POTENTIAL_MATCH / REVIEW_REQUIRED / NOT_MATCH), `match_score`, per-criterion status, detail, source and source row |
| GET | `/api/clinical/trials?q=&status=` | crc, pi | The 100 trials with criteria count, precomputed screened/potential counts; `status` ∈ RECRUITING, ACTIVE_NOT_RECRUITING, COMPLETED, NOT_YET_RECRUITING |
| GET | `/api/clinical/trials/{code}` | crc, pi | One trial and its structured criteria |
| GET | `/api/clinical/trials/{code}/candidates?after=0&scan=100&outcome=&include_deceased=false` | crc, pi | Live candidate search: evaluates the next `scan` (1–250) patients of the trial's population and returns `{population, scanned, tally, rows, next_after}`. The population is every patient whose diagnosis and age could still satisfy the protocol, so patients with missing or stale diagnosis evidence are included. Deceased patients are excluded unless asked for |
| GET | `/api/clinical/trials/{code}/screenings?status=&after=0&limit=50` | crc, pi | Precomputed `screening_result` rows for the trial (keyset by `screening_id`) |

Every patient-level call writes an `access` audit entry: *Dataset directory searched*, *Dataset patient chart accessed*, *Dataset patient history accessed*, *Dataset eligibility evaluated*, *Dataset candidate search* or *Dataset screening queue accessed*. Admins get `403` on all of them, and the denial is audited.

**Workflow on dataset patients.** `POST /api/screenings` and the Copilot endpoints also accept `{"patient": "TM-00090001", "trial": "AML-204"}`. On screening creation the patient's evidence is frozen into a snapshot row in `trialmatch_app` and the dataset trial definition is stored too. When that replaces an older definition with the same code, an audit entry *Trial definition synchronized from dataset* records the previous version. The rest of the workflow is unchanged.

## Example

```bash
# sign in (demo account from data/demo/initial-accounts.txt)
curl -s -c jar -H 'Content-Type: application/json' \
  -d '{"email":"sarah.chen@trialmatch.local","password":"<generated>","role":"crc"}' \
  http://127.0.0.1:8000/api/auth/login          # → {"user":…, "csrf":"<token>", …}

# start a screening (CSRF header required)
curl -s -b jar -H 'Content-Type: application/json' -H 'X-CSRF-Token: <token>' \
  -d '{"patient":"TM-00090001","trial":"AML-204"}' \
  http://127.0.0.1:8000/api/screenings
```
