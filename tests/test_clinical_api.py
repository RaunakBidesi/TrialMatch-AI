"""Dataset access layer + /api/clinical/* + workflow integration, on a real generated 1 % dataset (offline SQLite)."""
import csv, json, subprocess, sys
from datetime import date
from pathlib import Path
import pytest
from conftest import sign_in
from app import store, clinical_data

ROOT = Path(__file__).resolve().parents[1]
AS_OF = date(2026, 12, 1)


def age(dob):
    d = date.fromisoformat(dob)
    return AS_OF.year - d.year - ((AS_OF.month, AS_OF.day) < (d.month, d.day))


def audit_actions():
    with store.db() as con:
        return [json.loads(r[0])['action'] for r in con.execute('SELECT payload FROM audit ORDER BY id')]


ENDPOINTS = ['/api/clinical/patients', '/api/clinical/patients/90001', '/api/clinical/patients/90001/events',
             '/api/clinical/patients/90001/notes', '/api/clinical/patients/90001/evaluate?trial=AML-204', '/api/clinical/trials',
             '/api/clinical/trials/AML-204', '/api/clinical/trials/AML-204/candidates', '/api/clinical/trials/AML-204/screenings']


# ---------------------------------------------------------------- 1. access control
@pytest.mark.parametrize('path', ENDPOINTS + ['/api/clinical/status'])
def test_anonymous_denied(ds, path):
    (c, _), _ = ds
    assert c.get(path).status_code == 401


@pytest.mark.parametrize('path', ENDPOINTS)
def test_admin_cannot_read_patient_level_data(ds, path):
    (env, dataset) = ds
    c = sign_in(env, 'admin')
    assert c.get(path).status_code == 403


def test_status_for_any_signed_in_role(ds):
    env, dataset = ds
    for role in ('admin', 'crc', 'pi'):
        c = sign_in(env, role)
        body = c.get('/api/clinical/status').json()
        assert body['configured'] is True and body['counts']['patient'] == dataset['manifest']['counts']['patient'] and body['as_of'] == '2026-12-01'
        c.post('/api/auth/logout', json={})


def test_dataset_not_configured_is_503(env, monkeypatch):
    monkeypatch.delenv('PROJECT_DATABASE_URL', raising=False)
    c = sign_in(env, 'crc')
    assert c.get('/api/clinical/patients').status_code == 503
    assert c.get('/api/clinical/status').json() == {'configured': False}


# ---------------------------------------------------------------- 2. directory paging and filters
def test_pagination_returns_every_patient_exactly_once(ds):
    env, dataset = ds
    c = sign_in(env, 'crc')
    seen, after = [], 0
    while True:
        body = c.get(f'/api/clinical/patients?limit=37&after={after}').json()
        assert body['total'] == 511
        seen += [p['patient_id'] for p in body['patients']]
        if body['next_after'] is None:
            break
        after = body['next_after']
    assert len(seen) == len(set(seen)) == 511
    assert set(seen) == {int(p['patient_id']) for p in dataset['table']('patient')}


def test_filters_match_direct_computation(ds):
    env, dataset = ds
    c = sign_in(env, 'pi')
    rows = dataset['table']('patient')
    want = sorted(int(p['patient_id']) for p in rows if p['primary_diagnosis'] == 'AML' and p['sex'] == 'Female' and 40 <= age(p['date_of_birth']) <= 70)
    body = c.get('/api/clinical/patients?diagnosis=AML&sex=Female&age_min=40&age_max=70&limit=200').json()
    assert body['total'] == len(want) and [p['patient_id'] for p in body['patients']] == want
    assert all(p['primary_diagnosis'] == 'AML' and p['sex'] == 'Female' and 40 <= p['age'] <= 70 for p in body['patients'])


def test_search_by_name_mrn_prefix_and_id(ds):
    env, _ = ds
    c = sign_in(env, 'crc')
    assert [p['patient_id'] for p in c.get('/api/clinical/patients?q=marcus webb').json()['patients']] == [90001]
    assert c.get('/api/clinical/patients?q=tm-0009').json()['total'] == 11
    assert c.get('/api/clinical/patients?q=90003').json()['patients'][0]['name'] == 'Gerald Pruitt'


