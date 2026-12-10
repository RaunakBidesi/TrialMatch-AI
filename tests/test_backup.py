import os,subprocess,sys,sqlite3
from contextlib import closing
from pathlib import Path
from app import store

def test_sqlite_backup_restore_verification(env,tmp_path):
    target=tmp_path/'backup.sqlite3'
    p=subprocess.run([sys.executable,str(Path(__file__).resolve().parents[1]/'scripts/backup.py'),str(target)],env=dict(os.environ,DATABASE_MODE='sqlite_demo',TRIALMATCH_DATA_DIR=str(store.DATA)),capture_output=True,text=True)
    assert p.returncode==0,p.stderr
    with closing(sqlite3.connect(target)) as con:  # close explicitly: Windows cannot rename an open file
        assert con.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        assert con.execute('SELECT count(*) FROM users').fetchone()[0]==3
    # Snapshot is restorable as an isolated local store, including audit chain.
    target.rename(tmp_path/'trialmatch.sqlite3');old=store.DATA
    try:
        store.DATA=tmp_path
        with store.db() as con:assert store.audit_integrity(con)[0]
    finally:store.DATA=old
