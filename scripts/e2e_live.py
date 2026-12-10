#!/usr/bin/env python3
"""Live end-to-end run against Supabase in a real browser (plan1.1 S9).

Starts the app locally on the configured Supabase stores (.env; AI disabled), signs in with the demo accounts from
data/demo-sign-ins.txt (never printed) and drives every role through the real UI:

  CRC    directory search, chart + AML-204 evaluation, full event history, candidates on AML-204; starts a screening on
         an all-PASS candidate found through the candidate API (not hard-coded) -> CRC_REVIEWED -> READY_FOR_OUTREACH,
         adds a case note; starts one with an UNKNOWN -> CRC_REVIEWED -> PENDING_MD_REVIEW.
  PI     sees both (the READY case read-only) and medically excludes the pending one through the decision dialog.
  Admin  dashboard, users, Performance at scale; the audit chain must stay valid.

WRITES TO SUPABASE (approved, plan1.1 U7): two screenings, their transitions, one note, one PI decision and the audit
rows. Every rationale/note starts with "[E2E test <date>]". Screenshots go to docs/images/guide/ (for the role guides).

    python scripts/e2e_live.py [--output docs/evidence/e2e-live.json]
"""
import argparse, json, os, socket, subprocess, sys, time
from datetime import date
from pathlib import Path

import httpx
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
TAG = f'[E2E test {date.today().isoformat()}]'
SHOTS = ROOT / 'docs' / 'images' / 'guide'
TRIAL = 'AML-204'


