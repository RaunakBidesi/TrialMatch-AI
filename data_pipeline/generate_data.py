#!/usr/bin/env python3
"""Generate the reproducible synthetic EHR dataset for TrialMatch AI (see docs/DATA-SPEC.md).

Patient-first: each patient gets a latent profile (diagnosis, genomics, organ function, ECOG,
activity level); encounters, events, genomics and notes are derived from it, then a data-quality
layer removes/ages/contradicts some facts. Screening results are computed by the real rule
engine (app/eligibility.py) over each patient's emitted records, not sampled at random.

    python data_pipeline/generate_data.py [--scale 0.01] [--out DIR] [--force]
"""
from __future__ import annotations
import argparse, csv, json, math, random, sys
from bisect import bisect_right
from datetime import datetime, timedelta, date
from itertools import accumulate
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "data_pipeline"))
from datagen import reference as R, curated as CUR, trials as TR          # noqa: E402
from datagen.alloc import allocate                                         # noqa: E402
from datagen.notes import make_note                                        # noqa: E402
from app.evidence import build_evidence, criterion_from_row                # noqa: E402
from app.eligibility import evaluate, VERSION as ENGINE_VERSION            # noqa: E402

AS_OF_END = datetime(R.AS_OF.year, R.AS_OF.month, R.AS_OF.day, 23, 59, 59)
SEP = "\x1f"


def iso(dt):
    return dt.isoformat(" ")


def cum(weights):
    return list(accumulate(weights))


def pick(rng, items, cw):
    return items[min(bisect_right(cw, rng.random() * cw[-1]), len(items) - 1)]


HOUR_CW = {t: cum(w) for t, w in R.HOUR_WEIGHTS.items()}


def rand_dt(rng, day, etype):
    h = pick(rng, range(24), HOUR_CW[etype])
    return datetime(day.year, day.month, day.day, h, rng.randrange(60), rng.randrange(60))


def write_csv(out, table, rows):
    path = out / f"{table}.csv"
    n = 0
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(R.COLUMNS[table])
        for row in rows:
            w.writerow(row)
            n += 1
    print(f"  wrote {table:22} {n:>9,} rows", flush=True)
    return n


# ----------------------------------------------------------------------------- reference data
def build_reference(rng, counts):
    nf, npv = counts["facility"], counts["provider"]
    fw = [1.0 / (i ** 1.1) for i in range(1, nf + 1)]
    fcw = cum(fw)
    facilities = []
    for i in range(1, nf + 1):
        city, state = R.CITIES[(i - 1) % len(R.CITIES)]
        facilities.append([i, f"{R.FACILITY_NAMES[(i - 1) % len(R.FACILITY_NAMES)]} {i}",
                           "Academic Medical Center" if i % 2 else "Research Hospital", city, state,
                           f"{7000 + (i % 9000):05d}", "2021-06-01 00:00:00"])
    order = list(range(1, npv + 1))
    rng.shuffle(order)
    pw = {pid: 1.0 / (rank ** 0.9) for rank, pid in enumerate(order, 1)}
    providers, by_fac, onc_by_fac = [], {}, {}
    for pid in range(1, npv + 1):
        fid = pick(rng, range(1, nf + 1), fcw)
        spec = rng.choices(R.SPECIALTIES, R.SPECIALTY_WEIGHTS)[0]
        providers.append([pid, fid, f"Provider {pid}", spec, f"{1000000000 + pid:010d}", "2021-06-01 00:00:00"])
        by_fac.setdefault(fid, []).append(pid)
        if spec in R.ONC_SPECIALTIES:
            onc_by_fac.setdefault(fid, []).append(pid)
    all_ids = list(range(1, npv + 1))
    ref = {"fcw": fcw, "nf": nf, "pw": pw, "all_cw": cum([pw[p] for p in all_ids]), "all_ids": all_ids,
           "by_fac": {f: (v, cum([pw[p] for p in v])) for f, v in by_fac.items()},
           "onc_by_fac": {f: (v, cum([pw[p] for p in v])) for f, v in onc_by_fac.items()}}
    return facilities, providers, ref


def provider_at(rng, ref, fid, onc=False):
    pool = (ref["onc_by_fac"] if onc else ref["by_fac"]).get(fid)
    if pool:
        return pick(rng, pool[0], pool[1])
    return pick(rng, ref["all_ids"], ref["all_cw"])


# ----------------------------------------------------------------------------- patient profiles
def person_name(rng, sex, race, eth):
    hisp = eth.startswith("Hispanic")
    if sex == "Male":
        first = rng.choice(R.FIRST_HISPANIC_M if hisp and rng.random() < .6 else R.FIRST_ASIAN if race == "Asian" and rng.random() < .35 else R.FIRST_M)
    elif sex == "Female":
        first = rng.choice(R.FIRST_HISPANIC_F if hisp and rng.random() < .6 else R.FIRST_ASIAN if race == "Asian" and rng.random() < .35 else R.FIRST_F)
    else:
        first = rng.choice(R.FIRST_X)
    pool = R.LAST_BY_GROUP["Hispanic"] if hisp and rng.random() < .75 else R.LAST_BY_GROUP[race]
    mid = f" {rng.choice('ABCDEFGHJKLMNPRSTW')}." if rng.random() < .7 else ""
    return f"{first}{mid} {rng.choice(pool)}"


