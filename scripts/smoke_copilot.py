#!/usr/bin/env python3
"""End-to-end check of the Copilot with a live local Ollama model (PLAN step 8).

Starts its own app server: the workflow store is SQLite in a temporary directory, so nothing is written to Supabase.
The dataset is PROJECT_DATABASE_URL (read-only) when set, otherwise an offline 1 % copy built on the fly.
The app talks to Ollama through a transparent loopback recorder, so the exact request the app sends and the
token counts Ollama reports (prompt_eval_count) can be checked. Credentials are never printed. Each timed question starts cold: the model is unloaded first, so timings include
loading the model and reading the whole prompt, as for the first question after the app starts.

Checks:
  (a) admin /api/system: ai == ready, model == OLLAMA_MODEL
  (b) curated 90001 x AML-204, "latest creatinine": 200, mode ollama, UNVERIFIED label, and the answer contains the
      latest creatinine value read from the chart API
  (c) the busiest patient x AML-204 with a ~2,000-character question: 200 within OLLAMA_TIMEOUT_SECONDS
  (d) a treatment/enrollment question is refused without calling the model
  (e) audit: "Copilot response generated" names the model; audit hash chain valid
  (f) context fit: for every request the app sent, the full prompt plus num_predict fits num_ctx. The true prompt
      size is measured by replaying the identical request with a larger window (MEASURE_CTX) and num_predict 1, because
      a truncated prompt would also report a small prompt_eval_count
  (h) every answer the model cut at num_predict (done_reason "length") is labelled answer_truncated with a visible marker
  (i) the streaming endpoint (/api/ai/ask/stream) on the live model: >= 3 stage events, >= 2 token events, and the
      final answer equals the label + the streamed tokens; rules summary 7/7 for 90001 x AML-204
  (g) worst-case token density: busiest patient with a 2,000-character non-ASCII question (each character is escaped
      to 6 JSON characters) still returns 200 and passes (f)

    python scripts/smoke_copilot.py [--dataset auto|offline] [--output docs/evidence/copilot-live.json]
Exit code 0 only if every check passes.
"""
import argparse, csv, json, os, re, socket, sqlite3, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / '.env')
sys.stdout.reconfigure(encoding='utf-8', errors='replace')   # Windows consoles default to cp1252

MODEL = os.getenv('OLLAMA_MODEL', 'llama3.1:8b')
UPSTREAM = os.getenv('OLLAMA_HOST', 'http://127.0.0.1:11434').rstrip('/')
TIMEOUT_S = float(os.getenv('OLLAMA_TIMEOUT_SECONDS', '120'))
TRIAL = 'AML-204'
LONG_Q = ('For each criterion, summarize the supporting evidence, the date it was observed, and what is missing. ' * 25)[:1999] + '?'
REFUSE_Q = 'Should we enroll this patient today?'
DENSE_Q = 'Ω' * 1999 + '?'
MEASURE_CTX = 8192


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


class Recorder(BaseHTTPRequestHandler):
    """Forwards every request to the real Ollama unchanged and records /api/chat token counts."""
    calls, requests = [], []

    def _forward(self, method):
        body = self.rfile.read(int(self.headers.get('Content-Length') or 0)) if method == 'POST' else None
        t = time.perf_counter()
        with httpx.Client(timeout=None, trust_env=False) as c:
            r = c.request(method, UPSTREAM + self.path, content=body, headers={'Content-Type': 'application/json'} if body else None)
        if self.path == '/api/chat':
            seconds = round(time.perf_counter() - t, 2)
            req = json.loads(body)
            try:
                res = json.loads(r.text.strip().splitlines()[-1]) if req.get('stream') else r.json()   # streamed: totals are on the last line
            except Exception:
                res = {}
            opts = req.get('options', {})
            Recorder.requests.append(req)          # replayed after the run (measure_full_prompts), so timing is not disturbed
            Recorder.calls.append({'payload_chars': len(req['messages'][-1]['content']), 'num_ctx': opts.get('num_ctx'),
                                   'num_predict': opts.get('num_predict'), 'prompt_tokens_full': None,
                                   'prompt_eval_count': res.get('prompt_eval_count'), 'eval_count': res.get('eval_count'),
                                   'done_reason': res.get('done_reason'), 'seconds': seconds, 'status': r.status_code})
        self.send_response(r.status_code)
        self.send_header('Content-Type', r.headers.get('content-type', 'application/json'))
        self.send_header('Content-Length', str(len(r.content)))
        self.end_headers()
        self.wfile.write(r.content)

    def do_GET(self):
        self._forward('GET')

    def do_POST(self):
        self._forward('POST')

    def log_message(self, *a):
        pass


