# Guide for coordinators (CRC)

**Who you are:** a clinical research coordinator. You find patients who might fit a trial, check the evidence behind each criterion, and do the first-pass triage. **Why you come here:** instead of reading charts one by one, the rule engine evaluates every criterion against the records and shows you the source of each result, so you spend your time on the cases that need judgement.

All data is synthetic (50,011 generated patients, 100 trials, evaluated as of 2026-12-01). The app supports decisions; it never contacts or enrolls anyone.

## Sign in

1. Open the site and choose the **Coordinator (CRC)** card.
2. Sample account: `demo.crc@trialmatch.demo`, password: see the project page.
3. Sessions last 30 minutes. To switch roles, sign out first.

## Steps

**1. Find a patient.** *Patients* searches all 50,011 patients by name, MRN (`TM-…`) or id (press **Enter**); filter by diagnosis, sex or age.

![Directory search](../images/guide/crc-01-directory.png)

**2. Read the chart and evaluate.** *Open chart* shows labs with trends, genomics, notes, medications and the complete event history (**Load more**, filter by type). Pick a trial under **Evaluate against a trial**: each criterion shows PASS, FAIL or UNKNOWN with its source record and date.

![Chart and AML-204 evaluation](../images/guide/crc-02-chart-evaluation.png)

**3. Find candidates for a trial.** *Clinical trials* → **Find candidates**. The population is everyone the trial's diagnosis and age criteria could fit; **Scan next 100 patients** evaluates them live. Filter by outcome and start a review from a row. On the hosted site the first scan takes a few seconds.

![Candidates for AML-204](../images/guide/crc-03-candidates.png)

**4. Review the case (Screening dossier).** **Mark CRC reviewed**, then choose:
- **Mark ready for outreach** when *every* criterion is PASS. The case is ready for coordinator outreach per protocol.
- **Mark not eligible** when at least one criterion is FAIL.
- **Escalate to PI / Sub-I** for anything UNKNOWN or uncertain. A ready-for-outreach case can still be escalated if something changes.

Add **Case notes** for the team (for example contact preferences or records you are waiting for). Notes never change eligibility.

![Ready-for-outreach dossier with a case note](../images/guide/crc-04-dossier-ready.png)

**5. Track your work.** The *Screening queue* lists every case and its status.

![Screening queue](../images/guide/crc-05-queue.png)

**Copilot.** **✦ TrialMatch AI Copilot** (bottom right) → **Analyze eligibility** runs the same rules for the selected patient and trial. If every criterion passes it offers to mark the case ready for outreach (you confirm). **Ask AI** needs a local model; on the hosted site it is switched off and the panel says so.

## Only this role

- Start screenings and do the first-pass triage (CRC reviewed, Not eligible, Ready for outreach, Escalate).
- Run candidate scans for a trial.
- You cannot approve a patient for contact or medically exclude one: that is the investigator's decision.

If you see *"Record changed; refresh before retrying"*, someone else moved the case: reopen it and try again.
