"""Local synthetic-data persistence. SQLite is not a validated clinical record system."""
import os, json, sqlite3, hashlib, secrets
from datetime import datetime, timezone
from pathlib import Path
from contextlib import contextmanager

try:
    import psycopg
except ImportError:
    psycopg=None

ROOT=Path(__file__).resolve().parent.parent
DATA=Path(os.getenv('TRIALMATCH_DATA_DIR', str(ROOT/'data')))
DATABASE_URL=os.getenv('SUPABASE_DB_URL','').strip()
MODE=os.getenv('DATABASE_MODE','supabase').strip()
IntegrityError=(sqlite3.IntegrityError,)+( (psycopg.IntegrityError,) if psycopg else () )

def stamp(): return datetime.now(timezone.utc).isoformat()
def password_hash(password, salt=None):
    salt=salt or secrets.token_hex(16)
    return salt+':'+hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex()
def check_password(password, hashed):
    return secrets.compare_digest(password_hash(password,hashed.split(':')[0]),hashed)
class Row(dict):
    def __getitem__(self,key):return list(self.values())[key] if isinstance(key,int) else super().__getitem__(key)
class Cursor:
    def __init__(self,cur):self.cur=cur
    def convert(self,row):return Row(zip([d.name for d in self.cur.description],row)) if row is not None else None
    def fetchone(self):return self.convert(self.cur.fetchone())
    def __iter__(self):return (self.convert(r) for r in self.cur)
class Postgres:
    def __init__(self,con):self.con=con
    def execute(self,sql,args=()):
        sql=sql.replace('?', '%s').replace('ORDER BY rowid DESC','ORDER BY id DESC').replace('ORDER BY rowid','ORDER BY id')
        sql=sql.replace("json_extract(payload,'$.type')", "(payload::jsonb ->> 'type')")
        return Cursor(self.con.execute(sql,args))
    def executescript(self,sql):self.con.execute(sql,prepare=False)
# plan1.1 S5.2: reuse Supabase connections. Opening a TLS connection costs about 250 ms per database access, and one page
# load makes several. Idle connections are kept (at most SUPABASE_POOL_SIZE, default 4) and handed out one per transaction;
# a connection is only returned to the pool when it is healthy and idle (committed or rolled back), and the pool is
# emptied when the URL changes. A pooled connection that the server closed meanwhile is detected on checkout and replaced.
import threading
_pool=[];_pool_lock=threading.Lock();_pool_key=None;POOL_STATS={'opened':0,'reused':0,'discarded':0}
def _pool_size():
    try:return max(0,int(os.getenv('SUPABASE_POOL_SIZE','4')))
    except ValueError:return 4
def _connect(sslmode):
    POOL_STATS['opened']+=1
    return psycopg.connect(DATABASE_URL,connect_timeout=8,sslmode=sslmode)
def _discard(con):
    POOL_STATS['discarded']+=1
    try:con.close()
    except Exception:pass
def _checkout(sslmode):
    global _pool_key
    with _pool_lock:
        if _pool_key!=(DATABASE_URL,sslmode):
            while _pool:_discard(_pool.pop())
            _pool_key=(DATABASE_URL,sslmode)
        con=_pool.pop() if _pool else None
    if con is not None:
        try:
            con.execute('SET search_path TO trialmatch_app');POOL_STATS['reused']+=1;return con
        except Exception:
            _discard(con)
            try:con.rollback()
            except Exception:pass
    con=_connect(sslmode)
    con.execute('SET search_path TO trialmatch_app')
    return con
def _checkin(con,sslmode):
    healthy=not con.closed and not getattr(con,'broken',False) and con.info.transaction_status==psycopg.pq.TransactionStatus.IDLE
    with _pool_lock:
        if healthy and _pool_key==(DATABASE_URL,sslmode) and len(_pool)<_pool_size():_pool.append(con);return
    _discard(con)
def close_pool():
    with _pool_lock:
        while _pool:_discard(_pool.pop())
