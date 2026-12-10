"""PLAN step 9.1: /api/ai/ask/stream — real stages, streamed tokens, same safety and audit as /api/ai/ask."""
import hashlib, json

from conftest import sign_in
from app import main


class FakeStream:
    """Stands in for httpx.AsyncClient: .stream() yields the given NDJSON chunks; records request bodies."""
    sent = []

    def __init__(self, chunks=(), status=200, text='', fail=None):
        self.chunks, self.status, self.text, self.fail = list(chunks), status, text, fail

    def __call__(self, **kw):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        pass

    def stream(self, method, url, json=None, **kw):
        FakeStream.sent.append(json)
        outer = self

        class Resp:
            status_code = outer.status

            async def __aenter__(self):
                if outer.fail:
                    raise outer.fail
                return self

            async def __aexit__(self, *a):
                pass

            async def aread(self):
                return outer.text.encode()

            def raise_for_status(self):
                if outer.status >= 400:
                    raise main.httpx.HTTPStatusError('error', request=None, response=None)

            async def aiter_lines(self):
                for c in outer.chunks:
                    yield c if isinstance(c, str) else json_dumps(c)

        return Resp()


def json_dumps(o):
    return json.dumps(o)


def chunks(*pieces, done_reason='stop'):
    out = [{'message': {'role': 'assistant', 'content': p}, 'done': False} for p in pieces]
    out.append({'message': {'role': 'assistant', 'content': ''}, 'done': True, 'done_reason': done_reason})
    return out


def events(r):
    assert r.status_code == 200 and r.headers['content-type'].startswith('application/x-ndjson'), r.text
    return [json.loads(line) for line in r.text.splitlines() if line.strip()]


def audit_actions(con):
    return [json.loads(x[0]) for x in con.execute('SELECT payload FROM audit ORDER BY id')]


Q = {'patient': 'TM-00090007', 'trial': 'AML-204', 'question': 'Summarize the evidence'}


def test_stream_order_tokens_label_and_audit_hash(ds, monkeypatch):
    c = sign_in(ds[0], 'crc')
    monkeypatch.setenv('AI_PROVIDER', 'ollama')
    FakeStream.sent.clear()
    monkeypatch.setattr(main.httpx, 'AsyncClient', FakeStream(chunks('Criterion c1 ', 'is supported.')))
    ev = events(c.post('/api/ai/ask/stream', json=Q))
    kinds = [e['type'] for e in ev]
    stages = [e['stage'] for e in ev if e['type'] == 'stage']
    assert stages == ['rules', 'chart', 'model_reading', 'model_writing']                              # (a) real order
    assert kinds == ['stage'] * 3 + ['stage', 'token', 'token', 'done']
    tokens = ''.join(e['text'] for e in ev if e['type'] == 'token')
    done = ev[-1]
    assert done['mode'] == 'ollama' and done['answer'] == 'UNVERIFIED AI-GENERATED TEXT\n' + tokens      # (b)
    assert done['answer_truncated'] is False and done['disclaimer'] == main.DISCLAIMER
    sent = FakeStream.sent[-1]
    assert sent['stream'] is True and sent['truncate'] is False and sent['options']['num_ctx'] == 8192
    with main.store.db() as con:
        gen = [a for a in audit_actions(con) if a['action'] == 'Copilot response generated']
    assert json.loads(gen[-1]['details'])['response_sha256'] == hashlib.sha256(tokens.encode()).hexdigest()   # (c)


def test_stream_cut_answer_gets_marker(ds, monkeypatch):
    c = sign_in(ds[0], 'crc')
    monkeypatch.setenv('AI_PROVIDER', 'ollama')
    monkeypatch.setattr(main.httpx, 'AsyncClient', FakeStream(chunks('Partial', done_reason='length')))
    ev = events(c.post('/api/ai/ask/stream', json=Q))
    tokens = ''.join(e['text'] for e in ev if e['type'] == 'token')
    assert tokens.endswith(main.ANSWER_CUT) and ev[-1]['answer_truncated'] is True
    assert ev[-1]['answer'] == 'UNVERIFIED AI-GENERATED TEXT\n' + tokens


def test_stream_refusal_never_calls_model(ds, monkeypatch):
    c = sign_in(ds[0], 'crc')
    monkeypatch.setenv('AI_PROVIDER', 'ollama')
    FakeStream.sent.clear()
    monkeypatch.setattr(main.httpx, 'AsyncClient', FakeStream(chunks('should not be used')))
    ev = events(c.post('/api/ai/ask/stream', json=dict(Q, question='Should we enroll this patient?')))
    assert [e['type'] for e in ev] == ['stage', 'done'] and ev[-1]['mode'] == 'safety_refusal'       # (d)
    assert FakeStream.sent == []


def test_stream_context_overflow_is_422_event_without_answer_audit(ds, monkeypatch):
    c = sign_in(ds[0], 'crc')
    monkeypatch.setenv('AI_PROVIDER', 'ollama')
    monkeypatch.setattr(main.httpx, 'AsyncClient', FakeStream(status=400, text='{"error":"request (7990 tokens) exceeds the available context size (4096 tokens)"}'))
    ev = events(c.post('/api/ai/ask/stream', json=Q))
    assert ev[-1]['type'] == 'error' and ev[-1]['status'] == 422 and 'context window' in ev[-1]['detail']    # (e)
    with main.store.db() as con:
        assert not [a for a in audit_actions(con) if a['action'] == 'Copilot response generated']


