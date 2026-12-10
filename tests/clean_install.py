"""Opt-in Linux/macOS clean venv install, actual launcher restart and persistence test.
plan1.1 S1: demo mode builds the offline 1 % dataset on first start, so data_pipeline/ is copied and readiness waits longer."""
import os,sys,tempfile,shutil,subprocess,time,socket,signal,json
from pathlib import Path
import httpx
ROOT=Path(__file__).resolve().parents[1];out=Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory(prefix='trialmatch-clean-') as tmp:
    dest=Path(tmp)/'application';dest.mkdir()
    for name in ['app','scripts','data_pipeline']:shutil.copytree(ROOT/name,dest/name,ignore=shutil.ignore_patterns('__pycache__','output','output-*'))
    for name in ['start.sh','requirements.txt','.env.example']:shutil.copy(ROOT/name,dest/name)
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    env=dict(os.environ,DATABASE_MODE='supabase',SUPABASE_DB_URL='',AI_PROVIDER='disabled',APP_PORT=str(port),TRIALMATCH_DATA_DIR=str(Path(tmp)/'data'),TRIALMATCH_SKIP_INSTALL='0')
    def stop(proc):
        os.killpg(proc.pid,signal.SIGTERM)
        try:proc.wait(timeout=10)
        except subprocess.TimeoutExpired:os.killpg(proc.pid,signal.SIGKILL);proc.wait()
        for _ in range(100):
            with socket.socket() as sock:
                sock.settimeout(.2)
                if sock.connect_ex(('127.0.0.1',port))!=0:break
            time.sleep(.1)
        else:raise RuntimeError('Server listener remained open after shutdown')
    with out.with_suffix('.install.log').open('w') as log,httpx.Client(trust_env=False,timeout=10) as client:
        def start():
            proc=subprocess.Popen(['bash','start.sh','--demo'],cwd=dest,env=env,stdout=log,stderr=log,start_new_session=True)
            for _ in range(2400):
                if proc.poll() is not None:raise RuntimeError('Launcher exited before readiness; see install log')
                try:
                    if client.get(f'http://127.0.0.1:{port}/api/health').status_code==200:
                        time.sleep(.2)
                        if proc.poll() is not None:raise RuntimeError('Launcher exited during readiness check')
                        return proc
                except Exception:time.sleep(.2)
            stop(proc);raise RuntimeError('Clean installation did not become ready')
        proc=start()
        base=f'http://127.0.0.1:{port}'
        try:
            line=next(x for x in (Path(tmp)/'data/initial-accounts.txt').read_text().splitlines() if x.startswith('crc: '));email,pwd=line[5:].split(' | ')
            r=client.post(base+'/api/auth/login',json={'email':email,'password':pwd,'role':'crc'});assert r.status_code==200;client.headers['X-CSRF-Token']=r.json()['csrf']
            r=client.post(base+'/api/screenings',json={'patient':'TM-00090008','trial':'AML-204'});assert r.status_code==200;sid=r.json()['id']
        finally:stop(proc)
        env['TRIALMATCH_SKIP_INSTALL']='1';first_pid=proc.pid;proc=start();assert proc.pid!=first_pid
        try:
            r=client.get(base+'/api/state');assert r.status_code==200 and any(s['id']==sid for s in r.json()['screenings'])
            packages=subprocess.check_output([str(dest/'.venv/bin/python'),'-m','pip','freeze'],text=True).splitlines()
            out.write_text(json.dumps({'clean_venv_install':'PASS','launcher_start':'PASS','launcher_restart':'PASS','shutdown_listener_closed':True,'distinct_launcher_processes':True,'session_and_screening_persist_after_restart':'PASS','mode':'sqlite_demo','platform':sys.platform,'runtime_packages':packages},indent=2))
        finally:stop(proc)
print('Clean installation, provided launcher, restart and persistence: PASS')
