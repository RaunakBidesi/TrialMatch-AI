#!/usr/bin/env python3
"""How accurate is the rule engine? (plan1.1 S8a; project report section 12)

The data is synthetic, so we know every patient's *true* state: the generator draws a latent profile (diagnosis, genes,
organ function, ECOG, CNS disease, transplant history) and only then writes noisy, partly missing and occasionally wrong
records from it. This script:

  1. re-runs the generator with the dataset's seed and scale plus `--truth`, which also writes each patient's latent
     state (the CSVs are byte-identical to a normal run; with --reference they are compared to the loaded dataset's CSVs,
     so the truth provably belongs to the data in the database);
  2. builds the offline SQLite copy and runs the app's own code on the *observed* records: `clinical_data.evidence_for`
     (the same evidence builder) and the rules engine, for every living patient x every RECRUITING trial;
  3. runs the same engine on the *true* state (as fresh, sourced evidence) to get true eligibility;
  4. compares: agreement per criterion, UNKNOWN rate, false PASS / false FAIL with their data-quality cause, pair-level
     confusion (truly eligible vs POTENTIAL_MATCH / REVIEW_REQUIRED / NOT_MATCH), Precision@K of the app's candidate
     ordering, and patients the app's SQL pre-filter would never show although they are truly eligible.

Every engine false PASS must have a data-quality cause (measurement variability, a unit slip, a changed ECOG, conflicting
notes...); "UNEXPLAINED" would mean an engine bug and fails the run (exit 1).

    python data_pipeline/evaluate_accuracy.py --scale 1.0 --reference data_pipeline/output \
        --json docs/reports/accuracy.json --md docs/ACCURACY.md
    python data_pipeline/evaluate_accuracy.py --render        # only re-render the Markdown from the JSON
"""
import argparse, filecmp, heapq, json, math, os, subprocess, sys, time
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'data_pipeline'))
from app.eligibility import evaluate as engine_evaluate, VERSION as ENGINE_VERSION   # noqa: E402
from app.evidence import ORGAN_LIMITS, GENE_FIELDS                                     # noqa: E402

DEFAULT_JSON = ROOT / 'docs' / 'reports' / 'accuracy.json'
DEFAULT_MD = ROOT / 'docs' / 'ACCURACY.md'
TABLE_FILES = ('facility', 'provider', 'patient', 'encounter', 'clinical_event', 'clinical_note', 'genomic_result', 'trial',
               'eligibility_criterion', 'screening_result', 'screening_evidence', 'app_user')
LABS = ('CREATININE', 'BILIRUBIN', 'AST', 'ALT', 'PLATELETS', 'WBC', 'HEMOGLOBIN')
KS = (10, 50)
OUTCOME_RANK = {'POTENTIAL_MATCH': 0, 'REVIEW_REQUIRED': 1, 'NOT_MATCH': 2}


# ----------------------------------------------------------------------------- truth
def truth_evidence(T, as_of_iso):
    v = {'age': T['age'], 'diagnosis': T['group'], 'disease_status': T['status'] or 'not applicable', 'ecog': T['ecog_now'],
         'organ_function': all(T['labs'][k] <= lim for k, lim in ORGAN_LIMITS.items()),
         'prior_allogeneic_transplant': T['allo'], 'active_cns_disease': T['cns']}
    for k, x in T['labs'].items():
        v[k.lower()] = float(x)
    for gene, field in GENE_FIELDS.items():
        v[field] = gene in T['positive']
    return {f: {'value': x, 'source': 'latent truth (generator)', 'observed_at': as_of_iso} for f, x in v.items()}


def _straddles(obs, true, op, target):
    def ok(x):
        return x <= target if op == 'lte' else x >= target if op == 'gte' else target[0] <= x <= target[1]
    return obs is not None and ok(obs) != ok(true)


