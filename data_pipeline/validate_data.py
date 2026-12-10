#!/usr/bin/env python3
"""Validate the loaded trialmatch_project schema against the generated manifest (read-only).

Checks (DATA-SPEC section 9): row counts vs manifest, every foreign key (no orphans), same-patient
consistency of linked rows, chronology (at day granularity: an event's day must lie between the patient's
first and last encounter days; the first encounter is the registration, the last is the death encounter for deceased patients), curated ground-truth outcomes, and database size.
Exit code 0 only when every check passes. --json prints a machine-readable report.
"""
import argparse, json, os, sys
from pathlib import Path
import psycopg
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.evidence import DX_PREFIX_GROUP, CNS_CODE   # noqa: E402  (shared vocabulary)
S = "trialmatch_project"
sys.path.insert(0, str(ROOT))
from data_pipeline.schemas import check_schema  # noqa: E402
SIZE_LIMIT_MB = 480          # Supabase free plan is 500 MB; includes the kept 10K/100K benchmark schemas (~55 MB, plan1.1 U6b)

# (name, child table, child column, parent table, parent column): the 15 declared FKs in sql/schema.sql
# (defense in depth: these fail only if a constraint is missing) plus one logical FK, evidence source -> event.
FOREIGN_KEYS = [
    ("provider.facility_id", "provider", "facility_id", "facility", "facility_id"),
    ("encounter.patient_id", "encounter", "patient_id", "patient", "patient_id"),
    ("encounter.facility_id", "encounter", "facility_id", "facility", "facility_id"),
    ("encounter.provider_id", "encounter", "provider_id", "provider", "provider_id"),
    ("clinical_event.patient_id", "clinical_event", "patient_id", "patient", "patient_id"),
    ("clinical_event.provider_id", "clinical_event", "provider_id", "provider", "provider_id"),
    ("clinical_event.encounter_id", "clinical_event", "encounter_id", "encounter", "encounter_id"),
    ("clinical_note.patient_id", "clinical_note", "patient_id", "patient", "patient_id"),
    ("genomic_result.patient_id", "genomic_result", "patient_id", "patient", "patient_id"),
    ("eligibility_criterion.trial_id", "eligibility_criterion", "trial_id", "trial", "trial_id"),
    ("screening_result.patient_id", "screening_result", "patient_id", "patient", "patient_id"),
    ("screening_result.trial_id", "screening_result", "trial_id", "trial", "trial_id"),
    ("screening_evidence.screening_id", "screening_evidence", "screening_id", "screening_result", "screening_id"),
    ("screening_evidence.criterion_id", "screening_evidence", "criterion_id", "eligibility_criterion", "criterion_id"),
    ("app_user.facility_id", "app_user", "facility_id", "facility", "facility_id"),
    ("screening_evidence.source_id (events)", "screening_evidence", "source_id", "clinical_event", "event_id"),
]

HEME_IN = ", ".join("'%s'" % k for k in DX_PREFIX_GROUP)
GROUP_CASE = "CASE SUBSTR(e.diagnosis_code, 1, 3) " + " ".join("WHEN '%s' THEN '%s'" % kv for kv in DX_PREFIX_GROUP.items()) + " END"

CONSISTENCY = {
    "event patient != encounter patient":
        f"SELECT COUNT(*) FROM {S}.clinical_event e JOIN {S}.encounter x USING(encounter_id) WHERE e.patient_id <> x.patient_id",
    "event day != encounter day":
        f"SELECT COUNT(*) FROM {S}.clinical_event e JOIN {S}.encounter x USING(encounter_id) WHERE e.event_date::date <> x.encounter_date::date",
    "event before first encounter / after last encounter":
        f"""SELECT COUNT(*) FROM {S}.clinical_event e JOIN (SELECT patient_id, MIN(encounter_date)::date f, MAX(encounter_date)::date l
             FROM {S}.encounter GROUP BY patient_id) b USING(patient_id) WHERE e.event_date::date < b.f OR e.event_date::date > b.l""",
    "record after dataset as-of date":
        f"""SELECT (SELECT COUNT(*) FROM {S}.clinical_event WHERE event_date::date > %(as_of)s)
                 + (SELECT COUNT(*) FROM {S}.clinical_note WHERE note_date::date > %(as_of)s)
                 + (SELECT COUNT(*) FROM {S}.genomic_result WHERE test_date::date > %(as_of)s)""",
    "evidence criterion not in screened trial":
        f"""SELECT COUNT(*) FROM {S}.screening_evidence v JOIN {S}.screening_result r USING(screening_id)
             JOIN {S}.eligibility_criterion c USING(criterion_id) WHERE c.trial_id <> r.trial_id""",
    "evidence source row of another patient (events)":
        f"""SELECT COUNT(*) FROM {S}.screening_evidence v JOIN {S}.screening_result r USING(screening_id)
             JOIN {S}.clinical_event e ON e.event_id = v.source_id WHERE v.source_type = 'CLINICAL_EVENT' AND e.patient_id <> r.patient_id""",
    "evidence source row missing (genomics/notes)":
        f"""SELECT (SELECT COUNT(*) FROM {S}.screening_evidence v LEFT JOIN {S}.genomic_result g ON g.genomic_id = v.source_id
                     WHERE v.source_type = 'GENOMIC_RESULT' AND g.genomic_id IS NULL)
                 + (SELECT COUNT(*) FROM {S}.screening_evidence v LEFT JOIN {S}.clinical_note n ON n.note_id = v.source_id
                     WHERE v.source_type = 'CLINICAL_NOTE' AND n.note_id IS NULL)""",
    # The app's candidate pre-filter relies on this (app/clinical_data._population_filter): a patient's coded
    # hematologic diagnosis group must equal patient.primary_diagnosis.
    "coded diagnosis group != primary_diagnosis":
        f"""SELECT COUNT(DISTINCT e.patient_id) FROM {S}.clinical_event e JOIN {S}.patient p USING(patient_id)
             WHERE e.diagnosis_code IS NOT NULL AND e.diagnosis_code <> '{CNS_CODE}'
               AND SUBSTR(e.diagnosis_code, 1, 3) IN ({HEME_IN}) AND p.primary_diagnosis <> {GROUP_CASE}""",
    "duplicate (patient, trial) screening":
        f"SELECT COUNT(*) - COUNT(DISTINCT (patient_id, trial_id)) FROM {S}.screening_result",
}