# ---------------------------------------------------------------- 3. chart and full history
def test_chart_is_complete(ds):
    env, _ = ds
    c = sign_in(env, 'crc')
    chart = c.get('/api/clinical/patients/TM-00090001').json()
    assert chart['patient']['name'] == 'Marcus Webb' and chart['as_of'] == '2026-12-01'
    for key in ('latest_labs', 'encounters', 'notes', 'genomics', 'medications', 'diagnoses'):
        assert chart[key], key
    assert {'CREATININE', 'BILIRUBIN', 'AST', 'ALT', 'ECOG'} <= {x['code'] for x in chart['latest_labs']}
    assert chart['evidence']['organ_function']['value'] is True and chart['evidence']['flt3_mutated']['source_table'] == 'genomic_result'


def test_event_and_note_paging_cover_entire_history(ds):
    env, dataset = ds
    c = sign_in(env, 'crc')
    events = dataset['table']('clinical_event')
    per = {}
    for e in events:
        per[e['patient_id']] = per.get(e['patient_id'], 0) + 1
    busiest = max(per, key=per.get)
    got, before = [], ''
    while True:
        body = c.get(f'/api/clinical/patients/{busiest}/events?limit=50&before={before}').json()
        assert body['total'] == per[busiest]
        got += [e['event_id'] for e in body['events']]
        if not body['next_before']:
            break
        before = body['next_before']
    assert len(got) == len(set(got)) == per[busiest]
    assert set(got) == {int(e['event_id']) for e in events if e['patient_id'] == busiest}
    notes = [n for n in dataset['table']('clinical_note') if n['patient_id'] == '90001']
    body = c.get('/api/clinical/patients/90001/notes?limit=100').json()
    assert body['total'] == len(notes) and {n['note_id'] for n in body['notes']} == {int(n['note_id']) for n in notes}


# ---------------------------------------------------------------- 4. live evaluation == precomputed == curated
def test_live_evaluation_equals_every_precomputed_screening(ds):
    env, dataset = ds
    codes = {t['trial_id']: t['protocol_code'] for t in dataset['table']('trial')}
    ev = {}
    for v in dataset['table']('screening_evidence'):
        ev.setdefault(v['screening_id'], []).append((int(v['criterion_id']), v['result']))
    screenings = dataset['table']('screening_result')
    assert len(screenings) > 100
    for s in screenings:
        live = clinical_data.evaluate(s['patient_id'], codes[s['trial_id']])
        assert [r['status'] for r in live['criteria']] == [r for _, r in sorted(ev[s['screening_id']])], (s['patient_id'], s['trial_id'])
        assert live['outcome'] == s['screening_status']


def test_curated_patients_via_api(ds):
    env, dataset = ds
    c = sign_in(env, 'pi')
    for pid, info in dataset['expected']['patients'].items():
        body = c.get(f'/api/clinical/patients/{pid}/evaluate?trial=AML-204').json()
        assert [r['status'] for r in body['criteria']] == info['expected'], pid
        assert [r['name'] for r in body['criteria']] == dataset['expected']['criteria_order']


# ---------------------------------------------------------------- 5. candidate search
@pytest.mark.parametrize('code', ['AML-204', 'AML-118', 'HEM-032', 'AML-077'])
def test_candidate_population_has_full_recall(ds, code):
    env, dataset = ds
    t = clinical_data.trial(code)
    alive = [p for p in dataset['table']('patient') if p['deceased_flag'] != 'true']
    evid = clinical_data.evidence_for([int(p['patient_id']) for p in alive])
    direct = {}
    for pid, e in evid.items():
        direct[pid] = clinical_data._rollup(clinical_data.evaluate_with(e, t))[0]
    c = sign_in(env, 'crc')
    scanned, after = {}, 0
    while True:
        body = c.get(f'/api/clinical/trials/{code}/candidates?scan=250&after={after}').json()
        for r in body['rows']:
            scanned[r['patient_id']] = r['outcome']
        if body['next_after'] is None:
            break
        after = body['next_after']
    assert body['population'] == len(scanned)
    for pid, outcome in direct.items():
        if outcome != 'NOT_MATCH':
            assert pid in scanned, f'{pid} ({outcome}) missing from candidate population'
    for pid, outcome in scanned.items():
        assert outcome == direct[pid]
    assert body['population'] < len(alive)      # the pre-filter actually narrows the scan


def test_candidate_outcome_filter_and_tally(ds):
    env, _ = ds
    c = sign_in(env, 'crc')
    body = c.get('/api/clinical/trials/AML-204/candidates?scan=250&outcome=POTENTIAL_MATCH').json()
    assert body['rows'] and all(r['outcome'] == 'POTENTIAL_MATCH' and r['counts']['FAIL'] == 0 and r['counts']['UNKNOWN'] == 0 for r in body['rows'])
    assert body['tally']['POTENTIAL_MATCH'] == len(body['rows']) and sum(body['tally'].values()) == body['scanned']


