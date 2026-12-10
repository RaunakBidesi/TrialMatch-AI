"""Create a private backup; never overwrites a destination. PostgreSQL requires pg_dump."""
import os,sys,sqlite3,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parent.parent/'.env')
from app import store

def main():
    if len(sys.argv)!=2:raise SystemExit('Usage: python scripts/backup.py NEW_DESTINATION')
    dest=Path(sys.argv[1]).resolve()
    fd=os.open(dest,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
    try:
        if store.MODE=='sqlite_demo':
            with sqlite3.connect(store.DATA/'trialmatch.sqlite3') as src,sqlite3.connect(dest) as dst:
                src.backup(dst)
                assert dst.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        else:
            env=dict(os.environ,PGDATABASE=store.DATABASE_URL,PGSSLMODE=os.getenv('SUPABASE_SSLMODE','require'))
            subprocess.run(['pg_dump','--format=custom','--schema=trialmatch_app','--file',str(dest)],env=env,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    except Exception:
        dest.unlink(missing_ok=True);raise SystemExit('Backup failed. Check database access and pg_dump installation; partial output removed.')
    print('Backup created. Keep it private and test restoration in an isolated database.')
if __name__=='__main__':main()