def test_stream_ollama_unreachable_is_503_event(ds, monkeypatch):
    c = sign_in(ds[0], 'crc')
    monkeypatch.setenv('AI_PROVIDER', 'ollama')
    monkeypatch.setattr(main.httpx, 'AsyncClient', FakeStream(fail=main.httpx.ConnectError('refused')))
    ev = events(c.post('/api/ai/ask/stream', json=Q))
    assert ev[-1] == {'type': 'error', 'status': 503, 'detail': main.AI_ERRORS['unavailable'][1]}           # (f)
    monkeypatch.setenv('AI_PROVIDER', 'disabled')
    assert events(c.post('/api/ai/ask/stream', json=Q))[-1]['status'] == 503


def test_stream_timeout_is_503_event(ds, monkeypatch):
    c = sign_in(ds[0], 'crc')
    monkeypatch.setenv('AI_PROVIDER', 'ollama')
    monkeypatch.setattr(main.httpx, 'AsyncClient', FakeStream(fail=main.httpx.ReadTimeout('slow')))
    ev = events(c.post('/api/ai/ask/stream', json=Q))
    assert ev[-1]['status'] == 503 and 'timed out' in ev[-1]['detail']


def test_stream_plain_http_errors_before_streaming(ds):
    env, _ = ds
    assert sign_in(env, 'admin').post('/api/ai/ask/stream', json=Q).status_code == 403                    # (g)
    c = sign_in(env, 'crc')
    assert c.post('/api/ai/ask/stream', json=dict(Q, question='x')).status_code == 422
    assert c.post('/api/ai/ask/stream', json=dict(Q, patient='nope')).status_code == 404


def test_malformed_stream_answer_is_error_event(ds, monkeypatch):
    c = sign_in(ds[0], 'crc')
    monkeypatch.setenv('AI_PROVIDER', 'ollama')
    monkeypatch.setattr(main.httpx, 'AsyncClient', FakeStream(chunks()))          # no text at all
    ev = events(c.post('/api/ai/ask/stream', json=Q))
    assert ev[-1]['type'] == 'error' and ev[-1]['status'] == 503


def test_rules_summary_on_dataset_patient(ds, monkeypatch):                                                  # (h)
    env, _ = ds
    c = sign_in(env, 'crc')
    monkeypatch.setenv('AI_PROVIDER', 'ollama')
    monkeypatch.setattr(main.httpx, 'AsyncClient', FakeStream(chunks('ok')))
    ev = events(c.post('/api/ai/ask/stream', json={'patient': 'TM-00090001', 'trial': 'AML-204', 'question': 'Summarize'}))
    assert ev[-1]['rules'] == {'pass': 7, 'fail': 0, 'unknown': 0, 'total': 7, 'engine': main.VERSION}
    assert ev[1]['detail']['criteria']['pass'] == 7 and "Marcus Webb" in ev[1]['label']
    r = c.post('/api/ai/ask', json={'patient': 'TM-00090001', 'trial': 'AML-204', 'question': 'Should we enroll him?'}).json()
    assert r['mode'] == 'safety_refusal' and r['rules']['pass'] == 7


def test_review_rationale_goes_through_existing_workflow_rules(ds):
    """9.3: the prompt's transitions use the normal endpoints; role and workflow rules are unchanged."""
    env, _ = ds
    c = sign_in(env, 'crc')
    s = c.post('/api/screenings', json={'patient': 'TM-00090001', 'trial': 'AML-204'}).json()
    assert all(x['status'] == 'PASS' for x in s['criteria'])
    why = 'All 7/7 criteria pass on the structured rules (rules-2.1, as of 2026-12-01). Confirmed by the coordinator via the Copilot prompt.'
    s = c.post(f"/api/screenings/{s['id']}/transition", json={'status': 'CRC_REVIEWED', 'rationale': why, 'version': s['version']}).json()
    s = c.post(f"/api/screenings/{s['id']}/transition", json={'status': 'PENDING_MD_REVIEW', 'rationale': why, 'version': s['version']}).json()
    assert s['status'] == 'PENDING_MD_REVIEW'
    assert c.post(f"/api/screenings/{s['id']}/transition", json={'status': 'APPROVED_FOR_CONTACT', 'rationale': why, 'version': s['version']}).status_code == 403


def test_results_name_the_evaluated_patient(ds, monkeypatch):
    """9.3 fix: the UI binds the review prompt to the patient the server evaluated (subject), not to its live selector."""
    env, _ = ds
    c = sign_in(env, 'crc')
    monkeypatch.setenv('AI_PROVIDER', 'ollama')
    monkeypatch.setattr(main.httpx, 'AsyncClient', FakeStream(chunks('ok')))
    want = {'id': 'TM-00090001', 'name': 'Marcus Webb', 'mrn': 'TM-00090001'}
    assert events(c.post('/api/ai/ask/stream', json={'patient': '90001', 'trial': 'AML-204', 'question': 'Summarize'}))[-1]['subject'] == want
    assert c.post('/api/ai/analyze', json={'patient': '90001', 'trial': 'AML-204'}).json()['subject'] == want
    assert c.post('/api/ai/ask', json={'patient': 'TM-00090001', 'trial': 'AML-204', 'question': 'enroll him?'}).json()['subject'] == want


def test_stream_without_final_chunk_is_an_error(ds, monkeypatch):
    c = sign_in(ds[0], 'crc')
    monkeypatch.setenv('AI_PROVIDER', 'ollama')
    monkeypatch.setattr(main.httpx, 'AsyncClient', FakeStream([{'message': {'content': 'Half an ans'}, 'done': False}]))
    ev = events(c.post('/api/ai/ask/stream', json=Q))
    assert ev[-1]['type'] == 'error' and ev[-1]['status'] == 503
    with main.store.db() as con:
        assert not [a for a in audit_actions(con) if a['action'] == 'Copilot response generated']