def make_base(rng, P):
    age, aml = P["age"], P["group"] == "AML"
    g = rng.gauss
    cr = math.exp(g(math.log(1.1 + 0.1 * max(0, (age - 60) / 10)), .35)) * (1.1 if aml else 1)
    z = g(0, 1)
    ast = math.exp(math.log(30) + .6 * (.7 * z + .714 * g(0, 1)))
    alt = math.exp(math.log(30) + .6 * (.7 * z + .714 * g(0, 1)))
    if aml:
        u = rng.random()
        wbc = math.exp(g(math.log(40), .6)) if u < .35 else math.exp(g(math.log(2), .5)) if u < .75 else math.exp(g(math.log(8), .5))
        plt = math.exp(g(math.log(55), .6))
    else:
        wbc, plt = math.exp(g(math.log(8), .7)), math.exp(g(math.log(150), .5))
    return {"CREATININE": cr, "BILIRUBIN": math.exp(g(math.log(1.0), .5)), "AST": ast, "ALT": alt,
            "LDH": math.exp(g(math.log(200), .5)) * (1.8 if aml else 1), "HEMOGLOBIN": max(4.0, g(10.5 - (1 if aml else 0), 2.0)),
            "WBC": wbc, "PLATELETS": plt, "BP_SYS": g(125, 18), "BP_DIA": g(78, 10), "HR": g(78, 12), "TEMP": g(98.2, .5)}


NOISE = {"CREATININE": .12, "BILIRUBIN": .2, "AST": .2, "ALT": .2, "LDH": .15, "WBC": .25, "PLATELETS": .2}
ROUND = {"CREATININE": 2, "BILIRUBIN": 1, "AST": 0, "ALT": 0, "LDH": 0, "HEMOGLOBIN": 1, "WBC": 1, "PLATELETS": 0,
         "BP_SYS": 0, "BP_DIA": 0, "HR": 0, "TEMP": 1}


def sample_value(rng, P, code, since_reg_days):
    b = P["base"][code]
    if code in NOISE:
        v = b * math.exp(rng.gauss(0, NOISE[code]))
    elif code == "HEMOGLOBIN":
        v = max(3.5, b + rng.gauss(0, .6))
    elif code in ("BP_SYS", "BP_DIA"):
        v = b + rng.gauss(0, 6)
    elif code == "HR":
        v = b + rng.gauss(0, 5)
    else:
        v = b + rng.gauss(0, .6)
    if P["group"] == "AML" and P["status"] != "remission" and since_reg_days < 90:   # induction nadir
        v *= {"PLATELETS": .6, "WBC": .5}.get(code, 1)
        if code == "HEMOGLOBIN":
            v -= .6
    return round(v, ROUND[code]) if ROUND[code] else int(round(v))


def omit_labs(rng):
    """Labs never recorded for a patient. Missingness is mostly by panel (a whole metabolic panel not
    drawn) plus occasional single missing tests: about 9% of patients lack any given lab."""
    out = list(R.CMP) if rng.random() < .06 else []
    out += [c for c in R.KEY_LABS if c not in out and rng.random() < .03]
    return out


def make_profile(rng, pid, reg_day, spec=None):
    """Latent profile. spec is a curated.CURATED entry (or None)."""
    P = {"pid": pid, "curated": spec is not None}
    P["group"] = "AML" if spec else rng.choices(R.GROUPS, R.GROUP_WEIGHTS)[0]
    g = P["group"]
    if spec:
        P["dob"] = spec["dob"]
        P["age"] = R.AS_OF.year - spec["dob"].year - ((R.AS_OF.month, R.AS_OF.day) < (spec["dob"].month, spec["dob"].day))
        P["sex"], P["race"] = spec["sex"], spec["race"]
        P["eth"] = spec.get("eth", "Not Hispanic or Latino")
        P["name"] = spec["name"]
    else:
        age = rng.gauss(65, 12) if g == "AML" else (rng.gauss(30, 9) if rng.random() < .45 else rng.gauss(65, 10)) if g == "ALL" else rng.gauss(62, 14)
        P["age"] = int(max(18, min(95, round(age))))
        month, day = rng.randint(1, 12), rng.randint(1, 28)
        # birth year chosen so the integer age at the as-of date is exactly P["age"]
        year = R.AS_OF.year - P["age"] - (1 if (month, day) > (R.AS_OF.month, R.AS_OF.day) else 0)
        P["dob"] = date(year, month, day)
        P["sex"] = rng.choices(R.SEXES, R.SEX_WEIGHTS)[0]
        P["race"] = rng.choices(R.RACES, R.RACE_WEIGHTS)[0]
        P["eth"] = rng.choices(R.ETHNICITIES, R.ETHNICITY_WEIGHTS)[0]
        P["name"] = person_name(rng, P["sex"], P["race"], P["eth"])
    P["zip"] = f"{7000 + rng.randrange(9000):05d}"
    P["reg_day"] = reg_day
    P["status"] = (spec and "active") or (rng.choices(["active", "relapsed", "remission"], [60, 25, 15])[0] if g == "AML" else None)
    # genomic truth
    prev = R.GENE_PREVALENCE.get(g)
    truth = {}
    for gene in R.GENES:
        p = prev[gene] if prev else R.OTHER_GENE_PREVALENCE
        pos = rng.random() < p
        truth[gene] = ("Positive", rng.choice(R.POSITIVE_VARIANTS[gene])) if pos else ("Negative", "wild-type")
    P["cns"] = rng.random() < (.03 if g == "AML" else .005)
    P["allo"] = rng.random() < {"AML": .08, "MDS": .05}.get(g, .01)
    P["ecog0"] = rng.choices([0, 1, 2, 3, 4], [20, 40, 25, 10, 5])[0]
    P["quality"] = {"omit": omit_labs(rng), "stale_days": rng.randrange(35, 300) if rng.random() < .15 else None,
                    "no_flt3": g in ("AML", "MDS") and rng.random() < .10,
                    "no_gene": [x for x in R.GENES if x != "FLT3" and rng.random() < .05],
                    "no_ecog": rng.random() < .08, "conflict": (not P["cns"]) and rng.random() < (.02 if g == "AML" else .005),
                    "cns_code_missing": P["cns"] and rng.random() < .15}
    P["fixed"], P["ecog_stale"], P["meds_fixed"] = {}, False, None
    if spec:
        truth["FLT3"], truth["NPM1"] = spec["flt3"], (spec["npm1"], "NPM1 type A (c.860_863dup)" if spec["npm1"] == "Positive" else "wild-type")
        P["cns"], P["allo"], P["ecog0"] = spec.get("cns", False), spec.get("allo", False), spec["ecog"]
        P["quality"] = {"omit": list(spec.get("omit", [])), "stale_days": None, "no_flt3": False, "no_gene": [], "no_ecog": False,
                        "conflict": spec.get("conflict", False), "cns_code_missing": False}
        P["fixed"], P["ecog_stale"], P["meds_fixed"] = spec["fixed"], spec.get("ecog_stale", False), spec["meds"]
    P["truth"] = truth
    P["base"] = make_base(rng, P)
    if spec:
        P["base"].update({k: v for k, v in spec["fixed"].items()})
    P["meds"] = P["meds_fixed"] or rng.sample(R.MEDS[g], k=min(len(R.MEDS[g]), rng.randint(1, 3)))
    P["comorbid"] = rng.sample(R.COMORBID_DX, k=rng.choice([0, 0, 1, 1, 2, 3]))
    return P


