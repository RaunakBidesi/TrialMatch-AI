#!/usr/bin/env python3
"""Build the project page (plan1.1 S11.2 / S11.3).

docs/PROJECT-PAGE.md is hand-written prose plus generated blocks between `<!-- BEGIN:name -->` and `<!-- END:name -->`.
The blocks are rendered from the saved reports, so every number on the page comes from a file:

  schema    data_pipeline/sql/schema.sql + supabase/schema.sql   (tables, columns, types, keys)
  sizes     docs/reports/table-sizes.json                         (rows, table/index size per table)
  loads     docs/reports/load-times.json                          (load time per size)
  scale     docs/reports/benchmarks-scale.json                    (query timings and plans at 10K/100K/1M)
  accuracy  docs/reports/accuracy.json                            (engine vs synthetic ground truth)
  live      --url (the deployed site), else "TBD after deploy"

    python scripts/build_project_page.py                    # refresh the blocks in docs/PROJECT-PAGE.md
    python scripts/build_project_page.py --check            # exit 1 if the blocks are out of date
    python scripts/build_project_page.py --url https://… --html
        # also write publish/project-page.html (git-ignored): self-contained, images embedded, and the sample
        # sign-ins filled in from data/demo-sign-ins.txt, for Canvas (save as PDF from the browser).
"""
import argparse, base64, html, json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MD = ROOT / 'docs' / 'PROJECT-PAGE.md'
REP = ROOT / 'docs' / 'reports'
ROLES = [('crc', 'Coordinator (CRC)', 'GUIDE-COORDINATOR.md'), ('pi', 'Investigator (PI / Sub-I)', 'GUIDE-INVESTIGATOR.md'),
         ('admin', 'Administrator', 'GUIDE-ADMIN.md')]
EMAILS = {'crc': 'demo.crc@trialmatch.demo', 'pi': 'demo.pi@trialmatch.demo', 'admin': 'demo.admin@trialmatch.demo'}
SCALE_QUERIES = ['candidate_population', 'event_type_date', 'directory_name_search', 'diagnosis_cohort',
                 'evidence_batch_100', 'patient_event_history', 'screening_dossier_evidence']


def load(name):
    return json.loads((REP / name).read_text(encoding='utf-8'))


# ----------------------------------------------------------------------------- blocks
def _split_top(body):
    out, depth, cur = [], 0, ''
    for ch in body:
        if ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
        if ch == ',' and depth == 0:
            out.append(cur.strip()); cur = ''
        else:
            cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


def parse_schema(path):
    text = re.sub(r'--[^\n]*', '', Path(path).read_text(encoding='utf-8'))
    tables = []
    for m in re.finditer(r'CREATE TABLE IF NOT EXISTS\s+(\w+)\s*\((.*?)\);', text, re.S | re.I):
        cols, keys = [], []
        for part in _split_top(m.group(2)):
            w = part.split()
            if not w:
                continue
            if re.match(r'(UNIQUE|PRIMARY|CHECK|CONSTRAINT|FOREIGN)\b', part, re.I):
                keys.append(' '.join(w)); continue
            name, typ = w[0], w[1].upper()
            typ = re.sub(r'CHECK.*', '', typ).rstrip(',')
            flags = []
            if 'PRIMARY KEY' in part.upper():
                flags.append('PK')
            ref = re.search(r'REFERENCES\s+(\w+)\((\w+)\)', part, re.I)
            if ref:
                flags.append(f'FK → {ref.group(1)}.{ref.group(2)}')
            if 'UNIQUE' in part.upper() and 'PK' not in flags:
                flags.append('unique')
            if 'NOT NULL' in part.upper() and 'PK' not in flags:
                flags.append('not null')
            cols.append((name, typ, ', '.join(flags)))
        tables.append((m.group(1), cols, keys))
    return tables


def block_schema():
    L = []
    for title, path in (('Dataset `trialmatch_project` (read-only for the app)', ROOT / 'data_pipeline/sql/schema.sql'),
                        ('Workflow store `trialmatch_app` (read/write)', ROOT / 'supabase/schema.sql')):
        L += [f'**{title}**', '', '| Table | Columns (type; keys) |', '|---|---|']
        for name, cols, keys in parse_schema(path):
            cells = '; '.join(f'`{c}` {t}' + (f' ({f})' if f else '') for c, t, f in cols)
            if keys:
                cells += '; ' + '; '.join(keys)
            L.append(f'| `{name}` | {cells} |')
        L.append('')
    return '\n'.join(L).rstrip()


