# User guide

TrialMatch AI helps a clinical research team decide **which patients may be worth contacting for an AML trial**, with every criterion backed by visible evidence. Everything is **synthetic**: 50,011 generated patients and 100 generated trials, evaluated as of 2026-12-01.

> The system supports human decisions; it cannot enroll or contact patients, and its AI never decides eligibility.

## Guides per role

| Role | Guide | Sample sign-in |
|---|---|---|
| Clinical Research Coordinator (CRC) | [GUIDE-COORDINATOR.md](guides/GUIDE-COORDINATOR.md) | `demo.crc@trialmatch.demo` |
| Principal Investigator / Sub-I (PI) | [GUIDE-INVESTIGATOR.md](guides/GUIDE-INVESTIGATOR.md) | `demo.pi@trialmatch.demo` |
| System Administrator | [GUIDE-ADMIN.md](guides/GUIDE-ADMIN.md) | `demo.admin@trialmatch.demo` |

The passwords of the sample accounts are on the project page, not in this public repository.

## Signing in

1. Open the site (or, locally, **http://127.0.0.1:8000** after the [README quick start](../README.md#quick-start)).
2. Choose the card for your role, enter the email and password, and sign in. The role you pick must match the account's role.
3. Sessions last 30 minutes (absolute). Use **Change password** in the top bar (14+ characters). To switch roles, sign out first.

On a fresh local installation the first three accounts and their generated passwords are in `data/initial-accounts.txt` (`data/demo/initial-accounts.txt` in demo mode); `python scripts/create_demo_accounts.py` adds the three sample accounts.

## Key concepts

**Criterion results**

| Result | Meaning |
|---|---|
| `PASS` | Recent, sourced, valid evidence satisfies the criterion |
| `FAIL` | Recent, sourced, valid evidence contradicts the criterion |
| `UNKNOWN` | Evidence is missing, stale, future-dated, contradictory or unsourced. **Not** the same as FAIL |

**Screening status**

| Status | Meaning | Who moves it |
|---|---|---|
| Automated screening (`AUTOMATED_MATCH`) | The engine has evaluated the criteria | created by a CRC |
| CRC reviewed (`CRC_REVIEWED`) | The coordinator checked the evidence | CRC |
| Not eligible (`NOT_ELIGIBLE`) | Closed: a documented FAIL exists | CRC |
| Ready for outreach (`READY_FOR_OUTREACH`) | Every criterion PASS; ready for coordinator outreach per protocol. Can still be escalated | CRC (only when every criterion passes) |
| Pending MD review (`PENDING_MD_REVIEW`) | Escalated to the investigator | CRC |
| Approved for contact (`APPROVED_FOR_CONTACT`) | Investigator cleared the candidate (every criterion PASS) | PI |
| Medically excluded (`MEDICALLY_EXCLUDED`) | Investigator excluded the candidate | PI |

**Case notes.** Coordinators and investigators can add short notes to a case (3–1000 characters). They are shown in the dossier, kept in the audit log, and never change eligibility.

## TrialMatch AI Copilot (CRC and PI)

Click **✦ TrialMatch AI Copilot** (bottom right), choose a patient and a trial (the patient follows the chart or dossier you have open; type a name or MRN and press **Enter** to pick another).

- **Analyze eligibility**: the same deterministic rules, criterion by criterion. No AI model involved.
- **Ask AI**: a local language model (Ollama) answers questions using only the selected record. Answers begin **"UNVERIFIED AI-GENERATED TEXT"**, can take minutes on a laptop without a graphics card, and never change a screening; requests to enroll, prescribe, dose, contact patients or override rules are refused. **On a server without a model (such as the hosted demo) Ask is disabled and the panel says "The AI Copilot is not available on this server. Rule-based results are shown."**
- **Mark ready for outreach**: after Analyze or Ask, if the **rule engine** finds that every criterion passes, a coordinator is asked "Mark <patient> (<MRN>) ready for coordinator outreach on <trial>?". **Yes** creates the screening if needed and moves it to *Ready for outreach*, recording why in the audit trail; **No** changes nothing. There is no prompt when a criterion is FAIL or UNKNOWN (those go to the investigator), or if you switched patient or trial while an answer was being prepared. An investigator viewing a pending case is offered **Open dossier**; the decision itself is always made in the dossier with a written rationale.

Limit: 20 AI requests per minute per user.

## Troubleshooting

| Message | What to do |
|---|---|
| Invalid credentials or role | Check the email, password **and** the role card you chose |
| Too many sign-in attempts | Wait 15 minutes |
| Sign in required or session expired | Sign in again (30-minute session) |
| Record changed; refresh before retrying | Reopen the case and redo the action |
| A documented FAIL is required | "Not eligible" needs at least one `FAIL`; otherwise escalate |
| Every criterion must PASS; escalate for medical review | "Ready for outreach" needs every criterion PASS; escalate instead |
| Resolve every FAIL or UNKNOWN … before approval | Use **Record evidence review** on each remaining criterion |
| Patient dataset not configured | The server has no `PROJECT_DATABASE_URL`; see [OPERATIONS.md](OPERATIONS.md) |
| The AI Copilot is not available on this server | Expected on the hosted demo; locally, set `AI_PROVIDER=ollama` and start Ollama ([OPERATIONS.md](OPERATIONS.md)) |
| Forgot a password | An administrator cannot read passwords; ask them to create a new account, or rotate the sample accounts with `scripts/create_demo_accounts.py --rotate` |