# ----------------------------------------------------------------------------- encounters
def plan_encounters(rng, P, n, ref):
    """Visit datetimes/types for one patient. Returns list of tuples in time order."""
    first, end = P["first_dt"], P["end_dt"]
    span = max(0, (end.date() - first.date()).days)
    w = R.ENC_TYPE_WEIGHTS["AML" if P["group"] == "AML" else "other"]
    cw = cum(w)
    days = [0] + [None] * (n - 1)
    for k in range(1, n - 1):
        for _ in range(3):
            d = int(span * (rng.random() ** 1.4))
            m = (first.date() + timedelta(days=d)).month
            if m in (12, 1, 2) or rng.random() < .93:
                break
        days[k] = d
    if n > 1:
        days[n - 1] = span
    days.sort()
    visits = []
    for k, d in enumerate(days):
        last = k == n - 1
        etype = ("Outpatient" if k == 0 or (last and P["curated"])             # curated: final visit is a clinic visit
                 else "Inpatient" if (last and P["deceased"])
                 else rng.choices(["Outpatient", "Inpatient", "Lab", "Emergency"], [75, 10, 10, 5])[0] if (last and P["active"])
                 else pick(rng, R.ENCOUNTER_TYPES, cw))
        day = first.date() + timedelta(days=d)
        if rng.random() > R.WEEKEND_KEEP[etype] and day.weekday() >= 5:
            day -= timedelta(days=day.weekday() - 4)          # back to Friday
            if day < first.date():
                day += timedelta(days=3)                      # or forward to Monday
        day = min(max(day, first.date()), end.date())
        dt = first if k == 0 else rand_dt(rng, day, etype)
        dt = min(max(dt, first), AS_OF_END)
        visits.append([dt, etype])
    visits.sort(key=lambda v: v[0])
    out = []
    for k, (dt, etype) in enumerate(visits):
        adm = "Emergency" if etype == "Emergency" else rng.choice(["Referral", "Transfer", "Emergency"]) if etype == "Inpatient" else ("Referral" if k == 0 else "Scheduled")
        if P["deceased"] and k == len(visits) - 1:
            disc = "Expired"
        elif etype in ("Inpatient", "Emergency"):
            disc = rng.choices(["Home", "Admitted", "Transferred", "Unknown"], [60, 20, 10, 10])[0]
        else:
            disc = "Home"
        fid = P["fac"] if rng.random() < .88 else pick(rng, range(1, ref["nf"] + 1), ref["fcw"])
        prov = P["prov"] if (fid == P["fac"] and rng.random() < .75) else provider_at(rng, ref, fid)
        out.append((dt, etype, adm, disc, fid, prov))
    return out


