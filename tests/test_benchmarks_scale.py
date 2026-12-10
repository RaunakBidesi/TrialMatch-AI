"""plan1.1 S7.3: docs/BENCHMARKS-SCALE.md is exactly what scripts/report_scale.py renders from the saved JSON, and the
JSON has every query at every size."""
import importlib.util, json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('report_scale', ROOT / 'scripts/report_scale.py')
rs = importlib.util.module_from_spec(spec); spec.loader.exec_module(rs)
DATA = json.loads((ROOT / 'docs/reports/benchmarks-scale.json').read_text(encoding='utf-8'))


def test_markdown_is_generated_from_the_json():
    assert (ROOT / 'docs/BENCHMARKS-SCALE.md').read_text(encoding='utf-8') == rs.render(DATA)


def test_three_sizes_and_every_query_measured_at_each():
    assert [s['key'] for s in DATA['scales']] == ['1pct', '10pct', 'full']
    assert [s['rows']['clinical_event'] for s in DATA['scales']] == [10_000, 100_000, 1_000_000]
    assert len(DATA['queries']) >= 10
    for q in DATA['queries']:
        for s in DATA['scales']:
            b = q['by_scale'][s['key']]
            assert b['with_indexes']['execution_ms'] >= 0 and b['without_indexes'] is not None


def test_every_number_in_the_markdown_tables_comes_from_the_json():
    md = (ROOT / 'docs/BENCHMARKS-SCALE.md').read_text(encoding='utf-8')
    allowed = set()
    for q in DATA['queries']:
        for b in q['by_scale'].values():
            for side in b.values():
                if side and not side.get('timed_out'):
                    allowed.add(f"{side['execution_ms']:.2f}")
    timing_table = md.split('## Server time per query')[1].split('## Query plan')[0]
    cells = re.findall(r'\| (\d+\.\d\d) ', timing_table)
    assert cells and set(cells) <= allowed