def block_sizes():
    d = load('table-sizes.json')
    L = ['| Schema | Table | Rows | Table (MB) | Indexes (MB) | Total (MB) |', '|---|---|---:|---:|---:|---:|']
    for s in d['schemas']:
        for t in s['tables']:
            L.append(f"| `{s['schema']}` | `{t['table']}` | {t['rows']:,} | {t['table_mb']:.2f} | {t['index_mb']:.2f} | {t['total_mb']:.2f} |")
        L.append(f"| `{s['schema']}` | **total** | **{s['rows']:,}** | **{s['table_mb']:.1f}** | **{s['index_mb']:.1f}** | **{s['total_mb']:.1f}** |")
    L += ['', f"Whole database: **{d['database_mb']} MB** of the Supabase free plan's 500 MB; TrialMatch schemas {d['schemas_total_mb']} MB, "
          f"the remaining {d['other_mb']} MB is system catalogs and Supabase's own schemas. Measured {d['generated']} "
          '(`python scripts/table_sizes.py`; exact `COUNT(*)`, `pg_table_size`, `pg_indexes_size`).']
    return '\n'.join(L)


def block_loads():
    d = load('load-times.json')
    L = ['| Size | Schema | Rows loaded | Load time | Rows per second |', '|---|---|---:|---:|---:|']
    for r in d['runs']:
        L.append(f"| {r['label']} | `{r['schema']}` | {r['rows']:,} | {r['seconds']} s | {r['rows'] / r['seconds']:,.0f} |")
    L += ['', d['note']]
    return '\n'.join(L)


def _ms(side):
    if not side:
        return 'n/a'
    return f"> {side['limit_ms'] / 1000:.0f} s (stopped)" if side.get('timed_out') else f"{side['execution_ms']:.2f}"


def block_scale():
    d = load('benchmarks-scale.json')
    S = d['scales']
    q = {x['name']: x for x in d['queries']}
    L = ['| Query (what the app does) | ' + ' | '.join(f"{s['label']}" for s in S) + f" | Without indexes at {S[-1]['label']} | Plan at {S[-1]['label']} |",
         '|---|' + '---:|' * len(S) + '---:|---|']
    for name in SCALE_QUERIES:
        x = q[name]
        w = [x['by_scale'][s['key']]['with_indexes'] for s in S]
        plan = [n for n in w[-1].get('plan', []) if ' on ' in n or ' using ' in n][:2]
        L.append(f"| `{name}`: {x['purpose']} | " + ' | '.join(_ms(v) for v in w) +
                 f" | {_ms(x['by_scale'][S[-1]['key']]['without_indexes'])} | {'; '.join(plan)} |")
    L += ['', 'Server time in ms (EXPLAIN ANALYZE), with indexes unless stated. Full table for all 12 queries, plans and the '
          'reproduction steps: [BENCHMARKS-SCALE.md](BENCHMARKS-SCALE.md); also on the admin page *Performance at scale*.']
    return '\n'.join(L)


def block_accuracy():
    d = load('accuracy.json')
    p, pl, k = d['population'], d['pair_level'], d['precision_at_k']
    pct = lambda x: f'{100 * x:.1f} %'   # noqa: E731
    return '\n'.join([
        f"- Scope: {p['living_evaluated']:,} living patients × {p['recruiting_trials']} recruiting trials = {p['pairs']:,} pairs, "
        f"{p['truly_eligible_pairs']:,} of them truly eligible.",
        f"- Truly eligible patients the engine does **not** exclude: **{pct(pl['sensitivity_not_excluded'])}** "
        f"(clear match {pct(pl['recall_potential_match'])}, the rest *review required*).",
        f"- Clear matches that are truly eligible (precision): **{pct(pl['precision_potential_match'])}**.",
        f"- Truly eligible patients hidden by the SQL pre-filter: **{pl['truly_eligible_hidden_by_prefilter']:,}**.",
        f"- Top-10 candidates that are truly eligible: **{pct(k['10']['mean'])}** (random order: {pct(k['10']['baseline_mean'])}).",
        f"- Unexplained disagreements: **{sum(d['unexplained'].values())}**; every error traces to the record "
        '(measurement noise near a threshold, unit slips, a changed ECOG, a missing transplant record).',
        '', 'Full report: [ACCURACY.md](ACCURACY.md).'])


