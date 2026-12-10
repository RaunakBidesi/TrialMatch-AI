"""Launch a fresh local synthetic workspace and run real browser checks (tests/browser_workflows.py).

plan1.1 S1: the workspace has no seeded patients; the launcher builds the offline 1 % dataset on first start
(about 1 minute), so readiness waits up to 4 minutes. Works on Windows, macOS and Linux.

    python tests/run_browser.py [OUTPUT.json]
"""
import os, sys, tempfile, subprocess, time, socket, signal
from pathlib import Path
import httpx

ROOT = Path(__file__).resolve().parents[1]
output = Path(sys.argv[1] if len(sys.argv) > 1 else 'browser-tests.json').resolve()


def stop(proc):
    if proc.poll() is not None:
        return
    if os.name == 'nt':        # the launcher starts uvicorn as a child: stop the whole tree
        subprocess.run(['taskkill', '/T', '/F', '/PID', str(proc.pid)], capture_output=True)
    else:
        os.killpg(proc.pid, signal.SIGTERM)
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill(); proc.wait()


with tempfile.TemporaryDirectory(prefix='trialmatch-browser-') as tmp:
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
    # PROJECT_DATABASE_URL='' (set, empty) keeps a real dataset URL in .env from being used: the launcher builds the offline copy.
    env = dict(os.environ, DATABASE_MODE='sqlite_demo', TRIALMATCH_DATA_DIR=tmp, APP_PORT=str(port), TRIALMATCH_SKIP_INSTALL='1',
               AI_PROVIDER='disabled', SUPABASE_DB_URL='', PROJECT_DATABASE_URL='', DATASET_AS_OF='2026-12-01')
    log = output.with_suffix('.server.log')
    with log.open('w') as f:
        kw = {} if os.name == 'nt' else {'start_new_session': True}
        proc = subprocess.Popen([sys.executable, str(ROOT / 'scripts/launch.py')], cwd=ROOT, env=env, stdout=f, stderr=f, **kw)
        try:
            for _ in range(1200):
                if proc.poll() is not None:
                    raise RuntimeError('Launcher exited before readiness; see ' + str(log))
                try:
                    if httpx.get(f'http://127.0.0.1:{port}/api/health', trust_env=False).status_code == 200:
                        break
                except Exception:
                    time.sleep(.2)
            else:
                raise RuntimeError('Application did not become ready')
            result = subprocess.run([sys.executable, str(ROOT / 'tests/browser_workflows.py'), '--url', f'http://127.0.0.1:{port}',
                                     '--accounts', str(Path(tmp) / 'initial-accounts.txt'), '--output', str(output)], cwd=ROOT)
            if result.returncode:
                raise SystemExit(result.returncode)
        finally:
            stop(proc)
