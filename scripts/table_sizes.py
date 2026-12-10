#!/usr/bin/env python3
"""Row counts and on-disk sizes of every TrialMatch schema on Supabase (plan1.1 S11.1). Read-only.

Per table: exact row count (COUNT(*)), table size (heap + TOAST), index size and total, from
pg_table_size / pg_indexes_size / pg_total_relation_size. Schemas: trialmatch_project (the dataset), trialmatch_app
(the workflow store) and the kept benchmark copies trialmatch_scale_1pct / trialmatch_scale_10pct. Also records
pg_database_size, so the remainder (catalogs, other schemas, WAL-free overhead) is visible.

    python scripts/table_sizes.py [--json docs/reports/table-sizes.json]
"""
import argparse, json, os, sys, time
from pathlib import Path

import psycopg
from psycopg import sql
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = [('trialmatch_project', 'PROJECT_DATABASE_URL', 'PROJECT_DATABASE_SSLMODE'),
           ('trialmatch_app', 'SUPABASE_DB_URL', 'SUPABASE_SSLMODE'),
           ('trialmatch_scale_10pct', 'PROJECT_DATABASE_URL', 'PROJECT_DATABASE_SSLMODE'),
           ('trialmatch_scale_1pct', 'PROJECT_DATABASE_URL', 'PROJECT_DATABASE_SSLMODE')]
MB = 1048576.0


def measure(con, schema):
    tables = [r[0] for r in con.execute(
        "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = %s AND c.relkind IN ('r', 'p') ORDER BY c.relname", (schema,))]
    out = []
    for t in tables:
        ident = sql.Identifier(schema, t)
        rows = con.execute(sql.SQL('SELECT COUNT(*) FROM {}').format(ident)).fetchone()[0]
        tb, ix, tot = con.execute('SELECT pg_table_size(%s::regclass), pg_indexes_size(%s::regclass), pg_total_relation_size(%s::regclass)',
                                  (f'{schema}.{t}',) * 3).fetchone()
        n_ix = con.execute("SELECT COUNT(*) FROM pg_indexes WHERE schemaname = %s AND tablename = %s", (schema, t)).fetchone()[0]
        out.append({'table': t, 'rows': rows, 'indexes': n_ix, 'table_mb': round(tb / MB, 2), 'index_mb': round(ix / MB, 2), 'total_mb': round(tot / MB, 2)})
    out.sort(key=lambda r: -r['total_mb'])
    return {'schema': schema, 'tables': out, 'rows': sum(r['rows'] for r in out),
            'table_mb': round(sum(r['table_mb'] for r in out), 1), 'index_mb': round(sum(r['index_mb'] for r in out), 1),
            'total_mb': round(sum(r['total_mb'] for r in out), 1)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--json', default=str(ROOT / 'docs' / 'reports' / 'table-sizes.json'))
    a = ap.parse_args(argv)
    load_dotenv(ROOT / '.env', override=True)
    result, db_mb, urls = [], None, set()
    for schema, var, ssl_var in SCHEMAS:
        url = os.getenv(var, '').strip()
        if not url.startswith(('postgresql://', 'postgres://')):
            raise SystemExit(f'{var} (PostgreSQL) is not set')
        urls.add(url)
        with psycopg.connect(url, sslmode=os.getenv(ssl_var, 'require'), connect_timeout=15, autocommit=True) as con:
            con.execute('SET default_transaction_read_only = on')        # the pooler ignores the connect option
            if not con.execute("SELECT 1 FROM pg_namespace WHERE nspname = %s", (schema,)).fetchone():
                print(f'{schema}: not present, skipped')
                continue
            result.append(measure(con, schema))
            db_mb = round(float(con.execute('SELECT pg_database_size(current_database())').fetchone()[0]) / MB, 1)
            print(f"{schema:24} {result[-1]['rows']:>12,} rows  {result[-1]['total_mb']:7.1f} MB "
                  f"(tables {result[-1]['table_mb']}, indexes {result[-1]['index_mb']})")
    measured = round(sum(s['total_mb'] for s in result), 1)
    report = {'generated': time.strftime('%Y-%m-%dT%H:%M:%S'), 'same_database': len(urls) == 1,
              'database_mb': db_mb, 'schemas_total_mb': measured,
              'other_mb': round(db_mb - measured, 1) if len(urls) == 1 else None,
              'note': 'Sizes from pg_table_size (heap + TOAST), pg_indexes_size and pg_total_relation_size; rows are exact COUNT(*). '
                      'other_mb = system catalogs, Supabase\'s own schemas and free space inside the database files.',
              'schemas': result}
    Path(a.json).parent.mkdir(parents=True, exist_ok=True)
    Path(a.json).write_text(json.dumps(report, indent=1) + '\n', encoding='utf-8')
    print(f"\ndatabase {db_mb} MB; TrialMatch schemas {measured} MB; other {report['other_mb']} MB. Wrote {a.json}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
