#!/usr/bin/env python3
"""Build an offline SQLite copy of the trialmatch_project dataset from generated CSVs.

Same 12 tables, columns and indexes as data_pipeline/sql/*.sql (types mapped to SQLite), empty CSV
fields stored as NULL, booleans as 0/1. Used by the automated tests (on a 1 % dataset) and for offline
demos: point the app at it with PROJECT_DATABASE_URL=sqlite:///<absolute path>.

    python data_pipeline/build_sqlite.py --input data_pipeline/output --out data/project.sqlite3
"""
import argparse, csv, json, re, sqlite3, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SQL = ROOT / "data_pipeline" / "sql"
TABLES = ["facility", "provider", "patient", "encounter", "trial", "eligibility_criterion", "clinical_event",
          "clinical_note", "genomic_result", "screening_result", "screening_evidence", "app_user"]
BOOL_COLUMNS = {("patient", "deceased_flag")}


def sqlite_ddl():
    """Translate the PostgreSQL DDL to SQLite (schema-qualified statements dropped, types mapped)."""
    text = (SQL / "schema.sql").read_text(encoding="utf-8")
    text = "\n".join(line for line in text.splitlines() if not line.startswith("--"))
    statements = [s.strip() for s in text.split(";") if s.strip().upper().startswith("CREATE TABLE")]
    out = []
    for s in statements:
        s = re.sub(r"\bBIGINT\b|\bINTEGER\b", "INTEGER", s)
        s = re.sub(r"VARCHAR\(\d+\)|\bTEXT\b|\bTIMESTAMP\b|\bDATE\b", "TEXT", s)
        s = re.sub(r"DECIMAL\(\d+,\s*\d+\)", "REAL", s)
        s = re.sub(r"\bBOOLEAN\b", "INTEGER", s)
        out.append(s)
    return out


def sqlite_indexes():
    text = (SQL / "indexes.sql").read_text(encoding="utf-8")
    out = []
    for s in text.split(";"):
        s = "\n".join(line for line in s.splitlines() if not line.strip().startswith("--")).strip()
        if s.upper().startswith("CREATE INDEX"):
            out.append(s.replace(" text_pattern_ops", ""))
    return out


def build(input_dir, out_path):
    input_dir, out_path = Path(input_dir), Path(out_path)
    missing = [t for t in TABLES if not (input_dir / f"{t}.csv").exists()]
    if missing:
        raise SystemExit("Missing CSV files: " + ", ".join(missing))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(out_path.suffix + ".tmp")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    try:
        con.execute("PRAGMA journal_mode=OFF")
        con.execute("PRAGMA synchronous=OFF")
        for stmt in sqlite_ddl():
            con.execute(stmt)
        counts = {}
        for table in TABLES:
            with (input_dir / f"{table}.csv").open(encoding="utf-8", newline="") as f:
                reader = csv.reader(f)
                cols = next(reader)
                bools = [i for i, c in enumerate(cols) if (table, c) in BOOL_COLUMNS]
                sql = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})"

                def rows():
                    for row in reader:
                        if len(row) != len(cols):
                            raise ValueError(f"{table}: row has {len(row)} values, expected {len(cols)}")
                        vals = [None if v == "" else v for v in row]
                        for i in bools:
                            vals[i] = None if vals[i] is None else int(vals[i].lower() == "true")
                        yield vals
                con.executemany(sql, rows())
            counts[table] = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        for stmt in sqlite_indexes():
            con.execute(stmt)
        con.execute("ANALYZE")
        con.commit()
    finally:
        con.close()
    tmp.replace(out_path)
    return counts


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--input", default=str(ROOT / "data_pipeline" / "output"))
    p.add_argument("--out", default=str(ROOT / "data" / "project.sqlite3"))
    a = p.parse_args()
    counts = build(a.input, a.out)
    manifest = Path(a.input) / "manifest.json"
    bad = []
    if manifest.exists():
        expected = json.loads(manifest.read_text())["counts"]
        bad = [t for t in TABLES if counts[t] != expected[t]]
    for t in TABLES:
        print(f"{t:24} {counts[t]:>10,}")
    if bad:
        sys.exit("Count mismatch vs manifest: " + ", ".join(bad))
    print(f"Wrote {a.out}. Use PROJECT_DATABASE_URL=sqlite:///{Path(a.out).resolve().as_posix()}")


if __name__ == "__main__":
    main()
