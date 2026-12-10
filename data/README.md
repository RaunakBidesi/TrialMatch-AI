# `data/` — runtime state

Created and managed by the application. **Git-ignored; never commit.** Safe to delete only when you intend to reset the store (see below).

| Path | Contents |
|---|---|
| `data/demo/trialmatch.sqlite3` | SQLite database for `--demo` mode |
| `data/demo/initial-accounts.txt` | Generated sign-in passwords for the demo store |
| `data/demo/ollama.log` | Output of an Ollama process started by the launcher |
| `data/initial-accounts.txt` | Generated passwords written when a non-demo store (Supabase) is first initialized |

Override the location with `TRIALMATCH_DATA_DIR`.

**Resetting the demo:** stop the app, delete `data/demo/trialmatch.sqlite3` **and** `data/demo/initial-accounts.txt`; the next `--demo` start creates fresh data and new passwords.

Once you have signed in, changed the passwords and stored them in a password manager, delete the `initial-accounts.txt` file.

Not to be confused with `data_pipeline/output/`, which holds the generated million-row CSV dataset.
