# Deploying TrialMatch AI (Render first, Hugging Face Spaces as the alternative)

The web app is one Docker container. Both databases stay on Supabase:

| Store | Schema | How the app uses it | Env var |
|---|---|---|---|
| Workflow store | `trialmatch_app` | read/write: users, sessions, screenings, decisions, hash-chained audit | `SUPABASE_DB_URL` |
| Clinical dataset | `trialmatch_project` | read-only (every connection runs `SET default_transaction_read_only = on`) | `PROJECT_DATABASE_URL` |

Nothing secret is in the image: `.dockerignore` is a whitelist (`requirements.txt`, `app/`, `docs/reports/*.json`), so `.env`, `data/`, generated CSVs, tests and tooling never enter it. The "Performance at scale" admin page reads the saved `docs/reports/benchmarks-scale.json` that is baked into the image, so hosting needs no benchmark schemas.

The hosted build runs with `AI_PROVIDER=disabled`: there is no model on a free host. Analyze still shows the rule engine's results; the Copilot's Ask box is disabled and says "The AI Copilot is not available on this server. Rule-based results are shown."

## Before you deploy (once)

1. **Supabase is already set up** (`trialmatch_app` schema applied, dataset loaded). Check with the admin page "Pipeline & indexing" locally, or `python data_pipeline/validate_data.py`.
2. **Use the Supabase *session pooler* URLs** (Supabase → Connect → Session pooler, port 5432, host `aws-…pooler.supabase.com`). The direct `db.<ref>.supabase.co` host is IPv6-only on the free plan and Render/Hugging Face can't reach it. URL-encode special characters in the password.
3. **Demo accounts:** `python scripts/create_demo_accounts.py` creates `demo.crc@`, `demo.pi@` and `demo.admin@trialmatch.demo` and writes their passwords only to `data/demo-sign-ins.txt` (git-ignored). `--rotate` gives them new passwords and signs them out everywhere.
4. **Build and smoke-test the image locally** (needs Docker Desktop running):

   ```bash
   docker build -t trialmatch-ai .
   docker run --rm -p 8080:8080 --env-file .env -e PORT=8080 -e AI_PROVIDER=disabled \
       -e COOKIE_SECURE=false -e TRUSTED_PROXY_HOPS=0 trialmatch-ai
   # in a second terminal:
   python scripts/smoke_container.py --url http://127.0.0.1:8080 --accounts data/demo-sign-ins.txt \
       --expect-ai-disabled --expect-benchmarks --output docs/evidence/container-smoke.json
   ```

   `COOKIE_SECURE=false` is only for plain-HTTP local testing; hosted it must be `true`.

   `docker --env-file` keeps quotes literally: if `.env` has `KEY="value"`, the container receives the quotes and fails with `missing "=" after …` at startup. Use unquoted values in the file you pass to Docker (python-dotenv, which the app uses locally, accepts both). Hosting dashboards take the bare value.

## Render (recommended)

1. Push the repository to GitHub (the user does this; `.env` and `data/` are git-ignored).
2. Render dashboard → **New → Blueprint** → pick the repository. Render reads `render.yaml`: one Docker web service `trialmatch-ai`, free plan, health check `/api/health`, auto-deploy off.
3. Render asks for the values marked `sync: false`:

   | Key | Value |
   |---|---|
   | `SUPABASE_DB_URL` | the session pooler URL of the workflow store |
   | `PROJECT_DATABASE_URL` | the session pooler URL used for the dataset (can be the same database) |
   | `PUBLIC_ORIGIN` | `https://<service-name>.onrender.com` (no trailing slash). Fill it after the first deploy shows the URL, then redeploy |

4. **Deploy.** The first build takes a few minutes. Open `https://<service>.onrender.com/api/health` → `{"status":"ok"}`.
5. Smoke-test the live site:

   ```bash
   python scripts/smoke_container.py --url https://<service>.onrender.com --accounts data/demo-sign-ins.txt \
       --expect-ai-disabled --expect-benchmarks --output docs/evidence/render-smoke.json
   ```

