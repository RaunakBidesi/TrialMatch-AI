# TrialMatch AI — Windows installation

> Part of the [documentation set](../README.md). Mac users: [INSTALL-MAC.md](INSTALL-MAC.md). Supabase: [../SUPABASE-SETUP.md](../SUPABASE-SETUP.md).

## Prerequisites

- **Windows 10/11** with **Python 3.10 or newer** installed from <https://www.python.org/downloads/windows/> with the *py launcher* enabled (the installer's default). Check: `py -3 --version`.
- Internet access for the first run (installs pinned packages into a local `.venv`).
- Optional: [Ollama for Windows](https://ollama.com/download/windows) for the AI Copilot. Everything else works without it.

## Run in demo mode (no database needed)

From the project folder (the one containing `start.bat`):

```bat
start.bat --demo
```

1. The script creates `.venv`, installs `requirements.txt`, copies `.env.example` to `.env` if you have none, and starts the server.
2. Open **http://127.0.0.1:8000**.
3. Passwords for the three accounts are in `data\demo\initial-accounts.txt`.
4. Stop with **Ctrl+C**.

Verified on Windows 11 with Python 3.13 (demo mode: install, start, `/api/health` and UI served). `--demo` forces `DATABASE_MODE=sqlite_demo` and stores everything in `data\demo\` — synthetic data only, and not a test of Supabase.

`start-demo.bat` is the same thing plus `--setup-ai` (starts Ollama and downloads the configured model if `AI_PROVIDER=ollama`).

## Run against Supabase

Complete [SUPABASE-SETUP.md](../SUPABASE-SETUP.md), then:

```bat
start.bat
```

## Running tests / pipeline scripts

Use the project's virtual environment:

```bat
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe data_pipeline\validate_data.py
```

The browser workflow tests (`tests\run_browser.py`) and the clean-install test are Linux/macOS oriented.

## Troubleshooting

| Problem | Fix |
|---|---|
| `Python 3.10+ is required.` | Install Python and tick *py launcher*; reopen the terminal |
| `Port 8000 is in use` | Set `APP_PORT=8001` in `.env`, or stop the other program |
| Antivirus/SmartScreen blocks the `.bat` | Run it from a terminal (`cmd` or PowerShell) instead of double-clicking |
| A `.venv` copied from a Mac/Linux machine (`bin/` instead of `Scripts/`) | Delete the `.venv` folder (only that) and rerun `start.bat` |
| `Database startup failed` | See the error types in [SUPABASE-SETUP.md](../SUPABASE-SETUP.md#23-start-the-app); use `--demo` to confirm the app itself runs |
