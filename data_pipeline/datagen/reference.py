"""Constants, vocabularies and distribution parameters for the synthetic dataset.

Everything here is synthetic and tunable; see docs/DATA-SPEC.md for the rationale.
"""
from datetime import date

SEED = 20261111
AS_OF = date(2026, 12, 1)          # dataset snapshot date; screening evidence ages are measured from here
START = date(2022, 1, 1)           # earliest registration

DEFAULTS = {
    "facility": 40, "provider": 500, "patient": 50_000, "encounter": 250_000,
    "clinical_event": 1_000_000, "clinical_note": 100_000, "trial": 100,
    "screening_result": 25_000, "app_user": 200,
}

COLUMNS = {
    "facility": ["facility_id", "name", "facility_type", "city", "state", "zip_code", "created_at"],
    "provider": ["provider_id", "facility_id", "name", "specialty", "npi", "created_at"],
    "patient": ["patient_id", "mrn", "display_name", "date_of_birth", "sex", "race", "ethnicity", "zip_code",
                "deceased_flag", "primary_diagnosis", "created_at"],
    "encounter": ["encounter_id", "patient_id", "encounter_date", "encounter_type", "admission_source",
                  "discharge_status", "facility_id", "provider_id", "created_at"],
    "clinical_event": ["event_id", "patient_id", "event_date", "event_type", "diagnosis_code", "lab_code",
                       "lab_value", "medication_code", "procedure_code", "provider_id", "encounter_id"],
    "clinical_note": ["note_id", "patient_id", "note_date", "note_type", "note_text", "created_at"],
    "genomic_result": ["genomic_id", "patient_id", "test_date", "gene", "variant", "result", "test_type",
                       "lab_name", "created_at"],
    "trial": ["trial_id", "nct_id", "protocol_code", "title", "phase", "condition", "sponsor", "start_date",
              "end_date", "status", "created_at"],
    "eligibility_criterion": ["criterion_id", "trial_id", "criterion_type", "criterion_text", "structured_field",
                              "operator", "value", "unit", "max_age_days", "created_at"],
    "screening_result": ["screening_id", "patient_id", "trial_id", "match_score", "screening_status",
                         "screened_at", "created_at", "engine_version", "as_of"],
    "screening_evidence": ["evidence_id", "screening_id", "criterion_id", "result", "evidence_text",
                           "source_type", "source_id", "created_at"],
    "app_user": ["user_id", "facility_id", "name", "email", "password_hash", "role", "created_at"],
}
TABLE_ORDER = ["facility", "provider", "patient", "encounter", "clinical_event", "clinical_note",
               "genomic_result", "trial", "eligibility_criterion", "screening_result",
               "screening_evidence", "app_user"]

# ---------------------------------------------------------------- cohort
GROUPS = ["AML", "MDS", "Lymphoma", "Multiple Myeloma", "ALL", "Other"]
GROUP_WEIGHTS = [20, 15, 18, 15, 12, 20]
GROUP_DX = {   # ICD-10-style primary diagnosis code(s) per group
    "AML": "C92.00", "MDS": "D46.9", "Lymphoma": "C85.90", "Multiple Myeloma": "C90.00",
    "ALL": "C91.00", "Other": "D47.9",
}
from app.evidence import DX_PREFIX_GROUP, CODE_AML_STATUS, CNS_CODE, ALLO_PROC   # single source of truth
AML_STATUS_CODE = {v: k for k, v in CODE_AML_STATUS.items()}
COMORBID_DX = ["I10", "E11.9", "D64.9", "R50.9", "N18.3", "J44.9", "E78.5", "K21.9"]

# events per patient / encounters per patient: relative weight multipliers (scaled to hit exact totals)
EVENT_MULT = {"AML": 3.3, "MDS": 1.3, "ALL": 1.5, "Lymphoma": 1.0, "Multiple Myeloma": 1.0, "Other": 0.7}
ENC_MULT = {"AML": 2.5, "MDS": 1.2, "ALL": 1.4, "Lymphoma": 1.0, "Multiple Myeloma": 1.0, "Other": 0.8}