# ----------------------------------------------------------------------------- per-patient records
def gen_patient_records(rng, P, encs, E, n_notes, as_of_dt):
    """encs: list of (enc_id, dt, etype, fac, prov). Returns (events, genomics, notes) as dict lists."""
    q = P["quality"]
    g = P["group"]
    n = len(encs)
    first_dt, last = encs[0][1], encs[-1][1]
    status = P["status"]
    active = P["active"]
    cands = []                                           # (prio, rnd, dict)

    def add(prio, k, dt, etype, **kw):
        cands.append((prio, rng.random(), {"dt": dt, "type": etype, "k": k, **kw}))

    def evdt(k):
        dt = encs[k][1]
        off = dt - timedelta(minutes=rng.randrange(0, 60))
        return off if off.date() == dt.date() else dt

    # --- ECOG trajectory
    ecog, ecogs = P["ecog0"], []
    for k in range(n):
        if rng.random() < .12:
            worse = P["deceased"] and k > n * .6
            ecog = min(4, ecog + 1) if (rng.random() < (.6 if worse else .35)) else max(0, ecog - 1)
        ecogs.append(ecog)
    if P["fixed"]:
        ecogs[-1] = P["ecog0"]
    # ground truth for data_pipeline/evaluate_accuracy.py (records state only; no random draws)
    P["ecog_now"], P["since_last"] = ecogs[-1], (last.date() - first_dt.date()).days
    # --- diagnoses
    dx0 = R.GROUP_DX[g]
    add(0, 0, evdt(0), "DIAGNOSIS", dx=dx0)
    if g == "AML" and status in ("remission", "relapsed"):
        k = min(n - 1, max(1, n // 2 + rng.randrange(0, max(1, n // 2))))
        add(0, k, evdt(k), "DIAGNOSIS", dx=R.AML_STATUS_CODE[status])
    if P["cns"] and not q["cns_code_missing"]:
        k = min(n - 1, 1 if n > 1 else 0)
        add(0, k, evdt(k), "DIAGNOSIS", dx=R.CNS_CODE)
        add(1, k, evdt(k), "PROCEDURE", proc="PROC-LUMBAR-PUNCTURE")
    if P["allo"]:
        k = min(n - 1, max(1, n // 3))
        add(0, k, evdt(k), "PROCEDURE", proc=R.ALLO_PROC)
    add(1, 0, evdt(0), "PROCEDURE", proc="PROC-BM-BIOPSY")
    for code in P["comorbid"]:
        k = rng.randrange(n)
        add(1, k, evdt(k), "DIAGNOSIS", dx=code)
    for k in range(1, n):                                    # comorbidity follow-up codes on later visits
        if P["comorbid"] and rng.random() < .25:
            add(1, k, evdt(k), "DIAGNOSIS", dx=rng.choice(P["comorbid"]))

    # --- per-encounter content
    aml = g == "AML"
    p_cbc = {"Outpatient": .6 if aml else .35, "Lab": .85 if aml else .7, "Inpatient": .9 if aml else .85, "Emergency": .8 if aml else .7}
    for k, (eid, dt, etype, fac, prov) in enumerate(encs):
        since = (dt.date() - first_dt.date()).days
        final = k == n - 1
        if etype in p_cbc:
            if final or rng.random() < p_cbc[etype]:
                for code in R.CBC:
                    add(0 if (final and active) else 1, k, evdt(k), "LAB", lab=code, val=sample_value(rng, P, code, since))
            if final or rng.random() < p_cbc[etype] * .7:
                for code in R.CMP:
                    add(0 if (final and active) else 1, k, evdt(k), "LAB", lab=code, val=sample_value(rng, P, code, since))
            if rng.random() < (.12 if aml else .05):
                add(2, k, evdt(k), "LAB", lab="LDH", val=sample_value(rng, P, "LDH", since))
        if etype in ("Outpatient", "Inpatient", "Telehealth") and (rng.random() < (.5 if aml else .3) or final) and not q["no_ecog"]:
            if not (P["ecog_stale"] and (R.AS_OF - dt.date()).days < 120):
                add(0 if (final and active) else 1, k, evdt(k), "ASSESSMENT", lab="ECOG", val=ecogs[k])
        if etype != "Telehealth" and rng.random() < .42:
            for code in R.VITALS:
                add(1, k, evdt(k), "VITAL", lab=code, val=sample_value(rng, P, code, since))
            if etype in ("Inpatient", "Emergency"):
                add(1, k, evdt(k), "VITAL", lab="TEMP", val=sample_value(rng, P, "TEMP", since))
        if k > 0 and rng.random() < (.7 if aml else .45):
            add(1, k, evdt(k), "MEDICATION", med=rng.choice(P["meds"]))
            if aml and rng.random() < .5:
                add(1, k, evdt(k), "MEDICATION", med=rng.choice(P["meds"]))
        if rng.random() < .36:
            add(1, k, evdt(k), "PROCEDURE", proc=rng.choice(R.PROCEDURES[2:]))

    # --- curated: force latest values at the final visit
    if P["fixed"]:
        fixed_dt = evdt(n - 1)
        cands = [c for c in cands if not (c[2]["type"] == "LAB" and c[2]["k"] == n - 1 and c[2]["lab"] in P["fixed"])]
        for code, v in P["fixed"].items():
            add(0, n - 1, fixed_dt, "LAB", lab=code, val=v)

    # --- data-quality layer
    stale = (R.AS_OF - timedelta(days=q["stale_days"])) if q["stale_days"] else None
    keep = []
    for prio, rnd, e in cands:
        if e["type"] == "LAB" and (e["lab"] in q["omit"] or (stale and e["dt"].date() > stale)):
            continue
        keep.append((prio, rnd, e))
    cands = keep
    # --- reconcile to exactly E events: drop least important first, pad with vitals/repeat labs
    if len(cands) > E:
        cands.sort(key=lambda c: (-c[0], c[1]))
        drop = len(cands) - E
        cands = [c for i, c in enumerate(cands) if i >= drop or c[0] == 0]
        if len(cands) > E:                                  # only critical events remain: thin them
            cands.sort(key=lambda c: c[1])
            cands = cands[len(cands) - E:]
    while len(cands) < E:
        k = rng.randrange(n)
        since = (encs[k][1].date() - first_dt.date()).days
        r = rng.random()
        if r < .35 and encs[k][2] != "Telehealth":
            code = rng.choice(R.VITALS)
            add(2, k, evdt(k), "VITAL", lab=code, val=sample_value(rng, P, code, since))
        elif r < .8:
            add(1, k, evdt(k), "MEDICATION", med=rng.choice(P["meds"]))
        else:
            code = rng.choice([c for c in R.KEY_LABS if c not in q["omit"]] or ["WBC"])
            if stale and encs[k][1].date() > stale:
                continue
            add(1, k, evdt(k), "LAB", lab=code, val=sample_value(rng, P, code, since))
    events = [c[2] for c in cands]
    events.sort(key=lambda e: (e["dt"], e["type"], e.get("lab", ""), e.get("dx", ""), e.get("med", ""), e.get("proc", "")))
    # implausible measurement errors (decimal/unit slips), very rare, never on curated patients
    if not P["curated"]:
        for e in events:
            if e["type"] == "LAB" and e["lab"] != "ECOG" and rng.random() < .002:
                e["val"] = round(e["val"] * 10, 1)
                P.setdefault("implausible", []).append(e["lab"])
    for i, e in enumerate(events):
        e["ref"] = P["pid"] * 1000 + i

    # --- genomics
    gen = []
    panel_dates = []
    if g == "AML" or g == "MDS" or rng.random() < .55:
        d0 = (first_dt + timedelta(days=rng.randint(1, 14))).date()
        base_day = datetime(d0.year, d0.month, d0.day, rng.randint(8, 16), rng.randrange(60), rng.randrange(60))
        panel_dates.append(min(base_day, last))
        if g == "AML" and rng.random() < .4:
            for _ in range(rng.choice([1, 1, 2])):
                d = panel_dates[0] + timedelta(days=rng.randint(60, 420))
                if d < last:
                    panel_dates.append(d.replace(hour=rng.randint(8, 16), minute=rng.randrange(60), second=rng.randrange(60)))
    genes = R.GENES if g == "AML" else R.MDS_PANEL if g == "MDS" else rng.sample(R.GENES, 3)
    genes = [x for x in genes if not (x == "FLT3" and q["no_flt3"]) and x not in q["no_gene"]]
    ttype = rng.choices(R.TEST_TYPES, R.TEST_TYPE_WEIGHTS)[0]
    lab = rng.choice(["Synthetic Lab A", "Synthetic Lab B"])
    for d in panel_dates:
        for gene in genes:
            res, var = P["truth"][gene]
            if not P["curated"] and rng.random() < .02:
                res, var = "Indeterminate", "unknown"
                P.setdefault("indeterminate", []).append(gene)
            gen.append({"dt": d, "gene": gene, "variant": var, "result": res, "test_type": ttype, "lab": lab})
    gen.sort(key=lambda x: (x["dt"], x["gene"]))
    for i, x in enumerate(gen):
        x["ref"] = P["pid"] * 100 + i

    # --- notes
    notes = []
    if n_notes:
        # which visits get a note: the last visit when a CNS fact must be documented, the first visit
        # (consultation), inpatient stays (discharge summaries), then random visits
        forced = [n - 1] if (q["conflict"] or P["cns"]) else []
        pref = [k for k in [0] + [k for k in range(n - 1, 0, -1) if encs[k][2] == "Inpatient"] if k not in forced]
        rest = [k for k in range(n) if k not in forced and k not in pref]
        rng.shuffle(rest)
        idx = sorted(set(forced + (pref + rest)[:max(0, n_notes - len(forced))]))
        series = {}
        for e in events:
            if e["type"] in ("LAB", "ASSESSMENT"):
                series.setdefault(e["lab"], []).append((e["dt"], e["val"]))
        panel0 = panel_dates[0] if panel_dates else None
        flt3_res = P["truth"]["FLT3"][0] if "FLT3" in genes and panel0 else None
        status_events = [(e["dt"], R.CODE_AML_STATUS[e["dx"]]) for e in events if e.get("dx") in R.CODE_AML_STATUS]
        cns_dt = next((e["dt"] for e in events if e.get("dx") == R.CNS_CODE), None)
        allo_dt = next((e["dt"] for e in events if e.get("proc") == R.ALLO_PROC), None)
        for j, k in enumerate(idx):
            eid, dt, etype, fac, prov = encs[k]
            ntype = "Consultation" if k == 0 else "Discharge Summary" if etype == "Inpatient" else rng.choice(["Progress Note", "Oncology Note"])
            labs = {}
            for code, s in series.items():
                prior = [v for (t, v) in s if t <= dt]
                labs[code] = prior[-1] if prior else None
            st = None
            for t, s in status_events:
                if t <= dt:
                    st = s
            flt3 = None if not flt3_res else ("pending" if dt < panel0 else "positive" if flt3_res == "Positive" else "negative" if flt3_res == "Negative" else None)
            style = None
            if P["cns"] and cns_dt and (dt >= cns_dt) and (rng.random() < .6 or k == n - 1):
                style = "confirmed"
            elif P["cns"] and q["cns_code_missing"] and (rng.random() < .6 or k == n - 1):
                style = "confirmed"
            elif q["conflict"] and (k == n - 1 or (k >= 2 and rng.random() < .5)):
                style = "conflict"
            elif rng.random() < .05:
                style = "negated"
            text = make_note(rng, P, ntype, labs, st, flt3, style, bool(allo_dt and dt >= allo_dt))
            ndt = dt + timedelta(minutes=rng.randrange(0, 180))
            ndt = ndt if ndt.date() == dt.date() and ndt <= AS_OF_END else dt
            notes.append({"dt": ndt, "type": ntype, "text": text, "created": ndt})
        notes.sort(key=lambda x: x["dt"])
        for i, x in enumerate(notes):
            x["ref"] = P["pid"] * 100 + i
    return events, gen, notes


TRUTH_LABS = ("CREATININE", "BILIRUBIN", "AST", "ALT", "PLATELETS", "WBC", "HEMOGLOBIN")


def truth_record(P):
    """The patient's latent state at the as-of date (plan1.1 S8a), before measurement noise, missingness and errors:
    true current labs = baseline with the same induction-nadir rule sample_value applies at the final visit
    (curated patients: their fixed values); ECOG = the trajectory's final value; plus the data-quality flags applied."""
    labs = {}
    for code in TRUTH_LABS:
        v = P["base"][code]
        if P["group"] == "AML" and P["status"] != "remission" and P["since_last"] < 90:
            v *= {"PLATELETS": .6, "WBC": .5}.get(code, 1)
            if code == "HEMOGLOBIN":
                v -= .6
        labs[code] = round(v, 4)
    labs.update({k: v for k, v in P["fixed"].items() if k in labs})
    q = P["quality"]
    return {"pid": P["pid"], "group": P["group"], "status": P["status"], "age": P["age"], "deceased": P["deceased"],
            "ecog_now": P["ecog_now"], "cns": P["cns"], "allo": P["allo"],
            "positive": sorted(g for g, (r, _) in P["truth"].items() if r == "Positive"), "labs": labs,
            "quality": {"omit": q["omit"], "stale_days": q["stale_days"], "no_flt3": q["no_flt3"], "no_gene": q["no_gene"],
                        "no_ecog": q["no_ecog"], "conflict": q["conflict"], "cns_code_missing": q["cns_code_missing"],
                        "ecog_stale": P["ecog_stale"], "implausible": P.get("implausible", []),
                        "indeterminate": P.get("indeterminate", [])}}


# ----------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(ROOT / "data_pipeline" / "output"))
    ap.add_argument("--seed", type=int, default=R.SEED)
    ap.add_argument("--scale", type=float, default=1.0, help="scale every row-count target (e.g. 0.01)")
    ap.add_argument("--force", action="store_true", help="overwrite existing CSV files")
    ap.add_argument("--truth", help="also write each patient's latent ground truth as JSON lines here (plan1.1 S8a)")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if not a.force and any((out / f"{t}.csv").exists() for t in R.COLUMNS):
        raise SystemExit("Refusing to overwrite existing CSVs. Move them or pass --force.")
    mins = {"facility": 5, "provider": 20, "patient": 300, "encounter": 900, "clinical_event": 4000, "clinical_note": 300,
            "trial": 4, "screening_result": 100, "app_user": 10}
    counts = {k: max(mins[k], int(v * a.scale)) for k, v in R.DEFAULTS.items()}
    rng = random.Random(a.seed)
    print(f"Generating (scale {a.scale}, seed {a.seed}, as-of {R.AS_OF}) -> {out}", flush=True)

    facilities, providers, ref = build_reference(rng, counts)
    trials, crit_rows = TR.make_trials(rng, counts["trial"])
    crit_ids = {}
    for i, c in enumerate(crit_rows, 1):
        c["criterion_id"] = i
        crit_ids.setdefault(c["trial_id"], []).append(c)
    trial_crit = {t: [criterion_from_row(c["structured_field"], c["operator"], c["value"], c["unit"], c["max_age_days"],
                                         c["criterion_id"], c["criterion_text"], c["criterion_type"].lower()) for c in cs]
                  for t, cs in crit_ids.items()}

    # ---- profiles
    N = counts["patient"]
    days_span = (R.AS_OF - R.START).days - 1
    reg_days = sorted(R.START + timedelta(days=int(days_span * (rng.random() ** .75))) for _ in range(N))
    profiles = []
    for i, d in enumerate(reg_days, 1):
        profiles.append(make_profile(random.Random(f"{a.seed}:{i}"), i, d))
    for spec in CUR.CURATED:
        reg = R.AS_OF - timedelta(days=300 if spec.get("ecog_stale") else rng.randint(120, 260))
        profiles.append(make_profile(random.Random(f"{a.seed}:{spec['pid']}"), spec["pid"], reg, spec))
    for P in profiles:
        prng = random.Random(f"{a.seed}:{P['pid']}:ctx")
        P["fac"] = pick(prng, range(1, ref["nf"] + 1), ref["fcw"])
        P["prov"] = provider_at(prng, ref, P["fac"], onc=True)
        spec_vis = P["curated"]
        P["first_dt"] = rand_dt(prng, P["reg_day"] + timedelta(days=(7 - P["reg_day"].weekday()) % 7 if P["reg_day"].weekday() >= 5 else 0), "Outpatient")
        P["first_dt"] = min(P["first_dt"], AS_OF_END)
        span = (R.AS_OF - P["first_dt"].date()).days
        P["deceased"] = (not spec_vis) and prng.random() < ({"AML": .03}.get(P["group"], .003) * (3 if P["status"] == "relapsed" else 1))
        P["active"] = spec_vis or (not P["deceased"] and prng.random() < .72)
        if spec_vis:
            P["end_dt"] = datetime.combine(R.AS_OF - timedelta(days=prng.randint(2, 9)), datetime.min.time()) + timedelta(hours=10, minutes=prng.randrange(60))
        elif P["deceased"]:
            P["end_dt"] = P["first_dt"] + timedelta(days=int(span * prng.uniform(.2, .95)))
        elif P["active"]:
            P["end_dt"] = max(P["first_dt"], AS_OF_END - timedelta(days=int(prng.expovariate(1 / 14))))
        else:
            P["end_dt"] = P["first_dt"] + timedelta(days=int(span * prng.uniform(.15, .9)))
        P["end_dt"] = min(max(P["end_dt"], P["first_dt"]), AS_OF_END)
        P["follow"] = (P["end_dt"].date() - P["first_dt"].date()).days

    reg = [P for P in profiles if not P["curated"]]
    cur = [P for P in profiles if P["curated"]]
    CUR_ENC, CUR_EV, CUR_NOTES = 12, 45, 5

    # ---- exact totals via skewed allocation
    arng = random.Random(f"{a.seed}:alloc")
    f = lambda P: .35 + .65 * min(P["follow"], 1200) / 1200
    enc_w = [arng.lognormvariate(0, 1.0) * R.ENC_MULT[P["group"]] * f(P) for P in reg]
    enc_lo = [3 if P["group"] == "AML" else 1 for P in reg]
    enc_hi = [max(lo, min(150, 1 + P["follow"] // 2)) for P, lo in zip(reg, enc_lo)]
    n_enc = allocate(enc_w, counts["encounter"] - CUR_ENC * len(cur), enc_lo, enc_hi, arng)
    ev_w = [ne * arng.lognormvariate(0, .55) * (R.EVENT_MULT[P["group"]] / R.ENC_MULT[P["group"]]) for P, ne in zip(reg, n_enc)]
    ev_lo = [max(12 if P["group"] == "AML" else 2, ne) for P, ne in zip(reg, n_enc)]
    ev_hi = [max(lo, 600) for lo in ev_lo]
    n_ev = allocate(ev_w, counts["clinical_event"] - CUR_EV * len(cur), ev_lo, ev_hi, arng)
    nt_w = [ne * (1.4 if P["group"] == "AML" else 1.0) * arng.lognormvariate(0, .4) for P, ne in zip(reg, n_enc)]
    nt_lo = [1 if P["quality"]["conflict"] or P["cns"] else 0 for P in reg]
    nt_hi = [max(lo, min(ne, 30)) for lo, ne in zip(nt_lo, n_enc)]
    n_notes = allocate(nt_w, counts["clinical_note"] - CUR_NOTES * len(cur), nt_lo, nt_hi, arng)
    for P, ne, ev, nn in zip(reg, n_enc, n_ev, n_notes):
        P["n_enc"], P["n_ev"], P["n_notes"] = ne, ev, nn
    for P in cur:
        P["n_enc"], P["n_ev"], P["n_notes"] = CUR_ENC, CUR_EV, CUR_NOTES

    # ---- encounters for everyone, then time-ordered ids
    print("planning encounters...", flush=True)
    enc_rows = []
    for P in profiles:
        erng = random.Random(f"{a.seed}:{P['pid']}:enc")
        for k, v in enumerate(plan_encounters(erng, P, P["n_enc"], ref)):
            enc_rows.append((iso(v[0]), P["pid"], k) + v[1:] + (v[0],))
    enc_rows.sort(key=lambda r: (r[0], r[1], r[2]))
    enc_by_pid = {}
    enc_out = []
    for eid, r in enumerate(enc_rows, 1):
        dt_s, pid, k, etype, adm, disc, fid, prov, dt = r
        enc_by_pid.setdefault(pid, []).append((eid, dt, etype, fid, prov))
        enc_out.append([eid, pid, dt_s, etype, adm, disc, fid, prov, dt_s])
    del enc_rows

    # ---- screening pairs (chosen from patient attributes up front)
    prng = random.Random(f"{a.seed}:pairs")
    by_group = {}
    for P in profiles:
        by_group.setdefault(P["group"], []).append(P)
    need_gene = {}
    for t in trials:
        for c in crit_ids[t["trial_id"]]:
            if c["structured_field"].endswith("_mutated") and c["value"] == "true":
                need_gene[t["trial_id"]] = c["structured_field"][:-8].upper()
    pairs = {}
    per_trial = max(1, counts["screening_result"] // len(trials))
    for t in trials:
        pool = by_group.get(t["group"], [])
        if not pool:
            continue
        gene = need_gene.get(t["trial_id"])
        pos = [P for P in pool if gene and P["truth"][gene][0] == "Positive"]
        for _ in range(per_trial):
            P = prng.choice(pos) if pos and prng.random() < .8 else prng.choice(pool)
            pairs.setdefault(P["pid"], set()).add(t["trial_id"])
    for P in cur:
        pairs.setdefault(P["pid"], set()).add(1)

    # ---- per-patient records
    print("generating patient records...", flush=True)
    shard_dir = out / "_shards"
    shard_dir.mkdir(exist_ok=True)
    shard_files = {}
    gen_rows, note_rows, patient_rows = [], [], []
    screenings = []                   # [screened_dt, pid, tid, [(crit_dict, result, ref)]]
    needed = {"E": set(), "G": set(), "N": set()}
    truth_fh = open(a.truth, "w", encoding="utf-8") if a.truth else None
    for done, P in enumerate(profiles, 1):
        pid = P["pid"]
        rrng = random.Random(f"{a.seed}:{pid}:rec")
        encs = enc_by_pid[pid]
        events, gen, notes = gen_patient_records(rrng, P, encs, P["n_ev"], P["n_notes"], AS_OF_END)
        if truth_fh:
            truth_fh.write(json.dumps(truth_record(P)) + "\n")
        enc_ix = {}
        for e in events:
            eid, _, _, _, prov = encs[e["k"]]
            key = e["dt"].strftime("%Y-%m")
            fh = shard_files.get(key)
            if fh is None:
                fh = shard_files[key] = open(shard_dir / f"ev_{key}.tmp", "w", encoding="utf-8", newline="")
            fh.write(SEP.join(map(str, (iso(e["dt"]), e["ref"], pid, e["type"], e.get("dx", ""), e.get("lab", ""),
                                        "" if e.get("val") is None else e["val"], e.get("med", ""), e.get("proc", ""), prov, eid))) + "\n")
        for x in gen:
            gen_rows.append((iso(x["dt"]), pid, x["ref"], x["gene"], x["variant"], x["result"], x["test_type"], x["lab"]))
        for x in notes:
            note_rows.append((iso(x["dt"]), pid, x["ref"], x["type"], x["text"]))
        patient_rows.append([pid, f"TM-{pid:08d}", P["name"], P["dob"].isoformat(), P["sex"], P["race"], P["eth"], P["zip"],
                             str(P["deceased"]).lower(), P["group"], iso(P["first_dt"])])
        if pid in pairs:
            ev = build_evidence(P["dob"], R.AS_OF,
                                [{"ref": e["ref"], "date": iso(e["dt"]), "dx": e.get("dx", ""), "lab": e.get("lab", ""),
                                  "value": e.get("val"), "proc": e.get("proc", "")} for e in events],
                                [{"ref": x["ref"], "date": iso(x["dt"]), "gene": x["gene"], "variant": x["variant"], "result": x["result"]} for x in gen],
                                [{"ref": x["ref"], "date": iso(x["dt"]), "text": x["text"]} for x in notes])
            for tid in sorted(pairs[pid]):
                crits = trial_crit[tid]
                res = evaluate({"evidence": ev}, {"criteria": crits}, R.AS_OF)
                items = []
                for c, r in zip(crits, res):
                    refinfo = ev.get(c["field"], {}).get("ref")
                    if refinfo and refinfo[1] is not None:
                        needed[refinfo[0][0]].add(refinfo[1])
                    items.append((c, r, refinfo))
                srng = random.Random(f"{a.seed}:{pid}:{tid}:scr")
                sdt = rand_dt(srng, R.AS_OF - timedelta(days=srng.randint(1, 60)), "Outpatient")
                screenings.append([iso(sdt), pid, tid, items])
        if done % 5000 == 0:
            print(f"  {done:,}/{len(profiles):,} patients", flush=True)
    for fh in shard_files.values():
        fh.close()

    # ---- finalize: time-ordered ids
    print("writing CSVs...", flush=True)
    write_csv(out, "facility", facilities)
    write_csv(out, "provider", providers)
    patient_rows.sort(key=lambda r: r[0])
    write_csv(out, "patient", patient_rows)
    write_csv(out, "encounter", enc_out)
    ev_id_of = {}
    eid = 0

    def event_rows():
        nonlocal eid
        for key in sorted(shard_files):
            path = shard_dir / f"ev_{key}.tmp"
            lines = [l.rstrip("\n").split(SEP) for l in path.open(encoding="utf-8")]
            lines.sort(key=lambda r: (r[0], int(r[1])))
            for r in lines:
                eid += 1
                if int(r[1]) in needed["E"]:
                    ev_id_of[int(r[1])] = eid
                yield [eid, r[2], r[0], r[3], r[4], r[5], r[6], r[7], r[8], r[9], r[10]]
            path.unlink()
    n_events = write_csv(out, "clinical_event", event_rows())
    shard_dir.rmdir()

    gen_rows.sort(key=lambda r: (r[0], r[1], r[3]))
    g_id_of = {}
    write_csv(out, "genomic_result", ([i, r[1], r[0], r[3], r[4], r[5], r[6], r[7], r[0]] for i, r in enumerate(gen_rows, 1)))
    for i, r in enumerate(gen_rows, 1):
        g_id_of[r[2]] = i
    note_rows.sort(key=lambda r: (r[0], r[1]))
    n_id_of = {}
    write_csv(out, "clinical_note", ([i, r[1], r[0], r[3], r[4], r[0]] for i, r in enumerate(note_rows, 1)))
    for i, r in enumerate(note_rows, 1):
        n_id_of[r[2]] = i

    write_csv(out, "trial", ([t["trial_id"], t["nct_id"], t["protocol_code"], t["title"], t["phase"], t["condition"], t["sponsor"],
                              t["start_date"], t["end_date"], t["status"], t["created_at"]] for t in trials))
    write_csv(out, "eligibility_criterion", ([c["criterion_id"], c["trial_id"], c["criterion_type"], c["criterion_text"], c["structured_field"],
                                              c["operator"], c["value"], c["unit"], c["max_age_days"], c["created_at"]] for c in crit_rows))

    screenings.sort(key=lambda s: (s[0], s[1], s[2]))
    source_type = {"E": "CLINICAL_EVENT", "G": "GENOMIC_RESULT", "N": "CLINICAL_NOTE", "P": "PATIENT"}
    stat_count = {"POTENTIAL_MATCH": 0, "REVIEW_REQUIRED": 0, "NOT_MATCH": 0}
    sr_rows, se_rows = [], []
    evid = 0
    for sid, (sdt, pid, tid, items) in enumerate(screenings, 1):
        statuses = [r["status"] for _, r, _ in items]
        status = "NOT_MATCH" if "FAIL" in statuses else "REVIEW_REQUIRED" if "UNKNOWN" in statuses else "POTENTIAL_MATCH"
        stat_count[status] += 1
        sr_rows.append([sid, pid, tid, f"{100 * statuses.count('PASS') / max(1, len(statuses)):.2f}", status, sdt, sdt, ENGINE_VERSION, R.AS_OF.isoformat()])
        for c, r, refinfo in items:
            evid += 1
            stype, sref = "ABSENT", ""
            if refinfo:
                stype = source_type[refinfo[0][0]]
                if refinfo[1] is not None:
                    sref = {"E": ev_id_of, "G": g_id_of, "N": n_id_of}[refinfo[0][0]][refinfo[1]]
                else:
                    sref = pid
            se_rows.append([evid, sid, c["id"], r["status"], r["detail"][:300], stype, sref, sdt])
    write_csv(out, "screening_result", sr_rows)
    write_csv(out, "screening_evidence", se_rows)
    users = []
    for i in range(1, counts["app_user"] + 1):
        users.append([i, rng.randint(1, counts["facility"]), f"Synthetic User {i}", f"user{i}@trialmatch.local",
                      "NOT_A_LOGIN_CREDENTIAL_HASH", rng.choice(["coordinator", "investigator", "admin"]), "2021-06-01 00:00:00"])
    write_csv(out, "app_user", users)

    manifest = {"seed": a.seed, "scale": a.scale, "as_of": R.AS_OF.isoformat(), "engine_version": ENGINE_VERSION,
                "counts": {"facility": len(facilities), "provider": len(providers), "patient": len(patient_rows), "encounter": len(enc_out),
                           "clinical_event": n_events, "clinical_note": len(note_rows), "genomic_result": len(gen_rows),
                           "trial": len(trials), "eligibility_criterion": len(crit_rows), "screening_result": len(sr_rows),
                           "screening_evidence": len(se_rows), "app_user": len(users)},
                "screening_status": stat_count,
                "curated_patient_ids": [c["pid"] for c in CUR.CURATED], "synthetic_only": True,
                "note": "All patient-level records, names and trial rows are synthetic. app_user password_hash is a placeholder and is not valid for application login."}
    if truth_fh:
        truth_fh.close()
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    (out / "expected_outcomes.json").write_text(json.dumps(
        {"trial_id": 1, "protocol_code": "AML-204", "criteria_order": [c["criterion_text"] for c in crit_ids[1]],
         "patients": {str(c["pid"]): {"name": c["name"], "scenario": c["scenario"], "expected": c["expected"]} for c in CUR.CURATED}}, indent=2) + "\n")
    print("\nDone. Synthetic data only; not real patient records.")


if __name__ == "__main__":
    main()
