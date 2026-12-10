#!/usr/bin/env python3
"""Audit the generated CSVs against docs/DATA-SPEC.md and write docs/DATA-PROFILE.md.

Offline (reads CSV only). Hard checks (integrity, chronology, counts, curated outcomes) make the
exit status non-zero; distribution figures are reported next to their targets.

    python data_pipeline/profile_data.py [--dir DATA_DIR] [--report docs/DATA-PROFILE.md]
"""
from __future__ import annotations
import argparse, csv, json, statistics, sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "data_pipeline"))
from datagen import reference as R   # noqa: E402


def rows(d, name):
    with (Path(d) / f"{name}.csv").open(encoding="utf-8", newline="") as f:
        r = csv.reader(f)
        head = next(r)
        ix = {h: i for i, h in enumerate(head)}
        for row in r:
            yield ix, row


def pct(vals, q):
    vals = sorted(vals)
    return vals[min(len(vals) - 1, int(q / 100 * len(vals)))] if vals else float("nan")


def profile(d):
    d = Path(d)
    man = json.loads((d / "manifest.json").read_text())
    as_of = date.fromisoformat(man["as_of"])
    fails, md = [], []

    def check(ok, msg):
        if not ok:
            fails.append(msg)
        return "PASS" if ok else "**FAIL**"

    # ------------------------------------------------------------------ load keys
    patients = {}
    for ix, r in rows(d, "patient"):
        patients[int(r[ix["patient_id"]])] = {"group": r[ix["primary_diagnosis"]], "dob": r[ix["date_of_birth"]], "sex": r[ix["sex"]],
                                              "race": r[ix["race"]], "eth": r[ix["ethnicity"]], "dead": r[ix["deceased_flag"]] == "true",
                                              "created": r[ix["created_at"]], "name": r[ix["display_name"]], "mrn": r[ix["mrn"]]}
    facilities = {int(r[ix["facility_id"]]) for ix, r in rows(d, "facility")}
    providers = {int(r[ix["provider_id"]]) for ix, r in rows(d, "provider")}
    trials = {int(r[ix["trial_id"]]): r[ix["protocol_code"]] for ix, r in rows(d, "trial")}
    crit_trial = {int(r[ix["criterion_id"]]): int(r[ix["trial_id"]]) for ix, r in rows(d, "eligibility_criterion")}

    enc, enc_by_p = {}, defaultdict(list)
    enc_hours, enc_wd, enc_month = defaultdict(Counter), Counter(), Counter()
    fac_enc, prov_enc = Counter(), Counter()
    orphan = Counter()
    for ix, r in rows(d, "encounter"):
        eid, pid = int(r[ix["encounter_id"]]), int(r[ix["patient_id"]])
        dts = r[ix["encounter_date"]]
        enc[eid] = (pid, dts[:10])
        enc_by_p[pid].append((dts, r[ix["discharge_status"]]))
        et = r[ix["encounter_type"]]
        enc_hours[et][int(dts[11:13])] += 1
        enc_wd[date.fromisoformat(dts[:10]).weekday()] += 1
        enc_month[dts[:7]] += 1
        fid, prid = int(r[ix["facility_id"]]), int(r[ix["provider_id"]])
        fac_enc[fid] += 1
        prov_enc[prid] += 1
        orphan["enc.patient"] += pid not in patients
        orphan["enc.facility"] += fid not in facilities
        orphan["enc.provider"] += prid not in providers
    first_last = {p: (min(v)[0][:10], max(v)[0][:10]) for p, v in enc_by_p.items()}
    expired = {p for p, v in enc_by_p.items() if max(v)[1] == "Expired"}

    # ------------------------------------------------------------------ events
    ev_count = Counter()
    ev_patient = {}
    labvals = defaultdict(list)
    types = Counter()
    chron = Counter()
    latest_lab, latest_ecog = {}, {}
    dx_events, cns, allo = defaultdict(list), set(), set()
    n_ev = 0
    for ix, r in rows(d, "clinical_event"):
        n_ev += 1
        eid, pid = int(r[ix["event_id"]]), int(r[ix["patient_id"]])
        ev_count[pid] += 1
        ev_patient[eid] = pid
        t = r[ix["event_type"]]
        types[t] += 1
        day = r[ix["event_date"]][:10]
        enc_id = int(r[ix["encounter_id"]])
        orphan["event.patient"] += pid not in patients
        orphan["event.encounter"] += enc_id not in enc
        orphan["event.provider"] += int(r[ix["provider_id"]]) not in providers
        if enc_id in enc:
            chron["event patient != encounter patient"] += enc[enc_id][0] != pid
            chron["event day != encounter day"] += enc[enc_id][1] != day
        fl = first_last.get(pid)
        if fl:
            chron["event before first encounter"] += day < fl[0]
            chron["event after last encounter"] += day > fl[1]
        chron["event after as-of date"] += day > as_of.isoformat()
        lab = r[ix["lab_code"]]
        if lab and r[ix["lab_value"]] != "":
            v = float(r[ix["lab_value"]])
            labvals[lab].append(v)
            if lab == "ECOG":
                if pid not in latest_ecog or r[ix["event_date"]] > latest_ecog[pid][0]:
                    latest_ecog[pid] = (r[ix["event_date"]], int(v))
            elif lab in R.KEY_LABS:
                k = (pid, lab)
                if k not in latest_lab or r[ix["event_date"]] > latest_lab[k]:
                    latest_lab[k] = r[ix["event_date"]]
        dx = r[ix["diagnosis_code"]]
        if dx == R.CNS_CODE:
            cns.add(pid)
        if r[ix["procedure_code"]] == R.ALLO_PROC:
            allo.add(pid)
    for p in expired:
        pass
    # events after the final 'Expired' encounter
    exp_day = {p: first_last[p][1] for p in expired}
    # (events are bounded by last-encounter day above, which for deceased patients is the death encounter)

    # ------------------------------------------------------------------ genomics
    gen_latest = {}
    gen_dates_bad = 0
    n_gen = 0
    for ix, r in rows(d, "genomic_result"):
        n_gen += 1
        pid, gene, dt = int(r[ix["patient_id"]]), r[ix["gene"]], r[ix["test_date"]]
        orphan["genomic.patient"] += pid not in patients
        k = (pid, gene)
        if k not in gen_latest or dt > gen_latest[k][0]:
            gen_latest[k] = (dt, r[ix["result"]])
        fl = first_last.get(pid)
        gen_dates_bad += bool(fl and dt[:10] < fl[0])
    chron["genomic test before first encounter"] += gen_dates_bad

    note_n, note_len, note_dates_bad, note_ids = 0, [], 0, {}
    cns_pos_notes = 0
    for ix, r in rows(d, "clinical_note"):
        note_n += 1
        pid, text, dt = int(r[ix["patient_id"]]), r[ix["note_text"]], r[ix["note_date"]]
        note_ids[int(r[ix["note_id"]])] = pid
        note_len.append(len(text))
        orphan["note.patient"] += pid not in patients
        fl = first_last.get(pid)
        note_dates_bad += bool(fl and not (fl[0] <= dt[:10] <= fl[1]))
    chron["note outside patient's encounter span"] += note_dates_bad
    chron["birth after registration"] += sum(1 for p in patients.values() if p["dob"] > p["created"][:10])

    # ------------------------------------------------------------------ screening
    sr = {}
    status = Counter()
    for ix, r in rows(d, "screening_result"):
        sid = int(r[ix["screening_id"]])
        sr[sid] = (int(r[ix["patient_id"]]), int(r[ix["trial_id"]]))
        status[r[ix["screening_status"]]] += 1
        orphan["screening.patient"] += sr[sid][0] not in patients
        orphan["screening.trial"] += sr[sid][1] not in trials
    se = defaultdict(list)
    crit_res = defaultdict(Counter)
    src_bad = 0
    gen_ids = {}
    for ix, r in rows(d, "genomic_result"):
        gen_ids[int(r[ix["genomic_id"]])] = int(r[ix["patient_id"]])
    for ix, r in rows(d, "screening_evidence"):
        sid, cid = int(r[ix["screening_id"]]), int(r[ix["criterion_id"]])
        se[sid].append((cid, r[ix["result"]]))
        orphan["evidence.screening"] += sid not in sr
        orphan["evidence.criterion"] += cid not in crit_trial
        if sid in sr and cid in crit_trial:
            chron["evidence criterion not in screening's trial"] += crit_trial[cid] != sr[sid][1]
            crit_res[(sr[sid][1], cid)][r[ix["result"]]] += 1
        st, sref = r[ix["source_type"]], r[ix["source_id"]]
        if sref != "" and sid in sr:
            ref = int(sref)
            owner = {"CLINICAL_EVENT": ev_patient, "GENOMIC_RESULT": gen_ids, "CLINICAL_NOTE": note_ids}.get(st)
            src_bad += (owner is not None and owner.get(ref) != sr[sid][0]) or (st == "PATIENT" and ref != sr[sid][0])
    chron["evidence source belongs to another patient"] += src_bad

    # ------------------------------------------------------------------ counts
    actual = {"patient": len(patients), "encounter": len(enc), "clinical_event": n_ev, "clinical_note": note_n,
              "genomic_result": n_gen, "trial": len(trials), "eligibility_criterion": len(crit_trial),
              "screening_result": len(sr), "facility": len(facilities), "provider": len(providers)}
    md.append("# Data profile\n")
    md.append(f"Generated by `data_pipeline/profile_data.py` from `{d.name}/` — seed `{man['seed']}`, scale `{man['scale']}`, "
              f"as-of `{man['as_of']}`, engine `{man['engine_version']}`. Do not edit by hand; re-run the profiler.\n")
    md.append("## 1. Integrity and counts\n")
    md.append("| Table | Rows (manifest) | Rows (counted) | Check |\n|---|---:|---:|---|")
    for t, n in actual.items():
        md.append(f"| {t} | {man['counts'][t]:,} | {n:,} | {check(man['counts'][t] == n, f'{t} count')} |")
    md.append(f"| screening_evidence | {man['counts']['screening_evidence']:,} | {sum(len(v) for v in se.values()):,} | "
              f"{check(man['counts']['screening_evidence'] == sum(len(v) for v in se.values()), 'evidence count')} |\n")
    md.append("| Foreign-key / orphan check | Orphans | Check |\n|---|---:|---|")
    for k in sorted(orphan):
        md.append(f"| {k} | {orphan[k]} | {check(orphan[k] == 0, 'orphan ' + k)} |")
    md.append("\n## 2. Chronology and consistency (must all be 0)\n")
    md.append("| Rule | Violations | Check |\n|---|---:|---|")
    for k in sorted(chron):
        md.append(f"| {k} | {chron[k]} | {check(chron[k] == 0, k)} |")

    # ------------------------------------------------------------------ cohort
    md.append("\n## 3. Cohort\n")
    grp = Counter(p["group"] for p in patients.values() if p["mrn"] < "TM-00090000")
    tot = sum(grp.values())
    md.append("| Primary diagnosis | Patients | Share | Target |\n|---|---:|---:|---:|")
    tgt = dict(zip(R.GROUPS, R.GROUP_WEIGHTS))
    for g in R.GROUPS:
        share = 100 * grp[g] / tot
        md.append(f"| {g} | {grp[g]:,} | {share:.1f}% | {tgt[g]}% {check(abs(share - tgt[g]) < 1.5 or tot < 5000, 'group mix ' + g)} |")
    reg = [p for p in patients.values() if p["mrn"] < "TM-00090000"]
    age = lambda p: (as_of - date.fromisoformat(p["dob"])).days / 365.25
    md.append(f"\nAge (regular patients): mean {statistics.mean(age(p) for p in reg):.1f}, p5 {pct([age(p) for p in reg], 5):.0f}, "
              f"p50 {pct([age(p) for p in reg], 50):.0f}, p95 {pct([age(p) for p in reg], 95):.0f}. "
              f"Sex: " + ", ".join(f"{k} {100 * v / len(reg):.1f}%" for k, v in Counter(p['sex'] for p in reg).most_common()) + ". "
              f"Race: " + ", ".join(f"{k} {100 * v / len(reg):.1f}%" for k, v in Counter(p['race'] for p in reg).most_common()) + ". "
              f"Deceased: {100 * sum(p['dead'] for p in reg) / len(reg):.2f}%.\n")
    md.append(f"Distinct display names: {len({p['name'] for p in reg}):,} of {len(reg):,} patients (names intentionally repeat).\n")

    # ------------------------------------------------------------------ skew
    md.append("## 4. Skew and cardinality\n")
    evs = sorted((ev_count.get(p, 0) for p in patients), reverse=True)
    encs = sorted((len(enc_by_p.get(p, [])) for p in patients), reverse=True)
    top = max(1, len(evs) // 100)
    top_share = 100 * sum(evs[:top]) / sum(evs)
    le5 = 100 * sum(1 for v in evs if v <= 5) / len(evs)
    md.append("| Measure | Value | Target | Check |\n|---|---:|---|---|")
    md.append(f"| Events per patient: mean / median / max | {statistics.mean(evs):.1f} / {statistics.median(evs):.0f} / {evs[0]} | mean 20 | |")
    md.append(f"| Encounters per patient: mean / median / max | {statistics.mean(encs):.1f} / {statistics.median(encs):.0f} / {encs[0]} | mean 5 | |")
    md.append(f"| Top 1% of patients' share of events | {top_share:.1f}% | ≥ 6% | {check(top_share >= 6 or len(evs) < 5000, 'top 1% share')} |")
    md.append(f"| Patients with ≤ 5 events | {le5:.1f}% | ≥ 25% | {check(le5 >= 25 or len(evs) < 5000, 'low-activity share')} |")
    md.append(f"| Patients with no encounter | {sum(1 for p in patients if p not in enc_by_p)} | 0 | {check(all(p in enc_by_p for p in patients), 'patient without encounter')} |")
    fshare = 100 * max(fac_enc.values()) / sum(fac_enc.values())
    pv = sorted(prov_enc.values(), reverse=True)
    pshare = 100 * sum(pv[:max(1, len(pv) // 20)]) / sum(pv)
    md.append(f"| Largest facility's share of encounters | {fshare:.1f}% | 20–30% | |")
    md.append(f"| Top 5% of providers' share of encounters | {pshare:.1f}% | skewed | |")
    tgt_mix = {"LAB": 50, "VITAL": 15, "MEDICATION": 14, "DIAGNOSIS": 8, "PROCEDURE": 7, "ASSESSMENT": 6}
    md.append("\n| Event type | Share | Target |\n|---|---:|---:|")
    for k, v in sorted(types.items(), key=lambda kv: -kv[1]):
        md.append(f"| {k} | {100 * v / n_ev:.1f}% | {tgt_mix.get(k, '-')}% |")
    md.append("")

    # ------------------------------------------------------------------ labs
    md.append("## 5. Laboratory and assessment values\n")
    md.append("| Code | Unit | n | p5 | median | p95 |\n|---|---|---:|---:|---:|---:|")
    for c in list(R.KEY_LABS) + ["LDH", "ECOG", "BP_SYS", "BP_DIA", "HR", "TEMP"]:
        v = labvals.get(c, [])
        if v:
            md.append(f"| {c} | {R.LAB_UNITS[c]} | {len(v):,} | {pct(v, 5):.2f} | {pct(v, 50):.2f} | {pct(v, 95):.2f} |")
    ec = Counter(v[1] for v in latest_ecog.values())
    md.append("\nLatest ECOG per patient: " + ", ".join(f"{k}: {100 * ec[k] / sum(ec.values()):.0f}%" for k in sorted(ec)) + " (target 0:20 1:40 2:25 3:10 4:5, drifting with disease course).\n")

    # ------------------------------------------------------------------ genomics
    md.append("## 6. Genomics (latest result per patient and gene, among tested)\n")
    md.append("| Gene | AML positive | AML target | MDS positive | Other positive |\n|---|---:|---:|---:|---:|")
    for gene in R.GENES:
        cells = {}
        for g in ("AML", "MDS", "Other-all"):
            pos = tested = 0
            for (pid, gn), (dt, res) in gen_latest.items():
                if gn != gene or res == "Indeterminate" or pid >= 90000:
                    continue
                grp_ = patients[pid]["group"]
                if (g == "Other-all" and grp_ in ("AML", "MDS")) or (g != "Other-all" and grp_ != g):
                    continue
                tested += 1
                pos += res == "Positive"
            cells[g] = (100 * pos / tested, tested) if tested else (None, 0)
        tgt_ = R.GENE_PREVALENCE["AML"][gene] * 100
        ok = tot < 5000 or abs(cells["AML"][0] - tgt_) < 3
        fmt = lambda c: "not in panel" if c[0] is None else f"{c[0]:.1f}%"
        md.append(f"| {gene} | {fmt(cells['AML'])} (n={cells['AML'][1]:,}) | {tgt_:.0f}% {check(ok, 'gene prevalence ' + gene)} | {fmt(cells['MDS'])} | {fmt(cells['Other-all'])} |")
    aml = [p for p, v in patients.items() if v["group"] == "AML" and p < 90000]
    md.append(f"\nAML patients with a CNS-disease code: {100 * sum(p in cns for p in aml) / len(aml):.1f}% (target ≈3%); "
              f"with a prior allogeneic transplant: {100 * sum(p in allo for p in aml) / len(aml):.1f}% (target ≈8%).\n")

    # ------------------------------------------------------------------ timing
    md.append("## 7. Timing\n")
    wk = sum(enc_wd[i] for i in range(5)) / sum(enc_wd.values())
    md.append(f"Weekday share of all encounters: {100 * wk:.1f}% (target ≈ 88–92%; emergency and inpatient run 7 days).\n")
    md.append("| Encounter type | Peak hours | Share 00:00–05:59 |\n|---|---|---:|")
    for t in R.ENCOUNTER_TYPES:
        h = enc_hours[t]
        n = sum(h.values()) or 1
        peaks = ", ".join(f"{k:02d}h" for k, _ in h.most_common(3))
        md.append(f"| {t} | {peaks} | {100 * sum(h[i] for i in range(6)) / n:.1f}% |")
    by_year = Counter()
    for m, v in enc_month.items():
        by_year[m[:4]] += v
    md.append("\nEncounters per year: " + ", ".join(f"{k}: {v:,}" for k, v in sorted(by_year.items())) + ".\n")

    # ------------------------------------------------------------------ data quality / freshness
    md.append("## 8. Evidence freshness and data-quality defects (AML patients)\n")
    def fresh(pid, lab, days=30):
        t = latest_lab.get((pid, lab))
        return t is not None and (as_of - date.fromisoformat(t[:10])).days <= days
    md.append("| Measure | Value |\n|---|---:|")
    for lab in ("CREATININE", "BILIRUBIN", "PLATELETS"):
        md.append(f"| AML patients with no {lab} on record | {100 * sum((p, lab) not in latest_lab for p in aml) / len(aml):.1f}% (≈ 9% injected as a defect; the rest never had that panel drawn) |")
    md.append(f"| AML patients with all 7 key labs within 30 days of as-of | {100 * sum(all(fresh(p, l) for l in R.KEY_LABS) for p in aml) / len(aml):.1f}% |")
    md.append(f"| AML patients with an ECOG within 90 days of as-of | {100 * sum(p in latest_ecog and (as_of - date.fromisoformat(latest_ecog[p][0][:10])).days <= 90 for p in aml) / len(aml):.1f}% |")
    md.append(f"| AML patients never tested for FLT3 | {100 * sum((p, 'FLT3') not in gen_latest for p in aml) / len(aml):.1f}% (≈ 10% injected as a defect) |\n")

    # ------------------------------------------------------------------ screening
    md.append("## 9. Computed screenings\n")
    md.append(f"{len(sr):,} screenings over {len(trials)} trials, computed by `app/eligibility.py` (`{man['engine_version']}`) from each patient's own records. "
              "Status: " + ", ".join(f"{k} {v:,} ({100 * v / len(sr):.1f}%)" for k, v in status.most_common()) + ".\n")
    a204 = {k: v for k, v in crit_res.items() if k[0] == 1}
    if a204:
        tx = {int(r[ix["criterion_id"]]): r[ix["criterion_text"]] for ix, r in rows(d, "eligibility_criterion") if int(r[ix["trial_id"]]) == 1}
        md.append("AML-204 per-criterion results across its screened patients:\n")
        md.append("| Criterion | PASS | FAIL | UNKNOWN |\n|---|---:|---:|---:|")
        for (t, cid), c in sorted(a204.items(), key=lambda kv: kv[0][1]):
            n = sum(c.values())
            md.append(f"| {tx[cid]} | {100 * c['PASS'] / n:.0f}% | {100 * c['FAIL'] / n:.0f}% | {100 * c['UNKNOWN'] / n:.0f}% |")
        md.append("")

    # ------------------------------------------------------------------ curated
    md.append("## 10. Curated ground-truth patients (AML-204)\n")
    exp = json.loads((d / "expected_outcomes.json").read_text())
    by_pt = {v[0]: sid for sid, v in sr.items() if v[1] == 1}
    md.append("| Patient | Name | Scenario | Expected | Actual | Check |\n|---|---|---|---|---|---|")
    for pid, info in exp["patients"].items():
        sid = by_pt.get(int(pid))
        got = [r for _, r in sorted(se.get(sid, []))]
        md.append(f"| {pid} | {info['name']} | {info['scenario']} | {' '.join(x[0] for x in info['expected'])} | {' '.join(x[0] for x in got)} | "
                  f"{check(got == info['expected'], 'curated ' + pid)} |")
    md.append("\n(P = PASS, F = FAIL, U = UNKNOWN, in criterion order c1–c7.)\n")
    md.append("## Result\n")
    md.append("All hard checks passed." if not fails else "**Failed checks:** " + "; ".join(fails))
    return "\n".join(md) + "\n", fails


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=str(ROOT / "data_pipeline" / "output"))
    ap.add_argument("--report", default=str(ROOT / "docs" / "DATA-PROFILE.md"))
    a = ap.parse_args()
    text, fails = profile(a.dir)
    Path(a.report).write_text(text, encoding="utf-8")
    print(text)
    print(f"Report written to {a.report}")
    if fails:
        raise SystemExit(f"{len(fails)} hard check(s) failed: " + "; ".join(fails))


if __name__ == "__main__":
    main()
