# Evidence

Raw artifacts produced during the release-2.0 audit (6 Nov 2026). They support the PDFs in [`../reports/`](../reports/README.md) and are kept unmodified as a record. Paths inside them refer to the package layout at the time of the audit (`TrialMatch-AI-Company-Package/…`), not to the current repository layout.

| Artifact | Shows |
|---|---|
| `api-tests.log`, `api-tests.xml` | pytest output / JUnit XML for the API and rule tests |
| `browser-tests.json`, `browser-tests.log`, `browser-live-tests.json` | Real-Chromium workflow results (mock and live-Ollama variants) |
| `live-ollama-initial.json`, `live-ollama-final.json`, `live-ollama-final.log` | Real model challenge runs — initial 45 s timeout failure and the fixed final run |
| `ollama-runtime-sha256.txt` | Checksum of the Ollama runtime used |
| `clean-install.json`, `clean-install.log` | Fresh-venv install, launch, restart and persistence test |
| `dependency-audit-final.json`, `dependency-audit-final.log`, `pip-check.log` | `pip-audit` advisories scan and dependency consistency check |
| `static-checks.json` | Static package/JS/shell checks |
| `input-inventory.json`, `FILE-INVENTORY.json` | Hashes and review notes for the files received and delivered |
| `audit-findings.json` | Machine-readable list of audit findings and their resolution |

**Added 9 Dec 2026 (dataset integration), current repository layout:**

| Artifact | Shows |
|---|---|
| `smoke-dataset.json` | `scripts/smoke_dataset.py` against Supabase: total 50,011, curated 11/11, live = precomputed 200/200, chart and candidate-scan latency |
| `browser-dataset.json`, `browser-dataset/*.png` | `tests/browser_dataset.py`: 9 real-Chromium scenarios on a 1 % offline dataset (directory, chart, history, evaluation, candidates, start-screening, Copilot, PI approval, escaping), failed-request log and screenshots |
