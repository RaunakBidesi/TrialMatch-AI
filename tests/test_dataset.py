"""The synthetic dataset generator: integrity, chronology, curated ground truth, determinism (1% scale)."""
import hashlib, json, subprocess, sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'data_pipeline'))


def generate(out, scale='0.01', seed=None):
    cmd = [sys.executable, str(ROOT / 'data_pipeline/generate_data.py'), '--scale', scale, '--out', str(out), '--force']
    if seed:
        cmd += ['--seed', str(seed)]
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=280)
    assert r.returncode == 0, r.stderr[-2000:]


@pytest.fixture(scope='module')
def data(tmp_path_factory):
    out = tmp_path_factory.mktemp('dataset')
    generate(out)
    return out


def test_counts_match_manifest_and_targets(data):
    import profile_data
    text, fails = profile_data.profile(data)
    assert not fails, fails
    man = json.loads((data / 'manifest.json').read_text())
    assert man['counts']['clinical_event'] == 10000 and man['counts']['encounter'] == 2500 and man['counts']['clinical_note'] == 1000
    assert man['counts']['patient'] == 500 + 11 and man['as_of'] == '2026-12-01'


def test_curated_patients_have_their_expected_outcomes(data):
    import profile_data
    text, fails = profile_data.profile(data)
    assert text.count('| PASS |') >= 11 and not [f for f in fails if f.startswith('curated')]


def test_output_is_deterministic(data, tmp_path):
    generate(tmp_path)
    for name in ('patient.csv', 'clinical_event.csv', 'screening_evidence.csv', 'clinical_note.csv'):
        assert hashlib.sha256((data / name).read_bytes()).hexdigest() == hashlib.sha256((tmp_path / name).read_bytes()).hexdigest(), name


def test_different_seed_changes_data(data, tmp_path):
    generate(tmp_path, seed=7)
    assert (data / 'patient.csv').read_bytes() != (tmp_path / 'patient.csv').read_bytes()


def test_absent_values_are_empty_not_filler(data):
    import csv
    with (data / 'clinical_event.csv').open(encoding='utf-8', newline='') as f:
        rows = list(csv.DictReader(f))
    dx = [r for r in rows if r['diagnosis_code']]
    assert 0.03 < len(dx) / len(rows) < 0.15                     # diagnosis codes are sparse
    assert all(r['lab_value'] == '' for r in rows if r['event_type'] in ('DIAGNOSIS', 'MEDICATION', 'PROCEDURE'))