def cause(field, crit, T, ev, as_of, engine_status):
    """Most specific data-quality reason the engine's status differs from the truth (or is UNKNOWN)."""
    q, e = T['quality'], ev.get(field)
    stale = e is not None and (as_of - date.fromisoformat(e['observed_at'])).days > crit['max_age_days']
    labs = list(ORGAN_LIMITS) if field == 'organ_function' else [field.upper()] if field.upper() in LABS else []
    if labs:
        # a slip only explains the result if the value actually used is about 10x the true level
        if any(L in q['implausible'] and ev.get(L.lower(), {}).get('value') is not None
               and abs(math.log(max(ev[L.lower()]['value'], 1e-6) / max(T['labs'][L], 1e-6))) > math.log(5) for L in labs):
            return 'recorded value has a unit slip (x10 error)'
        if engine_status == 'UNKNOWN':
            if any(L in q['omit'] for L in labs):
                return 'lab never recorded'
            if q['stale_days']:
                return 'records stopped (no recent labs)'
            return 'lab older than the freshness window' if stale or e is None else 'recorded value outside the plausible range'
        for L in labs:
            o = ev.get(L.lower(), {}).get('value')
            if field == 'organ_function' and _straddles(o, T['labs'][L], 'lte', ORGAN_LIMITS[L]):
                return 'measurement variability near the threshold'
            if field != 'organ_function' and _straddles(o, T['labs'][L], crit['operator'], crit['value']):
                return 'measurement variability near the threshold'
        return 'UNEXPLAINED'
    if field == 'ecog':
        if engine_status == 'UNKNOWN':
            return 'ECOG never documented' if q['no_ecog'] or e is None else 'ECOG assessment out of date'
        return 'ECOG changed since the last assessment' if e and e['value'] != T['ecog_now'] else 'UNEXPLAINED'
    if field.endswith('_mutated'):
        gene = next(g for g, f in GENE_FIELDS.items() if f == field)
        if engine_status == 'UNKNOWN':
            if gene in q['indeterminate']:
                return 'indeterminate genomic result'
            return 'gene not tested' if e is None else 'genomic result older than the freshness window'
        return 'UNEXPLAINED'
    if (field == 'disease_status' and engine_status != 'UNKNOWN' and q.get('status_codes_same_day')
            and e and e['value'] == 'active' and T['status'] != 'active'):
        return 'initial and status AML codes on the same day (the later timestamp wins)'
    if field == 'active_cns_disease':
        if q['conflict']:
            return 'conflicting CNS documentation in notes'
        if q['cns_code_missing']:
            return 'CNS disease documented only in notes'
    if engine_status == 'UNKNOWN':
        return 'no documented activity within the freshness window' if stale or e is None else 'contradictory or unsupported evidence'
    # History facts are read from what is documented: a transplant or CNS disease that never made it into the records
    # (the generator thins a patient's events to their event budget) reads as "none". Only when the record really lacks it.
    if field == 'prior_allogeneic_transplant' and T['allo'] and e and e['value'] is False:
        return 'transplant missing from the recorded procedure history'
    if field == 'active_cns_disease' and T['cns'] and e and e['value'] is False:
        return 'CNS disease missing from the records'
    return 'UNEXPLAINED'


# ----------------------------------------------------------------------------- run
def prepare(work, scale, seed, reference, reuse):
    work.mkdir(parents=True, exist_ok=True)
    csv_dir, truth, db = work / 'csv', work / 'truth.jsonl', work / 'dataset.sqlite3'
    if not (reuse and truth.exists() and db.exists()):
        cmd = [sys.executable, str(ROOT / 'data_pipeline/generate_data.py'), '--scale', str(scale), '--out', str(csv_dir),
               '--force', '--truth', str(truth)] + (['--seed', str(seed)] if seed is not None else [])
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
    same = None
    if reference:
        diff = [f for f in [t + '.csv' for t in TABLE_FILES] + ['manifest.json']
                if not filecmp.cmp(csv_dir / f, Path(reference) / f, shallow=False)]
        if diff:
            raise SystemExit(f'Regenerated data differs from {reference}: {diff}. The truth would not match that dataset.')
        same = True
    if not (reuse and db.exists()):
        from build_sqlite import build
        build(str(csv_dir), str(db))
    return csv_dir, truth, db, same


