# Reports

| File | What it is |
|---|---|
| `TrialMatch-AI-Audit-Report.pdf` | *Comprehensive audit report* (audit TM-2026-1106, 6 Nov 2026): architecture, defects found in the uploaded 1.1.0 starter, the remediation implemented in 2.0.0, and the evidence still needed before any operational clinical use |
| `TrialMatch-AI-Test-Report.pdf` | *Execution and test report*: environment, PASS/FAIL/BLOCKED vocabulary, final results (75 automated checks, 43 browser checks, 38 real-model browser checks, clean install, dependency scan) and the full executed test inventory |
| `STARTER-TEST-REPORT.txt` | The *original* starter's self-reported checks. **Historical only** — superseded and not validation evidence |

Raw logs behind these reports: [`../evidence/`](../evidence/README.md). Summary of changes: [`../../CHANGELOG.md`](../../CHANGELOG.md).

Both PDFs describe themselves as **AI-assisted engineering records** — not regulatory certification, legal opinion, clinical validation or a signed quality-unit release. They record Supabase integration as **BLOCKED** at audit time (no usable credentials were supplied); that is the step still pending — see [`../SUPABASE-SETUP.md`](../SUPABASE-SETUP.md).
