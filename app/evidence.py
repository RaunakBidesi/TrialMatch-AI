"""Turn a patient's raw rows (events, genomic results, notes) into engine evidence.

Pure functions, no database access: the data generator and the application's
database layer both feed rows in here, so there is one definition of "evidence".
Absence of a record is never treated as a negative finding: a missing, stale or
contradictory source leaves the criterion UNKNOWN (decided by app/eligibility.py).
"""
import re
from datetime import date
from .eligibility import PLAUSIBLE

# --- vocabulary shared with data_pipeline/datagen ---------------------------------
DX_PREFIX_GROUP = {"C92": "AML", "D46": "MDS", "C81": "Lymphoma", "C82": "Lymphoma", "C83": "Lymphoma",
                   "C84": "Lymphoma", "C85": "Lymphoma", "C90": "Multiple Myeloma", "C91": "ALL", "D47": "Other"}
CODE_AML_STATUS = {"C92.00": "active", "C92.01": "remission", "C92.02": "relapsed"}
CNS_CODE = "C79.31"
ALLO_PROC = "PROC-ALLO-HSCT"
LABS = ("CREATININE", "BILIRUBIN", "AST", "ALT", "PLATELETS", "WBC", "HEMOGLOBIN", "LDH")
GENE_FIELDS = {"FLT3": "flt3_mutated", "NPM1": "npm1_mutated", "IDH1": "idh1_mutated",
               "IDH2": "idh2_mutated", "TP53": "tp53_mutated"}
ORGAN_LIMITS = {"CREATININE": 1.5, "BILIRUBIN": 1.5, "AST": 100, "ALT": 100}   # organ_function = all within limit
LAB_UNITS = {"CREATININE": "mg/dL", "BILIRUBIN": "mg/dL", "AST": "U/L", "ALT": "U/L", "LDH": "U/L",
             "HEMOGLOBIN": "g/dL", "WBC": "K/uL", "PLATELETS": "K/uL", "ECOG": "score",
             "BP_SYS": "mmHg", "BP_DIA": "mmHg", "HR": "bpm", "TEMP": "degF"}   # units are implied by the code

BOOL_FIELDS = {"organ_function", "prior_allogeneic_transplant", "active_cns_disease", *GENE_FIELDS.values()}
STR_FIELDS = {"diagnosis", "disease_status"}
INT_FIELDS = {"age", "ecog"}

_NEG = re.compile(r"\b(no evidence of|no sign of|no signs of|no|without|negative for|absence of|free of|denies)\b", re.I)
_CNS = re.compile(r"\b(CNS|central nervous system)\b", re.I)
_CNS_WHAT = re.compile(r"(leukemi|involvement|disease|infiltrat|relapse)", re.I)


def criterion_from_row(field, operator, value, unit, max_age_days, criterion_id=None, name='', kind='inclusion', version='synthetic-2'):
    """Build an engine criterion from eligibility_criterion column values (value is text)."""
    if operator == 'range':
        lo, hi = value.split('-')
        parsed = [float(lo), float(hi)]
        if field in INT_FIELDS:
            parsed = [int(parsed[0]), int(parsed[1])]
    elif field in BOOL_FIELDS:
        parsed = value.lower() == 'true'
    elif field in STR_FIELDS or operator == 'eq' and field not in INT_FIELDS:
        parsed = value
    elif field in INT_FIELDS:
        parsed = int(float(value))
    else:
        parsed = float(value)
    return {'id': criterion_id, 'name': name, 'field': field, 'operator': operator, 'value': parsed,
            'kind': kind, 'version': version, 'max_age_days': int(max_age_days), 'unit': unit}


def _day(ts):
    return str(ts)[:10]


def _cns_mentions(notes, as_of):
    """First note from the last 365 days that affirms or suspects CNS disease (negated mentions ignored), else None."""
    as_of_iso = as_of.isoformat()
    floor = as_of.replace(year=as_of.year - 1).isoformat() if not (as_of.month == 2 and as_of.day == 29) else as_of_iso
    for n in notes:
        if _day(n['date']) > as_of_iso or _day(n['date']) < floor:
            continue
        for sentence in re.split(r"[.;\n]", n['text']):
            if _CNS.search(sentence) and _CNS_WHAT.search(sentence) and not _NEG.search(sentence):
                return n
    return None


