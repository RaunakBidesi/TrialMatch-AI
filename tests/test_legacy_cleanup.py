"""plan1.1 S2: scripts/remove_legacy_demo.py removes exactly the seeded demo duplicates, refuses otherwise, keeps the audit chain."""
import importlib.util, json
from pathlib import Path
import pytest
from app import store

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('remove_legacy_demo', ROOT / 'scripts/remove_legacy_demo.py')
rl = importlib.util.module_from_spec(spec); spec.loader.exec_module(rl)

LEGACY = [('p1', 'Eleanor Brooks', 'MRN-008421'), ('p2', 'Olivia Chen', 'MRN-008422'), ('p3', 'Noah Williams', 'MRN-008423'),
          ('p4', 'James Wilson', 'MRN-008424'), ('p5', 'Amara Patel', 'MRN-008425')]


def seed_like_supabase(status='AUTOMATED_MATCH', decision=False):
    """Recreate the state found on Supabase in S0: 5 seed patients, 3 seed trials, the dataset AML-204 snapshot,
    one never-reviewed legacy screening and one real dataset screening."""
    with store.db(True) as con:
        for pid, name, mrn in LEGACY:
            con.execute('INSERT INTO patients VALUES(?,?)', (pid, json.dumps({'id': pid, 'name': name, 'mrn': mrn})))
        con.execute('INSERT INTO patients VALUES(?,?)', ('TM-00090001', json.dumps({'id': 'TM-00090001', 'name': 'Marcus Webb', 'source': 'trialmatch_project'})))
        for tid in ['AML-077', 'AML-118', 'HEM-032']:
            con.execute('INSERT INTO trials VALUES(?,?)', (tid, json.dumps({'id': tid, 'criteria': [{'id': 'c1'}]})))
        con.execute('INSERT INTO trials VALUES(?,?)', ('AML-204', json.dumps({'id': 'AML-204', 'source': 'trialmatch_project', 'criteria': [{}] * 7})))
        con.execute('INSERT INTO screenings VALUES(?,?,?,?)', ('slegacy', 'p1', 'AML-204', json.dumps({'id': 'slegacy', 'status': status})))
        con.execute('INSERT INTO screenings VALUES(?,?,?,?)', ('sreal', 'TM-00090001', 'AML-204', json.dumps({'id': 'sreal', 'status': 'PENDING_MD_REVIEW'})))
        if decision:
            con.execute('INSERT INTO decisions(screening,payload) VALUES(?,?)', ('slegacy', '{}'))


def snapshot():
    with store.db() as con:
        return {t: sorted(r[0] for r in con.execute(f'SELECT id FROM {t}')) for t in ('patients', 'trials', 'screenings')}, \
               con.execute('SELECT COUNT(*) FROM audit').fetchone()[0]


def test_dry_run_changes_nothing_and_apply_removes_exactly_the_legacy_rows(env, tmp_path):
    seed_like_supabase()
    before, audits = snapshot()
    code, what, path = rl.run(apply=False, backup_dir=tmp_path)
    assert code == 0 and path is None and snapshot() == (before, audits)
    assert what == {'patients': ['p1', 'p2', 'p3', 'p4', 'p5'], 'trials': ['AML-077', 'AML-118', 'HEM-032'], 'screenings': ['slegacy']}
    code, what, path = rl.run(apply=True, backup_dir=tmp_path)
    after, audits_after = snapshot()
    assert code == 0 and after == {'patients': ['TM-00090001'], 'trials': ['AML-204'], 'screenings': ['sreal']}
    assert audits_after == audits + 1
    with store.db() as con:
        assert store.audit_integrity(con)[0]
        last = json.loads(con.execute('SELECT payload FROM audit ORDER BY id DESC LIMIT 1').fetchone()[0])
    assert last['action'] == 'Legacy demo records removed' and json.loads(last['details'])['screenings'] == ['slegacy']
    backup = json.loads(Path(path).read_text(encoding='utf-8'))
    assert sorted(p['id'] for p in backup['patients']) == ['p1', 'p2', 'p3', 'p4', 'p5']
    assert backup['screenings'][0]['payload']['status'] == 'AUTOMATED_MATCH'
    # idempotent: a second run finds nothing and writes nothing
    assert rl.run(apply=True, backup_dir=tmp_path)[0:2] == (0, {'patients': [], 'trials': [], 'screenings': []})
    assert snapshot() == (after, audits_after)


@pytest.mark.parametrize('status,decision', [('PENDING_MD_REVIEW', False), ('AUTOMATED_MATCH', True)], ids=['reviewed', 'decided'])
def test_refuses_when_a_legacy_screening_has_workflow_history(env, tmp_path, status, decision):
    seed_like_supabase(status=status, decision=decision)
    before = snapshot()
    code, what, path = rl.run(apply=True, backup_dir=tmp_path)
    assert code == 2 and what['problems'] and path is None and snapshot() == before
    assert not list(tmp_path.glob('*.json'))


def test_refuses_dataset_snapshots_and_still_referenced_trials(env, tmp_path):
    seed_like_supabase()
    with store.db(True) as con:
        con.execute("UPDATE trials SET payload=? WHERE id='AML-118'", (json.dumps({'id': 'AML-118', 'source': 'trialmatch_project'}),))
        con.execute('INSERT INTO screenings VALUES(?,?,?,?)', ('sother', 'TM-00090001', 'HEM-032', json.dumps({'status': 'AUTOMATED_MATCH'})))
    before = snapshot()
    code, what, _ = rl.run(apply=True, backup_dir=tmp_path)
    assert code == 2 and snapshot() == before
    assert any('AML-118 is a dataset snapshot' in p for p in what['problems'])
    assert any('HEM-032 is still referenced by screening sother' in p for p in what['problems'])
