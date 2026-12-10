"""Real-Chromium checks of the dataset UI (PLAN steps 5 and 6.4) on an isolated local instance.

Starts its own app server (SQLite workflow store in a temp dir, AI disabled) against an offline 1 % dataset built
with data_pipeline/build_sqlite.py, then drives the coordinator and investigator flows. Writes a JSON report and
screenshots. Credentials are never printed.

    python tests/browser_dataset.py [--output docs/evidence/browser-dataset.json]
Needs: pip install playwright && python -m playwright install chromium
"""
import argparse, csv, json, os, socket, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import httpx
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser()
p.add_argument('--output', default=str(ROOT / 'docs/evidence/browser-dataset.json'))
a = p.parse_args()
out = Path(a.output).resolve()
shots = out.with_suffix('')
shots.mkdir(parents=True, exist_ok=True)
results, page_errors, console_errors, bad_responses = [], [], [], []
state = {'signed_in': False}


class FakeOllama(BaseHTTPRequestHandler):
    """Streams a short answer after a 6 s 'model reading' pause, so a test can act while an answer is in flight."""
    def do_GET(self):
        b = json.dumps({'models': [{'name': 'llama3.2:3b'}]}).encode()
        self.send_response(200); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_POST(self):
        self.rfile.read(int(self.headers.get('Content-Length') or 0))
        self.send_response(200); self.send_header('Content-Type', 'application/x-ndjson'); self.end_headers()
        time.sleep(6)
        for piece in ('The records show ', 'all criteria supported.'):
            self.wfile.write((json.dumps({'message': {'content': piece}, 'done': False}) + '\n').encode()); self.wfile.flush()
        self.wfile.write((json.dumps({'message': {'content': ''}, 'done': True, 'done_reason': 'stop'}) + '\n').encode()); self.wfile.flush()

    def log_message(self, *a):
        pass


def record(name, detail=''):
    results.append({'name': name, 'status': 'PASS', 'detail': detail})
    print('PASS', name, detail, flush=True)


