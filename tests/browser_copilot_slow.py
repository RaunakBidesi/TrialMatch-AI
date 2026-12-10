"""Real-Chromium check of the Copilot panel's live progress, slow and cut-off answers (PLAN steps 8 and 9.2).
Opt-in: takes about 3.5 minutes.

Runs an isolated app instance (SQLite workflow store in a temp dir, the offline 1 % dataset, patient TM-00090001)
against a fake *streaming* Ollama:
  1. progress: while the answer is pending, the spinner is visible and the server's stages appear in server order;
     partial answer text is visible before the answer is complete; the final text equals label + full answer;
  2. an answer the model stopped at its length limit is shown with the "cut off" marker;
  3. an answer that takes longer than the browser's general 150 s request limit, but less than the server's
     OLLAMA_TIMEOUT_SECONDS, is still displayed (the browser waits as long as the server does), and the progress
     block states the server's limit.
Writes a JSON report. Credentials are never printed.

    python tests/browser_copilot_slow.py [--delay 160] [--output docs/evidence/browser-copilot-slow.json]
"""
import argparse, json, os, socket, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser()
ap.add_argument('--delay', type=float, default=160, help='seconds the fake model takes for the slow answer (must exceed 150)')
ap.add_argument('--server-timeout', type=float, default=300)
ap.add_argument('--output', default=str(ROOT / 'docs/evidence/browser-copilot-slow.json'))
a = ap.parse_args()
assert 150 < a.delay < a.server_timeout, 'the delay must lie between the old 150 s browser cap and the server timeout'
results = []
STEPWISE = [(4, 'First part of the answer. '), (5, 'Second part. '), (5, 'Final part.')]
STEPWISE_TEXT = ''.join(x for _, x in STEPWISE)
STAGES = ['Sending the question to the server', 'Running the AML-204 criteria', "Reading", 'Model is reading', 'Model is writing']


def record(name, ok, detail):
    results.append({'name': name, 'ok': bool(ok), 'detail': detail})
    print('PASS' if ok else 'FAIL', name, detail, flush=True)


class FakeOllama(BaseHTTPRequestHandler):
    def _send(self, obj):
        b = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self._send({'models': [{'name': 'llama3.2:3b'}]})

    def _stream(self, plan, done_reason):
        """plan: [(seconds to wait, text piece)]; written as Ollama-style NDJSON, flushed piece by piece."""
        self.send_response(200)
        self.send_header('Content-Type', 'application/x-ndjson')
        self.end_headers()
        for wait, piece in plan:
            time.sleep(wait)
            self.wfile.write((json.dumps({'message': {'role': 'assistant', 'content': piece}, 'done': False}) + '\n').encode())
            self.wfile.flush()
        self.wfile.write((json.dumps({'message': {'role': 'assistant', 'content': ''}, 'done': True, 'done_reason': done_reason}) + '\n').encode())
        self.wfile.flush()

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)))
        question = json.loads(body['messages'][-1]['content']).get('question', '')
        if not body.get('stream'):
            self._send({'message': {'role': 'assistant', 'content': 'Non-streamed answer.'}, 'done_reason': 'stop', 'done': True})
        elif 'slowly' in question:
            self._stream([(a.delay, 'SLOW ANSWER DELIVERED.')], 'stop')
        elif 'stepwise' in question:
            self._stream(STEPWISE, 'stop')
        else:
            self._stream([(0, 'Criterion c1 is supported by the age field. '), (0, 'Criterion c2')], 'length')

    def log_message(self, *args):
        pass


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


