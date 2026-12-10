#!/usr/bin/env python3
"""Benchmark the queries TrialMatch AI actually runs against trialmatch_project (read-only).

Each query is timed over N repeats after one warm-up (median / min / max, milliseconds) and explained with
EXPLAIN (ANALYZE, BUFFERS). With --compare-indexes every query is also run with index access paths disabled
for that transaction only (SET LOCAL enable_indexscan / enable_bitmapscan / enable_indexonlyscan = off), which
shows what each index buys without dropping anything. Note: this also disables primary-key lookups, so the
"without" column is "no index access at all".

    python data_pipeline/benchmark.py --repeats 5 [--compare-indexes] [--json docs/reports/benchmarks-v2.json]
"""
import argparse, json, os, statistics, sys, time
from datetime import date, timedelta
from pathlib import Path

import psycopg
from psycopg import sql as sql_mod
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import clinical_data as cd          # noqa: E402  (the app's own SQL for the population filter)
from data_pipeline.schemas import check_schema   # noqa: E402


def build_queries(conn):
    """(name, purpose, index expected to serve it, sql, params). Parameter values are picked from the data."""
    one = lambda q, a=(): conn.execute(q, a).fetchone()
    busiest = one("SELECT patient_id FROM clinical_event GROUP BY patient_id ORDER BY COUNT(*) DESC LIMIT 1")[0]
    trial_id = one("SELECT trial_id FROM trial WHERE protocol_code = 'AML-204'")[0]
    sid = one("SELECT screening_id FROM screening_result WHERE trial_id = %s ORDER BY screening_id LIMIT 1", (trial_id,))[0]
    page = [r[0] for r in conn.execute("SELECT patient_id FROM patient WHERE primary_diagnosis = 'AML' ORDER BY patient_id LIMIT 100")]
    as_of = cd.as_of()
    t = cd.trial("AML-204")
    where, args = cd._population_filter(t, include_deceased=False)
    inlist = "(" + ", ".join(["%s"] * len(page)) + ")"
    return [
        ("patient_event_history", "Latest 100 events of the busiest patient (chart history page)", "idx_event_patient_date",
         "SELECT event_id, event_date, event_type, diagnosis_code, lab_code, lab_value FROM clinical_event "
         "WHERE patient_id = %s ORDER BY event_date DESC, event_id DESC LIMIT 100", (busiest,)),
        ("chart_all_events", "Every event of one patient up to the as-of date (chart + evidence)", "idx_event_patient_date",
         "SELECT event_id, event_date, event_type, diagnosis_code, lab_code, lab_value, procedure_code FROM clinical_event "
         "WHERE patient_id = %s AND event_date < %s ORDER BY event_date, event_id", (busiest, as_of + timedelta(days=1))),
        ("evidence_batch_100", "Events of 100 patients in one query (candidate scan page)", "idx_event_patient_date",
         f"SELECT event_id, patient_id, event_date, diagnosis_code, lab_code, lab_value, procedure_code FROM clinical_event "
         f"WHERE patient_id IN {inlist} AND event_date < %s ORDER BY patient_id, event_date, event_id", (*page, as_of + timedelta(days=1))),
        ("event_type_date", "Count of LAB events since 2025-01-01 (operational reporting)", "idx_event_type_date",
         "SELECT COUNT(*) FROM clinical_event WHERE event_type = %s AND event_date >= %s", ("LAB", date(2025, 1, 1))),
        ("diagnosis_cohort", "Patients with an AML diagnosis code (cohort selection)", "idx_event_diagnosis (partial)",
         "SELECT COUNT(DISTINCT patient_id) FROM clinical_event WHERE diagnosis_code = %s", ("C92.00",)),
        ("candidate_population", "AML-204 candidate population size (the app's pre-filter SQL)", "idx_patient_dx, idx_event_patient_date, idx_event_diagnosis",
         f"SELECT COUNT(*) FROM patient p WHERE {where}", tuple(args)),
        ("directory_by_diagnosis", "Directory page filtered by diagnosis", "idx_patient_dx",
         "SELECT patient_id, mrn, display_name FROM patient WHERE primary_diagnosis = %s AND patient_id > %s ORDER BY patient_id LIMIT 51", ("AML", 0)),
        ("directory_mrn_prefix", "Directory search by MRN prefix", "idx_patient_mrn (text_pattern_ops)",
         "SELECT patient_id, mrn, display_name FROM patient WHERE mrn LIKE %s ORDER BY patient_id LIMIT 51", ("TM-0009%",)),
        ("directory_name_search", "Directory search by name substring (no index can serve a leading wildcard)", "none (sequential scan expected)",
         "SELECT patient_id, mrn, display_name FROM patient WHERE LOWER(display_name) LIKE %s ORDER BY patient_id LIMIT 51", ("%webb%",)),
        ("genomic_cohort", "Patients with a positive FLT3 result (biomarker cohort)", "idx_genomic_gene_result",
         "SELECT COUNT(DISTINCT patient_id) FROM genomic_result WHERE gene = %s AND result = %s", ("FLT3", "Positive")),
        ("trial_screening_queue", "Top 100 REVIEW_REQUIRED screenings of a trial by score", "idx_screening_trial_status",
         "SELECT screening_id, patient_id, match_score, screening_status FROM screening_result "
         "WHERE trial_id = %s AND screening_status = %s ORDER BY match_score DESC LIMIT 100", (trial_id, "REVIEW_REQUIRED")),
        ("screening_dossier_evidence", "Criterion evidence of one screening", "idx_evidence_screening",
         "SELECT criterion_id, result, evidence_text, source_type, source_id FROM screening_evidence WHERE screening_id = %s", (sid,)),
    ]


