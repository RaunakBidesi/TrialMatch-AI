# TrialMatch AI — Apple Silicon Mac installation

> Part of the [documentation set](../README.md). For Windows see [INSTALL-WINDOWS.md](INSTALL-WINDOWS.md); for connecting Supabase see [../SUPABASE-SETUP.md](../SUPABASE-SETUP.md).

This release requires Python 3.10+ (3.12 recommended), internet for the first dependency installation, and a Supabase database connection. macOS/Apple Silicon startup was reviewed, not executed on a Mac. Linux launcher execution was tested.

**Run immediately with Supabase deferred:** after installing Python and Ollama, use `bash start.sh --demo --setup-ai`, or open `Start-Demo.command`. This explicit demo mode uses `data/demo` and generated private accounts. Use `bash start.sh --demo` on later starts. The Supabase steps below can wait until you are ready to connect it.

1. Extract the complete ZIP into a writable folder. Do not run it from inside the archive.
2. Install Python from https://www.python.org/downloads/macos/ if `python3 --version` is unavailable or older than 3.10.
3. Open your **test Supabase project**. In SQL Editor, apply `supabase/schema.sql`. This creates a new private `trialmatch_app` schema; it does not migrate or delete the earlier starter's public `trialmatch_*` tables. Keep this schema out of the exposed API schemas. Existing real records should not be imported into this evaluation release.
4. In Finder, duplicate `.env.example` as `.env`, or run `cp .env.example .env` in Terminal. Copy the exact **Session pooler** PostgreSQL URL from Supabase's Connect panel into `SUPABASE_DB_URL`. It contains the database password; URL-encode special characters. Use a session pooler/direct connection, not the transaction pooler. Project API keys and project HTTP URL cannot replace this database URL.
5. Leave `DATABASE_MODE=supabase`. The default `SUPABASE_SSLMODE=require` requires encrypted database transport but does not provide full host/certificate validation. For stronger validation, download the project CA certificate from Supabase, put `sslrootcert=/absolute/path/to/ca.crt` in the connection URL query and set `SUPABASE_SSLMODE=verify-full`. Have your database administrator provision a dedicated least-privilege backend role before remote evaluation; a project-owner URL is an evaluation convenience with broad privilege.
6. In Terminal enter `cd `, drag the project folder (the one containing `start.sh`) into the Terminal window, press Return, then run:

```bash
bash start.sh
```

The launcher creates `.venv`, installs pinned runtime packages, checks the database and port, and runs the web application in the foreground. It starts installed Ollama when configured. It does not install Homebrew, Ollama or cloudflared, or open a public link. Model download requires the explicit `--setup-ai` flag. Open **http://127.0.0.1:8000**. `Start-TrialMatch.command` is included as an executable Finder launcher; macOS security policy may still require normal user approval. The Terminal command above needs no permission changes.

7. Read `data/initial-accounts.txt` to obtain the three private passwords (the launcher prints the actual location). Sign in to the corresponding role with its generated password. Use **Change password**, save passwords privately, and remove the initial credentials file after all accounts have been rotated. The public login emails are examples, not secrets.
8. For the Copilot, install Ollama from https://ollama.com/download/mac and launch it. The example config uses `AI_PROVIDER=ollama`. Run `bash start.sh --setup-ai` to start an installed Ollama service and pull the configured model, or run `ollama pull llama3.1:8b` yourself. Analyze eligibility works without a model; Ask AI clearly reports failure when the model is unavailable. Large models need substantial RAM/disk; select a smaller supported model if needed and retest it. Live inference was tested on Linux/CPU; your Mac performance remains unverified. The timeout is configurable with `OLLAMA_TIMEOUT_SECONDS` (default 120 seconds). On a machine without a GPU, `llama3.2:3b` with `OLLAMA_TIMEOUT_SECONDS=300` is the tested option (see docs/OPERATIONS.md).
9. Stop the application using **Ctrl+C**. Restart with `bash start.sh`; database records persist. If port 8000 is already in use, set `APP_PORT=8001` in `.env` and use the printed URL. The launcher will not kill unrelated processes.

For offline development without a Supabase connection, explicitly set `DATABASE_MODE=sqlite_demo` in `.env`. This is synthetic local test mode and does not verify your Supabase integration. Returning to Supabase does not migrate the local demo records. Use a different `TRIALMATCH_DATA_DIR` when initializing a different empty database to avoid confusing private bootstrap credentials.

Troubleshooting:

- Database startup fails: verify the session-pooler URL, password encoding, TLS/network access and applied schema. The launcher hides driver details to avoid exposing secrets. Do not paste the database password into chat.
- Dependency installation fails: check network access and Python architecture/version. Delete only the generated `.venv` folder and rerun after correcting Python; do not delete your database or `.env`.
- Ask AI returns unavailable: check `ollama list`, the exact `OLLAMA_MODEL`, local Ollama service and `AI_PROVIDER=ollama`. No successful model inference is implied by a reachable service alone.
- Cookie/login issues after enabling remote HTTPS: remote use needs `COOKIE_SECURE=true`, trusted HTTPS, and reviewed proxy/origin handling. For loopback HTTP use `false`.
- Windows: install Python 3.10+, configure the same `.env`/Supabase schema, then run `start.bat`. The Windows scripts were inspected only.

See the audit and test reports for actual test scope and remaining clinical/security qualification work. Only synthetic data is authorized for this release.
