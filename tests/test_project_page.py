"""plan1.1 S11: the project page has every rubric section, its generated blocks are current, prose numbers match
their JSON sources, and the published HTML opens in Chromium with the three sample sign-ins."""
import importlib.util, json, re
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('build_project_page', ROOT / 'scripts/build_project_page.py')
bp = importlib.util.module_from_spec(spec); spec.loader.exec_module(bp)
PAGE = (ROOT / 'docs/PROJECT-PAGE.md').read_text(encoding='utf-8')
REP = ROOT / 'docs/reports'
RUBRIC = ['## Sample sign-ins', '## Value proposition', '## Users and what each does', '## Final schema',
          '## The database, loaded at scale', '## Working with the data', '## Behavior at scale', '## Engineering difficulties',
          '## Design decisions and alternatives', '## Sustainability', '## Given more time', '## Changes since the midterm report',
          '## Codebase and setup']


def test_every_rubric_section_exists():
    for h in RUBRIC:
        assert f'\n{h}\n' in PAGE, h
    assert '**Live site:**' in PAGE and 'did not work' in PAGE.lower()            # the rubric asks for one thing that did not work
    assert len(re.findall(r'!\[[^\]]*\]\(images/', PAGE)) >= 2
    for g in ('GUIDE-COORDINATOR.md', 'GUIDE-INVESTIGATOR.md', 'GUIDE-ADMIN.md'):
        assert f'guides/{g}' in PAGE


def test_generated_blocks_are_current():
    assert bp.fill(PAGE, bp.blocks(bp.current_url(PAGE))) == PAGE


def test_prose_numbers_match_their_sources():
    sizes = json.loads((REP / 'table-sizes.json').read_text())
    by = {s['schema']: s for s in sizes['schemas']}
    ev = {t['table']: t['rows'] for t in by['trialmatch_project']['tables']}
    assert ev['clinical_event'] == 1_000_000 and '**1,000,000 rows**' in PAGE
    mb = [round(by[s]['total_mb']) for s in ('trialmatch_scale_1pct', 'trialmatch_scale_10pct', 'trialmatch_project')]
    assert f'{mb[0]} MB → {mb[1]} MB → {mb[2]} MB' in PAGE
    assert f"{round(sizes['database_mb'])} MB for the whole database" in PAGE
    share = round(100 * by['trialmatch_project']['index_mb'] / by['trialmatch_project']['total_mb'])
    assert f'about {share} %' in PAGE
    scale = {q['name']: q for q in json.loads((REP / 'benchmarks-scale.json').read_text())['queries']}
    cp = scale['candidate_population']['by_scale']
    assert f"from {cp['1pct']['with_indexes']['execution_ms']:.1f} to {cp['full']['with_indexes']['execution_ms']:.0f} ms" in PAGE
    assert cp['full']['without_indexes']['timed_out'] and 'does not finish within 60 s at 1M events' in PAGE
    loads = json.loads((REP / 'load-times.json').read_text())['runs']
    assert loads[-1]['rows'] == sum(t['rows'] for t in by['trialmatch_project']['tables'])     # load rows == table rows
    assert [r['rows'] for r in loads[:2]] == [by['trialmatch_scale_1pct']['rows'], by['trialmatch_scale_10pct']['rows']]


def test_published_html_opens_with_the_sign_ins(tmp_path):
    sync_playwright = pytest.importorskip('playwright.sync_api').sync_playwright
    acc = tmp_path / 'acc.txt'
    acc.write_text('# test\ncrc: demo.crc@trialmatch.demo | Pw1crcAAAAAAAAAAAAAA\npi: demo.pi@trialmatch.demo | Pw2piBBBBBBBBBBBBBBB\n'
                   'admin: demo.admin@trialmatch.demo | Pw3adCCCCCCCCCCCCCCC\n', encoding='utf-8')
    out = tmp_path / 'page.html'
    before = (ROOT / 'docs/PROJECT-PAGE.md').read_text(encoding='utf-8')
    assert bp.main(['--html', '--accounts', str(acc), '--out', str(out)]) == 0
    assert (ROOT / 'docs/PROJECT-PAGE.md').read_text(encoding='utf-8') == before          # the md never gets passwords
    text = out.read_text(encoding='utf-8')
    assert 'BEGIN:' not in text and 'data:image/png;base64,' in text
    errors = []
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True)
        page = b.new_page()
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(out.as_uri())
        body = page.inner_text('body')
        b.close()
    assert not errors
    for email, pwd in [('demo.crc@trialmatch.demo', 'Pw1crcAAAAAAAAAAAAAA'), ('demo.pi@trialmatch.demo', 'Pw2piBBBBBBBBBBBBBBB'),
                       ('demo.admin@trialmatch.demo', 'Pw3adCCCCCCCCCCCCCCC')]:
        assert email in body and pwd in body
    assert 'Value proposition' in body and 'Behavior at scale' in body
