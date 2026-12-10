"""Hand-written ground-truth patients (ids 90001-90011) with known expected AML-204 outcomes.

90001-90006 are the six midterm benchmark scenarios; 90007-90011 are the original demo
patients. Every other field (visit history, vitals, notes, ...) is generated like any
other patient, but the facts below are forced so the expected outcome is certain.
Expected statuses follow the AML-204 criteria order:
  c1 age>=18, c2 AML, c3 FLT3 mutated, c4 organ function, c5 ECOG 0-2,
  c6 no prior allogeneic transplant, c7 no active CNS disease.
"""
from datetime import date

P, F, U = "PASS", "FAIL", "UNKNOWN"
FIRST_ID = 90001

# fixed: latest values forced at the final visit. omit: lab codes never recorded.
CURATED = [
    dict(name="Marcus Webb", sex="Male", dob=date(1974, 3, 14), race="White", scenario="clear_eligible",
         flt3=("Positive", "FLT3-ITD"), npm1="Negative", ecog=1,
         fixed=dict(CREATININE=1.0, BILIRUBIN=0.8, AST=28, ALT=30, WBC=14.2, HEMOGLOBIN=9.8, PLATELETS=62),
         meds=["AZACITIDINE", "VENETOCLAX"], expected=[P, P, P, P, P, P, P]),
    dict(name="Tessa Alvarez", sex="Female", dob=date(2008, 5, 20), race="White", eth="Hispanic or Latino", scenario="narrowly_eligible",
         flt3=("Positive", "FLT3-TKD D835Y"), npm1="Negative", ecog=2,
         fixed=dict(CREATININE=1.49, BILIRUBIN=1.5, AST=100, ALT=99, WBC=9.5, HEMOGLOBIN=8.6, PLATELETS=50),
         meds=["CYTARABINE", "DAUNORUBICIN"], expected=[P, P, P, P, P, P, P]),
    dict(name="Gerald Pruitt", sex="Male", dob=date(1971, 8, 9), race="Black", scenario="missing_lab",
         flt3=("Positive", "FLT3-ITD"), npm1="Positive", ecog=1, omit=["CREATININE"],
         fixed=dict(BILIRUBIN=0.9, AST=31, ALT=27, WBC=11.0, HEMOGLOBIN=10.1, PLATELETS=71),
         meds=["AZACITIDINE"], expected=[P, P, P, U, P, P, P]),
    dict(name="Helen Marchetti", sex="Female", dob=date(1965, 2, 27), race="White", scenario="conflicting_evidence",
         flt3=("Positive", "FLT3-ITD"), npm1="Negative", ecog=1, conflict=True,
         fixed=dict(CREATININE=1.1, BILIRUBIN=0.7, AST=35, ALT=33, WBC=8.4, HEMOGLOBIN=10.4, PLATELETS=88),
         meds=["DECITABINE"], expected=[P, P, P, P, P, P, U]),
    dict(name="Raymond Okafor", sex="Male", dob=date(1978, 10, 5), race="Black", scenario="exclusion_failure",
         flt3=("Positive", "FLT3-ITD"), npm1="Negative", ecog=1, cns=True,
         fixed=dict(CREATININE=1.0, BILIRUBIN=0.8, AST=29, ALT=26, WBC=22.1, HEMOGLOBIN=9.2, PLATELETS=58),
         meds=["CYTARABINE", "HYDROXYUREA"], expected=[P, P, P, P, P, P, F]),
    dict(name="Linda Kowalczyk", sex="Female", dob=date(1976, 1, 19), race="White", scenario="biomarker_failure",
         flt3=("Negative", "wild-type"), npm1="Negative", ecog=1,
         fixed=dict(CREATININE=1.0, BILIRUBIN=0.8, AST=30, ALT=28, WBC=6.9, HEMOGLOBIN=10.9, PLATELETS=95),
         meds=["AZACITIDINE"], expected=[P, P, F, P, P, P, P]),
    # original demo patients
    dict(name="Eleanor Brooks", sex="Female", dob=date(1962, 4, 18), race="White", scenario="demo_prior_transplant",
         flt3=("Positive", "FLT3-ITD"), npm1="Negative", ecog=1, allo=True,
         fixed=dict(CREATININE=0.9, BILIRUBIN=0.8, AST=26, ALT=24, WBC=7.8, HEMOGLOBIN=10.6, PLATELETS=110),
         meds=["AZACITIDINE", "VENETOCLAX"], expected=[P, P, P, P, P, F, P]),
    dict(name="Olivia Chen", sex="Female", dob=date(1974, 9, 22), race="Asian", scenario="demo_flt3_negative",
         flt3=("Negative", "wild-type"), npm1="Positive", ecog=0,
         fixed=dict(CREATININE=0.8, BILIRUBIN=0.7, AST=22, ALT=20, WBC=5.1, HEMOGLOBIN=11.8, PLATELETS=140),
         meds=["DECITABINE"], expected=[P, P, F, P, P, P, P]),
    dict(name="Noah Williams", sex="Male", dob=date(1985, 2, 3), race="White", scenario="demo_stale_ecog",
         flt3=("Positive", "FLT3-ITD"), npm1="Negative", ecog=1, ecog_stale=True,
         fixed=dict(CREATININE=0.8, BILIRUBIN=0.7, AST=24, ALT=22, WBC=12.3, HEMOGLOBIN=10.2, PLATELETS=77),
         meds=["GILTERITINIB"], expected=[P, P, P, P, U, P, P]),
    dict(name="James Wilson", sex="Male", dob=date(1948, 6, 11), race="White", scenario="demo_poor_performance",
         flt3=("Positive", "FLT3-ITD"), npm1="Positive", ecog=3,
         fixed=dict(CREATININE=1.4, BILIRUBIN=1.2, AST=44, ALT=36, WBC=31.0, HEMOGLOBIN=8.9, PLATELETS=64),
         meds=["HYDROXYUREA"], expected=[P, P, P, P, F, P, P]),
    dict(name="Amara Patel", sex="Female", dob=date(1966, 12, 8), race="Asian", scenario="demo_hepatic_failure",
         flt3=("Positive", "FLT3-ITD"), npm1="Positive", ecog=1,
         fixed=dict(CREATININE=0.9, BILIRUBIN=1.9, AST=61, ALT=57, WBC=9.9, HEMOGLOBIN=10.0, PLATELETS=83),
         meds=["AZACITIDINE"], expected=[P, P, P, F, P, P, P]),
]
for i, c in enumerate(CURATED):
    c["pid"] = FIRST_ID + i