def read_accounts(path):
    out = {}
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        if ': ' in line and ' | ' in line and line.split(':', 1)[0] in ('crc', 'pi', 'admin'):
            role, rest = line.split(': ', 1)
            out[role] = rest.split(' | ', 1)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--output', default=str(ROOT / 'docs' / 'evidence' / 'e2e-live.json'))
    ap.add_argument('--accounts', default=str(ROOT / 'data' / 'demo-sign-ins.txt'))
    a = ap.parse_args(argv)
    load_dotenv(ROOT / '.env')
    if os.getenv('DATABASE_MODE', 'supabase') != 'supabase' or not os.getenv('SUPABASE_DB_URL') or not os.getenv('PROJECT_DATABASE_URL'):
        raise SystemExit('This is the live Supabase run: SUPABASE_DB_URL and PROJECT_DATABASE_URL must be set in .env')
    accounts = read_accounts(a.accounts)
    SHOTS.mkdir(parents=True, exist_ok=True)
    steps, page_errors, bad = [], [], []
    state = {'signed_in': False}
    new_rows = []

    def step(name, detail=''):
        steps.append({'step': name, 'status': 'PASS', 'detail': detail})
        print('PASS', name, ('- ' + detail) if detail else '', flush=True)

    with socket.socket() as s:
        s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]
    env = dict(os.environ, AI_PROVIDER='disabled', COOKIE_SECURE='false', TRUSTED_PROXY_HOPS='0')
    log_path = ROOT / 'data' / 'e2e-live-server.log'
    log = log_path.open('w', encoding='utf-8')
    server = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', str(port), '--no-access-log'],
                              cwd=ROOT, env=env, stdout=log, stderr=log)
    url = f'http://127.0.0.1:{port}'
    ok = False
    try:
        for _ in range(150):
            try:
                if httpx.get(url + '/api/health', trust_env=False, timeout=5).status_code == 200:
                    break
            except Exception:
                time.sleep(.2)
        else:
            raise RuntimeError('server did not start (see data/e2e-live-server.log)')

        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            page = browser.new_context(viewport={'width': 1440, 'height': 950}).new_page()
            page.set_default_timeout(120000)
            expect.set_options(timeout=120000)          # Supabase candidate scans take 5-15 s
            page.on('pageerror', lambda e: page_errors.append(str(e)))
            page.on('response', lambda r: bad.append({'url': r.url.replace(url, ''), 'status': r.status, 'signed_in': state['signed_in']})
                    if r.status >= 400 else None)
            page.goto(url)

            def login(role):
                tag = {'crc': 'Crc', 'pi': 'Pi', 'admin': 'Admin'}[role]
                page.fill(f'#login{tag}Email', accounts[role][0]); page.fill(f'#login{tag}Pass', accounts[role][1])
                page.locator(f'[data-click="loginAs(\'{role}\')"]').click()
                page.wait_for_selector('#mainApp', state='visible'); state['signed_in'] = True

            def logout():
                page.locator('[data-click="logout()"]').first.click()
                page.wait_for_selector('#loginScreen', state='visible'); state['signed_in'] = False

            def nav(name):
                page.locator(f'[data-page="{name}"]').click(); page.wait_for_selector(f'#{name}.active')

            def shot(name):
                page.screenshot(path=str(SHOTS / f'{name}.png'), full_page=False)

            def api(path, payload=None):
                return page.evaluate('([p,b])=>api(p,b===null?undefined:b)', [path, payload])

            def move(sid, status, why):
                s = next(x for x in page.evaluate('loadState().then(()=>rawState.screenings)') if x['id'] == sid)
                return api(f'/api/screenings/{sid}/transition', {'status': status, 'rationale': f'{TAG} {why}', 'version': s['version']})

            # ---------------- coordinator
            login('crc')
            nav('crc-patients')
            expect(page.locator('#dirCount')).to_contain_text('patients')
            page.fill('#dirQ', 'webb'); page.press('#dirQ', 'Enter')
            expect(page.locator('#dirRows')).to_contain_text('Marcus Webb')
            shot('crc-01-directory')
            step('CRC directory search', page.locator('#dirCount').inner_text())
            page.locator('#dirRows tr', has_text='Marcus Webb').get_by_role('button', name='Open chart').click()
            expect(page.locator('#chartName')).to_have_text('Marcus Webb')
            page.select_option('#chartTrial', TRIAL); page.locator('#chartEvalGo').click()
            expect(page.locator('#chartOutcome')).to_contain_text('Potential match')
            assert page.locator('#chartEval .criterion .pill.pass').count() == 7
            shot('crc-02-chart-evaluation')
            step('CRC chart and live AML-204 evaluation (7 PASS)')
            expect(page.locator('#eventsShown')).to_contain_text('events')
            shown = page.locator('#chartEvents tr').count()
            total = int(page.locator('#eventsCount').inner_text().split()[0].replace(',', ''))
            if shown < total:
                page.locator('#eventsMore').click()
                expect(page.locator('#chartEvents tr')).to_have_count(min(total, shown + 50))
            else:
                expect(page.locator('#eventsMore')).to_be_hidden()        # all loaded: no "Load more" (S9 finding)
            expect(page.locator('#eventsShown')).to_contain_text(f"of {total:,} events")
            assert page.locator('#chartEvents tr').count() <= total
            step('CRC full event history', page.locator('#eventsShown').inner_text())
            nav('crc-trials')
            page.fill('#trialSearch', TRIAL)
            page.locator('#trialRows tr', has_text=TRIAL).get_by_role('button', name='Find candidates').click()
            page.wait_for_selector('#crc-candidates.active')
            expect(page.locator('#candStats')).to_contain_text('Scanned')
            shot('crc-03-candidates')
            step('CRC candidates on AML-204', page.locator('#candStats').inner_text())

            screened = {(s['patient'], s['trial']) for s in page.evaluate('loadState().then(()=>rawState.screenings)')}

            def find(outcome, need):
                after, pages = 0, 0
                while pages < 40:
                    d = api(f'/api/clinical/trials/{TRIAL}/candidates?after={after}&scan=100&outcome={outcome}')
                    for r in d['rows']:
                        if need(r) and (r['mrn'], TRIAL) not in screened:
                            return r
                    if d['next_after'] is None:
                        return None
                    after, pages = d['next_after'], pages + 1
                return None
            clear = find('POTENTIAL_MATCH', lambda r: r['counts']['FAIL'] == 0 and r['counts']['UNKNOWN'] == 0)
            unsure = find('REVIEW_REQUIRED', lambda r: r['counts']['FAIL'] == 0 and r['counts']['UNKNOWN'] >= 1)
            assert clear and unsure, 'no unscreened all-PASS or UNKNOWN candidate found on AML-204'

            # all-PASS candidate: start through the UI's start-screening dialog
            nav('crc-queue')
            page.locator('#crc-queue [data-click="startScreening()"]').click()
            page.fill('#screenPatientQ', clear['mrn']); page.press('#screenPatientQ', 'Enter')
            expect(page.locator('#screenPatient')).to_contain_text(clear['mrn'])
            page.select_option('#screenTrial', TRIAL)
            page.locator('[data-click="createScreening()"]').click()
            page.wait_for_selector('#crc-dossier.active')
            sid = next(s['id'] for s in page.evaluate('loadState().then(()=>rawState.screenings)') if s['patient'] == clear['mrn'] and s['trial'] == TRIAL)
            move(sid, 'CRC_REVIEWED', 'Coordinator first-pass review of the structured rule results.')
            r = move(sid, 'READY_FOR_OUTREACH', 'Every criterion passes on the structured rules; ready for coordinator outreach.')
            assert r['status'] == 'READY_FOR_OUTREACH'
            page.evaluate(f"loadState().then(()=>openScreen('{sid}'))")
            expect(page.locator('#screenDossier')).to_contain_text('Ready for coordinator outreach')
            page.fill('#noteText', f'{TAG} Patient prefers a phone call in the afternoon.')
            page.get_by_role('button', name='Add note').click()
            expect(page.locator('#caseNotes')).to_contain_text(TAG)
            shot('crc-04-dossier-ready')
            new_rows.append({'screening': sid, 'patient': clear['mrn'], 'trial': TRIAL, 'final_status': 'READY_FOR_OUTREACH', 'note': True})
            step('CRC all-PASS candidate -> CRC_REVIEWED -> READY_FOR_OUTREACH + case note', f"{clear['mrn']} ({sid})")

            s2 = api('/api/screenings', {'patient': unsure['mrn'], 'trial': TRIAL})
            move(s2['id'], 'CRC_REVIEWED', 'Coordinator first-pass review; one criterion is UNKNOWN.')
            r = move(s2['id'], 'PENDING_MD_REVIEW', 'UNKNOWN criterion needs medical review; escalated to the investigator.')
            assert r['status'] == 'PENDING_MD_REVIEW'
            nav('crc-queue')
            expect(page.locator('#queueRows')).to_contain_text(clear['name'])
            shot('crc-05-queue')
            new_rows.append({'screening': s2['id'], 'patient': unsure['mrn'], 'trial': TRIAL, 'final_status': None})
            step('CRC UNKNOWN candidate -> CRC_REVIEWED -> PENDING_MD_REVIEW', f"{unsure['mrn']} ({s2['id']})")
            logout()

            # ---------------- investigator
            login('pi')
            nav('pi-review')
            expect(page.locator('#piQueueRows')).to_contain_text(unsure['name'])
            row = page.locator('#piQueueRows tr', has_text=clear['name'])
            expect(row).to_contain_text('Ready for outreach')
            shot('pi-01-queue')
            row.get_by_role('button', name='View (read-only)').click()
            expect(page.locator('#piEvidence')).to_contain_text('Read-only status')
            assert page.get_by_role('button', name='Approve for contact', exact=True).count() == 0
            step('PI sees the READY case read-only')
            nav('pi-review')
            page.locator('#piQueueRows tr', has_text=unsure['name']).get_by_role('button', name='Review evidence').click()
            expect(page.locator('#piEvidence')).to_contain_text(unsure['name'])
            shot('pi-02-evidence')
            page.get_by_role('button', name='Medically exclude').click()
            page.fill('#decisionRationale', f'{TAG} Investigator review: the UNKNOWN criterion cannot be confirmed from the records; excluded for this test run.')
            shot('pi-03-decision')
            page.get_by_role('button', name='Confirm decision').click()
            expect(page.locator('#piEvidence')).to_contain_text('Read-only status')
            final = next(s for s in page.evaluate('loadState().then(()=>rawState.screenings)') if s['id'] == s2['id'])
            assert final['status'] == 'MEDICALLY_EXCLUDED'
            new_rows[-1]['final_status'] = final['status']
            nav('pi-decisions')
            expect(page.locator('#decisionRows')).to_contain_text(unsure['name'])
            step('PI medically excludes the pending case through the decision dialog')
            logout()

            # ---------------- administrator
            login('admin')
            nav('admin-home')
            expect(page.locator('#admin-home')).to_contain_text('Connected services')
            shot('admin-01-dashboard')
            nav('admin-users')
            expect(page.locator('#admin-users')).to_contain_text('demo.crc@trialmatch.demo')
            shot('admin-02-users')
            nav('admin-scale')
            expect(page.locator('#scaleTable')).to_contain_text('candidate_population')
            shot('admin-03-performance')
            st = api('/api/db/status')
            assert st['audit_chain_valid'] is True
            step('Admin dashboard, users, Performance at scale; audit chain valid', f"{st['events']} audit events")
            logout()
            browser.close()

        unexpected = [b for b in bad if b['signed_in'] or b['url'] != '/api/auth/me']
        ok = not page_errors and not unexpected
        report = {'when': time.strftime('%Y-%m-%dT%H:%M:%S'), 'tag': TAG, 'ok': ok, 'steps': steps, 'new_rows': new_rows,
                  'page_errors': page_errors, 'unexpected_failed_requests': unexpected,
                  'screenshots': sorted(p.name for p in SHOTS.glob('*.png')), 'audit_chain_valid': True, 'audit_events': st['events']}
        Path(a.output).parent.mkdir(parents=True, exist_ok=True)
        Path(a.output).write_text(json.dumps(report, indent=1) + '\n', encoding='utf-8')
        print(f"\n{len(steps)} steps passed; page errors {len(page_errors)}; unexpected failed requests {len(unexpected)}. ok={ok}")
    finally:
        server.terminate()
        try:
            server.wait(10)
        except subprocess.TimeoutExpired:
            server.kill()
        log.close()
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
