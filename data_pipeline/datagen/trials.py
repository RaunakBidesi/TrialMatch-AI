"""Synthetic trials with structured, machine-evaluable eligibility criteria.

Convention: structured_field/operator/value always encode the condition a patient
must satisfy to PASS. criterion_type (INCLUSION/EXCLUSION) records the protocol's
intent; e.g. EXCLUSION "no prior allogeneic transplant" is stored as
prior_allogeneic_transplant eq false.
"""
from datetime import date, timedelta
from .reference import AS_OF, FRESHNESS

CONDITION_TEXT = {"AML": "Acute Myeloid Leukemia", "MDS": "Myelodysplastic Syndromes", "ALL": "Acute Lymphoblastic Leukemia",
                  "Lymphoma": "Lymphoma", "Multiple Myeloma": "Multiple Myeloma", "Other": "Hematologic Malignancy"}
COND_WEIGHTS = [("AML", 70), ("MDS", 10), ("ALL", 8), ("Lymphoma", 6), ("Multiple Myeloma", 4), ("Other", 2)]
PHASES = ["Phase 1", "Phase 1/2", "Phase 2", "Phase 3"]
PHASE_WEIGHTS = [15, 15, 45, 25]
STATUSES = ["RECRUITING", "NOT_YET_RECRUITING", "ACTIVE_NOT_RECRUITING", "COMPLETED"]
STATUS_WEIGHTS = [55, 10, 20, 15]
SPONSORS = ["Northeast Hematology Consortium", "Garden State Oncology Network", "Atlantic Cancer Trials Group",
            "Hudson Research Alliance", "Liberty Translational Medicine", "Delaware Valley Leukemia Collaborative",
            "Metropolitan Cancer Institute", "Rutgers Cancer Institute", "Tri-State Clinical Research", "Pinelands Oncology Partners"]
SETTINGS = ["Newly Diagnosed", "Relapsed or Refractory", "Maintenance After Remission", "Frontline Elderly", "High-Risk"]
APPROACHES = ["Targeted Therapy", "Combination Therapy", "Precision Medicine", "Hypomethylating Agent Combination",
              "Novel Inhibitor", "Immunotherapy", "Low-Intensity Regimen", "Intensified Induction"]

# curated first four trials (AML-204 and the three original demo protocols)
CURATED = [
    {"protocol_code": "AML-204", "title": "FLT3-Targeted Therapy in Newly Diagnosed AML", "phase": "Phase 2", "group": "AML",
     "status": "RECRUITING", "sponsor": "Rutgers Cancer Institute"},
    {"protocol_code": "AML-118", "title": "Combination Therapy for Relapsed AML", "phase": "Phase 3", "group": "AML",
     "status": "RECRUITING", "sponsor": "Atlantic Cancer Trials Group", "extra": [("disease_status", "eq", "relapsed")]},
    {"protocol_code": "HEM-032", "title": "Precision Medicine in Hematologic Malignancies", "phase": "Phase 1", "group": "MDS",
     "status": "RECRUITING", "sponsor": "Northeast Hematology Consortium"},
    {"protocol_code": "AML-077", "title": "Maintenance Study Following AML Remission", "phase": "Phase 2", "group": "AML",
     "status": "ACTIVE_NOT_RECRUITING", "sponsor": "Hudson Research Alliance", "extra": [("disease_status", "eq", "remission")]},
]

AML_204_CRITERIA = [
    ("INCLUSION", "Age 18 years or older", "age", "gte", "18", ""),
    ("INCLUSION", "Confirmed AML diagnosis", "diagnosis", "eq", "AML", ""),
    ("INCLUSION", "FLT3 mutation present", "flt3_mutated", "eq", "true", ""),
    ("INCLUSION", "Renal and hepatic function within protocol range", "organ_function", "eq", "true", ""),
    ("INCLUSION", "Performance status ECOG 0–2", "ecog", "range", "0-2", "score"),
    ("EXCLUSION", "No prior allogeneic transplant", "prior_allogeneic_transplant", "eq", "false", ""),
    ("EXCLUSION", "No active CNS disease", "active_cns_disease", "eq", "false", ""),
]


def _pick(rng, pairs):
    return rng.choices([p[0] for p in pairs], [p[1] for p in pairs])[0]


