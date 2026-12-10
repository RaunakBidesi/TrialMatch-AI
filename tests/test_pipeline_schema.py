"""plan1.1 S7.1: the pipeline scripts accept only trialmatch_project or trialmatch_scale_* schemas, checked before
.env is read or any database connection is made."""
import subprocess, sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from data_pipeline.schemas import check_schema, schema_sql, DEFAULT  # noqa: E402


@pytest.mark.parametrize('ok', ['trialmatch_project', 'trialmatch_scale_1pct', 'trialmatch_scale_10pct'])
def test_allowed_schemas(ok):
    assert check_schema(ok) == ok


@pytest.mark.parametrize('bad', ['public', 'trialmatch_app', 'trialmatch_scale_', 'trialmatch_scale_X', 'trialmatch_scale_1;drop', '', None])
def test_refused_schemas(bad):
    with pytest.raises(SystemExit):
        check_schema(bad)


def test_ddl_is_retargeted_only_for_scale_copies():
    ddl = (ROOT / 'data_pipeline/sql/schema.sql').read_text()
    assert schema_sql(ddl, DEFAULT) == ddl
    moved = schema_sql(ddl, 'trialmatch_scale_1pct')
    assert 'CREATE SCHEMA IF NOT EXISTS trialmatch_scale_1pct;' in moved and 'trialmatch_project' not in moved


@pytest.mark.parametrize('script', ['load_postgres.py', 'validate_data.py', 'benchmark.py'])
def test_scripts_refuse_a_bad_schema_before_connecting(script, tmp_path):
    env = {k: v for k, v in __import__('os').environ.items() if 'DATABASE_URL' not in k}
    r = subprocess.run([sys.executable, str(ROOT / 'data_pipeline' / script), '--schema', 'trialmatch_app'],
                       cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode != 0 and "--schema must be 'trialmatch_project'" in r.stderr + r.stdout


def test_validator_checks_follow_the_schema():
    import importlib
    vd = importlib.import_module('data_pipeline.validate_data')
    vd = importlib.reload(vd)
    assert all('trialmatch_project.' in q for q in vd.CONSISTENCY.values())
    vd.use_schema('trialmatch_scale_10pct')
    assert vd.S == 'trialmatch_scale_10pct'
    assert all('trialmatch_project' not in q and 'trialmatch_scale_10pct.' in q for q in vd.CONSISTENCY.values())
    importlib.reload(vd)