6. Check behind-the-proxy rate limiting. `render.yaml` sets `TRUSTED_PROXY_HOPS=1`, assuming Render adds one `X-Forwarded-For` hop (not verified until the first deploy; Render's edge may add more). The app records the client IP only in the sign-in rate-limit table, not in the audit log. So: make one deliberately failed sign-in on the live site, then in the Supabase SQL editor run `SELECT key FROM trialmatch_app.attempts WHERE key LIKE 'ip:%';`. Your public IP should be there. If you see a Render/Cloudflare address instead, raise `TRUSTED_PROXY_HOPS` by one and redeploy.

**Free-plan behaviour:** the service sleeps after 15 minutes without traffic; the next visit waits about a minute while it starts. Open the site a minute before a demo.

## Hugging Face Spaces (alternative)

1. Create a Space → SDK **Docker** → blank template.
2. Push this repository to the Space (or copy `Dockerfile`, `requirements.txt`, `app/`, `docs/reports/*.json`), and put this front matter at the top of the Space's `README.md`:

   ```yaml
   ---
   title: TrialMatch AI
   sdk: docker
   app_port: 7860
   ---
   ```

3. Space → Settings → **Variables and secrets**: secrets `SUPABASE_DB_URL`, `PROJECT_DATABASE_URL`; variables `PORT=7860`, `PUBLIC_ORIGIN=https://<user>-<space>.hf.space`, and `TRUSTED_PROXY_HOPS=1`. The Dockerfile already sets `DATABASE_MODE=supabase`, `AI_PROVIDER=disabled`, `COOKIE_SECURE=true`.
4. The container runs as uid 1000, which is what Spaces expects. Free Spaces sleep after about 48 hours without traffic.
5. Run the same smoke script against `https://<user>-<space>.hf.space`.

## All environment variables

| Variable | Hosted value | Default | Meaning |
|---|---|---|---|
| `DATABASE_MODE` | `supabase` | `supabase` | `sqlite_demo` only for offline synthetic tests |
| `SUPABASE_DB_URL` | secret | — | workflow store (`trialmatch_app`), read/write |
| `SUPABASE_SSLMODE` | `require` | `require` | |
| `SUPABASE_POOL_SIZE` | `4` | `4` | reused workflow-store connections per instance; keep the total under the Supabase pooler limit |
| `PROJECT_DATABASE_URL` | secret | — | dataset (`trialmatch_project`), read-only; empty = "Patient dataset not configured" |
| `PROJECT_DATABASE_SSLMODE` | `require` | `require` | |
| `DATASET_AS_OF` | `2026-12-01` | `2026-12-01` | the dataset's fixed evaluation date |
| `AI_PROVIDER` | `disabled` | `disabled` | `ollama` only where an Ollama server runs next to the app |
| `OLLAMA_HOST`, `OLLAMA_MODEL`, `OLLAMA_TIMEOUT_SECONDS`, `OLLAMA_NUM_CTX` | unset | `http://127.0.0.1:11434`, `llama3.1:8b`, `120`, `8192` | only used with `AI_PROVIDER=ollama` |
| `COOKIE_SECURE` | `true` | `false` | session cookie only over HTTPS |
| `PUBLIC_ORIGIN` | `https://<host>` | request URL | the only origin allowed to POST (CSRF defence) |
| `TRUSTED_PROXY_HOPS` | `1` | `0` | how many proxies add `X-Forwarded-For`; used for per-IP sign-in rate limits |
| `SESSION_MINUTES` | `30` | `30` | session lifetime |
| `PORT` | set by the host | `8000` | listening port inside the container |
| `TRIALMATCH_DATA_DIR` | unset | `./data` | runtime scratch (SQLite mode only) |

## After deploying: checklist

- [ ] `/api/health` is ok; the smoke script passes against the public URL.
- [ ] Sign in as each demo role; the Copilot panel says the AI is not available; Analyze works.
- [ ] Admin → Performance at scale shows 10K / 100K / 1M.
- [ ] One failed sign-in, then `SELECT key FROM trialmatch_app.attempts WHERE key LIKE 'ip:%';` shows your public IP (proxy hops correct).
- [ ] Share the URL and `data/demo-sign-ins.txt` contents privately with graders; rotate the passwords after the course (`--rotate`).
