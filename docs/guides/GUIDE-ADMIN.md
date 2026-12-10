# Guide for administrators

**Who you are:** the system administrator. You manage who can sign in, watch the system's health and keep the audit trail trustworthy. **Why you come here:** the dashboard and audit log show what happened and when, without exposing patient records to you.

## Sign in

1. Open the site and choose the **System Administrator** card.
2. Sample account: `demo.admin@trialmatch.demo`, password: see the project page.
3. Sessions last 30 minutes. To switch roles, sign out first.

## Steps

**1. Overview.** Pick a period (1/7/30/90 days) and an activity type. Click a day's bar or a card to drill into the audit log; turn on auto-refresh (30 s). It shows users, screenings, pending reviews, rejected sign-ins, whether the audit chain is intact, and database and AI status (on the hosted site the AI is *disabled*).

![Administration overview](../images/guide/admin-01-dashboard.png)

**2. Manage users.** *User management*: add a user (password of 14+ characters), change a role, activate or deactivate. Any change signs that user out everywhere. You cannot disable or demote yourself or the last active administrator.

![User management](../images/guide/admin-02-users.png)

**3. Check the audit log.** *Audit log*: search and filter every recorded event (sign-ins, screenings, decisions, notes, account changes); **Export CSV**. Each entry is hash-chained to the previous one, so any edit or deletion breaks the chain and the dashboard shows it.

**4. Performance at scale.** The same database queries measured on 10K, 100K and 1M clinical events, with and without indexes, from a saved benchmark run (details in `docs/BENCHMARKS-SCALE.md`).

![Performance at scale](../images/guide/admin-03-performance.png)

Also read-only: *Role permissions* (what each role may do), *Pipeline & indexing* (what each pipeline stage really does today) and *Reference data* (the workflow statuses).

## Only this role

- Create, change and deactivate accounts; see the full audit log and system health.
- Administrators **cannot** open patient records, make clinical decisions or use the Copilot.
