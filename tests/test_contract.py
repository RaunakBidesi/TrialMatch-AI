"""plan1.1 S4: static contract between the browser (app/app.js), the server (app/main.py) and the docs (docs/API.md).

Catches drift such as the UI calling an endpoint that no longer exists, an endpoint missing from the API reference,
a workflow status without a label, or a page that a role can navigate to but is not allowed to open.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / 'app/app.js').read_text(encoding='utf-8')
PY = (ROOT / 'app/main.py').read_text(encoding='utf-8')
DOC = (ROOT / 'docs/API.md').read_text(encoding='utf-8')

ROUTES = {(m.upper(), p) for m, p in re.findall(r"@app\.(get|post|patch|put|delete)\('(/api/[^']*)'", PY)}


def norm(path):
    """'/api/screenings/{id}/transition' and '/api/screenings/${s.id}/transition' -> '/api/screenings/{}/transition'."""
    path = path.split('?')[0]
    path = re.sub(r'\$\{[^}]*\}', '{}', path)
    return re.sub(r'\{[^}/]*\}', '{}', path)


def route_regex(path):
    return re.compile('^' + re.escape(norm(path)).replace(r'\{\}', '[^/]+') + '$')


def js_paths():
    """Every '/api/...' literal the browser builds, as (literal, is_prefix). A literal ending in '/' (or in a template
    placeholder that is concatenated) is a prefix: the rest of the path comes from a variable."""
    out = []
    for q, body in re.findall(r"""(['`])(/api/[^'`]*)\1""", JS):
        p = norm(body)
        prefix = p.endswith('/') or bool(re.search(r"""(['`])""" + re.escape(body) + r"""\1\s*\+""", JS))
        out.append((p, prefix))
    return out


def test_every_browser_call_has_a_server_route():
    paths = js_paths()
    assert len(paths) >= 20, paths                                   # sanity: the scan found the calls
    regs = [route_regex(p) for _, p in ROUTES]
    missing = []
    for p, prefix in paths:
        if prefix:
            ok = any(norm(r).startswith(p) for _, r in ROUTES)
        else:
            ok = any(rx.match(p) for rx in regs)
        if not ok:
            missing.append(p)
    assert not missing, f'browser calls without a server route: {missing}'


def test_every_route_is_documented_in_api_md():
    documented = {(m, norm(p)) for m, p in re.findall(r"^\| (GET|POST|PATCH|PUT|DELETE) \| `(/api/[^`]*)`", DOC, re.M)}
    undocumented = sorted((m, p) for m, p in ROUTES if (m, norm(p)) not in documented)
    assert not undocumented, f'routes missing from docs/API.md: {undocumented}'
    stale = sorted((m, p) for m, p in documented if (m, p) not in {(m2, norm(p2)) for m2, p2 in ROUTES})
    assert not stale, f'docs/API.md documents routes that do not exist: {stale}'


def test_every_workflow_status_has_a_label_and_a_reference_row():
    transition = re.search(r"class Transition\(Strict\):\s*status:Literal\[([^\]]*)\]", PY).group(1)
    statuses = set(re.findall(r"'([A-Z_]+)'", transition)) | {'AUTOMATED_MATCH'}
    assert len(statuses) == 7, statuses                              # the report's 7 lifecycle states
    labels = re.search(r"const statusLabels=\{([^}]*)\}", JS).group(1)
    reference = re.search(r"function renderReference\(\)\{let states=\[(.*?)\]\];", JS, re.S).group(1)
    for s in statuses:
        assert re.search(r'\b' + s + r':', labels), f'{s} has no statusLabels entry'
        assert f"['{s}'," in reference, f'{s} has no row in the reference table'
    assert 'Legacy state' not in reference and 'transition blocked' not in reference


def test_every_navigable_page_is_allowed_for_its_role():
    nav = re.search(r"const navConfig=\{(.*?)\n\};", JS, re.S).group(1)
    allowed = re.search(r"const allowed=\{(.*?)\n\};", JS, re.S).group(1)
    for role in ('crc', 'pi', 'admin'):
        pages = set(re.findall(r"\['(" + role + r"-[a-z-]+)'", re.search(role + r":\[\[(.*?)\]\]\]\]", nav, re.S).group(1)))
        pages |= set(re.findall(r"navConfig\." + role + r"\[\d\]\[1\]\.splice\(\d+,0,\['(" + role + r"-[a-z-]+)'", JS))
        ok = set(re.findall(r"'(" + role + r"-[a-z-]+)'", re.search(role + r":\[([^\]]*)\]", allowed).group(1)))
        ok |= set(re.findall(r"allowed\." + role + r"\.push\('(" + role + r"-[a-z-]+)'\)", JS))
        assert pages, role
        assert pages <= ok, f'{role} can navigate to pages it may not open: {sorted(pages - ok)}'
        html = (ROOT / 'app/index.html').read_text(encoding='utf-8')
        for page in ok:
            assert f'id="{page}"' in html, f'allowed page {page} has no <section> in index.html'


def test_system_status_text_matches_what_is_built():
    pipeline = re.search(r"'pipeline':'([^']*)'", PY).group(1)
    assert 'seeded' not in pipeline.lower()
    for not_built in ('semantic retrieval', 'ClinicalTrials.gov ingestion', 'EHR integration'):
        assert not_built in pipeline and 'not implemented' in pipeline


def test_role_permissions_page_matches_the_workflow_rules():
    """plan1.1 S3 (verifier finding): the admin 'Role permissions' page must describe the rules the server enforces."""
    crc = re.search(r"\{role:'Coordinator \(CRC\)'.*?\]\]\}", JS, re.S).group(0)
    pi = re.search(r"\{role:'Investigator \(PI / Sub-I\)'.*?\]\]\}", JS, re.S).group(0)
    assert "['Mark READY_FOR_OUTREACH (every criterion PASS)','Allowed']" in crc
    assert "Authorize outreach','Denied'" not in crc and "['Medical clearance','Denied']" in crc
    assert "['Ready-for-outreach cases','Read']" in pi and "['APPROVED_FOR_CONTACT','Allowed']" in pi
    # the server side of the same rules
    assert "'CRC_REVIEWED':{'NOT_ELIGIBLE','READY_FOR_OUTREACH','PENDING_MD_REVIEW'}" in PY
    assert "'READY_FOR_OUTREACH':{'PENDING_MD_REVIEW'}" in PY