fake = ThreadingHTTPServer(('127.0.0.1', free_port()), FakeOllama)
threading.Thread(target=fake.serve_forever, daemon=True).start()
with tempfile.TemporaryDirectory(prefix='trialmatch-slowai-') as tmp:
    tmp, port = Path(tmp), free_port()
    # plan1.1 S1: no seeded patients; use the offline 1 % dataset (data_pipeline/demo_dataset.py, about 1 minute)
    sys.path.insert(0, str(ROOT))
    from data_pipeline.demo_dataset import ensure_demo_dataset
    dataset_url = ensure_demo_dataset(tmp / 'dataset', quiet=True)
    env = dict(os.environ, DATABASE_MODE='sqlite_demo', TRIALMATCH_DATA_DIR=str(tmp / 'app'), SUPABASE_DB_URL='', PROJECT_DATABASE_URL=dataset_url, DATASET_AS_OF='2026-12-01',
               AI_PROVIDER='ollama', OLLAMA_MODEL='llama3.2:3b', OLLAMA_HOST=f'http://127.0.0.1:{fake.server_address[1]}',
               OLLAMA_TIMEOUT_SECONDS=str(a.server_timeout))
    log = (tmp / 'server.log').open('w')
    server = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', str(port), '--no-access-log'],
                              cwd=ROOT, env=env, stdout=log, stderr=log)
    url = f'http://127.0.0.1:{port}'
    try:
        for _ in range(150):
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
            page = browser.new_page()
            page.set_default_timeout(30000)
            page.goto(url)
            page.fill('#loginCrcEmail', accounts['crc'][0])
            page.fill('#loginCrcPass', accounts['crc'][1])
            page.locator('[data-click="loginAs(\'crc\')"]').click()
            page.wait_for_selector('#mainApp', state='visible')
            page.evaluate("openPatient('TM-00090001')")                        # dataset patient (Marcus Webb)
            page.locator('#aiLauncher').click()
            expect(page.locator('#aiPatient')).to_have_value('TM-00090001')
            bots = page.locator('#aiMessages .ai-msg.bot')
            page.select_option('#aiTrial', 'AML-204')

            n = bots.count()
            page.fill('#aiPrompt', 'Answer stepwise please')
            page.locator('[data-click="askAICopilot()"]').click()
            expect(page.locator('#aiProgress.busy .ai-spinner')).to_be_visible()
            expect(page.locator('#aiProgressSteps li')).to_have_count(4, timeout=15000)      # stages before the first token
            busy_labels = page.locator('#aiProgressSteps li').all_inner_texts()
            spinner_while_waiting = page.locator('#aiProgress').get_attribute('class') == 'ai-progress busy'
            expect(bots).to_have_count(n + 1, timeout=20000)                                    # first token arrived
            partial = bots.last.inner_text()
            still_busy = 'busy' in (page.locator('#aiProgress').get_attribute('class') or '')
            in_order = all(any(want in got for got in busy_labels[i:i + 1]) for i, want in enumerate(STAGES[:4]))
            record('progress: spinner and server stages in order while waiting', spinner_while_waiting and in_order, repr(busy_labels))
            record('progress: partial answer visible before the answer is complete',
                   still_busy and 'First part' in partial and 'Final part' not in partial, repr(partial[-60:]))
            expect(page.locator('#aiProgress.ok')).to_be_visible(timeout=30000)
            final = bots.last.inner_text()
            labels = page.locator('#aiProgressSteps li').all_inner_texts()
            head = page.locator('#aiProgressHead').inner_text()
            record('progress: final text equals label + full answer; all stages ticked',
                   final.startswith('UNVERIFIED AI-GENERATED TEXT\n' + STEPWISE_TEXT) and head.startswith('Done in')
                   and len(labels) == 5 and STAGES[4] in labels[4]
                   and page.locator('#aiProgressSteps li.done').count() == 5, f'{head!r}; {final[:70]!r}')

            n = bots.count()
            page.fill('#aiPrompt', 'Summarize the evidence for each criterion')
            page.locator('[data-click="askAICopilot()"]').click()
            expect(bots).to_have_count(n + 1)
            text = bots.last.inner_text()
            record('answer cut at the length limit is labelled in the panel', 'Answer cut off at the model length limit' in text,
                   repr(text[-110:]))

            n = bots.count()
            page.fill('#aiPrompt', 'Summarize the evidence slowly')
            started = time.time()
            page.locator('[data-click="askAICopilot()"]').click()
            status = page.locator('#aiProgressHead').inner_text()
            limit_min = f'{round(a.server_timeout / 6) / 10:g} min'
            record('progress states the server limit', limit_min in status, repr(status))
            expect(bots).to_have_count(n + 1, timeout=int((a.server_timeout + 90) * 1000))
            waited, text = time.time() - started, bots.last.inner_text()
            record(f'answer taking {a.delay:g} s (> 150 s) is displayed', 'SLOW ANSWER DELIVERED.' in text and waited >= a.delay,
                   f'shown after {waited:.0f} s: {text[:80]!r}')
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=30)
        log.close()
        fake.shutdown()

ok = len(results) == 6 and all(r['ok'] for r in results)
out = Path(a.output)
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps({'generated_at': time.strftime('%Y-%m-%dT%H:%M:%S'), 'delay_seconds': a.delay,
                           'server_timeout_seconds': a.server_timeout, 'results': results, 'ok': ok}, indent=2), encoding='utf-8')
print(f'{sum(r["ok"] for r in results)}/6 passed. ok={ok}. Report: {out}')
sys.exit(0 if ok else 1)
