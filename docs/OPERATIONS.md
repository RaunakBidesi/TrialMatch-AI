# Operations

Configuration, running modes, AI setup, backup/recovery and troubleshooting.

## Configuration (`.env`)

Copy [`.env.example`](../.env.example) to `.env` (the launcher does this automatically on first run). `.env` is git-ignored and must stay private.

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_MODE` | `supabase` | `supabase` or `sqlite_demo`. The launcher never silently falls back from Supabase to SQLite |
| `SUPABASE_DB_URL` | — | PostgreSQL URL (session pooler) for the web app store (`trialmatch_app`) |
| `SUPABASE_SSLMODE` | `require` | `require`, `verify-ca` or `verify-full` (weaker modes are refused) |
| `PROJECT_DATABASE_URL` | — | The 50,011-patient dataset (`trialmatch_project`): `postgresql://…` (Supabase), or `sqlite:///<absolute path>` for an offline copy from `data_pipeline/build_sqlite.py`. Used by `data_pipeline/` and by the app (directory, charts, candidates, Copilot), read-only. Unset → the clinical pages show a "dataset not configured" notice (no seeded patients); `--demo` builds an offline 1 % copy |
| `PROJECT_DATABASE_SSLMODE` | `require` | TLS mode for the above |
| `DATASET_AS_OF` | `2026-12-01` | The date dataset patients are evaluated at (the dataset's fixed as-of date). Changing it makes live results differ from the precomputed screenings |
| `AI_PROVIDER` | `disabled` (`ollama` in `.env.example`) | `ollama` enables the local Ollama Copilot. Anything else disables it: the hosted site runs with `disabled`, and the Copilot panel says the AI is not available while rule-based results still show |
| `OLLAMA_HOST` | `http://127.0.0.1:11434` | Must be loopback `http` |
| `OLLAMA_MODEL` | `llama3.1:8b` | Model name; changing it requires re-evaluation |
| `OLLAMA_TIMEOUT_SECONDS` | `120` | Per-request model timeout. Use `300` for `llama3.2:3b` on a CPU-only laptop. The value is sent to the browser at sign-in, and the Copilot panel waits that long plus 60 s; other requests time out at 150 s |
| `OLLAMA_NUM_CTX` | `8192` | Model context window in tokens (2048–131072). The app sends `truncate: false`, so a prompt that doesn't fit gets a 422 asking the user to shorten the question, instead of being cut silently |
| `APP_PORT` | `8000` | Listening port of the local launcher (always bound to `127.0.0.1`) |
| `PORT` | `8000` | Container only (`Dockerfile`): the port uvicorn binds on `0.0.0.0`; set by Render |
| `SESSION_MINUTES` | `30` | Absolute session lifetime |
| `COOKIE_SECURE` | `false` | `true` only behind HTTPS |
| `PUBLIC_ORIGIN` | — | Browser-visible HTTPS origin, e.g. `https://trialmatch-ai-um3m.onrender.com` (no trailing slash). If it doesn't match the real URL, every browser sign-in gets `403 Cross-origin request rejected` |
| `TRUSTED_PROXY_HOPS` | `0` | Number of reverse proxies in front of the app (`1` on Render). With N > 0 the client IP for sign-in throttling is the N-th `X-Forwarded-For` entry from the right |
| `SUPABASE_POOL_SIZE` | `4` | Idle PostgreSQL connections the workflow store keeps for reuse (0 disables the pool) |
| `TRIALMATCH_DATA_DIR` | `data/` (`data/demo/` with `--demo`) | Where SQLite DB, initial accounts and Ollama log live |
| `TRIALMATCH_SKIP_INSTALL` | `0` | `1` skips `pip install` in the Mac/Linux launcher |

## Running modes

| Command | Database | Notes |
|---|---|---|
| `start.bat` / `bash start.sh` | Supabase (`SUPABASE_DB_URL`) | Fails closed with a clear message if not configured |
| `start.bat --demo` / `bash start.sh --demo` | SQLite in `data/demo/` | Synthetic local evaluation |
| `… --setup-ai` | either | Also start installed Ollama and `ollama pull` the configured model |
| `start-demo.bat`, `Start-Demo.command` | SQLite demo | Shortcut for `--demo --setup-ai` |
| `Start-TrialMatch.command` | Supabase | Mac Finder launcher |

The launcher, in order: checks the port → initializes the database → (if `AI_PROVIDER=ollama`) starts/checks Ollama → starts `uvicorn app.main:app` on `127.0.0.1`. `Ctrl+C` stops the app and any Ollama process the launcher started.

### Resetting the demo store

Stop the app and delete `data/demo/trialmatch.sqlite3` and `data/demo/initial-accounts.txt`; the next `--demo` start recreates the workflow database (no seed data; patients and trials come from the dataset) and **new** account passwords.

## Demo accounts (hosted site)

`python scripts/create_demo_accounts.py` creates `demo.crc@`, `demo.pi@` and `demo.admin@trialmatch.demo` in the configured workflow store and writes their generated passwords **only** to `data/demo-sign-ins.txt` (git-ignored). Existing accounts are skipped; `--rotate` gives them new passwords and revokes their sessions. `python scripts/build_project_page.py --html` puts the sign-ins on the published project page (`publish/`, git-ignored). After a rotation, rebuild that page.

Hosting: [DEPLOY.md](DEPLOY.md). Check a deployed site with `python scripts/smoke_container.py --url <site> --accounts data/demo-sign-ins.txt --expect-ai-disabled --expect-benchmarks`.

## AI Copilot (Ollama)

1. Install Ollama (<https://ollama.com/download>).
2. In `.env`: `AI_PROVIDER=ollama`.
3. `ollama pull llama3.1:8b` (4.9 GB), or `ollama pull llama3.2:3b` (2.0 GB) on a machine without a supported GPU, or start with `--setup-ai`. Set `OLLAMA_MODEL` to match.
4. Start the app. Admin → Overview shows AI status: `ready`, `model missing` or `offline`.

"Analyze eligibility" never needs a model. CPU-only inference of the 8B model took roughly 3–40 s per answer in the 6 Nov audit (Linux/CPU, small demo records). Only loopback Ollama endpoints are accepted.

**Measured on the dataset (10 Dec 2026, `scripts/smoke_copilot.py`, report `docs/evidence/copilot-live.json`):**
- Setup: `llama3.2:3b` on a CPU-only Windows laptop (i7-1260P, 16 GB RAM). Ollama ignores the Iris Xe integrated GPU.
- Latency, measured cold (the script unloads the model before each question, as for the first question after a start; a repeated identical question is much faster because Ollama caches the prompt): 42 s for a short question, 92 s for the busiest patient with a long question, 229 s for the worst case. A dataset context is 1,700–2,300 tokens for typical questions; the model reads about 40 prompt tokens/s and writes about 18 tokens/s on this CPU. Hence the recommended `OLLAMA_TIMEOUT_SECONDS=300`.
- Worst case: a 2,000-character non-ASCII question. JSON escaping makes it 6,848 tokens, which is why `OLLAMA_NUM_CTX` defaults to 8192 rather than 4096. With 4096, Ollama had silently dropped two thirds of the prompt.
- Faster answers need a GPU or a cloud model (see Ollama's docs). A cloud model sends the synthetic records to Ollama's servers, so the "local AI" statements in this repository would no longer hold.

Re-run the check after changing the model or the window: `python scripts/smoke_copilot.py` (it uses its own temporary workflow store, reads the dataset read-only, and exits 0 only if all 9 checks pass, including the streaming endpoint).

## Backup and recovery

```bash
python scripts/backup.py <NEW_FILE_PATH>      # refuses to overwrite an existing file
```

- **SQLite demo:** online backup API, integrity-checked.
- **Supabase:** runs `pg_dump --format=custom --schema=trialmatch_app` (install PostgreSQL client tools so `pg_dump` is on `PATH`). This backs up the web app schema only, **not** `trialmatch_project`.

Backups contain password hashes and records — encrypt and restrict them. Restore into an isolated database first with `pg_restore`; never over an active database without an approved plan. Retention, point-in-time recovery and recovery objectives are for the operating organization to define; Supabase PITR/failover were not tested.

## Public demo link (optional, synthetic only)

`scripts/share_demo.sh` starts a Cloudflare Quick Tunnel to the local port. Start the app with `COOKIE_SECURE=true`, set `PUBLIC_ORIGIN` to the generated `https://…` origin, install `cloudflared` separately, then run the script. Not validated; never for operational use.

## Troubleshooting

| Symptom | Check |
|---|---|
| `Port 8000 is in use` | Another process owns the port; change `APP_PORT` |
| `Database startup failed … Error type: X` | See [SUPABASE-SETUP.md](SUPABASE-SETUP.md#troubleshooting) |
| Everything works with `--demo` but not without | Supabase configuration (`.env`, schema applied?) |
| `Ask AI` unavailable | `ollama list`, exact `OLLAMA_MODEL`, `AI_PROVIDER=ollama`; a reachable service does not prove the model is installed |
| Login fails after enabling HTTPS | `COOKIE_SECURE=true`, `PUBLIC_ORIGIN` exact, proxy preserves Host/Origin |
| `.venv` created on another OS | Delete only `.venv` and rerun the launcher |
| Lost initial passwords | They are shown only once in `initial-accounts.txt`; for a demo store see *Resetting the demo store* |
