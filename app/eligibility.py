"""Conservative synthetic-protocol evaluator; never interprets arbitrary clinical prose.

Rules: a criterion is PASS/FAIL only when its evidence has a source, a valid
date inside the criterion's freshness window, is not flagged contradictory, and
holds a plausible value of the right type. Everything else is UNKNOWN.
"""
from datetime import date
import json
VERSION = 'rules-2.1'

# Physiologically plausible bounds per field. A value outside these is treated as
# a data error (UNKNOWN), never as a PASS/FAIL. Unlisted numeric fields keep the
# original conservative 0..5 bound.
PLAUSIBLE = {
    'age': (0, 120), 'ecog': (0, 4),
    'creatinine': (0.1, 30), 'bilirubin': (0.0, 60), 'ast': (1, 5000), 'alt': (1, 5000),
    'platelets': (1, 3000), 'wbc': (0.1, 1000), 'hemoglobin': (2, 25), 'ldh': (20, 20000),
}
DEFAULT_BOUND = (0, 5)
NUMERIC_OPS = ('gte', 'lte', 'range')


def _plausible(field, v):
    lo, hi = PLAUSIBLE.get(field, DEFAULT_BOUND)
    return type(v) in (int, float) and lo <= v <= hi


def evaluate(patient, trial, today=None):
    today = today or date.today()
    out = []
    for c in trial.get('criteria', []):
        ev = patient.get('evidence', {}).get(c.get('field'), {})
        result = dict(c, status='UNKNOWN', source=ev.get('source', 'Missing source record'),
                      date=ev.get('observed_at', 'Not supplied'), detail='Missing or unsupported structured evidence.', engine=VERSION)
        try:
            observed = date.fromisoformat(ev['observed_at'])
            age = (today - observed).days
            if not ev.get('source') or ev.get('contradictory') or age < 0 or age > c['max_age_days']:
                result['detail'] = 'Evidence is contradictory, future dated, stale, or lacks a source. Human review required.'
            elif ev.get('value') is not None:
                v, target, op = ev['value'], c['value'], c['operator']
                valid = False
                if op == 'eq' and type(v) is type(target):
                    passed, valid = v == target, True
                elif op in NUMERIC_OPS and _plausible(c['field'], v):
                    if op == 'gte':
                        passed, valid = v >= target, True
                    elif op == 'lte':
                        passed, valid = v <= target, True
                    else:
                        passed, valid = target[0] <= v <= target[1], True
                if valid:
                    result['status'] = 'PASS' if passed else 'FAIL'
                    result['detail'] = f"Structured value {json.dumps(v)}; required {op} {json.dumps(target)}. Source: {ev['source']}."
        except (KeyError, ValueError, TypeError):
            pass
        out.append(result)
    return out
