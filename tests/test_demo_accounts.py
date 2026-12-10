"""plan1.1 S6: scripts/create_demo_accounts.py creates, skips and rotates the 3 demo accounts; passwords stay in the file."""
import importlib.util, json
from pathlib import Path
from app import store

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('create_demo_accounts', ROOT / 'scripts/create_demo_accounts.py')
cda = importlib.util.module_from_spec(spec); spec.loader.exec_module(cda)


def creds(path):
    out = {}
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        if ': ' in line and ' | ' in line:
            role, rest = line.split(': ', 1); out[role] = tuple(rest.split(' | '))
    return out


def test_create_skip_rotate_and_sign_in(env, tmp_path, capsys):
    c, _ = env
    path = tmp_path / 'demo-sign-ins.txt'
    r = cda.run(path=path)
    assert r['created'] == ['demo.crc@trialmatch.demo', 'demo.pi@trialmatch.demo', 'demo.admin@trialmatch.demo'] and not r['skipped']
    first = creds(path)
    assert set(first) == {'crc', 'pi', 'admin'} and all(len(p) == 20 for _, p in first.values())
    assert len({p for _, p in first.values()}) == 3                                       # independent passwords
    for role, (email, pwd) in first.items():
        assert c.post('/api/auth/login', json={'email': email, 'password': pwd, 'role': role}).status_code == 200
    r = cda.run(path=path)                                                                 # idempotent
    assert r['skipped'] and not r['created'] and creds(path) == first
    # rotate: new password works, old one doesn't, the user's sessions are revoked
    c2 = c
    email, old = first['crc']
    assert c2.post('/api/auth/login', json={'email': email, 'password': old, 'role': 'crc'}).status_code == 200
    assert c2.get('/api/state').status_code == 200
    r = cda.run(rotate=True, path=path)
    assert r['rotated'] == ['demo.crc@trialmatch.demo', 'demo.pi@trialmatch.demo', 'demo.admin@trialmatch.demo']
    new = creds(path)
    assert new['crc'][1] != old
    assert c2.get('/api/state').status_code == 401                                         # session revoked
    assert c2.post('/api/auth/login', json={'email': email, 'password': old, 'role': 'crc'}).status_code == 401
    assert c2.post('/api/auth/login', json={'email': email, 'password': new['crc'][1], 'role': 'crc'}).status_code == 200
    with store.db() as con:
        events = [json.loads(x[0]) for x in con.execute('SELECT payload FROM audit ORDER BY id')]
        assert store.audit_integrity(con)[0]
    acts = [e['action'] for e in events]
    assert acts.count('Demo account created') == 3 and acts.count('Demo account password rotated') == 3
    text = json.dumps(events)
    assert all(p not in text for _, p in list(first.values()) + list(new.values()))      # no password in the audit log


def test_main_never_prints_a_password(env, tmp_path, monkeypatch, capsys):
    assert cda.main(['--file', str(tmp_path / 'demo-sign-ins.txt')]) == 0
    out = capsys.readouterr().out
    pwds = [p for _, p in creds(tmp_path / 'demo-sign-ins.txt').values()]
    assert len(pwds) == 3 and all(p not in out for p in pwds) and 'demo.crc@trialmatch.demo' in out
