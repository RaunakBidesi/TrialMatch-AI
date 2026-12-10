#!/usr/bin/env python3
"""Smoke-test a running TrialMatch AI instance (the Docker container, or the hosted site) end to end (plan1.1 S5.5).

Signs in with each demo account and exercises the main read paths of every role against the live databases:
health, session (AI availability), workspace state, dataset status, directory search, chart, live evaluation,
candidate search, the admin dashboard and (if present) the Performance-at-scale page. Writes only what the app itself
writes for these actions (sessions and access-audit entries). Credentials are read from a file and never printed.

    python scripts/smoke_container.py --url http://127.0.0.1:8080 --accounts data/demo-sign-ins.txt \
        [--output docs/evidence/container-smoke.json] [--expect-ai-disabled] [--expect-benchmarks]

The accounts file has one line per role: `role: email | password` (as written by scripts/create_demo_accounts.py).
"""
import argparse, json, sys, time
from datetime import datetime, timezone
from pathlib import Path

import httpx


def read_accounts(path):
    out = {}
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        if ': ' in line and ' | ' in line and line.split(':', 1)[0] in ('crc', 'pi', 'admin'):
            role, rest = line.split(': ', 1)
            email, pwd = rest.split(' | ', 1)
            out[role] = (email.strip(), pwd.strip())
    missing = {'crc', 'pi', 'admin'} - set(out)
    if missing:
        raise SystemExit(f'accounts file lacks roles: {sorted(missing)}')
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--url', required=True)
    ap.add_argument('--accounts', required=True)
    ap.add_argument('--output')
    ap.add_argument('--expect-ai-disabled', action='store_true')
    ap.add_argument('--expect-benchmarks', action='store_true')
    a = ap.parse_args(argv)
    base = a.url.rstrip('/')
    accounts = read_accounts(a.accounts)
    checks = []

    def check(name, ok, detail='', ms=None):
        checks.append({'check': name, 'status': 'PASS' if ok else 'FAIL', 'detail': detail, 'ms': ms})
        print(('PASS ' if ok else 'FAIL ') + name + (f' ({ms} ms)' if ms is not None else '') + (f' - {detail}' if detail else ''), flush=True)

    def timed(client, method, path, **kw):
        t = time.perf_counter()
        r = client.request(method, base + path, **kw)
        return r, round((time.perf_counter() - t) * 1000)

    with httpx.Client(trust_env=False, timeout=90) as anon:
        r, ms = timed(anon, 'GET', '/api/health')
        check('health', r.status_code == 200 and r.json().get('status') == 'ok', r.text[:80], ms)
        r, ms = timed(anon, 'GET', '/api/state')
        check('anonymous state is refused', r.status_code == 401, str(r.status_code), ms)

    for role in ('crc', 'pi', 'admin'):
        email, pwd = accounts[role]
        with httpx.Client(trust_env=False, timeout=120) as c:
            r, ms = timed(c, 'POST', '/api/auth/login', json={'email': email, 'password': pwd, 'role': role})
            ok = r.status_code == 200 and r.json()['user']['role'] == role
            check(f'{role}: sign in', ok, email, ms)
            if not ok:
                continue
            c.headers['X-CSRF-Token'] = r.json()['csrf']
            if a.expect_ai_disabled:
                check(f'{role}: session says the AI is not available', r.json().get('ai_enabled') is False)
            r, ms = timed(c, 'GET', '/api/state')
            check(f'{role}: workspace state', r.status_code == 200, f"{len(r.json().get('screenings', []))} screenings" if r.status_code == 200 else r.text[:120], ms)
            if role in ('crc', 'pi'):
                r, ms = timed(c, 'GET', '/api/clinical/status')
                check(f'{role}: dataset configured', r.status_code == 200 and r.json().get('configured') is True, '', ms)
                r, ms = timed(c, 'GET', '/api/clinical/patients', params={'q': 'webb', 'limit': 10})
                check(f'{role}: directory search', r.status_code == 200 and any(p['mrn'] == 'TM-00090001' for p in r.json()['patients']),
                      f"{r.json().get('total')} total" if r.status_code == 200 else r.text[:120], ms)
                r, ms = timed(c, 'GET', '/api/clinical/patients/90001')
                check(f'{role}: patient chart', r.status_code == 200 and r.json()['patient']['name'] == 'Marcus Webb', '', ms)
                r, ms = timed(c, 'GET', '/api/clinical/patients/90001/evaluate', params={'trial': 'AML-204'})
                st = [c['status'] for c in r.json().get('criteria', [])] if r.status_code == 200 else []
                # Marcus Webb is a curated 7-PASS patient (data_pipeline expected_outcomes.json)
                check(f'{role}: live evaluation (TM-00090001 x AML-204: 7 PASS)', len(st) == 7 and set(st) == {'PASS'},
                      f"{r.json().get('outcome')} {r.json().get('engine')} {''.join(x[0] for x in st)}" if r.status_code == 200 else r.text[:120], ms)
            if role == 'crc':
                r, ms = timed(c, 'GET', '/api/clinical/trials/AML-204/candidates', params={'scan': 50})
                check('crc: candidate search', r.status_code == 200 and r.json()['scanned'] > 0, f"scanned {r.json().get('scanned')}" if r.status_code == 200 else r.text[:120], ms)
            if role == 'admin':
                r, ms = timed(c, 'GET', '/api/admin/dashboard', params={'days': 7, 'kind': 'all'})
                check('admin: dashboard', r.status_code == 200, '', ms)
                r, ms = timed(c, 'GET', '/api/db/status')
                check('admin: audit chain valid', r.status_code == 200 and r.json().get('audit_chain_valid') is True, '', ms)
                if a.expect_benchmarks:
                    r, ms = timed(c, 'GET', '/api/admin/benchmarks')
                    check('admin: performance at scale data', r.status_code == 200 and r.json().get('scales'), '', ms)
            timed(c, 'POST', '/api/auth/logout', json={})

    ok = all(x['status'] == 'PASS' for x in checks)
    report = {'url': base, 'when': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'ok': ok,
              'passed': sum(x['status'] == 'PASS' for x in checks), 'total': len(checks), 'checks': checks}
    if a.output:
        Path(a.output).write_text(json.dumps(report, indent=1), encoding='utf-8')
    print(f"\n{report['passed']}/{report['total']} checks passed. ok={ok}")
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
