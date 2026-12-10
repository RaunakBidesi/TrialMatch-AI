# Requirements

The official brief for the course project this repository answers.

| File | Description |
|---|---|
| [`midterm_req.docx`](midterm_req.docx) | *Data Management for Advanced Data Science Application — Class Project*, Fall 2026: scope, technology rules, data expectations, deliverables, deadlines and grading |

Not to be confused with `requirements.txt` in the repository root, which lists the **Python package** dependencies.

## How the project maps to the brief

| Brief asks for | Where it lives |
|---|---|
| An application that involves a database | `app/` (FastAPI + UI) on Supabase PostgreSQL / SQLite demo — [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md) |
| ER diagram, schema, data plan | [docs/DATABASE.md](../docs/DATABASE.md), [docs/images/er-diagram-v2.mmd](../docs/images/er-diagram-v2.mmd), [docs/PROJECT-PAGE.md](../docs/PROJECT-PAGE.md), `data_pipeline/sql/schema.sql` |
| Large generated, realistic data | `data_pipeline/` — ~1.83 M synthetic rows across 12 tables (50,011 patients), loaded into Supabase and used by the app |
| Ability to inspect how queries execute | `data_pipeline/benchmark.py` (`EXPLAIN (ANALYZE, BUFFERS)`) and `data_pipeline/sql/indexes.sql` |
| User instruction guides | [docs/USER-GUIDE.md](../docs/USER-GUIDE.md), [docs/guides/](../docs/guides/) |
| Documented codebase | Per-folder READMEs and [docs/](../docs/README.md) |
| Working site with sample sign-ins | `start.bat` / `start.sh`; accounts in `data/initial-accounts.txt` ([docs/SUPABASE-SETUP.md](../docs/SUPABASE-SETUP.md)) |