def block_live(url):
    return f'**Live site:** {url}' if url else '**Live site:** TBD after deploy (Render; see [DEPLOY.md](DEPLOY.md)).'


def block_signins(passwords=None):
    L = ['| User type | Email | Password | Guide |', '|---|---|---|---|']
    for role, label, guide in ROLES:
        pw = f'`{passwords[role]}`' if passwords else 'on the published project page (Canvas), not in the public repo'
        L.append(f'| {label} | `{EMAILS[role]}` | {pw} | [{guide}](guides/{guide}) |')
    L += ['', 'These are demo accounts created for the class (synthetic data only); the passwords are generated and used nowhere else.']
    return '\n'.join(L)


def blocks(url=None, passwords=None):
    return {'schema': block_schema(), 'sizes': block_sizes(), 'loads': block_loads(), 'scale': block_scale(),
            'accuracy': block_accuracy(), 'live': block_live(url), 'signins': block_signins(passwords)}


def fill(text, b):
    for name, body in b.items():
        pat = re.compile(rf'(<!-- BEGIN:{name} -->\n)(?:.*?\n)?(<!-- END:{name} -->)', re.S)
        if not pat.search(text):
            raise SystemExit(f'PROJECT-PAGE.md has no block {name}')
        text = pat.sub(lambda m: m.group(1) + body + '\n' + m.group(2), text)
    return text


def current_url(text):
    m = re.search(r'<!-- BEGIN:live -->\n\*\*Live site:\*\* (https?://\S+)', text)
    return m.group(1) if m else None


# ----------------------------------------------------------------------------- HTML
def inline(s, base):
    s = html.escape(s, quote=False)
    def img(m):
        path = (base / html.unescape(m.group(2))).resolve()
        if path.is_file():
            data = base64.b64encode(path.read_bytes()).decode()
            return f'<img alt="{m.group(1)}" src="data:image/png;base64,{data}">'
        return f'<em>[missing image {m.group(2)}]</em>'
    s = re.sub(r'!\[([^\]]*)\]\(([^)]+)\)', img, s)
    s = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', lambda m: f'<a href="{m.group(2) if m.group(2).startswith("http") else "#"}">{m.group(1)}</a>'
               if m.group(2).startswith('http') else m.group(1) if Path(m.group(2)).name == m.group(1)
               else f'{m.group(1)} <span class="ref">({m.group(2)})</span>', s)
    s = re.sub(r'\*\*([^*]+)\*\*', r'<strong>\1</strong>', s)
    s = re.sub(r'(?<![\w*])\*([^*\n]+)\*(?![\w*])', r'<em>\1</em>', s)
    s = re.sub(r'`([^`]+)`', r'<code>\1</code>', s)
    return s


