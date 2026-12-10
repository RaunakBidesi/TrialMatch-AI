# Development guide

## Setup

```bash
python -m venv .venv
# Windows:      .venv\Scripts\python.exe -m pip install -r requirements-dev.txt
# macOS/Linux:  .venv/bin/python -m pip install -r requirements-dev.txt
```

| File | Contents |
|---|---|
| `requirements.txt` | Exact runtime dependency set (FastAPI, Starlette, uvicorn, httpx, psycopg 3, pydantic, python-dotenv) |
| `requirements-dev.txt` | `-r requirements.txt` + `pytest`, `playwright`, `pip-audit` |
| `requirements-lock.txt` | Full environment the tests were run in |

Run the app from source in demo mode: `python scripts/launch.py --demo` (or `start.bat --demo`).

## Tests

```bash
python -m pytest -q          # 256 tests, ~1.5–2.5 min, no network, no Supabase
```

The suite forces `DATABASE_MODE=sqlite_demo` and a temporary data directory, so it never touches your `.env` databases. See [../tests/README.md](../tests/README.md) for what each file covers and the opt-in browser/Ollama/clean-install checks.

> Do not point `TEST_DATABASE_MODE=supabase` at operational data; it exists for future integration testing against a throwaway project (`TEST_SUPABASE_DB_URL`).

## Code layout & conventions

- Backend code is intentionally compact. `app/main.py` holds routes and Pydantic models; **anything that changes state also writes an audit event in the same transaction** via `store.audit(...)`.
- Persistence goes through `store.db(write=False|True)`. Write SQL in the SQLite dialect with `?` placeholders; `store.Postgres` translates it. If you add a construct SQLite and PostgreSQL treat differently, extend the translation and add a test (`test_postgres_parameter_translation`).
- Evidence-handling rules live only in `app/eligibility.py`. Keep it conservative: when in doubt, return `UNKNOWN`. Bump `VERSION` when behavior changes; the version is stored with every screening.
- UI: no inline scripts or `on*=` attributes (CSP + test). Use `data-click="fn()"` attributes. Escape any server string before inserting it into HTML.
- Never log or return raw exception text from the database layer (it can include connection details).

## Adding things

| To add… | Touch |
|---|---|
| An API endpoint | Model + route in `app/main.py`, role dependency, audit call, test in `tests/test_api.py`, entry in [API.md](API.md) (`tests/test_contract.py` fails if a route is undocumented) |
| A trial with criteria | `data_pipeline/datagen/trials.py` (structured criteria: `field, operator (eq/gte/lte/range), value, unit, max_age_days`), then regenerate and reload the dataset; the app reads trials from `trialmatch_project` |
| A new rule operator | `app/eligibility.py` + tests in `tests/test_eligibility.py` |
| A table in the app schema | `supabase/schema.sql` **and** the SQLite block in `store.initialize()` |
| A table or column in the academic schema | `data_pipeline/sql/schema.sql`, `datagen/reference.py` `COLUMNS`, `generate_data.py`, `load_postgres.py` `TABLES`, `profile_data.py`/`validate_data.py`, [DATABASE.md](DATABASE.md); re-run `profile_data.py` |
| A trial criterion field | `app/evidence.py` (how the field is derived from raw rows), `datagen/trials.py` + `reference.FRESHNESS`, tests in `tests/test_evidence.py` |
| A distribution parameter or defect rate | `data_pipeline/datagen/reference.py` / `generate_data.py`; regenerate, run `profile_data.py`, and update [DATA-SPEC.md](DATA-SPEC.md) §13 if behavior changes |

## Release hygiene

- Keep secrets out of git: `.env` is ignored; verify with `git status` before committing.
- Generated CSVs (`data_pipeline/output/*.csv`) and runtime state (`data/`) are ignored; `manifest.json` and `expected_outcomes.json` are tracked. The generator must stay deterministic (`tests/test_dataset.py`): never use unseeded randomness or iterate sets of strings.
- Do not change the generator without re-running `python data_pipeline/profile_data.py`; commit the regenerated `docs/DATA-PROFILE.md`.
- Update [../CHANGELOG.md](../CHANGELOG.md) for behavior changes.
