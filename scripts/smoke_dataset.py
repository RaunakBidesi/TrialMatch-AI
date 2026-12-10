#!/usr/bin/env python3
"""Read-only smoke test of the app's dataset layer against the configured PROJECT_DATABASE_URL (Supabase).

Checks: directory total; the 11 curated AML-204 outcomes; live evaluation == precomputed screening evidence for a
random sample of pairs; chart and candidate-scan latency. Exit code 0 only if every check passes.

    python scripts/smoke_dataset.py [--sample 200] [--runs 5] [--report docs/evidence/smoke-dataset.json]
"""
import argparse, json, os, random, statistics, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv            # noqa: E402

load_dotenv(ROOT / ".env")
from app import clinical_data as cd       # noqa: E402

CHART_LIMIT_S, SCAN_LIMIT_S = 2.5, 6.0


def timed(fn, *a, **k):
    t = time.perf_counter()
    out = fn(*a, **k)
    return out, time.perf_counter() - t


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sample", type=int, default=200)
    p.add_argument("--runs", type=int, default=5)
    p.add_argument("--seed", type=int, default=20261209)
    p.add_argument("--report", default=str(ROOT / "docs" / "evidence" / "smoke-dataset.json"))
    a = p.parse_args()
    if not cd.configured():
        sys.exit("PROJECT_DATABASE_URL is not configured.")
    manifest = json.loads((ROOT / "data_pipeline/output/manifest.json").read_text())
    expected = json.loads((ROOT / "data_pipeline/output/expected_outcomes.json").read_text())
    checks = []

    def add(name, ok, detail):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        print(f"{'PASS' if ok else 'FAIL'}  {name}: {detail}")

    status = cd.status()
    add("backend is PostgreSQL", status["backend"] == "postgres", status["backend"])
    listing = cd.list_patients(limit=5)
    add("directory total = manifest", listing["total"] == manifest["counts"]["patient"], f"{listing['total']:,}")
    found = cd.list_patients(q="Marcus Webb")["patients"]
    add("name search finds curated patient", [x["patient_id"] for x in found] == [90001], str([x["patient_id"] for x in found]))

    bad = []
    for pid, info in expected["patients"].items():
        got = [r["status"] for r in cd.evaluate(pid, "AML-204")["criteria"]]
        if got != info["expected"]:
            bad.append(pid)
    add("curated outcomes (live)", not bad, f"{len(expected['patients']) - len(bad)}/{len(expected['patients'])} match" + (f"; mismatched {bad}" if bad else ""))

    with cd.session() as q:
        ids = [r["screening_id"] for r in q("SELECT screening_id FROM screening_result ORDER BY screening_id")]
        sample = sorted(random.Random(a.seed).sample(ids, min(a.sample, len(ids))))
        pairs = q(f"""SELECT s.screening_id, s.patient_id, t.protocol_code, s.screening_status FROM screening_result s
                     JOIN trial t USING(trial_id) WHERE s.screening_id IN {cd._in(sample)}""", sample)
        ev = {}
        for r in q(f"SELECT screening_id, criterion_id, result FROM screening_evidence WHERE screening_id IN {cd._in(sample)} "
                   "ORDER BY screening_id, criterion_id", sample):
            ev.setdefault(r["screening_id"], []).append(r["result"])
    mismatch = []
    for r in pairs:
        live = cd.evaluate(r["patient_id"], r["protocol_code"])
        if [x["status"] for x in live["criteria"]] != ev[r["screening_id"]] or live["outcome"] != r["screening_status"]:
            mismatch.append(r["screening_id"])
    add("live evaluation == precomputed (sample)", not mismatch and len(pairs) == len(sample),
        f"{len(pairs) - len(mismatch)}/{len(sample)} identical" + (f"; mismatched {mismatch[:10]}" if mismatch else ""))

    busiest = [90001, 90007]
    with cd.session() as q:
        busiest += [r["patient_id"] for r in q("SELECT patient_id FROM clinical_event GROUP BY patient_id ORDER BY COUNT(*) DESC LIMIT 3")]
    chart_t = [timed(cd.patient_chart, busiest[i % len(busiest)])[1] for i in range(a.runs)]
    add(f"chart latency median < {CHART_LIMIT_S}s", statistics.median(chart_t) < CHART_LIMIT_S,
        f"median {statistics.median(chart_t):.2f}s, max {max(chart_t):.2f}s over {a.runs} (incl. busiest patients)")
    scan_t, after, populations = [], 0, set()
    for _ in range(a.runs):
        out, dt = timed(cd.candidates, "AML-204", after=after, scan=100)
        scan_t.append(dt)
        populations.add(out["population"])
        after = out["next_after"] or 0
    add(f"candidate scan (100 patients) median < {SCAN_LIMIT_S}s", statistics.median(scan_t) < SCAN_LIMIT_S,
        f"median {statistics.median(scan_t):.2f}s, max {max(scan_t):.2f}s; AML-204 population {populations}")

    failed = [c for c in checks if not c["ok"]]
    report = {"as_of": cd.as_of().isoformat(), "engine": status["engine"], "counts": status["counts"], "checks": checks,
              "chart_seconds": [round(x, 3) for x in chart_t], "scan_seconds": [round(x, 3) for x in scan_t],
              "passed": len(checks) - len(failed), "failed": len(failed)}
    Path(a.report).parent.mkdir(parents=True, exist_ok=True)
    Path(a.report).write_text(json.dumps(report, indent=2) + "\n")
    print(f"\n{len(checks) - len(failed)}/{len(checks)} checks passed. Report: {a.report}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