def run(work, scale=1.0, seed=None, reference=None, reuse=False, progress=True):
    t0 = time.time()
    csv_dir, truth_path, db, same = prepare(Path(work), scale, seed, reference, reuse)
    manifest = json.loads((csv_dir / 'manifest.json').read_text())
    os.environ['PROJECT_DATABASE_URL'] = 'sqlite:///' + str(db)
    os.environ['DATASET_AS_OF'] = manifest['as_of']
    from app import clinical_data as cd
    as_of = cd.as_of()
    as_iso = as_of.isoformat()
    truth = {}
    for line in truth_path.read_text(encoding='utf-8').splitlines():
        T = json.loads(line)
        truth[T['pid']] = T
    trials = [cd.trial(t['protocol_code']) for t in cd.list_trials() if str(t['status_code']).upper() == 'RECRUITING']
    population = {}
    with cd.session() as q:
        for t in trials:
            where, args = cd._population_filter(t, False)
            population[t['protocol_code']] = {r['patient_id'] for r in q(f'SELECT p.patient_id FROM patient p WHERE {where}', args)}
    living = sorted(p for p, T in truth.items() if not T['deceased'])
    # Records whose AML codes conflict within one day (single-visit patients get the initial and the status code at
    # the same encounter, minutes apart). Read from the records, not from the truth.
    with cd.session() as q:
        for r in q("""SELECT patient_id FROM clinical_event WHERE diagnosis_code IN ('C92.00', 'C92.01', 'C92.02')
                      GROUP BY patient_id, SUBSTR(event_date, 1, 10) HAVING COUNT(DISTINCT diagnosis_code) > 1"""):
            if r['patient_id'] in truth:
                truth[r['patient_id']]['quality']['status_codes_same_day'] = True

    field_counts = defaultdict(Counter)            # field -> Counter of 'truth/engine'
    field_causes = defaultdict(Counter)            # field -> Counter of cause (disagreements and UNKNOWN)
    pair = Counter()                               # 'truth_eligible|outcome'
    prefilter_miss, fp_cases, fn_cases = 0, [], []
    unexplained = Counter()
    top = {t['protocol_code']: [] for t in trials}  # heap of (score, -pid, eligible) per trial, population only
    pop_elig = Counter()
    pop_size = Counter()
    B = 500
    for i in range(0, len(living), B):
        batch = living[i:i + B]
        evs = cd.evidence_for(batch)
        for pid in batch:
            ev, T = evs[pid], truth[pid]
            tev = truth_evidence(T, as_iso)
            for t in trials:
                crit = t['engine_criteria']
                eng = engine_evaluate({'evidence': ev}, {'criteria': crit}, as_of)
                tru = engine_evaluate({'evidence': tev}, {'criteria': crit}, as_of)
                t_eligible = all(r['status'] == 'PASS' for r in tru)
                outcome, score = cd._rollup(eng)
                pair[f"{'eligible' if t_eligible else 'ineligible'}|{outcome}"] += 1
                false_pass = []
                for c, r, tr in zip(crit, eng, tru):
                    field_counts[c['field']][f"{tr['status']}/{r['status']}"] += 1
                    if r['status'] == 'UNKNOWN' or (tr['status'] in ('PASS', 'FAIL') and r['status'] != tr['status']):
                        why = cause(c['field'], c, T, ev, as_of, r['status'])
                        field_causes[c['field']][why] += 1
                        if why == 'UNEXPLAINED':
                            unexplained[f"{c['field']} truth {tr['status']} engine {r['status']}"] += 1
                        if tr['status'] == 'FAIL' and r['status'] == 'PASS':
                            false_pass.append({'criterion': c['name'], 'field': c['field'], 'cause': why,
                                               'recorded': ev.get(c['field'], {}).get('value'), 'true': tev[c['field']]['value']})
                code = t['protocol_code']
                in_pop = pid in population[code]
                if t_eligible and not in_pop:
                    prefilter_miss += 1
                if not t_eligible and outcome == 'POTENTIAL_MATCH':
                    fp_cases.append({'patient_id': pid, 'trial': code, 'false_pass': false_pass})
                if t_eligible and outcome == 'NOT_MATCH':
                    fn_cases.append({'patient_id': pid, 'trial': code, 'false_fail': [
                        {'criterion': c['name'], 'field': c['field'], 'cause': cause(c['field'], c, T, ev, as_of, r['status']),
                         'recorded': ev.get(c['field'], {}).get('value'), 'true': tev[c['field']]['value']}
                        for c, r, tr in zip(crit, eng, tru) if r['status'] == 'FAIL']})
                if in_pop:
                    pop_size[code] += 1
                    pop_elig[code] += t_eligible
                    item = ((-OUTCOME_RANK[outcome], score, -pid), t_eligible)
                    h = top[code]
                    if len(h) < max(KS):
                        heapq.heappush(h, item)
                    elif item[0] > h[0][0]:
                        heapq.heapreplace(h, item)
        if progress:
            print(f'  {min(i + B, len(living)):,}/{len(living):,} patients', end='\r', flush=True)
    if progress:
        print()

    def p_at(k):
        vals, base = [], []
        for code, h in top.items():
            ranked = [e for _, e in sorted(h, key=lambda x: x[0], reverse=True)][:k]
            if pop_size[code] >= k and pop_elig[code] > 0:
                vals.append(sum(ranked) / k)
                base.append(pop_elig[code] / pop_size[code])
        return {'trials': len(vals), 'mean': round(sum(vals) / len(vals), 4) if vals else None,
                'baseline_mean': round(sum(base) / len(base), 4) if base else None}

    E = sum(v for k, v in pair.items() if k.startswith('eligible|'))
    get = lambda t, o: pair.get(f'{t}|{o}', 0)   # noqa: E731
    pm = get('eligible', 'POTENTIAL_MATCH') + get('ineligible', 'POTENTIAL_MATCH')
    fields = {}
    for f, cnt in sorted(field_counts.items()):
        n = sum(cnt.values())
        decided = {k: v for k, v in cnt.items() if not k.endswith('/UNKNOWN')}
        nd = sum(decided.values())
        fields[f] = {'evaluations': n, 'counts': dict(sorted(cnt.items())),
                     'unknown_rate': round(sum(v for k, v in cnt.items() if k.endswith('/UNKNOWN')) / n, 4),
                     'agreement_when_decided': round((cnt['PASS/PASS'] + cnt['FAIL/FAIL']) / nd, 4) if nd else None,
                     'false_pass': cnt['FAIL/PASS'], 'false_fail': cnt['PASS/FAIL'],
                     'causes': dict(field_causes[f].most_common())}
    fp_causes = Counter(x['cause'] for c in fp_cases for x in c['false_pass'])
    fn_causes = Counter(x['cause'] for c in fn_cases for x in c['false_fail'])
    return {
        'title': 'TrialMatch AI: rule-engine accuracy against the synthetic ground truth',
        'generated': time.strftime('%Y-%m-%dT%H:%M:%S'), 'engine': ENGINE_VERSION, 'seed': manifest['seed'], 'scale': manifest['scale'],
        'as_of': as_iso, 'reproduces_reference': same, 'runtime_s': round(time.time() - t0, 1),
        'population': {'patients': len(truth), 'living_evaluated': len(living), 'recruiting_trials': len(trials),
                       'pairs': sum(pair.values()), 'truly_eligible_pairs': E},
        'pair_level': {
            'confusion': {t: {o: get(t, o) for o in OUTCOME_RANK} for t in ('eligible', 'ineligible')},
            'sensitivity_not_excluded': round((get('eligible', 'POTENTIAL_MATCH') + get('eligible', 'REVIEW_REQUIRED')) / E, 4) if E else None,
            'recall_potential_match': round(get('eligible', 'POTENTIAL_MATCH') / E, 4) if E else None,
            'precision_potential_match': round(get('eligible', 'POTENTIAL_MATCH') / pm, 4) if pm else None,
            'false_positives': len(fp_cases), 'false_negatives': len(fn_cases),
            'false_positive_causes': dict(fp_causes.most_common()), 'false_negative_causes': dict(fn_causes.most_common()),
            'truly_eligible_hidden_by_prefilter': prefilter_miss},
        'precision_at_k': {str(k): p_at(k) for k in KS},
        'per_field': fields,
        'unexplained': dict(unexplained),
        'false_positive_examples': fp_cases[:25], 'false_negative_examples': fn_cases[:25],
    }