def to_html(md, base):
    out, lines, i = [], md.splitlines(), 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith('<!--'):
            i += 1; continue
        if ln.startswith('```'):
            lang, buf = ln[3:].strip(), []
            i += 1
            while i < len(lines) and not lines[i].startswith('```'):
                buf.append(lines[i]); i += 1
            i += 1
            if lang == 'mermaid':
                out.append('<p class="ref">(Diagram source in the repository; the schema table below lists every table, column and key.)</p>')
            else:
                out.append('<pre>' + html.escape('\n'.join(buf)) + '</pre>')
            continue
        m = re.match(r'(#{1,4}) (.*)', ln)
        if m:
            n = len(m.group(1)); out.append(f'<h{n}>{inline(m.group(2), base)}</h{n}>'); i += 1; continue
        if ln.startswith('|'):
            rows = []
            while i < len(lines) and lines[i].startswith('|'):
                rows.append(lines[i]); i += 1
            cells = [[c.strip() for c in r.strip('|').split(' | ')] for r in rows]
            head, body = cells[0], [r for r in cells[2:]]
            out.append('<table><thead><tr>' + ''.join(f'<th>{inline(c, base)}</th>' for c in head) + '</tr></thead><tbody>' +
                       ''.join('<tr>' + ''.join(f'<td>{inline(c, base)}</td>' for c in r) + '</tr>' for r in body) + '</tbody></table>')
            continue
        if re.match(r'(\s*)([-*]|\d+\.) ', ln):
            tag = 'ol' if re.match(r'\s*\d+\.', ln) else 'ul'
            items = []
            while i < len(lines) and re.match(r'(\s*)([-*]|\d+\.) ', lines[i]):
                items.append(re.sub(r'^\s*([-*]|\d+\.) ', '', lines[i])); i += 1
            out.append(f'<{tag}>' + ''.join(f'<li>{inline(x, base)}</li>' for x in items) + f'</{tag}>')
            continue
        if ln.startswith('> '):
            out.append(f'<blockquote>{inline(ln[2:], base)}</blockquote>'); i += 1; continue
        if not ln.strip():
            i += 1; continue
        buf = []
        while i < len(lines) and lines[i].strip() and not re.match(r'(#{1,4} |\||```|> |\s*([-*]|\d+\.) |<!--)', lines[i]):
            buf.append(lines[i]); i += 1
        out.append('<p>' + inline(' '.join(buf), base) + '</p>')
    css = ('body{font:15px/1.55 system-ui,Segoe UI,Arial,sans-serif;max-width:1050px;margin:32px auto;padding:0 20px;color:#1d2b36}'
           'h1{color:#0f3d52}h2{color:#0f3d52;border-bottom:2px solid #d9e6ea;padding-bottom:4px;margin-top:34px}'
           'table{border-collapse:collapse;margin:10px 0;font-size:13px;width:100%}th,td{border:1px solid #d6e0e4;padding:5px 7px;vertical-align:top;text-align:left}'
           'th{background:#eef5f6}code{background:#f1f4f6;padding:1px 4px;border-radius:4px;font-size:12px}pre{background:#f6f8fa;padding:10px;overflow:auto;font-size:12px}'
           'img{max-width:100%;border:1px solid #dde5e8;border-radius:6px;margin:8px 0}blockquote{border-left:4px solid #2a8a7f;margin:10px 0;padding:4px 12px;background:#f3faf8}'
           '.ref{color:#5b6f7c;font-size:12px}')
    return f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>TrialMatch AI: project page</title><style>{css}</style></head><body>' + '\n'.join(out) + '</body></html>'


def read_passwords(path):
    out = {}
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        if ': ' in line and ' | ' in line and line.split(':', 1)[0] in EMAILS:
            role, rest = line.split(': ', 1)
            out[role] = rest.split(' | ', 1)[1].strip()
    if set(out) != set(EMAILS):
        raise SystemExit(f'{path} must have crc, pi and admin lines (python scripts/create_demo_accounts.py)')
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--url', help='the deployed site (written into the page)')
    ap.add_argument('--check', action='store_true', help='exit 1 if PROJECT-PAGE.md blocks are out of date')
    ap.add_argument('--html', action='store_true', help='also write the self-contained HTML with the sign-ins')
    ap.add_argument('--accounts', default=str(ROOT / 'data' / 'demo-sign-ins.txt'))
    ap.add_argument('--out', default=str(ROOT / 'publish' / 'project-page.html'))
    a = ap.parse_args(argv)
    text = MD.read_text(encoding='utf-8')
    url = a.url or current_url(text)
    new = fill(text, blocks(url))
    if a.check:
        if new != text:
            print('PROJECT-PAGE.md is out of date: run python scripts/build_project_page.py')
            return 1
        print('PROJECT-PAGE.md is up to date.')
        return 0
    if new != text:
        MD.write_text(new, encoding='utf-8')
        print(f'Updated {MD.relative_to(ROOT)}')
    if a.html:
        page = fill(new, blocks(url, read_passwords(a.accounts)))
        out = Path(a.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(to_html(page, MD.parent), encoding='utf-8')
        print(f'Wrote {out} (contains the sample passwords; git-ignored, do not commit)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