def run(conn, manifest, expected_outcomes):
    checks = []

    def add(group, name, ok, detail):
        checks.append({"group": group, "name": name, "ok": bool(ok), "detail": detail})

    for table, n in manifest["counts"].items():
        actual = conn.execute(f"SELECT COUNT(*) FROM {S}.{table}").fetchone()[0]
        add("count", table, actual == n, f"expected={n:,} actual={actual:,}")
    for name, child, col, parent, pcol in FOREIGN_KEYS:
        where = f"c.{col} IS NOT NULL" + (" AND c.source_type = 'CLINICAL_EVENT'" if "source_id" in name else "")
        n = conn.execute(f"SELECT COUNT(*) FROM {S}.{child} c LEFT JOIN {S}.{parent} p ON p.{pcol} = c.{col} "
                         f"WHERE {where} AND p.{pcol} IS NULL").fetchone()[0]
        add("foreign key", name, n == 0, f"orphans={n:,}")
    for name, q in CONSISTENCY.items():
        n = conn.execute(q, {"as_of": manifest["as_of"]}).fetchone()[0]
        add("consistency", name, n == 0, f"violations={n:,}")

    if expected_outcomes:
        trial_id = expected_outcomes["trial_id"]
        for pid, info in expected_outcomes["patients"].items():
            by_text = dict(conn.execute(
                f"""SELECT c.criterion_text, v.result FROM {S}.screening_result r JOIN {S}.screening_evidence v USING(screening_id)
                    JOIN {S}.eligibility_criterion c USING(criterion_id) WHERE r.patient_id = %s AND r.trial_id = %s""",
                (int(pid), trial_id)).fetchall())
            got = [by_text[t] for t in expected_outcomes["criteria_order"] if t in by_text]
            add("curated", f"{pid} {info['name']}", got == info["expected"],
                f"expected={''.join(x[0] for x in info['expected'])} actual={''.join(x[0] for x in got) or '-'}")

    mb = float(conn.execute("SELECT pg_database_size(current_database()) / 1048576.0").fetchone()[0])
    add("size", "database size", mb < SIZE_LIMIT_MB, f"{mb:.1f} MB (limit {SIZE_LIMIT_MB} MB)")
    return checks


def use_schema(schema):
    """Point every check at another allowed schema (plan1.1 S7: temporary trialmatch_scale_* copies)."""
    global S
    check_schema(schema)
    for k, q in list(CONSISTENCY.items()):
        CONSISTENCY[k] = q.replace(S + '.', schema + '.')
    S = schema


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--schema", default=S, help="trialmatch_project (default) or a trialmatch_scale_* copy")
    p.add_argument("--manifest", default=str(ROOT / "data_pipeline" / "output" / "manifest.json"))
    p.add_argument("--json", action="store_true", help="print the report as JSON")
    a = p.parse_args()
    use_schema(a.schema)                                  # validated before .env is read
    load_dotenv(ROOT / ".env")
    dsn = os.getenv("PROJECT_DATABASE_URL", "").strip()
    if not dsn:
        raise SystemExit("Set PROJECT_DATABASE_URL in .env.")
    mpath = Path(a.manifest)
    if not mpath.exists():
        raise SystemExit(f"Manifest not found: {mpath}")
    manifest = json.loads(mpath.read_text())
    epath = mpath.with_name("expected_outcomes.json")
    expected = json.loads(epath.read_text()) if epath.exists() else None

    with psycopg.connect(dsn, sslmode=os.getenv("PROJECT_DATABASE_SSLMODE", "require"), autocommit=True) as conn:
        conn.execute("SET default_transaction_read_only = on")   # autocommit: applies to every following query
        checks = run(conn, manifest, expected)

    failed = [c for c in checks if not c["ok"]]
    if a.json:
        print(json.dumps({"manifest": str(mpath), "passed": len(checks) - len(failed), "failed": len(failed), "checks": checks}, indent=2))
    else:
        for c in checks:
            print(f"{c['group']:12} {c['name']:48} {c['detail']:40} {'OK' if c['ok'] else 'FAIL'}")
        print(f"\n{len(checks) - len(failed)}/{len(checks)} checks passed.")
    if failed:
        sys.exit("Validation failed: " + ", ".join(c["name"] for c in failed))
    if not a.json:
        print("All count, foreign-key, consistency, curated-outcome and size checks passed.")


if __name__ == "__main__":
    main()