# ----------------------------------------------------------------------------- report
def pct(x):
    return 'n/a' if x is None else f'{100 * x:.1f} %'


def render(d):
    p, pl = d['population'], d['pair_level']
    c = pl['confusion']
    L = [f"# {d['title']}", '',
         '> Generated by `data_pipeline/evaluate_accuracy.py` from `docs/reports/accuracy.json`. Every number below comes from '
         'that file (checked by `tests/test_accuracy.py`).', '',
         'Because the data is synthetic, every patient has a known true state: the generator first draws a latent profile and '
         'only then writes records from it, with measurement noise, missing tests, stale records, occasional unit slips, '
         'indeterminate genomic results and conflicting notes. We re-ran the generator with the dataset\'s seed '
         f"(`{d['seed']}`, scale {d['scale']}), "
         + ('confirmed that every regenerated CSV is byte-identical to the loaded dataset, ' if d['reproduces_reference'] else '')
         + 'ran the app\'s own evidence builder and rules engine '
         f"(`{d['engine']}`, as of {d['as_of']}) on the recorded data, and compared each result with the same engine run on "
         'the true state.', '',
         '## Scope', '',
         f"- Patients: {p['patients']:,} ({p['living_evaluated']:,} living patients evaluated; deceased patients are never candidates).",
         f"- Recruiting trials: {p['recruiting_trials']}. Patient x trial pairs: {p['pairs']:,}, of which {p['truly_eligible_pairs']:,} are truly eligible.",
         '', '## Patient x trial outcome vs truth', '',
         '| Truth \\ engine | POTENTIAL_MATCH | REVIEW_REQUIRED | NOT_MATCH |', '|---|---:|---:|---:|']
    for t in ('eligible', 'ineligible'):
        L.append(f'| Truly {t} | ' + ' | '.join(f"{c[t][o]:,}" for o in OUTCOME_RANK) + ' |')
    L += ['',
          f"- **Truly eligible patients the engine does not exclude** (POTENTIAL_MATCH or REVIEW_REQUIRED): **{pct(pl['sensitivity_not_excluded'])}**. "
          'Screening must not lose eligible patients; REVIEW_REQUIRED sends them to a coordinator.',
          f"- Truly eligible patients shown as a clear POTENTIAL_MATCH: {pct(pl['recall_potential_match'])} (the rest need review because a record is missing or stale).",
          f"- Precision of POTENTIAL_MATCH (truly eligible among clear matches): **{pct(pl['precision_potential_match'])}**.",
          f"- False positives (clear match, truly ineligible): {pl['false_positives']:,}. False negatives (NOT_MATCH, truly eligible): {pl['false_negatives']:,}.",
          f"- Truly eligible pairs the app's SQL pre-filter would never show: {pl['truly_eligible_hidden_by_prefilter']:,}.", '']
    for title, key in (('Why the false positives happen', 'false_positive_causes'), ('Why the false negatives happen', 'false_negative_causes')):
        L += [f'### {title}', '', '| Cause (per wrong criterion) | Count |', '|---|---:|']
        L += [f'| {k} | {v:,} |' for k, v in pl[key].items()] or ['| none | 0 |']
        L.append('')
    L += ['## Ranking: Precision@K of the candidate list', '',
          'Within each trial\'s pre-filtered population, candidates are ranked by outcome (clear matches first), then match score. '
          '(The app scans the population in pages of 100 and sorts each page by match score.) '
          'Precision@K = share of the top K that is truly eligible, averaged over trials; the baseline is the share of truly eligible '
          'patients in the same populations (what a random order would give).', '',
          '| K | Trials | Precision@K | Baseline |', '|---:|---:|---:|---:|']
    for k, v in d['precision_at_k'].items():
        L.append(f"| {k} | {v['trials']} | {pct(v['mean'])} | {pct(v['baseline_mean'])} |")
    L += ['', '## Per criterion field', '',
          'Agreement counts only evaluations the engine decided (PASS or FAIL); UNKNOWN is the engine declining to decide.', '',
          '| Field | Evaluations | UNKNOWN rate | Agreement when decided | False PASS | False FAIL | Main reasons for UNKNOWN or disagreement |',
          '|---|---:|---:|---:|---:|---:|---|']
    for f, v in d['per_field'].items():
        reasons = '; '.join(f'{k} ({n:,})' for k, n in list(v['causes'].items())[:3]) or '-'
        L.append(f"| `{f}` | {v['evaluations']:,} | {pct(v['unknown_rate'])} | {pct(v['agreement_when_decided'])} | "
                 f"{v['false_pass']:,} | {v['false_fail']:,} | {reasons} |")
    L += ['', '## Investigation', '']
    if d['unexplained']:
        L.append('**Unexplained disagreements (engine bugs to fix):** ' + '; '.join(f'{k}: {v}' for k, v in d['unexplained'].items()))
    else:
        L.append('Every disagreement and every UNKNOWN has a data-quality cause; **no unexplained engine error was found**. '
                 'The engine passes a truly ineligible criterion only where the record itself is wrong, noisy or incomplete '
                 '(see the causes above).')
    same_day = d['per_field'].get('disease_status', {}).get('causes', {}).get('initial and status AML codes on the same day (the later timestamp wins)', 0)
    if same_day:
        L += ['', f'**Finding (record conflict):** {same_day:,} decided disease-status results are wrong because the patient\'s '
              'initial AML code (active) and status code (relapsed or remission) were recorded on the same day, with the initial '
              'code a few minutes later. The engine takes the latest code, so the order of two same-day entries decides the '
              'status. (The generator can give a patient several encounters with the same timestamp; the same artefact explains '
              'some "ECOG changed since the last assessment" results.) A stricter rule would '
              'treat conflicting same-day status codes as UNKNOWN; that changes the rules version and the precomputed '
              'screenings, so it is listed under future work rather than changed here.']
    hist = sum(v['causes'].get(k, 0) for v in d['per_field'].values()
               for k in ('transplant missing from the recorded procedure history', 'CNS disease missing from the records'))
    if hist:
        L += ['', f'**Main safety limit:** {hist:,} criterion results passed "no prior transplant" or "no active CNS disease" '
              'for a patient who truly has it, because the event is missing from the records. The engine treats a fresh, '
              'complete-looking history without the event as "none" (it cannot see what was never documented). This is why '
              'a POTENTIAL_MATCH is a prescreening result: the investigator confirms transplant and CNS history before contact.']
    L += ['', 'Limits: the truth is the generator\'s model, so this measures the engine against the kinds of record problems '
          'the generator simulates, not against real hospital data. Lab "truth" is the patient\'s underlying level; a single '
          'noisy measurement close to a threshold can land on either side, which a real coordinator would also see. '
          'True eligibility is computed by the **same rules engine** on the latent state, so this tests the evidence builder '
          'and the data (what the engine is given), not the rule logic itself: a wrong operator or threshold would affect both '
          'sides equally and cancel out; the rule logic is covered by the unit tests in `tests/test_eligibility.py`. The causes '
          'listed for UNKNOWN results are descriptive (an UNKNOWN is never counted as an error).', '',
          f"Run: {d['generated']}, {d['runtime_s']} s. Reproduce: `python data_pipeline/evaluate_accuracy.py --scale {d['scale']} "
          '--reference data_pipeline/output --json docs/reports/accuracy.json --md docs/ACCURACY.md`.', '']
    return '\n'.join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--scale', type=float, default=1.0)
    ap.add_argument('--seed', type=int)
    ap.add_argument('--work', default=str(ROOT / 'data' / 'accuracy-work'), help='scratch folder (git-ignored under data/)')
    ap.add_argument('--reference', help='CSV folder of the loaded dataset; regenerated CSVs must be identical to it')
    ap.add_argument('--reuse', action='store_true', help='reuse the regenerated CSVs, truth and SQLite in --work')
    ap.add_argument('--json', default=str(DEFAULT_JSON))
    ap.add_argument('--md', default=str(DEFAULT_MD))
    ap.add_argument('--render', action='store_true', help='only re-render --md from --json')
    a = ap.parse_args(argv)
    if not a.render:
        d = run(a.work, a.scale, a.seed, a.reference, a.reuse)
        Path(a.json).parent.mkdir(parents=True, exist_ok=True)
        Path(a.json).write_text(json.dumps(d, indent=1, default=str) + '\n', encoding='utf-8')
        print(f"pairs {d['population']['pairs']:,}; not excluded {pct(d['pair_level']['sensitivity_not_excluded'])}; "
              f"PM precision {pct(d['pair_level']['precision_potential_match'])}; unexplained {sum(d['unexplained'].values())}")
    d = json.loads(Path(a.json).read_text(encoding='utf-8'))
    Path(a.md).write_text(render(d), encoding='utf-8')
    print(f'Wrote {a.json} and {a.md}')
    return 1 if d['unexplained'] else 0


if __name__ == '__main__':
    sys.exit(main())
