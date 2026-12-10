"""Build the offline 1 % dataset used by demo mode and by the opt-in browser checks (plan1.1 S1.4).

There are no seeded patients or trials any more: without PROJECT_DATABASE_URL the clinical pages are empty. Demo mode
(and any sqlite_demo run without a dataset URL) therefore builds this SQLite copy once and points the app at it.
Deliberately free of .env loading so test scripts can import it without touching real credentials.
"""
import shutil, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def ensure_demo_dataset(data_dir, csv_dir=None, quiet=False):
    """Return 'sqlite:///<data_dir>/dataset.sqlite3', building it first if it doesn't exist.

    csv_dir: reuse already-generated CSVs (they are kept); otherwise generate_data.py --scale 0.01 writes them to
    a temporary folder that is removed afterwards. The file is written as .part and renamed, so a failed build never
    leaves a half-written database behind."""
    db = Path(data_dir) / 'dataset.sqlite3'
    if not db.exists():
        db.parent.mkdir(parents=True, exist_ok=True)
        out = Path(csv_dir) if csv_dir else Path(data_dir) / 'dataset-csv'
        if not csv_dir:
            if not quiet:
                print('Building the offline 1 % demo dataset (first run only, about 1 minute)...', flush=True)
            subprocess.run([sys.executable, str(ROOT / 'data_pipeline/generate_data.py'), '--scale', '0.01', '--out', str(out), '--force'],
                           check=True, stdout=subprocess.DEVNULL)
        tmp = db.with_name('dataset.sqlite3.part')
        tmp.unlink(missing_ok=True)
        subprocess.run([sys.executable, str(ROOT / 'data_pipeline/build_sqlite.py'), '--input', str(out), '--out', str(tmp)],
                       check=True, stdout=subprocess.DEVNULL)
        tmp.replace(db)
        if not csv_dir:
            shutil.rmtree(out, ignore_errors=True)
    return 'sqlite:///' + db.resolve().as_posix()
