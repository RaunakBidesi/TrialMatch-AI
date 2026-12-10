"""app/evidence.py: raw records -> engine evidence. Missing, stale and contradictory facts must stay UNKNOWN."""
from datetime import date
import pytest
from app.evidence import build_evidence, criterion_from_row
from app.eligibility import evaluate

AS_OF = date(2026, 12, 1)
DOB = date(1970, 5, 1)


def ev(date_, ref, **kw):
    return {'ref': ref, 'date': date_, 'dx': '', 'lab': '', 'value': None, 'proc': '', **kw}


def lab(code, value, day='2026-11-20 09:00:00', ref=1):
    return ev(day, ref, lab=code, value=value)


def organ(events):
    return build_evidence(DOB, AS_OF, events, [], []).get('organ_function')


ALL_OK = [lab('CREATININE', 1.0, ref=1), lab('BILIRUBIN', 0.8, ref=2), lab('AST', 30, ref=3), lab('ALT', 30, ref=4)]


def test_age_from_date_of_birth():
    assert build_evidence(DOB, AS_OF, [], [], [])['age']['value'] == 56
    assert build_evidence(date(1970, 12, 2), AS_OF, [], [], [])['age']['value'] == 55    # birthday tomorrow


def test_organ_function_pass_needs_all_four_labs():
    assert organ(ALL_OK)['value'] is True
    assert organ(ALL_OK[:3]) is None                       # ALT missing -> no evidence -> UNKNOWN


def test_organ_function_fail_is_decidable_without_all_labs():
    assert organ([lab('BILIRUBIN', 1.9)])['value'] is False


def test_organ_function_freshness_uses_oldest_component():
    old = ALL_OK[:3] + [lab('ALT', 30, day='2026-10-01 09:00:00', ref=4)]
    assert organ(old)['observed_at'] == '2026-10-01'


def test_organ_function_ignores_implausible_component():
    assert organ(ALL_OK[:3] + [lab('ALT', 90000, ref=4)]) is None


def test_latest_lab_wins_and_future_records_are_ignored():
    events = [lab('CREATININE', 2.0, '2026-10-01 08:00:00', 1), lab('CREATININE', 1.0, '2026-11-15 08:00:00', 2), lab('CREATININE', 9.0, '2027-01-01 08:00:00', 3)]
    assert build_evidence(DOB, AS_OF, events, [], [])['creatinine']['value'] == 1.0


def test_gene_latest_result_and_indeterminate():
    g = lambda d, res, ref: {'ref': ref, 'date': d, 'gene': 'FLT3', 'variant': 'x', 'result': res}
    assert build_evidence(DOB, AS_OF, [], [g('2025-01-01', 'Negative', 1), g('2026-01-01', 'Positive', 2)], [])['flt3_mutated']['value'] is True
    assert build_evidence(DOB, AS_OF, [], [g('2026-01-01', 'Indeterminate', 1)], [])['flt3_mutated']['value'] is None


def note(text, day='2026-11-10 10:00:00', ref=1):
    return {'ref': ref, 'date': day, 'text': text}


@pytest.mark.parametrize('text,contradictory', [
    ('Headache; possible CNS involvement, lumbar puncture recommended.', True),
    ('Known CNS leukemia on prior lumbar puncture.', True),
    ('No evidence of CNS disease.', False),
    ('Patient without CNS involvement.', False),
    ('Doing well on therapy.', False)])
def test_cns_note_conflict_and_negation(text, contradictory):
    out = build_evidence(DOB, AS_OF, [lab('WBC', 5)], [], [note(text)])['active_cns_disease']
    assert out['value'] is False and bool(out.get('contradictory')) is contradictory


def test_old_cns_note_is_ignored():
    out = build_evidence(DOB, AS_OF, [lab('WBC', 5)], [], [note('possible CNS involvement', '2024-01-01 10:00:00')])['active_cns_disease']
    assert not out.get('contradictory')


def test_coded_cns_is_not_contradicted_by_notes():
    out = build_evidence(DOB, AS_OF, [ev('2026-11-01 09:00:00', 1, dx='C79.31')], [], [note('Known CNS leukemia.')])['active_cns_disease']
    assert out['value'] is True and not out.get('contradictory')


def test_no_activity_means_no_history_evidence():
    out = build_evidence(DOB, AS_OF, [], [], [])
    assert 'prior_allogeneic_transplant' not in out and 'active_cns_disease' not in out


def test_end_to_end_with_engine():
    evidence = build_evidence(DOB, AS_OF, ALL_OK + [ev('2026-11-20 09:00:00', 9, dx='C92.00'), lab('ECOG', 1, ref=8)], [], [])
    crits = [criterion_from_row('organ_function', 'eq', 'true', '', 30, 1), criterion_from_row('ecog', 'range', '0-2', 'score', 90, 2),
             criterion_from_row('diagnosis', 'eq', 'AML', '', 365, 3), criterion_from_row('age', 'range', '18-65', 'years', 365, 4)]
    out = evaluate({'evidence': evidence}, {'criteria': crits}, AS_OF)
    assert [r['status'] for r in out] == ['PASS', 'PASS', 'PASS', 'PASS']


def test_criterion_parsing():
    assert criterion_from_row('ecog', 'range', '0-2', 'score', 90)['value'] == [0, 2]
    assert criterion_from_row('creatinine', 'lte', '1.5', 'mg/dL', 30)['value'] == 1.5
    assert criterion_from_row('flt3_mutated', 'eq', 'true', '', 1825)['value'] is True
    assert criterion_from_row('diagnosis', 'eq', 'AML', '', 365)['value'] == 'AML'
