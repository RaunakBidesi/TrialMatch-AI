# `scripts/` — launchers and utilities

| Script | Purpose |
|---|---|
| `launch.py` | The real launcher. Checks the port, initializes the database (fails closed for Supabase), optionally starts Ollama / pulls the model, runs `uvicorn app.main:app` on `127.0.0.1`. Flags: `--demo` (SQLite in `data/demo`), `--setup-ai` (start Ollama and download the configured model) |
| `start_windows.bat` | Creates `.venv`, installs `requirements.txt`, creates `.env` from the template if missing, runs `launch.py` |
| `start_mac_linux.sh` | Same for macOS/Linux (honors `TRIALMATCH_SKIP_INSTALL=1`) |
| `backup.py` | `python scripts/backup.py NEW_FILE` — SQLite online backup, or `pg_dump` of the `trialmatch_app` schema. Refuses to overwrite; removes partial output on failure |
| `smoke_copilot.py` | End-to-end Copilot check with the **live** Ollama model (`OLLAMA_MODEL`). It runs its own app server with a temporary workflow store and reads the dataset read-only (Supabase if `PROJECT_DATABASE_URL` is set, otherwise an offline 1 % copy). Checks: AI status ready; a grounded answer (the latest creatinine for patient 90001 matches the chart); the busiest patient answered within the timeout; the worst-case question; refusal without calling the model; the audit entry names the model and the hash chain holds; answers cut at the length limit are labelled; the streaming endpoint delivers stages, tokens and a final answer equal to the streamed text; no prompt exceeds `OLLAMA_NUM_CTX` (the true prompt size is measured by replaying each request). Writes `docs/evidence/copilot-live.json`; exit 0 only if all pass |
| `smoke_dataset.py` | Read-only end-to-end check of the app's dataset layer against `PROJECT_DATABASE_URL` (Supabase): directory total, the 11 curated outcomes, live evaluation = precomputed for 200 random screenings, chart and candidate-scan latency. Writes `docs/evidence/smoke-dataset.json`; exit 0 only if all pass |
| `create_demo_accounts.py` | Creates the three demo sign-ins (`--rotate` for new passwords); passwords go only to `data/demo-sign-ins.txt` |
| `smoke_container.py` | End-to-end check of a running container or the hosted site for every role (`--url`, `--accounts`, `--expect-ai-disabled`, `--expect-benchmarks`) |
| `e2e_live.py` | Live browser run on Supabase that walks each role's workflow and saves the user-guide screenshots (writes tagged screenings) |
| `table_sizes.py` | Read-only: rows, table and index size per table for each schema → `docs/reports/table-sizes.json` |
| `report_scale.py` | Combines the 10K/100K/1M benchmark runs into `docs/reports/benchmarks-scale.json` and `docs/BENCHMARKS-SCALE.md` |
| `build_project_page.py` | Fills the generated blocks of `docs/PROJECT-PAGE.md` (`--check`, `--url`); `--html` writes the shareable page with sign-ins to `publish/` |
| `remove_legacy_demo.py` | One-time cleanup of the old seeded demo patients/trials from the workflow store (with backup) |
| `share_demo.sh` | Optional Cloudflare Quick Tunnel for a public **synthetic** demo (requires `cloudflared`; not validated) |

You normally use the thin wrappers in the repo root instead: `start.bat`, `start.sh`, `start-demo.bat`, `Start-TrialMatch.command`, `Start-Demo.command`.

Nothing here installs system software, requests administrator rights, or opens a public link on its own. Details: [docs/OPERATIONS.md](../docs/OPERATIONS.md).