def _optional_pool(rng, group):
    """Criteria drawn at random for a trial: (type, text, field, op, value, unit)."""
    pool = []
    ecog = rng.choice([1, 2])
    pool.append(("INCLUSION", f"ECOG performance status 0–{ecog}", "ecog", "range", f"0-{ecog}", "score"))
    pool.append(("INCLUSION", "Renal and hepatic function within protocol range", "organ_function", "eq", "true", ""))
    cr = rng.choice(["1.5", "2.0"])
    pool.append(("INCLUSION", f"Serum creatinine ≤ {cr} mg/dL", "creatinine", "lte", cr, "mg/dL"))
    bi = rng.choice(["1.5", "2.0", "3.0"])
    pool.append(("INCLUSION", f"Total bilirubin ≤ {bi} mg/dL", "bilirubin", "lte", bi, "mg/dL"))
    tr = rng.choice(["100", "150"])
    pool.append(("INCLUSION", f"AST ≤ {tr} U/L", "ast", "lte", tr, "U/L"))
    pool.append(("INCLUSION", f"ALT ≤ {tr} U/L", "alt", "lte", tr, "U/L"))
    plt = rng.choice(["50", "75", "100"])
    pool.append(("INCLUSION", f"Platelet count ≥ {plt} K/uL", "platelets", "gte", plt, "K/uL"))
    wbc = rng.choice(["25", "50"])
    pool.append(("INCLUSION", f"WBC ≤ {wbc} K/uL at enrollment", "wbc", "lte", wbc, "K/uL"))
    pool.append(("INCLUSION", "Hemoglobin ≥ 8 g/dL", "hemoglobin", "gte", "8", "g/dL"))
    pool.append(("EXCLUSION", "No prior allogeneic transplant", "prior_allogeneic_transplant", "eq", "false", ""))
    pool.append(("EXCLUSION", "No active CNS disease", "active_cns_disease", "eq", "false", ""))
    if group in ("AML", "MDS"):
        gene = _pick(rng, [("flt3", 40), ("npm1", 20), ("idh1", 10), ("idh2", 15), ("tp53", 15)])
        if gene == "tp53" and rng.random() < 0.6:
            pool.append(("EXCLUSION", "No TP53 mutation", "tp53_mutated", "eq", "false", ""))
        else:
            pool.append(("INCLUSION", f"{gene.upper()} mutation present", f"{gene}_mutated", "eq", "true", ""))
    return pool


def make_trials(rng, n_trials):
    """Return (trials, criteria). Criteria rows carry trial_id, no criterion_id yet."""
    trials, criteria = [], []
    for i in range(1, n_trials + 1):
        if i <= len(CURATED):
            c = CURATED[i - 1]
            group, code, title, phase, status, sponsor = c["group"], c["protocol_code"], c["title"], c["phase"], c["status"], c["sponsor"]
        else:
            group = _pick(rng, COND_WEIGHTS)
            code = f"SYN-{i:03d}"
            title = f"{rng.choice(APPROACHES)} in {rng.choice(SETTINGS)} {CONDITION_TEXT[group]}"
            phase = _pick(rng, list(zip(PHASES, PHASE_WEIGHTS)))
            status = _pick(rng, list(zip(STATUSES, STATUS_WEIGHTS)))
            sponsor = rng.choice(SPONSORS)
        start = date(2021, 1, 1) + timedelta(days=rng.randrange(0, 2100))
        end = start + timedelta(days=rng.randrange(730, 2200))
        trials.append({"trial_id": i, "nct_id": f"NCT-SYN-{i:06d}", "protocol_code": code, "title": title, "phase": phase,
                       "condition": CONDITION_TEXT[group], "group": group, "sponsor": sponsor,
                       "start_date": start.isoformat(), "end_date": end.isoformat(), "status": status,
                       "created_at": AS_OF.isoformat() + " 00:00:00"})
        if i == 1:
            rows = list(AML_204_CRITERIA)
        else:
            age_op = rng.choices([("gte", "18"), ("range", "18-75"), ("range", "18-65")], [60, 25, 15])[0]
            age_text = "Age 18 years or older" if age_op[0] == "gte" else f"Age {age_op[1].replace('-', ' to ')} years"
            rows = [("INCLUSION", age_text, "age", age_op[0], age_op[1], "years"),
                    ("INCLUSION", f"Confirmed {group if group != 'Other' else 'hematologic'} diagnosis", "diagnosis", "eq", group, "")]
            for field_op in CURATED[i - 1].get("extra", []) if i <= len(CURATED) else []:
                f, op, v = field_op
                rows.append(("INCLUSION", f"AML disease status: {v}", f, op, v, ""))
            pool = _optional_pool(rng, group)
            if group == "AML" and i > len(CURATED) and rng.random() < 0.4:
                st = rng.choice(["active", "relapsed", "remission"])
                pool.append(("INCLUSION", f"AML disease status: {st}", "disease_status", "eq", st, ""))
            want = rng.randint(4, 9)
            used = {r[2] for r in rows}
            rng.shuffle(pool)
            for r in pool:
                if len(rows) >= want + 2:
                    break
                if r[2] not in used:
                    rows.append(r)
                    used.add(r[2])
        for t, text, field, op, value, unit in rows:
            criteria.append({"trial_id": i, "criterion_type": t, "criterion_text": text, "structured_field": field,
                             "operator": op, "value": value, "unit": unit, "max_age_days": FRESHNESS[field],
                             "created_at": AS_OF.isoformat() + " 00:00:00"})
    return trials, criteria
