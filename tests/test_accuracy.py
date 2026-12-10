"""plan1.1 S8a: the accuracy evaluation (data_pipeline/evaluate_accuracy.py)."""
import filecmp, json, subprocess, sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'data_pipeline'))
import evaluate_accuracy as ea  # noqa: E402

GEN = [sys.executable, str(ROOT / 'data_pipeline/generate_data.py'), '--scale', '0.01', '--force']


def test_truth_output_does_not_change_the_generated_dataset(tmp_path):
    subprocess.run(GEN + ['--out', str(tmp_path / 'plain')], check=True, stdout=subprocess.DEVNULL)
    subprocess.run(GEN + ['--out', str(tmp_path / 'truth'), '--truth', str(tmp_path / 't.jsonl')], check=True, stdout=subprocess.DEVNULL)
    files = sorted(p.name for p in (tmp_path / 'plain').iterdir())
    assert len(files) == 14
    assert all(filecmp.cmp(tmp_path / 'plain' / f, tmp_path / 'truth' / f, shallow=False) for f in files)
    rows = [json.loads(x) for x in (tmp_path / 't.jsonl').read_text(encoding='utf-8').splitlines()]
    assert len(rows) == 511 and {'ecog_now', 'labs', 'positive', 'quality'} <= set(rows[0])
    marcus = next(r for r in rows if r['pid'] == 90001)                      # curated 7-PASS patient
    assert marcus['group'] == 'AML' and 'FLT3' in marcus['positive'] and not marcus['allo'] and not marcus['cns']


@pytest.fixture(scope='module')
def small(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    mp.setenv('PROJECT_DATABASE_URL', '')            # run() points it at the scratch SQLite; restored afterwards
    mp.setenv('DATASET_AS_OF', '2026-12-01')
    try:
        yield ea.run(tmp_path_factory.mktemp('acc'), scale=0.01, progress=False)
    finally:
        mp.undo()


def test_small_run_has_no_unexplained_disagreement(small):
    d = small
    assert d['unexplained'] == {}
    p, pl = d['population'], d['pair_level']
    assert p['living_evaluated'] > 400 and p['recruiting_trials'] >= 3 and p['pairs'] == p['living_evaluated'] * p['recruiting_trials']
    c = pl['confusion']
    assert sum(sum(v.values()) for v in c.values()) == p['pairs']
    assert c['eligible']['POTENTIAL_MATCH'] >= 2                               # Marcus Webb and Tessa Alvarez at least
    assert len(d['false_positive_examples']) == min(25, pl['false_positives'])
    assert pl['truly_eligible_hidden_by_prefilter'] == 0
    assert d['precision_at_k']['10']['mean'] > d['precision_at_k']['10']['baseline_mean']   # the ordering helps
    assert d['per_field']['age']['agreement_when_decided'] == 1.0 and d['per_field']['age']['unknown_rate'] == 0


def test_causes_are_specific():
    T = {'labs': {'CREATININE': 1.6, 'BILIRUBIN': 1, 'AST': 30, 'ALT': 30, 'PLATELETS': 100, 'WBC': 5, 'HEMOGLOBIN': 10},
         'ecog_now': 3, 'allo': True, 'cns': False, 'positive': [],
         'quality': {'implausible': [], 'omit': [], 'stale_days': None, 'no_ecog': False, 'indeterminate': [],
                     'conflict': False, 'cns_code_missing': False}}
    as_of, day = date(2026, 12, 1), '2026-11-20'
    crit = {'operator': 'lte', 'value': 1.5, 'max_age_days': 30}
    ev = {'creatinine': {'value': 1.4, 'observed_at': day}, 'ecog': {'value': 1, 'observed_at': day},
          'prior_allogeneic_transplant': {'value': False, 'observed_at': day}, 'age': {'value': 70, 'observed_at': day}}
    assert ea.cause('creatinine', crit, T, ev, as_of, 'PASS') == 'measurement variability near the threshold'
    T['quality']['implausible'] = ['CREATININE']                       # a slip somewhere in the history ...
    assert ea.cause('creatinine', crit, T, ev, as_of, 'PASS') == 'measurement variability near the threshold'   # ... but not this value
    ev['creatinine']['value'] = 16.0                                    # the value used is ~10x the true 1.6
    T['labs']['CREATININE'] = 1.4
    assert ea.cause('creatinine', crit, T, ev, as_of, 'FAIL') == 'recorded value has a unit slip (x10 error)'
    assert ea.cause('ecog', crit, T, ev, as_of, 'PASS') == 'ECOG changed since the last assessment'
    assert ea.cause('prior_allogeneic_transplant', crit, T, ev, as_of, 'PASS') == 'transplant missing from the recorded procedure history'
    assert ea.cause('age', crit, T, ev, as_of, 'PASS') == 'UNEXPLAINED'                      # an engine error would show up


def test_report_is_generated_from_the_saved_full_run():
    d = json.loads((ROOT / 'docs/reports/accuracy.json').read_text(encoding='utf-8'))
    assert d['scale'] == 1.0 and d['reproduces_reference'] is True and d['unexplained'] == {}
    assert d['population']['patients'] == 50011
    assert (ROOT / 'docs/ACCURACY.md').read_text(encoding='utf-8') == ea.render(d)