def test_precomputed_queue_matches_csv(ds):
    env, dataset = ds
    c = sign_in(env, 'crc')
    rows = [s for s in dataset['table']('screening_result') if s['trial_id'] == '1' and s['screening_status'] == 'REVIEW_REQUIRED']
    body = c.get('/api/clinical/trials/AML-204/screenings?status=REVIEW_REQUIRED&limit=200').json()
    assert body['total'] == len(rows) and {r['screening_id'] for r in body['rows']} == {int(s['screening_id']) for s in rows}


# ---------------------------------------------------------------- 6. workflow on dataset patients
def test_workflow_from_dataset_patient_to_pi_approval(ds):
    env, _ = ds
    c = sign_in(env, 'crc')
    # plan1.1 S1: no seeded trial rows exist; store an outdated AML-204 snapshot so the synchronization path is exercised
    with store.db(True) as con:
        con.execute('INSERT INTO trials VALUES(?,?)', ('AML-204', json.dumps({'id': 'AML-204', 'protocol_version': 'old-v1', 'criteria': [], 'status': 'Recruiting', 'title': 'outdated'})))
    r = c.post('/api/screenings', json={'patient': 'TM-00090001', 'trial': 'AML-204'})
    assert r.status_code == 200, r.text
    s = r.json()
    assert [x['status'] for x in s['criteria']] == ['PASS'] * 7 and s['evaluated_as_of'] == '2026-12-01'
    assert s['patient_snapshot']['name'] == 'Marcus Webb' and s['protocol_version'] == 'dataset-v2'
    assert c.post('/api/screenings', json={'patient': 'TM-00090001', 'trial': 'AML-204'}).status_code == 409
    with store.db() as con:
        assert store.get(con, 'patients', 'TM-00090001')['patient_id'] == 90001
        assert store.get(con, 'trials', 'AML-204')['protocol_version'] == 'dataset-v2'
    for status in ('CRC_REVIEWED', 'PENDING_MD_REVIEW'):
        r = c.post(f"/api/screenings/{s['id']}/transition", json={'status': status, 'rationale': 'Coordinator reviewed dataset evidence.', 'version': s['version']})
        assert r.status_code == 200, r.text
        s = r.json()
    c.post('/api/auth/logout', json={})
    pi = sign_in(env, 'pi')
    r = pi.post(f"/api/screenings/{s['id']}/transition", json={'status': 'APPROVED_FOR_CONTACT', 'rationale': 'All seven criteria pass with fresh evidence.', 'version': s['version']})
    assert r.status_code == 200 and r.json()['status'] == 'APPROVED_FOR_CONTACT'
    with store.db() as con:
        assert store.audit_integrity(con)[0]
    assert 'Trial definition synchronized from dataset' in audit_actions()


def test_failing_dataset_patient_can_be_closed_not_eligible(ds):
    env, _ = ds
    c = sign_in(env, 'crc')
    s = c.post('/api/screenings', json={'patient': 'TM-00090005', 'trial': 'AML-204'}).json()
    assert [x['status'] for x in s['criteria']] == ['PASS'] * 6 + ['FAIL']
    s = c.post(f"/api/screenings/{s['id']}/transition", json={'status': 'CRC_REVIEWED', 'rationale': 'Reviewed the CNS documentation.', 'version': 1}).json()
    r = c.post(f"/api/screenings/{s['id']}/transition", json={'status': 'NOT_ELIGIBLE', 'rationale': 'Active CNS disease is documented.', 'version': s['version']})
    assert r.status_code == 200 and r.json()['status'] == 'NOT_ELIGIBLE'


def test_non_recruiting_dataset_trial_rejected(ds):
    env, dataset = ds
    code = next(t['protocol_code'] for t in dataset['table']('trial') if t['status'] != 'RECRUITING')
    c = sign_in(env, 'crc')
    assert c.post('/api/screenings', json={'patient': 'TM-00090001', 'trial': code}).status_code == 409


def test_unknown_dataset_patient_is_404(ds):
    env, _ = ds
    c = sign_in(env, 'crc')
    assert c.post('/api/screenings', json={'patient': 'TM-99999999', 'trial': 'AML-204'}).status_code == 404