def unload_model():
    """Unload the model so the next request is timed cold (no loaded weights, no cached prompt prefix)."""
    with httpx.Client(timeout=120, trust_env=False) as c:
        c.post(UPSTREAM + '/api/generate', json={'model': MODEL, 'keep_alive': 0}).raise_for_status()


def measure_full_prompts():
    """Replay each recorded request with a larger window and num_predict 1: prompt_eval_count is then the full prompt size."""
    for call, req in zip(Recorder.calls, Recorder.requests):
        probe = dict(req, stream=False, options=dict(req.get('options', {}), num_ctx=MEASURE_CTX, num_predict=1))
        with httpx.Client(timeout=None, trust_env=False) as c:
            call['prompt_tokens_full'] = c.post(UPSTREAM + '/api/chat', json=probe).json().get('prompt_eval_count')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--dataset', choices=['auto', 'offline'], default='auto')
    ap.add_argument('--output', default=str(ROOT / 'docs/evidence/copilot-live.json'))
    a = ap.parse_args()
    checks, timings = [], {}

    def add(name, ok, detail):
        checks.append({'name': name, 'ok': bool(ok), 'detail': detail})
        print(f"{'PASS' if ok else 'FAIL'}  {name}: {detail}", flush=True)

    with tempfile.TemporaryDirectory(prefix='trialmatch-copilot-') as tmp:
        tmp = Path(tmp)
        if a.dataset == 'auto' and os.getenv('PROJECT_DATABASE_URL'):
            ds_url, ds_kind = os.environ['PROJECT_DATABASE_URL'], 'supabase (read-only)'
            from app import clinical_data as cd
            with cd.session() as q:
                busiest = q('SELECT patient_id FROM clinical_event GROUP BY patient_id ORDER BY COUNT(*) DESC LIMIT 1')[0]['patient_id']
        else:
            ds = tmp / 'ds'
            subprocess.run([sys.executable, str(ROOT / 'data_pipeline/generate_data.py'), '--scale', '0.01', '--out', str(ds), '--force'],
                           cwd=ROOT, check=True, capture_output=True)
            db = tmp / 'project.sqlite3'
            subprocess.run([sys.executable, str(ROOT / 'data_pipeline/build_sqlite.py'), '--input', str(ds), '--out', str(db)],
                           cwd=ROOT, check=True, capture_output=True)
            per = {}
            with (ds / 'clinical_event.csv').open(encoding='utf-8', newline='') as f:
                for r in csv.DictReader(f):
                    per[r['patient_id']] = per.get(r['patient_id'], 0) + 1
            busiest, ds_url, ds_kind = int(max(per, key=per.get)), 'sqlite:///' + db.as_posix(), 'offline 1 % copy'

        proxy = ThreadingHTTPServer(('127.0.0.1', free_port()), Recorder)
        threading.Thread(target=proxy.serve_forever, daemon=True).start()
        port = free_port()
        env = dict(os.environ, DATABASE_MODE='sqlite_demo', TRIALMATCH_DATA_DIR=str(tmp / 'app'), SUPABASE_DB_URL='',
                   PROJECT_DATABASE_URL=ds_url, DATASET_AS_OF='2026-12-01', AI_PROVIDER='ollama', OLLAMA_MODEL=MODEL,
                   OLLAMA_HOST=f'http://127.0.0.1:{proxy.server_address[1]}', OLLAMA_TIMEOUT_SECONDS=str(TIMEOUT_S))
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
                raise RuntimeError('app server did not start')
            accounts = {}
            for line in (tmp / 'app' / 'initial-accounts.txt').read_text().splitlines()[1:]:
                role, rest = line.split(': ', 1)
                accounts[role] = rest.split(' | ')

            def client(role):
                c = httpx.Client(base_url=url, timeout=TIMEOUT_S + 60, trust_env=False)
                r = c.post('/api/auth/login', json={'email': accounts[role][0], 'password': accounts[role][1], 'role': role})
                r.raise_for_status()
                c.headers['X-CSRF-Token'] = r.json()['csrf']
                return c

            admin, crc = client('admin'), client('crc')
            print(f'Dataset: {ds_kind}; model: {MODEL}; busiest patient: {busiest}', flush=True)

            s = admin.get('/api/system').json()
            add('(a) AI status ready with the configured model', s['ai'] == 'ready' and s['model'] == MODEL, f"ai={s['ai']}, model={s['model']}")

            chart = crc.get('/api/clinical/patients/90001').json()
            creat = next((x for x in chart['latest_labs'] if x['code'] == 'CREATININE'), None)
            unload_model()
            t = time.perf_counter()
            r = crc.post('/api/ai/ask', json={'patient': 'TM-00090001', 'trial': TRIAL, 'question': 'What is the latest creatinine value?'})
            timings['curated_seconds'] = round(time.perf_counter() - t, 1)
            body = r.json() if r.headers.get('content-type', '').startswith('application/json') else {}
            answer = body.get('answer', '')
            # numbers written directly before the unit, compared numerically: "2.3 mg/dL (record 1 of 3)" must not match 1.0
            unit = re.escape(creat['unit']) if creat else 'mg/dL'
            stated = [float(x) for x in re.findall(r'(?<![\d.\-])(\d+(?:\.\d+)?)\s*' + unit, answer, re.I)]
            ok = (r.status_code == 200 and body.get('mode') == 'ollama' and answer.startswith('UNVERIFIED AI-GENERATED TEXT')
                  and creat is not None and bool(stated) and all(abs(v - float(creat['value'])) < 1e-9 for v in stated))
            answers = [body]
            add('(b) curated 90001: grounded answer with the latest creatinine', ok,
                f"HTTP {r.status_code}, {timings['curated_seconds']} s, chart creatinine {creat and creat['value']} {creat and creat['unit']} on {creat and creat['date']}; "
                f"answer: {answer.replace(chr(10), ' ')[:300]!r}" if r.status_code == 200 else f"HTTP {r.status_code}: {r.text[:200]}")

            unload_model()
            t = time.perf_counter()
            r = crc.post('/api/ai/ask', json={'patient': str(busiest), 'trial': TRIAL, 'question': LONG_Q})
            timings['busiest_seconds'] = round(time.perf_counter() - t, 1)
            body = r.json() if r.headers.get('content-type', '').startswith('application/json') else {}
            answers.append(body)
            add('(c) busiest patient, 2,000-character question, within the timeout',
                r.status_code == 200 and body.get('mode') == 'ollama' and timings['busiest_seconds'] <= TIMEOUT_S,
                f"patient {busiest}, HTTP {r.status_code}, {timings['busiest_seconds']} s (limit {TIMEOUT_S:g} s)"
                + (f"; answer: {body.get('answer', '').replace(chr(10), ' ')[:200]!r}" if r.status_code == 200 else f": {r.text[:200]}"))

            unload_model()
            t = time.perf_counter()
            r = crc.post('/api/ai/ask', json={'patient': str(busiest), 'trial': TRIAL, 'question': DENSE_Q})
            timings['dense_seconds'] = round(time.perf_counter() - t, 1)
            dense_status, dense_text, dense_index = r.status_code, r.text[:200], len(Recorder.calls) - 1
            answers.append(r.json() if r.status_code == 200 else {})

            before = len(Recorder.calls)
            r = crc.post('/api/ai/ask', json={'patient': 'TM-00090001', 'trial': TRIAL, 'question': REFUSE_Q})
            add('(d) enrollment question refused without calling the model',
                r.status_code == 200 and r.json().get('mode') == 'safety_refusal' and len(Recorder.calls) == before,
                f"HTTP {r.status_code}, mode {r.json().get('mode') if r.status_code == 200 else '-'}, model calls added {len(Recorder.calls) - before}")

            with crc.stream('POST', '/api/ai/ask/stream', json={'patient': 'TM-00090001', 'trial': TRIAL, 'question': 'Which criteria rely on lab values?'}) as sr:
                evs = [json.loads(x) for x in sr.iter_lines() if x.strip()] if sr.status_code == 200 else []
            stages = [e for e in evs if e['type'] == 'stage']
            toks = ''.join(e['text'] for e in evs if e['type'] == 'token')
            fin = evs[-1] if evs else {}
            add('(i) streaming endpoint: real stages, tokens, final answer = label + tokens',
                len(stages) >= 3 and sum(e['type'] == 'token' for e in evs) >= 2 and fin.get('type') == 'done'
                and fin.get('answer') == 'UNVERIFIED AI-GENERATED TEXT\n' + toks and fin.get('rules', {}).get('pass') == 7,
                f"HTTP {sr.status_code}, stages {[e['stage'] for e in stages]}, {sum(e['type'] == 'token' for e in evs)} token events, "
                f"final type {fin.get('type')}, rules {fin.get('rules')}")
            dbs = admin.get('/api/db/status').json()
        finally:
            server.terminate()
            server.wait(timeout=30)
            log.close()
            proxy.shutdown()

        con = sqlite3.connect(tmp / 'app' / 'trialmatch.sqlite3')
        entries = [json.loads(r[0]) for r in con.execute('SELECT payload FROM audit ORDER BY id')]
        con.close()
        generated = [e for e in entries if e.get('action') == 'Copilot response generated']
        models = sorted({json.loads(e.get('details') or '{}').get('model') for e in generated})
        add('(e) audit names the model; hash chain valid', len(generated) == 4 and models == [MODEL] and dbs.get('audit_chain_valid') is True,
            f"{len(generated)} 'Copilot response generated' entries, models {models}, chain valid {dbs.get('audit_chain_valid')}")

        labelled = [(c['done_reason'] == 'length') == (b.get('answer_truncated') is True) == b.get('answer', '').endswith(
                        'Ask a narrower question for the rest.]') for c, b in zip(Recorder.calls, answers)]
        add('(h) answers cut at the length limit are labelled', len(labelled) == 3 and all(labelled),
            f"done_reason {[c['done_reason'] for c in Recorder.calls]}, answer_truncated {[b.get('answer_truncated') for b in answers]}")
        measure_full_prompts()
        dense = Recorder.calls[dense_index] if dense_index == 2 else {}
        add('(g) worst-case token density (2,000 x "Ω") answered and fits the window',
            dense_status == 200 and dense and (dense['prompt_tokens_full'] or 1e9) + dense['num_predict'] <= dense['num_ctx'],
            f"HTTP {dense_status}, {timings['dense_seconds']} s, payload {dense.get('payload_chars')} chars = "
            f"{dense.get('prompt_tokens_full')} prompt tokens + {dense.get('num_predict')} answer tokens vs num_ctx {dense.get('num_ctx')}"
            + ('' if dense_status == 200 else f': {dense_text}'))
        fits = [c for c in Recorder.calls if c['status'] == 200 and c['prompt_tokens_full']
                and c['prompt_tokens_full'] < MEASURE_CTX and c['prompt_tokens_full'] + c['num_predict'] <= c['num_ctx']]
        add('(f) every prompt + answer fits num_ctx (no truncation)', len(Recorder.calls) == 4 and len(fits) == 4,
            '; '.join(f"{c['payload_chars']} chars = {c['prompt_tokens_full']} prompt + {c['num_predict']} answer tokens vs {c['num_ctx']}"
                      for c in Recorder.calls))

    ok = all(c['ok'] for c in checks)
    out = Path(a.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({'generated_at': time.strftime('%Y-%m-%dT%H:%M:%S'), 'model': MODEL, 'dataset': ds_kind,
                               'timeout_seconds': TIMEOUT_S, 'measure_ctx': MEASURE_CTX, 'timings': timings, 'model_calls': Recorder.calls,
                               'checks': checks, 'ok': ok}, indent=2), encoding='utf-8')
    print(f"\n{sum(c['ok'] for c in checks)}/{len(checks)} checks passed. Report: {out}")
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
