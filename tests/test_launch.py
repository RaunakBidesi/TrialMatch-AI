import os,sys,socket,subprocess,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def run(tmp_path,**settings):
    return subprocess.run([sys.executable,str(ROOT/'scripts/launch.py')],cwd=ROOT,env=dict(os.environ,TRIALMATCH_DATA_DIR=str(tmp_path),**settings),capture_output=True,text=True,timeout=15)
def test_missing_supabase_fails_closed(tmp_path):
    r=run(tmp_path,DATABASE_MODE='supabase',SUPABASE_DB_URL='',APP_PORT='29876')
    assert r.returncode==1 and 'Database startup failed' in r.stdout
    assert not (tmp_path/'trialmatch.sqlite3').exists()
def test_port_conflict_actionable(tmp_path):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));sock.listen(1);port=sock.getsockname()[1]
        r=run(tmp_path,DATABASE_MODE='sqlite_demo',APP_PORT=str(port))
    assert r.returncode==1 and 'is in use' in r.stdout

def test_demo_mode_builds_the_offline_dataset_once(tmp_path, dataset):
    """plan1.1 S1.4: demo mode has no seeded patients, so the launcher builds the 1 % dataset (511 patients) once."""
    import sqlite3
    sys.path.insert(0, str(ROOT))
    from data_pipeline import demo_dataset as mod
    assert 'ensure_demo_dataset' in (ROOT / 'scripts/launch.py').read_text(encoding='utf-8')   # the launcher uses it
    url = mod.ensure_demo_dataset(tmp_path, csv_dir=dataset['dir'])
    db = tmp_path / 'dataset.sqlite3'
    assert url == 'sqlite:///' + db.resolve().as_posix() and db.exists()
    with sqlite3.connect(db) as con:
        assert con.execute('SELECT COUNT(*) FROM patient').fetchone()[0] == 511
    before = db.stat().st_mtime_ns
    assert mod.ensure_demo_dataset(tmp_path, csv_dir=dataset['dir']) == url and db.stat().st_mtime_ns == before
