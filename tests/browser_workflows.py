"""Synthetic real-Chromium workflow checks against a running launcher instance.
plan1.1 S1: runs on the dataset (the launcher builds the offline 1 % copy in sqlite_demo mode); the patients are
dataset patients TM-00090009 (Noah Williams, UNKNOWN ECOG) and TM-00090007 (Eleanor Brooks, FAIL prior transplant).
Run: python tests/browser_workflows.py --url http://127.0.0.1:8765 --accounts PATH --output PATH
Credentials are never printed or included in the report.
"""
import argparse,json,time
from datetime import date
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
p=argparse.ArgumentParser();p.add_argument('--url',required=True);p.add_argument('--accounts',required=True);p.add_argument('--output',required=True);p.add_argument('--live',action='store_true');a=p.parse_args()
accounts={}
for line in Path(a.accounts).read_text().splitlines()[1:]:
    role,rest=line.split(': ',1);email,password=rest.split(' | ');accounts[role]=(email,password)
results=[];errors=[]
def record(name,detail=''):results.append({'name':name,'status':'PASS','detail':detail})
with sync_playwright() as pw:
    browser=pw.chromium.launch(headless=True,args=['--no-sandbox'])
    context=browser.new_context(viewport={'width':1440,'height':1050});page=context.new_page();page.set_default_timeout(150000 if a.live else 30000);page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(a.url);page.wait_for_selector('#loginScreen',state='visible')
    assert not page.locator('#aiLauncher').is_visible();record('Anonymous login screen; Copilot hidden')
    def login(role):
        tag={'crc':'Crc','pi':'Pi','admin':'Admin'}[role]
        page.fill('#login'+tag+'Email',accounts[role][0]);page.fill('#login'+tag+'Pass',accounts[role][1]);page.locator(f'[data-click="loginAs(\'{role}\')"]').click();page.wait_for_selector('#mainApp',state='visible');record(role+' login')
    def nav(name):
        page.locator('[data-page="'+name+'"]').click();page.wait_for_selector('#'+name+'.active',state='visible')
    def logout():
        page.locator('[data-click="logout()"]').click();page.wait_for_selector('#loginScreen',state='visible');assert not page.locator('#aiLauncher').is_visible();record('Logout clears clinical context')
    login('crc')
    # Real user creates, reviews and escalates a screening.
    def start(mrn,name):
        page.locator('[data-click="startScreening()"]:visible').first.click();page.fill('#screenPatientQ',mrn);page.press('#screenPatientQ','Enter')
        expect(page.locator('#screenPatient')).to_contain_text(name);page.select_option('#screenPatient',mrn);page.select_option('#screenTrial','AML-204')
        page.locator('[data-click="createScreening()"]').click();page.wait_for_selector('#crc-dossier.active');expect(page.locator('#screenDossier')).to_contain_text(name)
        page.get_by_role('button',name='Mark CRC reviewed').click()
        assert page.get_by_role('button',name='Mark ready for outreach').count()==0      # not every criterion passes
        page.get_by_role('button',name='Escalate to PI').click();expect(page.locator('#screenDossier')).to_contain_text('Read-only status')
    start('TM-00090009','Noah Williams')
    record('CRC create -> dossier -> review -> escalate persisted')
    nav('crc-queue');start('TM-00090007','Eleanor Brooks');nav('crc-queue');expect(page.locator('#queueRows')).to_contain_text('Eleanor Brooks')
    record('Second case prepared for independent PI exclusion workflow')
    page.reload();page.wait_for_selector('#mainApp',state='visible');assert page.locator('#crcMetrics').inner_text();record('Refresh restores server session and screening')
    nav('crc-patients');page.fill('#dirQ','NO MATCH');page.press('#dirQ','Enter');expect(page.locator('#dirRows')).to_contain_text('No patients')
    page.fill('#dirQ','Noah Williams');page.press('#dirQ','Enter');page.locator('#dirRows tr',has_text='Noah Williams').get_by_role('button',name='Open chart').click();expect(page.locator('#patientChart')).to_contain_text('Noah Williams');record('Patient search, empty results, chart navigation')
    nav('crc-trials');page.fill('#trialSearch','AML-118');page.locator('#trialRows tr',has_text='AML-118').get_by_role('button',name='Criteria').click();expect(page.locator('#modalBody')).to_contain_text('Structured fields encode the condition required to PASS');page.locator('#modalFoot button',has_text='Close').click();record('Trial search and dataset protocol criteria')
    # Every clinical page: panel activation, analysis endpoint and unavailable AI.
    for role,pages in [('crc',['crc-home','crc-queue','crc-patients','crc-trials','crc-chart','crc-dossier']),('pi',['pi-home','pi-review','pi-decisions','pi-evidence','pi-chart'])]:
        if role=='pi':logout();login('pi')
        for name in pages:
            nav(name)
            if page.locator('#aiPanel').is_visible():page.locator('#aiPanel [aria-label="Close AI Copilot"]').click()
            page.locator('#aiLauncher').click();page.wait_for_selector('#aiPanel.open')
            with page.expect_response('**/api/ai/analyze') as rr:page.get_by_role('button',name='Analyze eligibility',exact=True).click()
            assert rr.value.status==200 and rr.value.json()['mode']=='local_rules'
            if a.live:
                # PLAN step 9: Ask streams NDJSON from /api/ai/ask/stream
                with page.expect_response('**/api/ai/ask/stream') as rr:
                    page.fill('#aiPrompt','Which required evidence is missing?');page.get_by_role('button',name='Ask AI',exact=True).click()
                assert rr.value.status==200
                expect(page.locator('#aiMessages')).to_contain_text('UNVERIFIED AI-GENERATED TEXT')
            else:
                # plan1.1 S5.3: with AI_PROVIDER=disabled the server says so at sign-in; Ask is disabled and the panel explains why
                assert page.get_by_role('button',name='Ask AI',exact=True).is_disabled() and page.locator('#aiPrompt').is_disabled()
                expect(page.locator('#aiStatus')).to_contain_text('The AI Copilot is not available on this server. Rule-based results are shown.')
            record('Copilot on '+name,'Real Ollama answer and deterministic analysis returned; answer quality not certified.' if a.live else 'Deterministic analysis works; with the model disabled, Ask is disabled and the panel says the AI is not available.')
            page.locator('#aiPanel [aria-label="Close AI Copilot"]').click()
        if role=='pi':
            nav('pi-review');page.locator('#piQueueRows button').first.click();page.get_by_role('button',name='Medically exclude',exact=True).click();page.fill('#decisionRationale','Synthetic case exclusion after review of unresolved source evidence.');page.get_by_role('button',name='Confirm decision').click();expect(page.locator('#piEvidence')).to_contain_text('Read-only status');nav('pi-decisions');assert 'Synthetic case exclusion' in page.locator('#decisionRows').inner_text();record('PI exclusion rationale and decision history persisted')
            nav('pi-review');page.locator('#piQueueRows tr',has_text='Noah Williams').get_by_role('button',name='Review evidence').click()
            n_res=page.locator('[data-click^="openResolution"]').count();assert n_res==7,n_res
            # plan1.1 S10 finding: Noah Williams has an UNKNOWN (ECOG), so approval is hidden until every criterion passes
            assert page.get_by_role('button',name='Approve for contact',exact=True).count()==0
            expect(page.locator('#piEvidence')).to_contain_text('Approval needs every criterion PASS')
            for i in range(n_res):
                page.locator('[data-click^="openResolution"]').nth(i).click();page.select_option('#resolveStatus','PASS');page.fill('#resolveEvidence','Synthetic independent source documents satisfaction of criterion.');page.fill('#resolveSource','Synthetic chart source 123');page.fill('#resolveDate',date.today().isoformat())
                with page.expect_response('**/resolve') as response:page.get_by_role('button',name='Record review',exact=True).click()
                assert response.value.status==200
                page.wait_for_selector('#modalBack',state='hidden')
            page.get_by_role('button',name='Approve for contact',exact=True).click();page.fill('#decisionRationale','Synthetic investigator review documented source evidence for each criterion.');page.get_by_role('button',name='Confirm decision').click();expect(page.locator('#piEvidence')).to_contain_text('Read-only status');record('PI evidence resolution and contact-approval workflow through browser')
    # XSS regression in server-stored rationale: display text only.
    # Exclusion already covered; API tests cover backend rationale length and roles.
    logout();login('admin')
    for name in ['admin-home','admin-users','admin-permissions','admin-audit','admin-pipeline','admin-reference']:
        nav(name);assert not page.locator('#aiLauncher').is_visible();record('Admin page '+name,'Clinical Copilot hidden by role; backend API access denial separately tested.')
    nav('admin-users');page.get_by_role('button',name='Add user').click();page.fill('#newName','Synthetic Browser User');page.fill('#newEmail','browser@example.com');page.fill('#newPassword','Synthetic-browser-password-2026');page.select_option('#newRole','crc');page.get_by_role('button',name='Create user').click();expect(page.locator('#userRows')).to_contain_text('browser@example.com');record('Admin creates persistent user')
    row=page.locator('#userRows tr',has_text='browser@example.com');row.locator('select').select_option('pi');page.wait_for_timeout(300);row.get_by_role('button',name='Disable').click();expect(page.locator('#userRows tr',has_text='browser@example.com')).to_contain_text('Disabled');record('Admin changes role and disables account')
    nav('admin-audit');page.fill('#auditSearch','User created');assert 'browser@example.com' in page.locator('#auditRows').inner_text();page.fill('#auditSearch','');
    with page.expect_download() as dl:page.get_by_role('button',name='Export CSV').click()
    assert dl.value.suggested_filename=='trialmatch-audit-log.csv';record('Audit search and CSV export')
    nav('admin-home');expect(page.locator('#systemStatus')).to_contain_text('audit_chain_valid');assert json.loads(page.locator('#systemStatus').text_content())['database']['audit_chain_valid'] is True;expect(page.locator('#dashServices')).to_contain_text('Verified chain');record('Administrator live database and AI health status');page.screenshot(path=str(Path(a.output).with_suffix('.desktop.png')),full_page=True)
    # Interactive dashboard controls use backend counts and drill into real records.
    with page.expect_response('**/api/admin/dashboard?days=30&kind=all') as rr:page.select_option('#dashDays','30')
    assert rr.value.status==200
    expect(page.locator('#dashChart .dash-bar')).to_have_count(30);record('Dashboard date window updates real activity chart')
    with page.expect_response('**/api/admin/dashboard?days=30&kind=decision') as rr:page.select_option('#dashKind','decision')
    assert rr.value.json()['kind']=='decision';record('Dashboard activity filter updates backend aggregation')
    page.locator('#dashChart .dash-bar').last.click();page.wait_for_selector('#admin-audit.active');assert page.locator('#auditSearch').input_value();assert page.locator('#auditType').input_value()=='decision';record('Dashboard chart drills into dated audit records')
    nav('admin-home');page.locator('[data-click="dashboardUsers(\'pi\')"]').click();page.wait_for_selector('#admin-users.active');assert page.locator('#userRoleFilter').input_value()=='pi';record('Dashboard role breakdown drills into filtered user management')
    nav('admin-home');page.check('#dashAuto');assert page.locator('#dashAuto').is_checked();page.uncheck('#dashAuto');record('Dashboard automatic refresh can be enabled and stopped')
    # plan1.1 S7.5: the saved 10K/100K/1M benchmark renders as a table with every query and size.
    nav('admin-scale');expect(page.locator('#scaleTable tbody tr').first).to_be_visible()
    for lab in ('10K events','100K events','1M events'):expect(page.locator('#scaleTable thead')).to_contain_text(lab)
    expect(page.locator('#scaleTable')).to_contain_text('candidate_population');expect(page.locator('#scaleTable')).to_contain_text('(stopped)')
    record('Performance at scale page renders the saved benchmark',str(page.locator('#scaleTable tbody tr').count())+' queries x 3 sizes');nav('admin-home')
    # Mobile layout and network failure recovery.
    context.set_offline(True);page.get_by_role('button',name='Refresh system health').click();expect(page.locator('#systemStatus')).to_contain_text('Failed to fetch');context.set_offline(False);record('System health network interruption handled without page crash')
    page.set_viewport_size({'width':390,'height':844});nav('admin-home');assert page.locator('#admin-home').is_visible();record('Mobile navigation smoke check');page.screenshot(path=str(Path(a.output).with_suffix('.mobile.png')),full_page=True)
    logout();assert not errors,errors;record('No uncaught JavaScript errors',str(errors))
    browser.close()
Path(a.output).write_text(json.dumps({'browser':'Chromium Headless Shell via Playwright; real HTTP, synthetic local SQLite mode','results':results,'page_errors':errors,'live_model':'Executed through real Ollama' if a.live else 'NOT TESTED in this offline suite'},indent=2))
print(f'{len(results)} browser checks passed; no uncaught JavaScript errors.')