with tempfile.TemporaryDirectory(prefix='trialmatch-dsui-') as tmp:
    tmp = Path(tmp)
    ds = tmp / 'ds'
    subprocess.run([sys.executable, str(ROOT / 'data_pipeline/generate_data.py'), '--scale', '0.01', '--out', str(ds), '--force'],
                   cwd=ROOT, check=True, capture_output=True)
    db = tmp / 'project.sqlite3'
    subprocess.run([sys.executable, str(ROOT / 'data_pipeline/build_sqlite.py'), '--input', str(ds), '--out', str(db)],
                   cwd=ROOT, check=True, capture_output=True)
    with (ds / 'clinical_event.csv').open(encoding='utf-8', newline='') as f:
        per = {}
        for r in csv.DictReader(f):
            per[r['patient_id']] = per.get(r['patient_id'], 0) + 1
    busiest = max(per, key=per.get)
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        fake_port = s.getsockname()[1]
    fake = ThreadingHTTPServer(('127.0.0.1', fake_port), FakeOllama)
    threading.Thread(target=fake.serve_forever, daemon=True).start()
    env = dict(os.environ, DATABASE_MODE='sqlite_demo', TRIALMATCH_DATA_DIR=str(tmp / 'app'), AI_PROVIDER='ollama',
               OLLAMA_HOST=f'http://127.0.0.1:{fake_port}', OLLAMA_MODEL='llama3.2:3b',
               PROJECT_DATABASE_URL='sqlite:///' + db.as_posix(), DATASET_AS_OF='2026-12-01', SUPABASE_DB_URL='')
    log = (tmp / 'server.log').open('w')
    server = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', str(port), '--no-access-log'],
                              cwd=ROOT, env=env, stdout=log, stderr=log)
    url = f'http://127.0.0.1:{port}'
    try:
        for _ in range(100):
            try:
                if httpx.get(url + '/api/health', trust_env=False).status_code == 200:
                    break
            except Exception:
                time.sleep(.2)
        else:
            raise RuntimeError('server did not start')
        accounts = {}
        for line in (tmp / 'app' / 'initial-accounts.txt').read_text().splitlines()[1:]:
            role, rest = line.split(': ', 1)
            accounts[role] = rest.split(' | ')

        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            page = browser.new_context(viewport={'width': 1440, 'height': 1000}).new_page()
            page.set_default_timeout(30000)
            page.on('pageerror', lambda e: page_errors.append(str(e)))
            page.on('console', lambda m: console_errors.append(m.text) if m.type == 'error' else None)
            page.on('response', lambda r: bad_responses.append({'url': r.url.replace(url, ''), 'status': r.status, 'signed_in': state['signed_in']})
                    if r.status >= 400 else None)
            page.goto(url)

            def login(role):
                tag = {'crc': 'Crc', 'pi': 'Pi', 'admin': 'Admin'}[role]
                page.fill(f'#login{tag}Email', accounts[role][0])
                page.fill(f'#login{tag}Pass', accounts[role][1])
                page.locator(f'[data-click="loginAs(\'{role}\')"]').click()
                page.wait_for_selector('#mainApp', state='visible')
                state['signed_in'] = True

            def nav(name):
                page.locator(f'[data-page="{name}"]').click()
                page.wait_for_selector(f'#{name}.active')

            def shot(name):
                page.screenshot(path=str(shots / f'{name}.png'), full_page=False)

            # ---------------- 5.1 directory
            login('crc')
            nav('crc-patients')
            expect(page.locator('#dirCount')).to_contain_text('of 511 patients')
            assert page.locator('#dirRows tr').count() == 50
            page.locator('#dirNext').click()
            expect(page.locator('#dirCount')).to_contain_text('Showing 51–100 of 511')
            page.locator('#dirPrev').click()
            expect(page.locator('#dirCount')).to_contain_text('Showing 1–50 of 511')
            page.select_option('#dirDx', 'AML')
            expect(page.locator('#dirCount')).not_to_contain_text('of 511 patients')
            page.select_option('#dirDx', '')
            page.fill('#dirQ', 'webb')
            page.press('#dirQ', 'Enter')
            expect(page.locator('#dirRows')).to_contain_text('Marcus Webb')
            expect(page.locator('#dirCount')).to_contain_text('of 1 patients')
            shot('01-directory-search')
            record('5.1 directory: 511 total, paging, diagnosis filter, name search')
            html = page.evaluate("pill('<b class=pwn>X</b>')")     # an unknown status value from the dataset
            assert '&lt;b' in html and '<b' not in html, html
            record('5.5 status pills escape values outside the known vocabulary')
            # plan1.1 S1: the seeded demo patients (MRN-008421..25) are gone from every list, including the Copilot selector
            assert 'MRN-0084' not in page.content()
            assert not [o for o in page.locator('#aiPatient option').all_text_contents() if 'MRN-0084' in o]
            record('S1 no seeded demo patients anywhere (directory, Copilot selector)')

            # ---------------- 5.2 chart
            page.locator('#dirRows tr', has_text='Marcus Webb').get_by_role('button', name='Open chart').click()
            expect(page.locator('#chartName')).to_have_text('Marcus Webb')
            for code in ('CREATININE', 'BILIRUBIN', 'ECOG'):
                expect(page.locator('#chartLabs')).to_contain_text(code)
            expect(page.locator('#chartGenomics')).to_contain_text('FLT3')
            expect(page.locator('#chartNotes .event').first).to_be_visible()
            page.select_option('#chartTrial', 'AML-204')
            page.locator('#chartEvalGo').click()
            expect(page.locator('#chartOutcome')).to_contain_text('Potential match')
            assert page.locator('#chartEval .criterion .pill.pass').count() == 7
            # plan1.1 S9 finding: with every event loaded, "Load more" must be hidden ([hidden] vs .btn display)
            n_ev = page.locator('#chartEvents tr').count()
            assert n_ev < 50, n_ev
            expect(page.locator('#eventsShown')).to_contain_text(f'Showing {n_ev} of {n_ev} events')
            expect(page.locator('#eventsMore')).to_be_hidden()
            shot('02-chart-evaluation')
            record('5.2 chart: labs, genomics, notes; AML-204 evaluation 7 PASS')

            # ---------------- 6.4 Copilot follows the chart and analyzes
            page.locator('#aiLauncher').click()
            expect(page.locator('#aiPatient')).to_have_value('TM-00090001')
            page.select_option('#aiTrial', 'AML-204')
            page.locator('[data-click="runAIAnalysis()"]').click()
            expect(page.locator('#aiMessages')).to_contain_text('PASS: No active CNS disease')
            assert page.locator('#aiMessages').inner_text().count('PASS: ') == 7
            shot('03-copilot-analyze')
            page.locator('#aiPanel [aria-label="Close AI Copilot"]').click()
            record('6.4 Copilot preselects the open chart patient; Analyze returns 7 PASS')

            # ---------------- 9.3 rule-based review prompt (coordinator)
            def screenings_for(pid, code='AML-204'):
                return page.evaluate(f"loadState().then(()=>screenings.filter(s=>s.patient==='{pid}'&&s.trial==='{code}').map(s=>s.status))")
            offer = page.locator('#aiOfferBox')
            page.locator('#aiLauncher').click()
            page.select_option('#aiTrial', 'AML-204')
            page.locator('[data-click="runAIAnalysis()"]').click()
            expect(offer).to_contain_text('All 7 criteria pass on the structured rules')
            expect(offer).to_contain_text('Mark Marcus Webb (TM-00090001) ready for coordinator outreach on AML-204?')   # plan1.1 S3
            assert 'enroll' not in offer.inner_text().lower()
            shot('07-review-prompt')
            offer.get_by_role('button', name='No').click()
            expect(offer).to_have_count(0)
            expect(page.locator('#aiMessages')).to_contain_text('Not marked. Nothing was changed.')
            assert screenings_for('TM-00090001') == []
            record('9.3a coordinator: all-PASS prompt shown; No writes nothing')
            page.locator('[data-click="runAIAnalysis()"]').click()
            offer.get_by_role('button', name='Yes, mark ready for outreach').click()
            expect(page.locator('#aiMessages')).to_contain_text('Marked ready for outreach')
            assert screenings_for('TM-00090001') == ['READY_FOR_OUTREACH']
            page.locator('[data-click="runAIAnalysis()"]').click()                              # already ready for outreach
            expect(page.locator('#aiMessages .ai-msg.bot').last).to_contain_text('PASS: No active CNS disease')
            page.wait_for_timeout(300)
            assert offer.count() == 0
            page.locator('#aiPanel [aria-label="Close AI Copilot"]').click()
            nav('crc-queue')
            expect(page.locator('#queueRows tr', has_text='Marcus Webb')).to_contain_text('Ready for outreach')
            record('9.3b coordinator: Yes creates the screening and marks it ready for outreach; no repeat prompt')
            # plan1.1 S3.2: a ready-for-outreach dossier shows the notice and lets the coordinator still escalate
            page.locator('#queueRows tr', has_text='Marcus Webb').get_by_role('button', name='Open dossier').click()
            expect(page.locator('#screenDossier')).to_contain_text('Ready for coordinator outreach')
            assert page.get_by_role('button', name='Mark ready for outreach').count() == 0
            page.get_by_role('button', name='Escalate to PI / Sub-I').click()
            expect(page.locator('#screenDossier')).to_contain_text('Read-only status')
            assert screenings_for('TM-00090001') == ['PENDING_MD_REVIEW']
            record('S3 ready-for-outreach dossier: notice shown; coordinator escalates to the investigator')
            page.evaluate("openPatient('TM-00090003')")
            page.locator('#aiLauncher').click()
            expect(page.locator('#aiPatient')).to_have_value('TM-00090003')
            page.select_option('#aiTrial', 'AML-204')
            page.locator('[data-click="runAIAnalysis()"]').click()
            expect(page.locator('#aiMessages .ai-msg.bot').last).to_contain_text('UNKNOWN: ')
            page.wait_for_timeout(300)
            assert offer.count() == 0 and screenings_for('TM-00090003') == []
            page.locator('#aiPanel [aria-label="Close AI Copilot"]').click()
            record('9.3c no prompt when a criterion is UNKNOWN (90003)')

            # ---------------- 5.2 full history paging on the busiest patient
            page.evaluate(f"openPatient('TM-{int(busiest):08d}')")
            expect(page.locator('#eventsShown')).to_contain_text(f'of {per[busiest]:,} events')
            assert page.locator('#chartEvents tr').count() == 50
            page.locator('#eventsMore').click()
            expect(page.locator('#eventsShown')).to_contain_text(f'Showing 100 of {per[busiest]:,}')
            page.select_option('#eventType', 'LAB')
            expect(page.locator('#eventsCount')).not_to_contain_text(f'{per[busiest]:,} events')
            record('5.2 complete event history: load more + type filter', f'busiest patient {busiest}: {per[busiest]} events')

            # ---------------- 5.3 trials and candidates
            nav('crc-trials')
            assert page.locator('#trialRows tr').count() == 4
            page.fill('#trialSearch', 'AML-204')
            page.locator('#trialRows tr', has_text='AML-204').get_by_role('button', name='Criteria').click()
            expect(page.locator('#modalBody')).to_contain_text('FLT3 mutation present')
            page.locator('#modalFoot').get_by_role('button', name='Find candidates').click()
            page.wait_for_selector('#crc-candidates.active')
            expect(page.locator('#candStats')).to_contain_text('Scanned 100 of')
            while page.locator('#candScan').is_enabled():
                page.locator('#candScan').click()
                expect(page.locator('#candScan')).not_to_have_text('Scanning…')   # (CSP forbids wait_for_function strings)
            expect(page.locator('#candScan')).to_have_text('Population fully scanned')
            page.select_option('#candOutcome', 'POTENTIAL_MATCH')
            rows = page.locator('#candRows tr')
            assert rows.count() >= 1 and all('Potential match' in rows.nth(i).inner_text() for i in range(rows.count()))
            target = rows.filter(has_not_text='Marcus Webb').first
            name = target.locator('b').first.inner_text()
            shot('04-candidates')
            target.get_by_role('button', name='Start CRC review').click()
            page.wait_for_selector('#crc-dossier.active')
            expect(page.locator('#screenDossier')).to_contain_text(name)
            expect(page.locator('#screenDossier .criterion')).to_have_count(7)
            record('5.3 candidates: criteria modal, full population scan, filter, start CRC review', name)
            nav('crc-trials')
            page.fill('#trialSearch', 'AML-204')
            page.locator('#trialRows tr', has_text='AML-204').get_by_role('button', name='Find candidates').click()
            page.wait_for_selector('#crc-candidates.active')
            page.select_option('#candMode', 'pre')
            expect(page.locator('#preCount')).to_contain_text('pre-screened')
            record('5.3 pre-screened results view')

            # ---------------- 5.4 start-screening modal
            nav('crc-queue')
            page.locator('#crc-queue [data-click="startScreening()"]').click()
            page.fill('#screenPatientQ', 'Tessa')
            page.press('#screenPatientQ', 'Enter')
            expect(page.locator('#screenPatient')).to_contain_text('Tessa Alvarez')
            page.select_option('#screenTrial', 'AML-204')
            page.locator('[data-click="createScreening()"]').click()
            page.wait_for_selector('#crc-dossier.active')
            expect(page.locator('#screenDossier')).to_contain_text('Tessa Alvarez')
            page.get_by_role('button', name='Mark CRC reviewed').click()
            page.get_by_role('button', name='Escalate to PI').click()
            expect(page.locator('#screenDossier')).to_contain_text('Read-only status')
            nav('crc-queue')
            expect(page.locator('#queueRows')).to_contain_text('Tessa Alvarez')
            expect(page.locator('#queueRows')).to_contain_text(name)
            shot('05-queue')
            record('5.4 start-screening modal with server patient search; CRC review + escalation')

            # ---------------- 9.3e the prompt is bound to the evaluated patient, not the live selector
            # an unscreened patient who passes every criterion of a recruiting trial, found through the candidate search API
            # (the 1 % data has only 3 all-PASS AML-204 patients and earlier scenarios use all of them, so other trials are searched)
            found = page.evaluate("""(async()=>{await loadState();
              const ts=(await api('/api/clinical/trials?'+qs({status:'RECRUITING'}))).trials.map(t=>t.protocol_code);
              for(const code of ts){let after=0;
                for(;;){const d=await api(`/api/clinical/trials/${encodeURIComponent(code)}/candidates?`+qs({after,scan:100,outcome:'POTENTIAL_MATCH'}));
                  const r=d.rows.find(x=>x.counts.FAIL===0&&x.counts.UNKNOWN===0&&!screenings.some(s=>s.patient===x.mrn&&s.trial===code));
                  if(r)return {mrn:r.mrn,code};if(d.next_after===null)break;after=d.next_after;}}
              return null;})()""")
            assert found, 'no unscreened all-PASS patient on any recruiting trial in the 1 % dataset'
            fresh, code = found['mrn'], found['code']
            page.evaluate(f"openPatient('{fresh}')")
            page.locator('#aiLauncher').click()
            expect(page.locator('#aiPatient')).to_have_value(fresh)
            twin = page.locator('#aiPatient option:checked').inner_text().split(' · ')[0]
            page.select_option('#aiTrial', code)
            page.fill('#aiPrompt', 'Summarize the evidence')
            page.locator('[data-click="askAICopilot()"]').click()
            expect(page.locator('#aiProgress.busy')).to_be_visible()
            assert page.locator('[data-click="askAICopilot()"]').is_disabled()             # no second Ask while one is running
            page.evaluate("openPatient('TM-00090003')")                                    # switch patient mid-stream
            expect(page.locator('#aiPatient')).to_have_value('TM-00090003')
            expect(page.locator('#aiProgress.ok')).to_be_visible(timeout=30000)
            expect(page.locator('#aiMessages')).to_contain_text('The selection changed while this answer was prepared')
            assert offer.count() == 0 and screenings_for(fresh, code) == [] and screenings_for('TM-00090003', code) == []
            assert page.locator('[data-click="askAICopilot()"]').is_enabled()
            record('9.3e switching patient mid-answer: no prompt, nothing written', f'{twin} {fresh} {code}')

            # ---------------- 9.3f stale state: screening advanced elsewhere after the prompt appeared
            page.evaluate(f"openPatient('{fresh}')")
            expect(page.locator('#aiPatient')).to_have_value(fresh)
            page.select_option('#aiTrial', code)
            page.locator('[data-click="runAIAnalysis()"]').click()
            expect(offer).to_contain_text(f'Mark {twin} ({fresh}) ready for coordinator outreach on {code}?')
            page.evaluate("""async([pid,code])=>{const why='Advanced in another session for the stale-state check.';
              let s=await api('/api/screenings',{patient:pid,trial:code});
              s=await api(`/api/screenings/${s.id}/transition`,{status:'CRC_REVIEWED',rationale:why,version:s.version});
              await api(`/api/screenings/${s.id}/transition`,{status:'PENDING_MD_REVIEW',rationale:why,version:s.version});}""", [fresh, code])
            offer.get_by_role('button', name='Yes, mark ready for outreach').click()
            last = page.locator('#aiMessages .ai-msg.bot').last
            expect(last).to_contain_text(f'Not marked: the {code} screening for {twin} ({fresh})')
            expect(last).to_contain_text('is already "Pending MD review". Nothing was changed.')
            assert 'Marked ready for outreach' not in last.inner_text() and screenings_for(fresh, code) == ['PENDING_MD_REVIEW']
            page.locator('#aiPanel [aria-label="Close AI Copilot"]').click()
            record('9.3f stale state: Yes reports the true status and writes nothing')

            # ---------------- plan1.1 S3.2: "Mark ready for outreach" only when every criterion passes
            ready = page.evaluate("""(async()=>{await loadState();
              const ts=(await api('/api/clinical/trials?'+qs({status:'RECRUITING'}))).trials.map(t=>t.protocol_code);
              for(const code of ts){let after=0;
                for(;;){const d=await api(`/api/clinical/trials/${encodeURIComponent(code)}/candidates?`+qs({after,scan:100,outcome:'POTENTIAL_MATCH'}));
                  const r=d.rows.find(x=>x.counts.FAIL===0&&x.counts.UNKNOWN===0&&!screenings.some(s=>s.patient===x.mrn));
                  if(r)return {mrn:r.mrn,code};if(d.next_after===null)break;after=d.next_after;}}
              return null;})()""")
            assert ready, 'no second unscreened all-PASS patient in the 1 % dataset'
            def reviewed(mrn, code):
                return page.evaluate("""async([pid,code])=>{let s=await api('/api/screenings',{patient:pid,trial:code});
                  s=await api(`/api/screenings/${s.id}/transition`,{status:'CRC_REVIEWED',rationale:'Coordinator first-pass review (browser check).',version:s.version});
                  await loadState();return s.id;}""", [mrn, code])
            sid = reviewed('TM-00090004', 'AML-204')                                          # UNKNOWN: conflicting note
            page.evaluate(f"openScreen('{sid}')")
            expect(page.locator('#screenDossier')).to_contain_text('Mark not eligible')
            assert page.get_by_role('button', name='Mark ready for outreach').count() == 0
            sid = reviewed(ready['mrn'], ready['code'])
            page.evaluate(f"openScreen('{sid}')")
            page.get_by_role('button', name='Mark ready for outreach').click()
            expect(page.locator('#screenDossier')).to_contain_text('Ready for coordinator outreach')
            assert screenings_for(ready['mrn'], ready['code']) == ['READY_FOR_OUTREACH']
            ready_name = page.evaluate(f"pBy('{ready['mrn']}').name")
            record('S3 dossier: ready-for-outreach action only when every criterion passes', f"{ready['mrn']} {ready['code']}; none for TM-00090004")
            # plan1.1 S8b: the coordinator adds a case note; markup in it is shown as text, never rendered
            NOTE = '<img src=x onerror=alert(1)> Prefers a call after 3 pm'
            page.fill('#noteText', 'ab')
            page.get_by_role('button', name='Add note').click()
            expect(page.locator('#toast')).to_contain_text('at least 3 characters')
            page.fill('#noteText', NOTE)
            page.get_by_role('button', name='Add note').click()
            expect(page.locator('#caseNotes')).to_contain_text(NOTE)
            expect(page.locator('#caseNotes')).to_contain_text('(Coordinator)')
            assert page.locator('#caseNotes img').count() == 0

            # ---------------- PI: directory + approval
            page.locator('[data-click="logout()"]').first.click()
            page.wait_for_selector('#loginScreen', state='visible')
            login('pi')
            nav('pi-patients')
            expect(page.locator('#dirCount')).to_contain_text('of 511 patients')
            nav('pi-review')
            page.locator('#piQueueRows tr', has_text='Tessa Alvarez').get_by_role('button', name='Review evidence').click()
            page.get_by_role('button', name='Approve for contact', exact=True).click()
            page.fill('#decisionRationale', 'All seven AML-204 criteria pass on fresh dataset evidence.')
            page.get_by_role('button', name='Confirm decision').click()
            expect(page.locator('#piEvidence')).to_contain_text('Read-only status')
            nav('pi-decisions')
            expect(page.locator('#decisionRows')).to_contain_text('Tessa Alvarez')
            shot('06-pi-decision')
            record('PI directory (511) and approval of a dataset patient')
            nav('pi-review')
            row = page.locator('#piQueueRows tr', has_text=ready_name)
            expect(row).to_contain_text('Ready for outreach')
            row.get_by_role('button', name='View (read-only)').click()
            expect(page.locator('#piEvidence')).to_contain_text('Read-only status')
            assert page.get_by_role('button', name='Approve for contact', exact=True).count() == 0
            record('S3 investigator sees ready-for-outreach cases read-only')
            expect(page.locator('#caseNotes')).to_contain_text(NOTE)
            page.fill('#noteText', 'Investigator: confirm transplant history with the referring site.')
            page.get_by_role('button', name='Add note').click()
            expect(page.locator('#caseNotes')).to_contain_text('(Investigator)')
            notes = page.evaluate(f"rawState.screenings.find(s=>s.patient==='{ready['mrn']}'&&s.trial==='{ready['code']}').notes.map(n=>[n.role,n.text])")
            assert notes == [['crc', NOTE], ['pi', 'Investigator: confirm transplant history with the referring site.']], notes
            assert screenings_for(ready['mrn'], ready['code']) == ['READY_FOR_OUTREACH']          # notes never move the case
            record('S8b case notes: coordinator and investigator add notes; markup shown as text; status unchanged')

            # ---------------- 9.3 investigator: prompt opens the dossier, approves nothing
            page.evaluate("openPatient('TM-00090001')")
            page.locator('#aiLauncher').click()
            page.select_option('#aiTrial', 'AML-204')
            page.locator('[data-click="runAIAnalysis()"]').click()
            expect(offer).to_contain_text('waiting for your review. Open the screening dossier?')
            offer.get_by_role('button', name='Open dossier').click()
            page.wait_for_selector('#pi-evidence.active')
            expect(page.locator('#piEvidence')).to_contain_text('Marcus Webb')
            assert screenings_for('TM-00090001') == ['PENDING_MD_REVIEW']
            record('9.3d investigator: prompt opens the screening dossier; nothing approved')

            # ---------------- plan1.1 S1: without a dataset the clinical pages show one notice (no seeded fallback)
            ctx2 = browser.new_context(); p2 = ctx2.new_page(); p2.set_default_timeout(30000)
            p2.on('pageerror', lambda e: page_errors.append(str(e)))
            p2.route('**/api/clinical/status', lambda r: r.fulfill(status=200, content_type='application/json', body='{"configured": false}'))
            p2.goto(url)
            p2.fill('#loginCrcEmail', accounts['crc'][0]); p2.fill('#loginCrcPass', accounts['crc'][1])
            p2.locator('[data-click="loginAs(\'crc\')"]').click(); p2.wait_for_selector('#mainApp', state='visible')
            p2.locator('[data-page="crc-patients"]').click()
            expect(p2.locator('#crcDirectory')).to_contain_text('Patient dataset not configured')
            p2.locator('[data-page="crc-trials"]').click()
            expect(p2.locator('#trialRows')).to_contain_text('Patient dataset not configured')
            assert 'MRN-0084' not in p2.content()
            ctx2.close()
            record('S1 dataset not configured: directory and trials show the notice, no fallback data')
            browser.close()
    finally:
        server.terminate()
        fake.shutdown()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
        log.close()
    import sqlite3
    con = sqlite3.connect(tmp / 'app' / 'trialmatch.sqlite3')
    moves = [json.loads(r[0]) for r in con.execute('SELECT payload FROM audit ORDER BY id')]
    con.close()
    stale = [m for m in moves if m['action'] == 'Workflow transition' and 'Copilot prompt' in m['details'] and not m['record'].startswith('Marcus Webb')]
    if stale:
        results.append({'name': '9.3f audit', 'status': 'FAIL', 'detail': str(stale)})
        print('FAIL 9.3f audit: prompt-made transitions for another patient', stale)
    moves = [m for m in moves if m['action'] == 'Workflow transition' and m['record'].startswith('Marcus Webb')]
    why = [json.loads(m['details']) for m in moves]
    if [(w['before'], w['after']) for w in why] == [('AUTOMATED_MATCH', 'CRC_REVIEWED'), ('CRC_REVIEWED', 'READY_FOR_OUTREACH'), ('READY_FOR_OUTREACH', 'PENDING_MD_REVIEW')] \
            and all('All 7/7 criteria pass' in w['rationale'] and 'Copilot prompt' in w['rationale'] and 'marked ready for outreach' in w['rationale'] for w in why[:2]) \
            and 'Copilot prompt' not in why[2]['rationale']:
        record('9.3b audit: Marcus Webb prompt transitions (7/7, Copilot prompt, ready for outreach) then a manual escalation')
    else:
        results.append({'name': '9.3b audit', 'status': 'FAIL', 'detail': str(why)})
        print('FAIL 9.3b audit', why)

# The only expected failed request is the app's anonymous session probe (GET /api/auth/me -> 401) before sign-in.
expected = [r for r in bad_responses if r['url'] == '/api/auth/me' and r['status'] == 401 and not r['signed_in']]
unexpected = [r for r in bad_responses if r not in expected]
other_console = [m for m in console_errors if not m.startswith('Failed to load resource')]
ok = all(r['status'] == 'PASS' for r in results) and len(results) == 22 and not page_errors and not unexpected and not other_console and len(expected) <= 1 and len(console_errors) - len(other_console) == len(expected)
report = {'results': results, 'page_errors': page_errors, 'console_errors': console_errors, 'failed_requests': bad_responses,
          'expected_failed_requests': expected, 'unexpected_failed_requests': unexpected, 'passed': len(results), 'ok': ok}
out.write_text(json.dumps(report, indent=2) + '\n')
print(f"\n{len(results)} scenarios passed; page errors: {len(page_errors)}; unexpected failed requests: {len(unexpected)}; "
      f"other console errors: {len(other_console)}; expected pre-login probe 401s: {len(expected)}. ok={ok}. Report: {out}")
sys.exit(0 if ok else 1)
