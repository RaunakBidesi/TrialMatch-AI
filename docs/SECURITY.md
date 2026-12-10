# Security model and limits

TrialMatch AI is a **synthetic-data evaluation application**. It is built with healthcare-grade habits but is **not** certified for HIPAA, GxP or 21 CFR Part 11 and has had no clinical validation. Do not enter real patient data.

## Controls in place

### Authentication & sessions
- Per-installation, randomly generated initial passwords (`secrets.token_urlsafe(18)`), written once to a `0600` file.
- Passwords hashed with **scrypt** (`n=16384, r=8, p=1`, 16-byte random salt); constant-time comparison; a dummy hash is checked for unknown emails to blunt user enumeration.
- Server-side sessions: random 256-bit cookie token, only its **SHA-256** is stored. Cookie is `HttpOnly`, `SameSite=Strict`, `Secure` when `COOKIE_SECURE=true`. Absolute 30-minute lifetime (`SESSION_MINUTES`) — not an idle timeout.
- Sessions are revoked on password change, role/activation change and logout.
- Sign-in throttling: 10 failures per email and 50 per IP per 15 minutes → `429`. Behind a reverse proxy (Render) the client IP is read from `X-Forwarded-For`, trusting only `TRUSTED_PROXY_HOPS` entries from the right, so a client cannot spoof a fresh bucket.
- Passwords must be ≥ 14 characters (change and user creation).

### Authorization
- Three roles enforced **on the server** for every endpoint; denials are audited.
- Administrators cannot read clinical records or use the Copilot; coordinators can mark a case ready for outreach only when every criterion is `PASS` (anything else goes to the investigator); only PIs can make medical decisions or record source reviews.
- Workflow transitions are validated against an allow-list; PI approval requires every criterion `PASS`.

### Request protection
- CSRF token required on authenticated mutations; `Origin` must match the app origin (or `PUBLIC_ORIGIN`); `Sec-Fetch-Site: cross-site` rejected; no wildcard CORS.
- JSON-only mutations, 32 KB body cap enforced on streamed/chunked bodies, strict Pydantic models that reject unknown fields.
- Responses carry a strict CSP (`script-src 'self'`, no inline scripts), `X-Frame-Options: DENY`, `nosniff`, `no-referrer`, `no-store`; HSTS when secure cookies are on.
- Only `index.html` and `app.js` are served; Python source and configuration are not exposed. UI text is escaped; no `eval`/inline handlers (enforced by a test).
- Audit CSV export neutralizes spreadsheet formula injection.

### Data & integrity
- All SQL is parameterized. Database transactions are atomic; versioned optimistic concurrency on screenings; uniqueness enforced by constraints.
- Supabase schema: access revoked from `PUBLIC`/`anon`/`authenticated`, RLS enabled on all tables, audit table protected by a mutation-blocking trigger. The backend uses a direct Postgres connection with TLS required.
- Screening snapshots freeze the evidence used. Hash-chained audit log; chain validity is shown to admins.

### AI safety
- Local Ollama only; loopback `http://` host enforced; no data leaves the machine.
- Deterministic rules decide eligibility; the model's output is untrusted text, labeled unverified, hashed in the audit, and cannot alter state.
- Prompt-level defenses plus a refusal filter. Rate-limited (20/min/user). Errors are explicit (HTTP 503) rather than falling back to invented answers.

## Known limitations and risks

| Item | Detail | Suggested action |
|---|---|---|
| Dataset reads | All `/api/clinical/*` patient-level endpoints need a clinical role (`crc`/`pi`) and write an `access` audit entry; `/status` needs a sign-in. Dataset connections are read-only (`default_transaction_read_only`), pooled (≤ 8), parameterized, with a 20 s statement timeout | Directory searches are audited per request. With real data, consider minimum-necessary views and pseudonymized audit records |
| **`.env` holds live credentials** | The local `.env` contains database URLs with passwords. It is git-ignored | Never commit/share it; rotate the Supabase DB password if it was ever shared; prefer a least-privilege DB role over the project owner |
| `sslmode=require` | Encrypts but does not verify the server certificate | Use `verify-full` + `sslrootcert` for stronger guarantees |
| Audit chain | Detects edits to retained rows, not tail truncation or a full rewrite by a database owner (owners bypass RLS and triggers) | Anchor chain heads externally; off-host backups; retention policy |
| Audit content | Entries can contain clinical references | Pseudonymize, restrict audit access, define retention if ever used with real data |
| Local HTTP | The launcher serves plain HTTP on `127.0.0.1` | For any remote use: HTTPS reverse proxy, `COOKIE_SECURE=true`, `PUBLIC_ORIGIN=<https origin>`, correct Host/Origin forwarding |
| No SSO / MFA / password reset / tenant isolation | Single organization, local accounts | Out of scope for this release |
| Session lifetime | Absolute 30 min, no idle timeout | Acceptable for evaluation |
| AI | Local models can hallucinate or be prompt-injected; no model accuracy validation | Clinical challenge set, model/digest pinning, qualified human review |
| Third-party licenses | Models, libraries and services not reviewed | Review before distribution (see `LICENSE-NOTICE.txt`) |
| `scripts/share_demo.sh` | Optional Cloudflare Quick Tunnel for public synthetic demos; not validated | Synthetic data only; never for operational use |
| Windows & Supabase | The audit never ran the Windows launcher or live Supabase. The Windows launcher was since run in demo mode (Windows 11, Python 3.13; 9 Dec 2026). Live Supabase is still unverified | Follow the checklist in [SUPABASE-SETUP.md](SUPABASE-SETUP.md) |

## Reporting and review

The AI-assisted audit and test reports are in [reports/](reports/README.md); raw evidence is in [evidence/](evidence/README.md). Each hardening change is listed in [../CHANGELOG.md](../CHANGELOG.md).