# ---------------------------------------------------------------- facilities, providers
FACILITY_NAMES = ["Rutgers Research Center", "Metro Clinical Institute", "Garden State Medical Center",
                  "Atlantic Research Hospital", "Hudson Valley Cancer Institute", "Liberty Oncology Associates",
                  "Princeton Regional Hospital", "Raritan Bay Medical Center"]
CITIES = [("New Brunswick", "NJ"), ("Newark", "NJ"), ("Edison", "NJ"), ("Princeton", "NJ"), ("New York", "NY"),
          ("Hoboken", "NJ"), ("Philadelphia", "PA"), ("Stamford", "CT")]
SPECIALTIES = ["Oncology", "Hematology", "Internal Medicine", "Radiology", "Pathology", "Genetics"]
SPECIALTY_WEIGHTS = [25, 25, 20, 10, 10, 10]
ONC_SPECIALTIES = ("Oncology", "Hematology")

# ---------------------------------------------------------------- demographics / names
SEXES = ["Male", "Female", "Other"]
SEX_WEIGHTS = [52, 47, 1]
RACES = ["White", "Black", "Asian", "Other"]
RACE_WEIGHTS = [55, 20, 15, 10]
ETHNICITIES = ["Not Hispanic or Latino", "Hispanic or Latino"]
ETHNICITY_WEIGHTS = [84, 16]

FIRST_M = ["James", "Michael", "Robert", "David", "William", "Richard", "Joseph", "Thomas", "Daniel", "Matthew",
           "Anthony", "Mark", "Steven", "Paul", "Andrew", "Kevin", "Brian", "George", "Edward", "Ronald",
           "Timothy", "Jason", "Jeffrey", "Ryan", "Jacob", "Gary", "Nicholas", "Eric", "Stephen", "Larry",
           "Justin", "Scott", "Brandon", "Benjamin", "Samuel", "Gregory", "Frank", "Raymond", "Patrick", "Jack",
           "Dennis", "Jerry", "Tyler", "Aaron", "Henry", "Adam", "Douglas", "Nathan", "Peter", "Zachary",
           "Noah", "Ethan", "Lucas", "Mason", "Oliver", "Elijah", "Logan", "Carter", "Owen", "Wyatt"]
FIRST_F = ["Mary", "Patricia", "Jennifer", "Linda", "Elizabeth", "Barbara", "Susan", "Jessica", "Sarah", "Karen",
           "Nancy", "Lisa", "Margaret", "Betty", "Sandra", "Ashley", "Dorothy", "Kimberly", "Emily", "Donna",
           "Michelle", "Carol", "Amanda", "Melissa", "Deborah", "Stephanie", "Rebecca", "Laura", "Sharon", "Cynthia",
           "Kathleen", "Amy", "Shirley", "Angela", "Helen", "Anna", "Brenda", "Pamela", "Nicole", "Samantha",
           "Katherine", "Emma", "Ruth", "Christine", "Catherine", "Debra", "Rachel", "Carolyn", "Janet", "Maria",
           "Heather", "Diane", "Olivia", "Julie", "Joyce", "Victoria", "Ava", "Grace", "Hannah", "Chloe"]