@contextmanager
def db(write=False):
    if MODE=='supabase':
        if not DATABASE_URL:raise RuntimeError('Supabase is required: set SUPABASE_DB_URL, or explicitly choose DATABASE_MODE=sqlite_demo for synthetic local tests.')
        if not psycopg:raise RuntimeError('Install pinned requirements including psycopg.')
        sslmode=os.getenv('SUPABASE_SSLMODE','require')
        if sslmode not in ('require','verify-ca','verify-full'):raise RuntimeError('Supabase requires TLS; use require, verify-ca or verify-full')
        con=_checkout(sslmode)
        wrapper=Postgres(con)
        try:
            if write:con.execute('SELECT pg_advisory_xact_lock(7241810001)')
            yield wrapper
            con.commit()
        except Exception:
            try:con.rollback()
            except Exception:pass
            raise
        finally:_checkin(con,sslmode)
    elif MODE=='sqlite_demo':
        con=sqlite3.connect(DATA/'trialmatch.sqlite3',timeout=15)
        con.row_factory=sqlite3.Row
        con.execute('PRAGMA foreign_keys=ON')
        try:
            if write:con.execute('BEGIN IMMEDIATE')
            yield con
            con.commit()
        except Exception:con.rollback();raise
        finally:con.close()
    else:raise RuntimeError('DATABASE_MODE must be supabase or sqlite_demo')

def audit(con,actor,action,record,details,kind='screening'):
    event={'time':stamp(),'actor':actor,'action':action,'record':record,'details':details,'type':kind}
    payload=json.dumps(event,sort_keys=True,separators=(',',':'))
    prev=con.execute('SELECT hash FROM audit ORDER BY id DESC LIMIT 1').fetchone()
    prev=prev[0] if prev else ''
    digest=hashlib.sha256((prev+payload).encode()).hexdigest()
    con.execute('INSERT INTO audit(payload,prev,hash) VALUES(?,?,?)',(payload,prev,digest))

def initialize():
    DATA.mkdir(parents=True,exist_ok=True);os.chmod(DATA,0o700)
    with db(True) as con:
        if MODE=='sqlite_demo':con.executescript('''
        CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,email TEXT UNIQUE NOT NULL,name TEXT NOT NULL,role TEXT NOT NULL CHECK(role IN ('crc','pi','admin')),active INTEGER NOT NULL,hash TEXT NOT NULL,last TEXT);
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id),expires REAL NOT NULL,csrf TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS patients(id TEXT PRIMARY KEY,payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS trials(id TEXT PRIMARY KEY,payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS screenings(id TEXT PRIMARY KEY,patient TEXT NOT NULL REFERENCES patients(id),trial TEXT NOT NULL REFERENCES trials(id),payload TEXT NOT NULL,UNIQUE(patient,trial));
        CREATE TABLE IF NOT EXISTS decisions(id INTEGER PRIMARY KEY,screening TEXT NOT NULL REFERENCES screenings(id),payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,payload TEXT NOT NULL,prev TEXT NOT NULL,hash TEXT NOT NULL);
        CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit BEGIN SELECT RAISE(ABORT,'append only'); END;
        CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit BEGIN SELECT RAISE(ABORT,'append only'); END;
        CREATE TABLE IF NOT EXISTS attempts(key TEXT PRIMARY KEY,count INTEGER NOT NULL,until REAL NOT NULL);
        ''')
        if MODE=='supabase':
            # Apply reviewed supabase/schema.sql separately; startup never silently changes remote DDL.
            con.execute('SELECT 1 FROM users LIMIT 1')
        if not con.execute('SELECT 1 FROM users LIMIT 1').fetchone():
            accounts=[]
            for role,name,email in [('crc','Sarah Chen','sarah.chen@trialmatch.local'),('pi','Dr. Michael Rivera','mrivera@trialmatch.local'),('admin','Alex Morgan','alex.morgan@trialmatch.local')]:
                pwd=secrets.token_urlsafe(18)
                con.execute('INSERT INTO users VALUES(?,?,?,?,?,?,?)',(role,email,name,role,1,password_hash(pwd),'Never'))
                accounts.append(f'{role}: {email} | {pwd}')
            path=DATA/'initial-accounts.txt'
            fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,'w') as f:f.write('SYNTHETIC LOCAL DEMO ACCOUNTS — keep private\n'+'\n'.join(accounts)+'\n')
            # Patients and trials come only from the dataset (trialmatch_project); the workflow stores snapshots on demand.
            audit(con,'system','Initialized synthetic workspace','workspace','No seeded patients or trials; dataset trialmatch_project is the source','system')
    if MODE=='sqlite_demo':os.chmod(DATA/'trialmatch.sqlite3',0o600)

def get(con,table,id):
    assert table in ('patients','trials','screenings')
    row=con.execute(f'SELECT payload FROM {table} WHERE id=?',(id,)).fetchone()
    return json.loads(row[0]) if row else None

def audit_integrity(con):
    prev='';count=0
    for row in con.execute('SELECT payload,prev,hash FROM audit ORDER BY id'):
        if row['prev']!=prev or hashlib.sha256((prev+row['payload']).encode()).hexdigest()!=row['hash']:return False,count
        prev=row['hash'];count+=1
    return True,count
