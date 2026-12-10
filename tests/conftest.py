import os,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
os.environ['DATABASE_MODE']='sqlite_demo'
import pytest
from fastapi.testclient import TestClient
from app import store,main

@pytest.fixture
def env(tmp_path,monkeypatch):
    monkeypatch.setattr(store,'DATA',tmp_path/'db')
    monkeypatch.setattr(store,'MODE',os.getenv('TEST_DATABASE_MODE','sqlite_demo'))
    # Never reach the real clinical dataset from .env; dataset tests opt in with their own offline copy.
    monkeypatch.delenv('PROJECT_DATABASE_URL',raising=False)
    monkeypatch.delenv('DATASET_AS_OF',raising=False)
    if store.MODE=='supabase':monkeypatch.setattr(store,'DATABASE_URL',os.environ['TEST_SUPABASE_DB_URL'])
    from datetime import date
    from app.eligibility import evaluate
    monkeypatch.setattr(main,'evaluate',lambda p,t:evaluate(p,t,date(2026,11,6)))
    with TestClient(main.app) as client:
        accounts={}
        for line in (store.DATA/'initial-accounts.txt').read_text().splitlines()[1:]:
            role,rest=line.split(': ',1);email,pwd=rest.split(' | ');accounts[role]=(email,pwd)
        yield client,accounts

def sign_in(env,role):
    c,accounts=env;email,pwd=accounts[role]
    r=c.post('/api/auth/login',json={'email':email,'password':pwd,'role':role})
    assert r.status_code==200,r.text
    c.headers['X-CSRF-Token']=r.json()['csrf']
    return c


# ---- offline 1 % clinical dataset (generated + built with data_pipeline/build_sqlite.py once per session)
import csv,json,subprocess
ROOT=Path(__file__).resolve().parents[1]
@pytest.fixture(scope='session')
def dataset(tmp_path_factory):
    out = tmp_path_factory.mktemp('ds')
    r = subprocess.run([sys.executable, str(ROOT / 'data_pipeline/generate_data.py'), '--scale', '0.01', '--out', str(out), '--force'],
                       cwd=ROOT, capture_output=True, text=True, timeout=280)
    assert r.returncode == 0, r.stderr[-2000:]
    db = out / 'project.sqlite3'
    r = subprocess.run([sys.executable, str(ROOT / 'data_pipeline/build_sqlite.py'), '--input', str(out), '--out', str(db)],
                       cwd=ROOT, capture_output=True, text=True, timeout=280)
    assert r.returncode == 0, r.stdout + r.stderr          # build_sqlite exits non-zero on any count mismatch vs manifest

    def table(name):
        with (out / f'{name}.csv').open(encoding='utf-8', newline='') as f:
            return list(csv.DictReader(f))
    return {'dir': out, 'db': db, 'table': table, 'manifest': json.loads((out / 'manifest.json').read_text()),
            'expected': json.loads((out / 'expected_outcomes.json').read_text())}


@pytest.fixture
def ds(env, dataset, monkeypatch):
    monkeypatch.setenv('PROJECT_DATABASE_URL', 'sqlite:///' + dataset['db'].as_posix())
    return env, dataset