FIRST_X = ["Alex", "Jordan", "Taylor", "Casey", "Riley", "Morgan", "Jamie", "Avery"]
LAST_BY_GROUP = {
    "White": ["Smith", "Johnson", "Williams", "Brown", "Jones", "Miller", "Davis", "Wilson", "Anderson", "Taylor",
              "Thomas", "Moore", "Martin", "Jackson", "Thompson", "White", "Harris", "Clark", "Lewis", "Robinson",
              "Walker", "Young", "Allen", "King", "Wright", "Scott", "Hill", "Green", "Adams", "Baker",
              "Nelson", "Carter", "Mitchell", "Roberts", "Turner", "Phillips", "Campbell", "Parker", "Evans", "Edwards",
              "Collins", "Stewart", "Morris", "Murphy", "Cook", "Rogers", "Morgan", "Cooper", "Peterson", "Reed",
              "Bailey", "Bell", "Kelly", "Howard", "Ward", "Cox", "Richardson", "Wood", "Watson", "Brooks"],
    "Black": ["Washington", "Jefferson", "Jackson", "Robinson", "Williams", "Johnson", "Harris", "Brown", "Jones",
              "Davis", "Freeman", "Coleman", "Simmons", "Bryant", "Alexander", "Hamilton", "Griffin", "Henderson",
              "Patterson", "Powell", "Hayes", "Gibson", "Ellis", "Grant", "Stokes", "Banks", "Booker", "Fields"],
    "Asian": ["Chen", "Wang", "Li", "Zhang", "Liu", "Patel", "Shah", "Singh", "Kumar", "Gupta", "Kim", "Park", "Lee",
              "Nguyen", "Tran", "Pham", "Tanaka", "Sato", "Yamamoto", "Wu", "Huang", "Lin", "Yang", "Sharma",
              "Reddy", "Iyer", "Mehta", "Desai", "Choi", "Jung"],
    "Other": ["Khan", "Ali", "Hassan", "Ahmed", "Cohen", "Levy", "Ivanov", "Petrov", "Kowalski", "Novak", "Silva",
              "Costa", "Haddad", "Nasser", "Okafor", "Mensah", "Abebe", "Yilmaz", "Demir", "Rossi"],
    "Hispanic": ["Garcia", "Rodriguez", "Martinez", "Hernandez", "Lopez", "Gonzalez", "Perez", "Sanchez", "Ramirez",
                 "Torres", "Flores", "Rivera", "Gomez", "Diaz", "Cruz", "Reyes", "Morales", "Ortiz", "Gutierrez",
                 "Chavez", "Ramos", "Ruiz", "Mendoza", "Vargas", "Castillo", "Jimenez", "Moreno", "Romero"],
}
FIRST_HISPANIC_M = ["Jose", "Luis", "Carlos", "Juan", "Miguel", "Jorge", "Pedro", "Diego", "Mateo", "Santiago"]
FIRST_HISPANIC_F = ["Maria", "Carmen", "Ana", "Sofia", "Isabella", "Lucia", "Valentina", "Camila", "Gabriela", "Rosa"]
FIRST_ASIAN = ["Wei", "Ming", "Hiro", "Priya", "Anil", "Sunita", "Minh", "Linh", "Jin", "Soo", "Arjun", "Neha"]

# ---------------------------------------------------------------- labs / units / code dictionary
from app.evidence import LAB_UNITS  # noqa: E402  (single definition, shared with the app)
CBC = ("WBC", "HEMOGLOBIN", "PLATELETS")
CMP = ("CREATININE", "BILIRUBIN", "AST", "ALT")
KEY_LABS = CBC + CMP
VITALS = ("BP_SYS", "BP_DIA", "HR")

GENES = ["FLT3", "NPM1", "IDH1", "IDH2", "TP53", "CEBPA", "RUNX1", "DNMT3A"]
# Probability a patient carries a mutation in the gene, by diagnosis group (approximate; tunable).
GENE_PREVALENCE = {
    "AML": {"FLT3": 0.30, "NPM1": 0.30, "IDH1": 0.08, "IDH2": 0.12, "TP53": 0.09, "CEBPA": 0.08, "RUNX1": 0.10, "DNMT3A": 0.25},
    "MDS": {"FLT3": 0.03, "NPM1": 0.03, "IDH1": 0.04, "IDH2": 0.06, "TP53": 0.15, "CEBPA": 0.02, "RUNX1": 0.12, "DNMT3A": 0.12},
}
OTHER_GENE_PREVALENCE = 0.02
MDS_PANEL = ["TP53", "RUNX1", "DNMT3A", "IDH1", "IDH2", "NPM1"]
POSITIVE_VARIANTS = {
    "FLT3": ["FLT3-ITD"] * 4 + ["FLT3-TKD D835Y"], "NPM1": ["NPM1 type A (c.860_863dup)"],
    "IDH1": ["IDH1 R132H", "IDH1 R132C"], "IDH2": ["IDH2 R140Q", "IDH2 R172K"], "TP53": ["TP53 R175H", "TP53 R248Q"],
    "CEBPA": ["CEBPA bZIP in-frame"], "RUNX1": ["RUNX1 R201X"], "DNMT3A": ["DNMT3A R882H"],
}
TEST_TYPES = ["Myeloid NGS Panel", "PCR", "FISH"]
TEST_TYPE_WEIGHTS = [70, 25, 5]