NO_INDEX_TIMEOUT_S = 60


def _settings(conn, no_index):
    if no_index:
        for knob in ("enable_indexscan", "enable_bitmapscan", "enable_indexonlyscan"):
            conn.execute(f"SET LOCAL {knob} = off")
        conn.execute(f"SET LOCAL statement_timeout = '{NO_INDEX_TIMEOUT_S}s'")


def run(conn, sql, params, repeats, no_index):
    def once():
        with conn.transaction():
            _settings(conn, no_index)
            start = time.perf_counter()
            rows = conn.execute(sql, params).fetchall()
            return (time.perf_counter() - start) * 1000, len(rows)
    try:
        once()                               # warm-up (caches), not timed
    except psycopg.errors.QueryCanceled:
        return {"timed_out": True, "median_ms": None, "limit_ms": NO_INDEX_TIMEOUT_S * 1000, "plan": ["(did not finish within the limit)"]}
    timings = [once() for _ in range(repeats)]
    with conn.transaction():
        _settings(conn, no_index)
        plan = conn.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, params).fetchone()[0][0]
    ms = [t for t, _ in timings]
    nodes = []

    def walk(n):
        label = n["Node Type"] + (f" using {n['Index Name']}" if "Index Name" in n else "") + (f" on {n['Relation Name']}" if "Relation Name" in n else "")
        nodes.append(label)
        for c in n.get("Plans", []):
            walk(c)
    walk(plan["Plan"])
    return {"median_ms": round(statistics.median(ms), 3), "min_ms": round(min(ms), 3), "max_ms": round(max(ms), 3), "rows": timings[0][1],
            "execution_ms": round(plan["Execution Time"], 3), "shared_hit": plan["Plan"].get("Shared Hit Blocks", 0),
            "shared_read": plan["Plan"].get("Shared Read Blocks", 0), "plan": nodes}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--repeats", type=int, default=5)
    p.add_argument("--compare-indexes", action="store_true")
    p.add_argument("--json", help="write results to this JSON file")
    p.add_argument("--schema", default="trialmatch_project", help="trialmatch_project (default) or a trialmatch_scale_* copy (plan1.1 S7)")
    a = p.parse_args()
    if a.repeats < 1:
        raise SystemExit("--repeats must be at least 1")
    check_schema(a.schema)                                  # validated before .env is read
    load_dotenv(ROOT / ".env", override=True)
    dsn = os.getenv("PROJECT_DATABASE_URL", "").strip()
    if not dsn.startswith(("postgresql://", "postgres://")):
        raise SystemExit("PROJECT_DATABASE_URL (PostgreSQL) missing from .env")
    results = []
    with psycopg.connect(dsn, sslmode=os.getenv("PROJECT_DATABASE_SSLMODE", "require"), autocommit=True) as conn:
        conn.execute("SET default_transaction_read_only = on")
        conn.execute(sql_mod.SQL("SET search_path TO {}").format(sql_mod.Identifier(a.schema)))
        server = conn.execute("SHOW server_version").fetchone()[0]
        print(f"TRIALMATCH AI DATABASE BENCHMARK - PostgreSQL {server} - repeats {a.repeats}\n" + "=" * 72)
        for name, purpose, index, sql, params in build_queries(conn):
            r = {"name": name, "purpose": purpose, "index": index, "with_indexes": run(conn, sql, params, a.repeats, False)}
            if a.compare_indexes:
                r["without_indexes"] = run(conn, sql, params, a.repeats, True)
                wo = r["without_indexes"]
                r["speedup"] = (round(wo["median_ms"] / max(r["with_indexes"]["median_ms"], 0.001), 1) if not wo.get("timed_out")
                                else f"> {round(wo['limit_ms'] / r['with_indexes']['median_ms'])}")
            results.append(r)
            w = r["with_indexes"]
            line = f"{name:28} {w['median_ms']:9.2f} ms (exec {w['execution_ms']:8.2f}) rows={w['rows']:<6}"
            if a.compare_indexes:
                wo = r["without_indexes"]
                line += (f" | no-index TIMEOUT > {wo['limit_ms'] / 1000:.0f} s" if wo.get("timed_out") else
                         f" | no-index {wo['median_ms']:9.2f} ms (exec {wo['execution_ms']:8.2f}) x{r['speedup']}")
            print(line + "\n    plan: " + " > ".join(w["plan"][:4]))
    if a.json:
        out = {"generated": time.strftime("%Y-%m-%dT%H:%M:%S"), "server_version": server, "repeats": a.repeats,
               "compare_indexes": a.compare_indexes, "note": "Timings include the network round trip to the database; "
               "execution_ms is the server-side EXPLAIN ANALYZE time.", "queries": results}
        Path(a.json).parent.mkdir(parents=True, exist_ok=True)
        Path(a.json).write_text(json.dumps(out, indent=2) + "\n")
        print(f"\nWrote {a.json}")
    print("\nBenchmark completed successfully (read-only).")


if __name__ == "__main__":
    main()
