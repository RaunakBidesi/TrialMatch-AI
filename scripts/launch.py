"""Foreground loopback launcher. Starts installed Ollama when configured; no hidden installers."""
import os,sys,socket,subprocess,shutil,time,signal
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from dotenv import load_dotenv
import httpx
load_dotenv(Path(__file__).resolve().parent.parent/'.env')
if '--demo' in sys.argv:
    os.environ['DATABASE_MODE']='sqlite_demo'
    os.environ.setdefault('TRIALMATCH_DATA_DIR',str(Path(__file__).resolve().parent.parent/'data/demo'))
from app import store

def tags(host):
    try:
        with httpx.Client(trust_env=False,timeout=2) as client:
            r=client.get(host+'/api/tags');r.raise_for_status();return r.json()
    except Exception:return None

from data_pipeline.demo_dataset import ensure_demo_dataset   # plan1.1 S1.4: no seeded data; demo mode builds an offline 1 % dataset

def main():
    port=int(os.getenv('APP_PORT','8000'))
    try:
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            sock.bind(('127.0.0.1',port))
    except OSError:
        print(f'Port {port} is in use. Stop the other server or set APP_PORT in .env.');return 1
    # --demo is always offline; any other SQLite run without a dataset URL gets the same offline copy.
    if '--demo' in sys.argv or (store.MODE=='sqlite_demo' and not os.getenv('PROJECT_DATABASE_URL')):
        try:os.environ['PROJECT_DATABASE_URL']=ensure_demo_dataset(store.DATA)
        except (OSError,subprocess.CalledProcessError):print('Building the offline demo dataset failed. Check disk space and run python data_pipeline/build_sqlite.py manually (see docs/OPERATIONS.md).');return 1
    try:store.initialize()
    except Exception as e:
        print('Database startup failed. Apply supabase/schema.sql and check SUPABASE_DB_URL/network, or explicitly set DATABASE_MODE=sqlite_demo for synthetic tests. Error type: '+type(e).__name__);return 1
    owned_ollama=None;ollama_log=None;web=None
    try:
        if os.getenv('AI_PROVIDER','disabled')=='ollama':
            from app.main import ollama_host
            host=ollama_host();model=os.getenv('OLLAMA_MODEL','llama3.1:8b');available=tags(host)
            binary=shutil.which('ollama')
            if available is None and binary:
                print('Starting installed local Ollama...',flush=True)
                ollama_log=(store.DATA/'ollama.log').open('a')
                env=dict(os.environ,OLLAMA_HOST=host,OLLAMA_NO_CLOUD='1')
                owned_ollama=subprocess.Popen([binary,'serve'],env=env,stdout=ollama_log,stderr=ollama_log)
                for _ in range(40):
                    available=tags(host)
                    if available is not None:break
                    time.sleep(.25)
            if available is None:
                print('Ollama is unavailable. Install it from https://ollama.com/download. Ask AI will report unavailable; deterministic analysis remains accessible.',flush=True)
                if '--setup-ai' in sys.argv:return 1
            elif model not in [m.get('name') for m in available.get('models',[])]:
                if '--setup-ai' in sys.argv and binary:
                    print(f'Downloading configured model {model}. This can take several minutes and several GB.',flush=True)
                    subprocess.run([binary,'pull',model],env=dict(os.environ,OLLAMA_HOST=host),check=True)
                else:print(f'Model {model} is not installed. Run bash start.sh --setup-ai or ollama pull {model}.',flush=True)
            else:print(f'Ollama ready with {model}.',flush=True)
        print(f'TrialMatch AI: http://127.0.0.1:{port}',flush=True)
        print('Synthetic evaluation only. Private initial accounts: '+str(store.DATA/'initial-accounts.txt'),flush=True)
        print('Stop with Ctrl+C. An Ollama service started by this launcher is stopped with the application.',flush=True)
        web=subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1','--port',str(port),'--no-proxy-headers','--no-access-log'])
        return web.wait()
    except KeyboardInterrupt:return 0
    except (OSError,ValueError,subprocess.CalledProcessError):
        print('Service setup failed. Check local Ollama configuration and the private data/ollama.log file.');return 1
    finally:
        for proc in (web,owned_ollama):
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=10)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
        if ollama_log:ollama_log.close()
if __name__=='__main__':sys.exit(main())