def build_evidence(dob, as_of, events, genomics, notes):
    """Return {field: {value, source, observed_at, [contradictory], ref}} for one patient.

    dob/as_of are date objects. events/genomics/notes are iterables of dicts:
      event   {ref, date, dx, lab, value, proc}      (date = 'YYYY-MM-DD[ HH:MM:SS]')
      genomic {ref, date, gene, variant, result}
      note    {ref, date, text}
    Records dated after as_of are ignored.
    """
    cutoff = as_of.isoformat() + ' 99'
    iso = as_of.isoformat()
    ev = {}

    # age (from date of birth)
    years = as_of.year - dob.year - ((as_of.month, as_of.day) < (dob.month, dob.day))
    ev['age'] = {'value': years, 'source': 'Patient registry (date of birth)', 'observed_at': iso, 'ref': ('PATIENT', None)}

    events = [e for e in events if str(e['date']) <= cutoff]
    latest_lab, latest_dx, latest_any = {}, None, None
    has_cns, has_allo = False, False
    for e in events:
        d = str(e['date'])
        if latest_any is None or d > str(latest_any['date']):
            latest_any = e
        if e.get('lab'):
            cur = latest_lab.get(e['lab'])
            if cur is None or d > str(cur['date']):
                latest_lab[e['lab']] = e
        code = e.get('dx') or ''
        if code:
            if code == CNS_CODE:
                has_cns = True
            elif code[:3] in DX_PREFIX_GROUP and (latest_dx is None or d > str(latest_dx['date'])):
                latest_dx = e
        if e.get('proc') == ALLO_PROC:
            has_allo = True

    if latest_dx:
        # A coded diagnosis stays on the problem list until changed, so it is confirmed as of the
        # patient's latest documented activity (not the date the code was first entered).
        code = latest_dx['dx']
        group = DX_PREFIX_GROUP[code[:3]]
        seen_dx = _day(latest_any['date'])
        ev['diagnosis'] = {'value': group, 'source': f"Diagnosis {code} (problem list)", 'observed_at': seen_dx, 'ref': ('EVENT', latest_dx['ref'])}
        if group == 'AML' and code in CODE_AML_STATUS:
            ev['disease_status'] = {'value': CODE_AML_STATUS[code], 'source': f"Diagnosis {code} (problem list)", 'observed_at': seen_dx, 'ref': ('EVENT', latest_dx['ref'])}

    for lab in LABS:
        e = latest_lab.get(lab)
        if e is not None and e.get('value') is not None:
            ev[lab.lower()] = {'value': float(e['value']), 'source': f"Lab {lab}", 'observed_at': _day(e['date']), 'ref': ('EVENT', e['ref'])}
    e = latest_lab.get('ECOG')
    if e is not None and e.get('value') is not None:
        ev['ecog'] = {'value': int(round(float(e['value']))), 'source': 'ECOG performance status assessment', 'observed_at': _day(e['date']), 'ref': ('EVENT', e['ref'])}

    # organ function: every component within limit. A failing component is enough to decide FAIL;
    # PASS needs all four present, plausible and recent (oldest component date governs freshness).
    comps, failing = [], None
    for lab, limit in ORGAN_LIMITS.items():
        rec = ev.get(lab.lower())
        lo, hi = PLAUSIBLE[lab.lower()]
        if rec and lo <= rec['value'] <= hi:
            comps.append((lab, rec))
            if rec['value'] > limit and (failing is None or rec['observed_at'] > failing[1]['observed_at']):
                failing = (lab, rec)
    if failing:
        lab, rec = failing
        ev['organ_function'] = {'value': False, 'source': f"Lab {lab} above protocol limit", 'observed_at': rec['observed_at'], 'ref': rec['ref']}
    elif len(comps) == len(ORGAN_LIMITS):
        oldest = min(comps, key=lambda c: c[1]['observed_at'])
        ev['organ_function'] = {'value': True, 'source': 'Creatinine, bilirubin, AST, ALT', 'observed_at': oldest[1]['observed_at'], 'ref': oldest[1]['ref']}

    # genomics: latest result per gene wins; an indeterminate result is not evidence either way
    latest_gene = {}
    for g in genomics:
        if str(g['date']) > cutoff:
            continue
        cur = latest_gene.get(g['gene'])
        if cur is None or str(g['date']) > str(cur['date']):
            latest_gene[g['gene']] = g
    for gene, field in GENE_FIELDS.items():
        g = latest_gene.get(gene)
        if g is None:
            continue
        value = True if g['result'] == 'Positive' else False if g['result'] == 'Negative' else None
        ev[field] = {'value': value, 'source': f"{gene} molecular result ({g['result']})", 'observed_at': _day(g['date']), 'ref': ('GENOMIC', g['ref'])}

    # history facts: absence is only meaningful up to the last documented activity
    if latest_any is not None:
        seen = _day(latest_any['date'])
        ev['prior_allogeneic_transplant'] = {'value': has_allo, 'source': 'Procedure history' if has_allo else 'Procedure history (none recorded)', 'observed_at': seen, 'ref': ('EVENT', latest_any['ref'])}
        cns = {'value': has_cns, 'source': 'Problem list' if has_cns else 'Problem list (no CNS involvement coded)', 'observed_at': seen, 'ref': ('EVENT', latest_any['ref'])}
        mention = _cns_mentions(notes, as_of)
        if mention is not None and not has_cns:
            cns['contradictory'] = True
            cns['ref'] = ('NOTE', mention['ref'])
        ev['active_cns_disease'] = cns
    return ev
