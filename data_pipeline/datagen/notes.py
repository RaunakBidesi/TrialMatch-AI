"""Patient-specific clinical note text assembled from the patient's own facts."""

DX_TEXT = {"AML": "acute myeloid leukemia", "MDS": "myelodysplastic syndrome", "ALL": "acute lymphoblastic leukemia",
           "Lymphoma": "lymphoma", "Multiple Myeloma": "multiple myeloma", "Other": "a hematologic disorder"}
PHASE_TEXT = {"active": "newly diagnosed, not yet in remission", "remission": "in remission", "relapsed": "in relapse"}
SYMPTOMS = ["Reports fatigue and reduced exercise tolerance.", "Denies fever or chills.", "Mild nausea after the last cycle.",
            "Reports easy bruising.", "Occasional night sweats.", "No bleeding episodes since last visit.",
            "Appetite improved; weight stable.", "Reports mild bone pain.", "Intermittent low-grade fever, cultures negative.",
            "Tolerating therapy without new complaints.", "Shortness of breath on exertion.", "Mouth sores, improving."]
PLANS = ["Continue current regimen.", "Repeat labs next week.", "Transfuse for hemoglobin below 7.", "Follow up in 2 weeks.",
         "Discuss clinical trial options.", "Bone marrow biopsy to be scheduled.", "Hold therapy pending count recovery.",
         "Dose reduction discussed.", "Return precautions reviewed."]
REASONS = ["febrile neutropenia", "chemotherapy administration", "transfusion support", "infection", "symptom management"]
CNS_TEXT = {
    "confirmed": "Known CNS leukemia on prior lumbar puncture; intrathecal therapy ongoing.",
    "conflict": "Headache and blurred vision; possible CNS involvement, lumbar puncture recommended.",
    "negated": "No evidence of CNS disease.",
}


def make_note(rng, p, note_type, labs, status, flt3, cns_style, allo):
    """p: patient dict (age, sex, group). labs: {code: latest value or None}. status: AML status or None.
    flt3: 'positive'|'negative'|'pending'|None. cns_style: 'confirmed'|'conflict'|'negated'|None."""
    dx = DX_TEXT[p["group"]]
    sex = {"Male": "male", "Female": "female"}.get(p["sex"], "patient")
    phase = f", {PHASE_TEXT[status]}" if status else ""
    if note_type == "Consultation":
        head = f"Referred for evaluation of {dx}. {p['age']}-year-old {sex}{phase}."
    elif note_type == "Discharge Summary":
        head = f"Discharged after admission for {rng.choice(REASONS)}. {p['age']}-year-old {sex} with {dx}{phase}."
    elif note_type == "Oncology Note":
        head = f"Oncology visit. {p['age']}-year-old {sex} with {dx}{phase}."
    else:
        head = f"{p['age']}-year-old {sex} with {dx}{phase}, seen for follow-up."
    parts = [head, rng.choice(SYMPTOMS)]
    if labs.get("ECOG") is not None and rng.random() < 0.8:
        parts.append(f"ECOG performance status {int(round(labs['ECOG']))}.")
    if rng.random() < 0.5:
        bits = [f"{k} {labs[k]:.1f}" for k in ("WBC", "HEMOGLOBIN", "PLATELETS") if labs.get(k) is not None]
        if bits:
            parts.append("Labs: " + ", ".join(bits).replace("HEMOGLOBIN", "Hgb").replace("PLATELETS", "Plt") + ".")
    if flt3 and rng.random() < 0.6:
        parts.append({"positive": "FLT3 mutation detected on molecular panel.", "negative": "FLT3 not detected.",
                      "pending": "Molecular panel pending."}[flt3])
    if allo and rng.random() < 0.7:
        parts.append("History of allogeneic stem cell transplant.")
    if cns_style:
        parts.append(CNS_TEXT[cns_style])
    parts.append(rng.choice(PLANS))
    return " ".join(parts)