# ---------------------------------------------------------------- 7. bad input never 500
@pytest.mark.parametrize('path,code', [
    ('/api/clinical/patients?limit=0', 422), ('/api/clinical/patients?limit=201', 422),
    ('/api/clinical/patients?q=' + 'x' * 81, 422), ('/api/clinical/patients?age_min=-1', 422),
    ('/api/clinical/patients?diagnosis=Flu', 422), ('/api/clinical/patients/999999', 404),
    ('/api/clinical/patients/abc', 404), ('/api/clinical/patients/90001/events?before=garbage', 422),
    ('/api/clinical/patients/90001/events?type=BOGUS', 422), ('/api/clinical/patients/90001/evaluate?trial=NOPE-1', 404),
    ('/api/clinical/trials/NOPE-1', 404), ('/api/clinical/trials/AML-204/candidates?scan=251', 422),
    ('/api/clinical/trials/AML-204/candidates?outcome=MAYBE', 422), ('/api/clinical/trials/AML-204/screenings?status=X', 422),
    ('/api/clinical/patients?after=9223372036854775808', 422), ('/api/clinical/trials/AML-204/candidates?after=99999999999999999999', 422),
    ('/api/clinical/trials/AML-204/screenings?after=9223372036854775808', 422), ('/api/clinical/patients?q=a%00b', 422),
    ('/api/clinical/patients/90001/events?before=%00', 422)])
def test_bad_input(ds, path, code):
    env, _ = ds
    c = sign_in(env, 'crc')
    assert c.get(path).status_code == code


def test_sex_filter_includes_other(ds):
    env, dataset = ds
    c = sign_in(env, 'crc')
    want = sum(p['sex'] == 'Other' for p in dataset['table']('patient'))
    assert c.get('/api/clinical/patients?sex=Other').json()['total'] == want


def test_sql_text_is_plain_data(ds):
    env, _ = ds
    c = sign_in(env, 'crc')
    for q in ("'; DROP TABLE patient;--", '%', '_', "a' OR '1'='1"):
        body = c.get('/api/clinical/patients', params={'q': q}).json()
        assert body['total'] == 0
    assert c.get('/api/clinical/status').json()['counts']['patient'] == 511


# ---------------------------------------------------------------- 8. audit
def test_patient_level_reads_are_audited(ds):
    env, _ = ds
    c = sign_in(env, 'crc')
    for path in ENDPOINTS:
        assert c.get(path).status_code == 200, path
    actions = audit_actions()
    for action in ('Dataset directory searched', 'Dataset patient chart accessed', 'Dataset patient history accessed',
                   'Dataset eligibility evaluated', 'Dataset candidate search', 'Dataset screening queue accessed'):
        assert action in actions, action
    with store.db() as con:
        assert store.audit_integrity(con)[0]


def test_existing_workflow_rows_load_and_move_with_or_without_the_dataset(env, dataset, monkeypatch):
    """plan1.1 S1.2(c): a screening that already exists (TM-00090001) keeps loading and moving through the workflow,
    also when the dataset is not configured (the workflow store holds its own patient/trial snapshots)."""
    monkeypatch.setenv('PROJECT_DATABASE_URL', 'sqlite:///' + dataset['db'].as_posix())
    c = sign_in(env, 'crc')
    s = c.post('/api/screenings', json={'patient': 'TM-00090001', 'trial': 'AML-204'}).json()
    monkeypatch.delenv('PROJECT_DATABASE_URL')                       # dataset gone: existing rows must still work
    assert c.post('/api/screenings', json={'patient': 'TM-00090002', 'trial': 'AML-204'}).status_code == 503
    st = c.get('/api/state').json()
    assert [x['id'] for x in st['screenings']] == [s['id']]
    assert [p['id'] for p in st['patients']] == ['TM-00090001'] and [t['id'] for t in st['trials']] == ['AML-204']
    for status in ('CRC_REVIEWED', 'PENDING_MD_REVIEW'):
        r = c.post(f"/api/screenings/{s['id']}/transition", json={'status': status, 'rationale': 'Existing workflow record reviewed.', 'version': s['version']})
        assert r.status_code == 200, r.text
        s = r.json()
    pi = sign_in(env, 'pi')
    r = pi.post(f"/api/screenings/{s['id']}/transition", json={'status': 'APPROVED_FOR_CONTACT', 'rationale': 'All seven criteria pass with fresh evidence.', 'version': s['version']})
    assert r.status_code == 200 and r.json()['status'] == 'APPROVED_FOR_CONTACT'
    assert pi.get('/api/state').json()['decisions'][0]['patient'] == 'Marcus Webb'
    with store.db() as con:
        assert store.audit_integrity(con)[0]
