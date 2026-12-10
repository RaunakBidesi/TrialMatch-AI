# Documentation index

| Document | Audience | Contents |
|---|---|---|
| [USER-GUIDE.md](USER-GUIDE.md) | Coordinators, investigators, admins | Step-by-step use of each role's workspace and the AI Copilot |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Developers, reviewers | Components, request lifecycle, rule engine, design decisions |
| [DATABASE.md](DATABASE.md) | Developers, graders | Both schemas, ER diagram, indexes, benchmarks, audit hash chain |
| [DATA-SPEC.md](DATA-SPEC.md) | Developers, graders | Design of the 50,000-patient synthetic dataset (distributions, quality defects, curated test patients) and what the app still needs to use it |
| [DATA-PROFILE.md](DATA-PROFILE.md) | Developers, graders | **Measured** profile of the generated data: integrity, skew, prevalence, timing, screening results |
| [BENCHMARKS.md](BENCHMARKS.md) | Developers, graders | Query timings on Supabase with and without indexes, plans and interpretation |
| [API.md](API.md) | Developers | Every HTTP endpoint with roles, bodies and errors |
| [SUPABASE-SETUP.md](SUPABASE-SETUP.md) | Whoever connects the database | Connection strings, schema, dataset load, verification checklist |
| [OPERATIONS.md](OPERATIONS.md) | Operators | `.env` reference, run modes, Ollama, backup/recovery, troubleshooting |
| [SECURITY.md](SECURITY.md) | Reviewers | Controls in place and known limitations |
| [DEVELOPMENT.md](DEVELOPMENT.md) | Contributors | Setup, tests, conventions, how to extend |
| [guides/INSTALL-WINDOWS.md](guides/INSTALL-WINDOWS.md) | Windows users | Installation and troubleshooting |
| [guides/INSTALL-MAC.md](guides/INSTALL-MAC.md) | Mac users | Installation and troubleshooting |
| [reports/](reports/README.md) | Reviewers | Audit and test reports (PDF) |
| [evidence/](evidence/README.md) | Reviewers | Raw logs and JSON behind those reports |
| [images/er-diagram-v2.mmd](images/er-diagram-v2.mmd) · [images/er-diagram-app.mmd](images/er-diagram-app.mmd) | Everyone | Entity-relationship diagrams (Mermaid) of the 12-table dataset and the workflow store; rendered in [DATABASE.md](DATABASE.md). `er-diagram.png` is the midterm (v1) design |

Other docs live next to the code they describe:
[`app/`](../app/README.md) · [`supabase/`](../supabase/README.md) · [`data_pipeline/`](../data_pipeline/README.md) · [`scripts/`](../scripts/README.md) · [`tests/`](../tests/README.md) · [`data/`](../data/README.md) · [`requirements/`](../requirements/README.md) · [`../CHANGELOG.md`](../CHANGELOG.md)