MEDS = {
    "AML": ["AZACITIDINE", "VENETOCLAX", "CYTARABINE", "DAUNORUBICIN", "DECITABINE", "GILTERITINIB", "MIDOSTAURIN",
            "HYDROXYUREA", "ONDANSETRON", "ACYCLOVIR", "POSACONAZOLE"],
    "MDS": ["AZACITIDINE", "DECITABINE", "LENALIDOMIDE", "EPOETIN", "ONDANSETRON"],
    "ALL": ["VINCRISTINE", "PREDNISONE", "ASPARAGINASE", "METHOTREXATE", "ONDANSETRON"],
    "Lymphoma": ["RITUXIMAB", "CYCLOPHOSPHAMIDE", "DOXORUBICIN", "PREDNISONE", "ONDANSETRON"],
    "Multiple Myeloma": ["BORTEZOMIB", "LENALIDOMIDE", "DEXAMETHASONE", "DARATUMUMAB", "ZOLEDRONIC-ACID"],
    "Other": ["EPOETIN", "FOLIC-ACID", "PREDNISONE", "ONDANSETRON"],
}
PROCEDURES = ["PROC-BM-BIOPSY", "PROC-LUMBAR-PUNCTURE", "PROC-TRANSFUSION-RBC", "PROC-TRANSFUSION-PLT",
              "PROC-PICC-LINE", "PROC-ECHO", "PROC-CT-CHEST"]

ENCOUNTER_TYPES = ["Outpatient", "Inpatient", "Emergency", "Telehealth", "Lab"]
ENC_TYPE_WEIGHTS = {"AML": [55, 15, 7, 8, 15], "other": [60, 5, 8, 12, 15]}
NOTE_TYPES = ["Progress Note", "Consultation", "Discharge Summary", "Oncology Note"]

# hour-of-day weights (index = hour 0..23)
def _w(spans, base=0.0):
    w = [base] * 24
    for h, v in spans.items():
        w[h] = v
    return w
HOUR_WEIGHTS = {
    "Outpatient": _w({8: 6, 9: 10, 10: 13, 11: 12, 12: 5, 13: 8, 14: 11, 15: 9, 16: 6, 17: 2}, 0.05),
    "Telehealth": _w({8: 4, 9: 8, 10: 10, 11: 9, 12: 4, 13: 7, 14: 9, 15: 8, 16: 6, 17: 3}, 0.05),
    "Lab": _w({6: 8, 7: 16, 8: 14, 9: 10, 10: 7, 11: 4, 12: 2, 13: 2, 14: 3, 15: 2, 16: 1}, 0.03),
    "Inpatient": _w({7: 4, 8: 6, 9: 7, 10: 7, 11: 6, 12: 5, 13: 5, 14: 5, 15: 5, 16: 4, 17: 4, 18: 4, 19: 3, 20: 3, 21: 2, 22: 2, 23: 1}, 0.4),
    "Emergency": _w({8: 3, 9: 3, 10: 4, 11: 4, 12: 5, 13: 5, 14: 5, 15: 5, 16: 6, 17: 6, 18: 7, 19: 7, 20: 7, 21: 6, 22: 5, 23: 4, 0: 3, 1: 2, 2: 1.5, 3: 1, 4: 1, 5: 1.5, 6: 2, 7: 2.5}, 0.5),
}
WEEKEND_KEEP = {"Outpatient": 0.32, "Telehealth": 0.32, "Lab": 0.32, "Inpatient": 1.0, "Emergency": 1.0}

# freshness windows used when trial criteria are generated (days)
FRESHNESS = {"age": 365, "diagnosis": 365, "disease_status": 180, "ecog": 90, "creatinine": 30, "bilirubin": 30,
             "ast": 30, "alt": 30, "platelets": 30, "wbc": 30, "hemoglobin": 30, "organ_function": 30,
             "flt3_mutated": 1825, "npm1_mutated": 1825, "idh1_mutated": 1825, "idh2_mutated": 1825,
             "tp53_mutated": 1825, "prior_allogeneic_transplant": 3650, "active_cns_disease": 180}
