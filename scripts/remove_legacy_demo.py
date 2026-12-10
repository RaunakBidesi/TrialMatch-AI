#!/usr/bin/env python3
"""Remove the legacy seeded demo records from the workflow store (plan1.1 S2). Dry run unless --apply.

Before plan1.1 the workflow store was seeded with 5 demo patients (p1-p5: Eleanor Brooks, Olivia Chen, Noah Williams,
James Wilson, Amara Patel) and 4 one-criterion demo trials. The same patients exist in the dataset as 90007-90011 and
the trial codes exist there with full criteria, so the seeded copies are duplicates.

Removes, in one transaction:
  * patients p1-p5 (only rows that are NOT dataset snapshots),
  * trials AML-077, AML-118, HEM-032 (only seed definitions, i.e. without source=trialmatch_project; AML-204 is the
    dataset snapshot already and is kept),
  * screenings of those patients, but only if every one is still AUTOMATED_MATCH and has no investigator decision.
Refuses (exit 2, nothing changed) if any guard fails. The audit log is never modified; one audit event
"Legacy demo records removed" is appended. A JSON backup of every removed row is written first to
data/backups/legacy-demo-<UTC timestamp>.json (private, never overwritten).

    python scripts/remove_legacy_demo.py            # dry run: print what would be removed
    python scripts/remove_legacy_demo.py --apply    # do it
"""
import argparse, json, os, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv  # noqa: E402
load_dotenv(ROOT / '.env')
from app import store  # noqa: E402

LEGACY_PATIENTS = ['p1', 'p2', 'p3', 'p4', 'p5']
LEGACY_TRIALS = ['AML-077', 'AML-118', 'HEM-032']


def collect(con):
    """Return (rows to remove, problems). Rows: {'patients': [...], 'trials': [...], 'screenings': [...]} with payloads."""
    problems = []
    patients = [{'id': r[0], 'payload': json.loads(r[1])} for r in con.execute('SELECT id, payload FROM patients')]
    patients = [p for p in patients if p['id'] in LEGACY_PATIENTS]
    for p in patients:
        if p['payload'].get('source') == 'trialmatch_project':
            problems.append(f"patient {p['id']} is a dataset snapshot, not a seed record")
    trials = [{'id': r[0], 'payload': json.loads(r[1])} for r in con.execute('SELECT id, payload FROM trials')]
    trials = [t for t in trials if t['id'] in LEGACY_TRIALS]
    for t in trials:
        if t['payload'].get('source') == 'trialmatch_project':
            problems.append(f"trial {t['id']} is a dataset snapshot, not a seed definition")
    pids = {p['id'] for p in patients}
    all_screens = [{'id': r[0], 'patient': r[1], 'trial': r[2], 'payload': json.loads(r[3])}
                   for r in con.execute('SELECT id, patient, trial, payload FROM screenings')]
    screenings = [s for s in all_screens if s['patient'] in pids]
    for s in screenings:
        if s['payload'].get('status') != 'AUTOMATED_MATCH':
            problems.append(f"screening {s['id']} has status {s['payload'].get('status')} (only never-reviewed screenings may be removed)")
        if con.execute('SELECT COUNT(*) FROM decisions WHERE screening = ?', (s['id'],)).fetchone()[0]:
            problems.append(f"screening {s['id']} has investigator decisions")
    removed_ids = {s['id'] for s in screenings}
    tids = {t['id'] for t in trials}
    for s in all_screens:
        if s['id'] not in removed_ids and s['trial'] in tids:
            problems.append(f"trial {s['trial']} is still referenced by screening {s['id']}")
    return {'patients': patients, 'trials': trials, 'screenings': screenings}, problems


def summary(rows):
    return {'patients': [p['id'] for p in rows['patients']], 'trials': [t['id'] for t in rows['trials']],
            'screenings': [s['id'] for s in rows['screenings']]}


def run(apply=False, backup_dir=None):
    """Returns (exit code, summary dict, backup path or None)."""
    backup_dir = Path(backup_dir or store.DATA / 'backups')
    with store.db(apply) as con:
        rows, problems = collect(con)
        what = summary(rows)
        if problems:
            return 2, dict(what, problems=problems), None
        if not any(what.values()):
            return 0, what, None
        if not apply:
            return 0, what, None
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        path = backup_dir / f'legacy-demo-{stamp}.json'
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(rows, f, indent=1, sort_keys=True)
        for s in rows['screenings']:
            con.execute('DELETE FROM screenings WHERE id = ?', (s['id'],))
        for p in rows['patients']:
            con.execute('DELETE FROM patients WHERE id = ?', (p['id'],))
        for t in rows['trials']:
            con.execute('DELETE FROM trials WHERE id = ?', (t['id'],))
        store.audit(con, 'system', 'Legacy demo records removed', 'workspace',
                    json.dumps(dict(what, reason='Seeded demo duplicates of dataset patients 90007-90011 and one-criterion demo trials (plan1.1 S2)'),
                               sort_keys=True), 'system')
        return 0, what, path


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--apply', action='store_true', help='remove the rows (default: dry run)')
    a = ap.parse_args(argv)
    code, what, path = run(apply=a.apply)
    if code:
        print('REFUSED, nothing changed:'); [print('  - ' + p) for p in what['problems']]
        return code
    if not any(what.values()):
        print('Nothing to remove: no legacy demo records found.'); return 0
    print(('Removed' if a.apply else 'Would remove (dry run)') + ': ' + json.dumps(what))
    if path:
        print(f'Backup of the removed rows: {path}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
