"""Read-only access to the synthetic EHR dataset (schema trialmatch_project).

Backend from PROJECT_DATABASE_URL:
  postgresql://...      Supabase / PostgreSQL (pooled read-only connections)
  sqlite:///<path>      offline copy built by data_pipeline/build_sqlite.py (tests, demos)

Dataset patients are evaluated as of DATASET_AS_OF (default 2026-12-01, the dataset's fixed as-of date),
so live results equal the precomputed screenings. Evidence comes from app/evidence.py, the same adapter
the generator used; eligibility from app/eligibility.py.
"""
from __future__ import annotations

import os, re, sqlite3, threading
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from decimal import Decimal

from .eligibility import evaluate as engine_evaluate, VERSION as ENGINE_VERSION
from .evidence import build_evidence, criterion_from_row, LAB_UNITS, DX_PREFIX_GROUP, CNS_CODE

try:
    import psycopg
except ImportError:  # pragma: no cover
    psycopg = None

DIAGNOSIS_LABEL = {"AML": "Acute myeloid leukemia", "MDS": "Myelodysplastic syndromes", "ALL": "Acute lymphoblastic leukemia",
                   "Lymphoma": "Lymphoma", "Multiple Myeloma": "Multiple myeloma", "Other": "Other hematologic condition"}
DX_NAMES = {"C92.00": "Acute myeloid leukemia, not in remission", "C92.01": "Acute myeloid leukemia, in remission",
            "C92.02": "Acute myeloid leukemia, in relapse", "D46.9": "Myelodysplastic syndrome", "C85.90": "Non-Hodgkin lymphoma",
            "C90.00": "Multiple myeloma", "C91.00": "Acute lymphoblastic leukemia", "D47.9": "Neoplasm of uncertain behavior, lymphoid/hematopoietic",
            "C79.31": "Secondary malignant neoplasm of brain (CNS involvement)", "I10": "Essential hypertension",
            "E11.9": "Type 2 diabetes mellitus", "D64.9": "Anemia", "R50.9": "Fever", "N18.3": "Chronic kidney disease, stage 3",
            "J44.9": "Chronic obstructive pulmonary disease", "E78.5": "Hyperlipidemia", "K21.9": "Gastro-esophageal reflux disease"}
TRIAL_STATUS_LABEL = {"RECRUITING": "Recruiting", "ACTIVE_NOT_RECRUITING": "Active, not recruiting", "COMPLETED": "Completed",
                      "NOT_YET_RECRUITING": "Not yet recruiting"}
HEME_PREFIXES = tuple(sorted(DX_PREFIX_GROUP))
EVENT_TYPES = ("LAB", "VITAL", "ASSESSMENT", "DIAGNOSIS", "MEDICATION", "PROCEDURE")
OUTCOMES = ("POTENTIAL_MATCH", "REVIEW_REQUIRED", "NOT_MATCH")
TREND_LABS = ("CREATININE", "BILIRUBIN", "AST", "ALT", "PLATELETS", "WBC", "HEMOGLOBIN", "LDH", "ECOG")


class DatasetUnavailable(RuntimeError):
    """The dataset is not configured or cannot be reached."""


class NotFound(LookupError):
    pass


def as_of() -> date:
    return date.fromisoformat(os.getenv("DATASET_AS_OF", "2026-12-01"))


def _url():
    return os.getenv("PROJECT_DATABASE_URL", "").strip()


def configured():
    return bool(_url())


# ----------------------------------------------------------------------------- backends
def _plain(v):
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    return v


class _Sqlite:
    kind = "sqlite"

    def __init__(self, path):
        self.path = path

    @contextmanager
    def conn(self):
        con = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True, check_same_thread=False)
        try:
            yield con
        finally:
            con.close()

    def query(self, con, sql, args=()):
        sql = sql.replace("%s", "?")
        args = [a.isoformat(sep=" ") if isinstance(a, datetime) else a.isoformat() if isinstance(a, date) else a for a in args]
        cur = con.execute(sql, args)
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, map(_plain, r))) for r in cur.fetchall()]


class _Postgres:
    kind = "postgres"

    def __init__(self, url):
        if psycopg is None:
            raise DatasetUnavailable("psycopg is not installed")
        self.url = url
        self.idle = []
        self.lock = threading.Lock()
        self.slots = threading.BoundedSemaphore(8)

    def _connect(self):
        con = psycopg.connect(self.url, connect_timeout=10, autocommit=True, prepare_threshold=None,
                              sslmode=os.getenv("PROJECT_DATABASE_SSLMODE", "require"))
        con.execute("SET default_transaction_read_only = on")
        con.execute("SET search_path TO trialmatch_project")
        con.execute("SET statement_timeout = '20s'")
        return con

    @contextmanager
    def conn(self):
        if not self.slots.acquire(timeout=30):          # at most MAX_CONNECTIONS concurrent connections
            raise DatasetUnavailable("Clinical dataset is busy; retry shortly.")
        con = None
        try:
            with self.lock:
                con = self.idle.pop() if self.idle else None
            if con is None or con.closed:
                con = self._connect()
            healthy = True
            try:
                yield con
            except _DRIVER_ERRORS:
                healthy = False                          # a driver/network error may leave the connection unusable
                raise
            finally:
                if healthy and not con.closed and con.info.transaction_status == psycopg.pq.TransactionStatus.IDLE:
                    with self.lock:
                        if len(self.idle) < 4:
                            self.idle.append(con)
                            con = None
                if con is not None:
                    con.close()
        finally:
            self.slots.release()

    def query(self, con, sql, args=()):
        cur = con.execute(sql, args)
        cols = [d.name for d in cur.description]
        return [dict(zip(cols, map(_plain, r))) for r in cur.fetchall()]


_backend_cache = {}
_backend_lock = threading.Lock()


def _backend():
    url = _url()
    if not url:
        raise DatasetUnavailable("The clinical dataset is not configured (set PROJECT_DATABASE_URL).")
    with _backend_lock:
        b = _backend_cache.get(url)
        if b is None:
            if url.startswith("sqlite:///"):
                b = _Sqlite(url[len("sqlite:///"):])
            elif url.startswith(("postgresql://", "postgres://")):
                b = _Postgres(url)
            else:
                raise DatasetUnavailable("PROJECT_DATABASE_URL must start with postgresql:// or sqlite:///")
            _backend_cache[url] = b
    return b


@contextmanager
def session():
    """Yield q(sql, args) -> list[dict]. Connection problems surface as DatasetUnavailable."""
    b = _backend()
    try:
        with b.conn() as con:
            yield lambda sql, args=(): b.query(con, sql, args)
    except _DRIVER_ERRORS as e:          # driver/network errors: report without leaking details
        raise DatasetUnavailable(f"Clinical dataset query failed ({type(e).__name__}).") from e


_DRIVER_ERRORS = (sqlite3.Error, OSError) + ((psycopg.Error,) if psycopg else ())


def _in(values):
    return "(" + ", ".join(["%s"] * len(values)) + ")"


def _years_before(d, years):
    try:
        return d.replace(year=d.year - years)
    except ValueError:          # 29 February
        return d.replace(year=d.year - years, day=28)


def _dob_bounds(age_min=None, age_max=None):
    """(dob_upper_inclusive, dob_lower_exclusive) so that age at as_of() is within [age_min, age_max]."""
    ref = as_of()
    upper = _years_before(ref, age_min) if age_min is not None else None
    lower = _years_before(ref, age_max + 1) if age_max is not None else None
    return upper, lower


def _age(dob):
    ref, d = as_of(), date.fromisoformat(str(dob)[:10])
    return ref.year - d.year - ((ref.month, ref.day) < (d.month, d.day))


def _bool(v):
    return v in (True, 1, "1", "true", "t")


def _like_escape(text):
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def parse_patient_id(value):
    """Accept 90001, '90001' or the MRN 'TM-00090001'."""
    s = str(value).strip().upper()
    m = re.fullmatch(r"TM-(\d{8})", s) or re.fullmatch(r"(\d{1,9})", s)
    if not m:
        raise NotFound("Unknown patient")
    return int(m.group(1))


def _initials(name):
    words = (name or "?").split()
    return (words[0][0] + (words[-1][0] if len(words) > 1 else "")).upper()


def mrn(pid):
    return f"TM-{int(pid):08d}"


# ----------------------------------------------------------------------------- status
def status():
    tables = ["patient", "encounter", "clinical_event", "clinical_note", "genomic_result", "trial",
              "eligibility_criterion", "screening_result", "screening_evidence"]
    with session() as q:
        counts = {t: q(f"SELECT COUNT(*) AS n FROM {t}")[0]["n"] for t in tables}
    return {"backend": _backend().kind, "as_of": as_of().isoformat(), "engine": ENGINE_VERSION, "counts": counts}


def get_dataset_status():            # backward-compatible name
    return status()["counts"]


# ----------------------------------------------------------------------------- patients
PATIENT_COLS = ("p.patient_id, p.mrn, p.display_name, p.date_of_birth, p.sex, p.race, p.ethnicity, p.zip_code, "
                "p.deceased_flag, p.primary_diagnosis, p.created_at")


def _patient_out(r):
    return {"patient_id": r["patient_id"], "mrn": r["mrn"], "name": r["display_name"], "dob": str(r["date_of_birth"])[:10],
            "age": _age(r["date_of_birth"]), "sex": r["sex"], "race": r["race"], "ethnicity": r["ethnicity"],
            "zip": r["zip_code"], "deceased": _bool(r["deceased_flag"]), "primary_diagnosis": r["primary_diagnosis"],
            "diagnosis_label": DIAGNOSIS_LABEL.get(r["primary_diagnosis"], r["primary_diagnosis"]),
            "registered": str(r["created_at"])[:10] if r.get("created_at") else None}


def list_patients(q="", diagnosis=None, sex=None, age_min=None, age_max=None, after=0, limit=50):
    where, args = [], []
    text = (q or "").strip()
    if text:
        up = text.upper()
        if re.fullmatch(r"\d{1,9}", text):
            where.append("p.patient_id = %s"); args.append(int(text))
        elif up.startswith("TM-"):
            where.append("p.mrn LIKE %s ESCAPE '\\'"); args.append(_like_escape(up) + "%")
        else:
            where.append("LOWER(p.display_name) LIKE %s ESCAPE '\\'"); args.append("%" + _like_escape(text.lower()) + "%")
    if diagnosis:
        where.append("p.primary_diagnosis = %s"); args.append(diagnosis)
    if sex:
        where.append("p.sex = %s"); args.append(sex)
    upper, lower = _dob_bounds(age_min, age_max)
    if upper:
        where.append("p.date_of_birth <= %s"); args.append(upper)
    if lower:
        where.append("p.date_of_birth > %s"); args.append(lower)
    base = " AND ".join(where) or "1=1"
    with session() as qy:
        total = qy(f"SELECT COUNT(*) AS n FROM patient p WHERE {base}", args)[0]["n"]
        rows = qy(f"""SELECT {PATIENT_COLS},
                        (SELECT MAX(e.encounter_date) FROM encounter e WHERE e.patient_id = p.patient_id) AS last_encounter
                      FROM patient p WHERE {base} AND p.patient_id > %s ORDER BY p.patient_id LIMIT %s""",
                  args + [int(after or 0), int(limit) + 1])
    more = len(rows) > limit
    rows = rows[:limit]
    out = []
    for r in rows:
        x = _patient_out(r)
        x["last_encounter"] = str(r["last_encounter"])[:10] if r["last_encounter"] else None
        out.append(x)
    return {"patients": out, "total": total, "next_after": out[-1]["patient_id"] if more and out else None, "limit": limit}


def get_patients(search="", limit=50, offset=0):     # backward-compatible name
    return list_patients(q=search, limit=limit)["patients"]


def _events_for(q, pids, cutoff=None):
    cutoff = cutoff or (as_of() + timedelta(days=1))
    return q(f"""SELECT event_id, patient_id, event_date, event_type, diagnosis_code, lab_code, lab_value,
                        medication_code, procedure_code, provider_id, encounter_id
                 FROM clinical_event WHERE patient_id IN {_in(pids)} AND event_date < %s
                 ORDER BY patient_id, event_date, event_id""", list(pids) + [cutoff])


def _genomics_for(q, pids):
    return q(f"""SELECT genomic_id, patient_id, test_date, gene, variant, result, test_type, lab_name
                 FROM genomic_result WHERE patient_id IN {_in(pids)} ORDER BY patient_id, test_date, genomic_id""", list(pids))


def _notes_for(q, pids, since=None):
    sql = f"SELECT note_id, patient_id, note_date, note_type, note_text FROM clinical_note WHERE patient_id IN {_in(pids)}"
    args = list(pids)
    if since:
        sql += " AND note_date >= %s"; args.append(since)
    return q(sql + " ORDER BY patient_id, note_date, note_id", args)


def _evidence(patient_row, events, genomics, notes):
    ev = build_evidence(date.fromisoformat(str(patient_row["date_of_birth"])[:10]), as_of(),
                        [{"ref": e["event_id"], "date": e["event_date"], "dx": e["diagnosis_code"] or "", "lab": e["lab_code"] or "",
                          "value": e["lab_value"], "proc": e["procedure_code"] or ""} for e in events],
                        [{"ref": g["genomic_id"], "date": g["test_date"], "gene": g["gene"], "variant": g["variant"], "result": g["result"]}
                         for g in genomics],
                        [{"ref": n["note_id"], "date": n["note_date"], "text": n["note_text"] or ""} for n in notes])
    for v in ev.values():                     # JSON-friendly source pointer
        kind, ref = v.pop("ref", (None, None))
        v["source_table"] = {"EVENT": "clinical_event", "GENOMIC": "genomic_result", "NOTE": "clinical_note",
                             "PATIENT": "patient"}.get(kind)
        v["source_id"] = ref if ref is not None else (patient_row["patient_id"] if kind == "PATIENT" else None)
    return ev


def evidence_for(pids):
    """{patient_id: evidence} for many patients, three batched queries."""
    pids = sorted({int(p) for p in pids})
    if not pids:
        return {}
    since = _years_before(as_of(), 1)
    with session() as q:
        pts = {r["patient_id"]: r for r in q(f"SELECT {PATIENT_COLS} FROM patient p WHERE p.patient_id IN {_in(pids)}", pids)}
        evs, gens, notes = _events_for(q, pids), _genomics_for(q, pids), _notes_for(q, pids, since)
    by = {p: ([], [], []) for p in pids}
    for e in evs:
        by[e["patient_id"]][0].append(e)
    for g in gens:
        by[g["patient_id"]][1].append(g)
    for n in notes:
        by[n["patient_id"]][2].append(n)
    return {p: _evidence(pts[p], *by[p]) for p in pids if p in pts}


def patient_chart(pid):
    pid = parse_patient_id(pid)
    with session() as q:
        rows = q(f"SELECT {PATIENT_COLS} FROM patient p WHERE p.patient_id = %s", [pid])
        if not rows:
            raise NotFound("Unknown patient")
        prow = rows[0]
        events = _events_for(q, [pid])
        genomics = _genomics_for(q, [pid])
        notes = _notes_for(q, [pid])
        enc_total = q("SELECT COUNT(*) AS n FROM encounter WHERE patient_id = %s", [pid])[0]["n"]
        encounters = q("""SELECT e.encounter_id, e.encounter_date, e.encounter_type, e.admission_source, e.discharge_status,
                                 f.name AS facility, pr.name AS provider, pr.specialty
                          FROM encounter e LEFT JOIN facility f ON f.facility_id = e.facility_id
                          LEFT JOIN provider pr ON pr.provider_id = e.provider_id
                          WHERE e.patient_id = %s ORDER BY e.encounter_date DESC, e.encounter_id DESC LIMIT 25""", [pid])
        screenings = q("""SELECT s.screening_id, t.protocol_code, t.title, s.screening_status, s.match_score, s.screened_at, s.as_of
                          FROM screening_result s JOIN trial t ON t.trial_id = s.trial_id
                          WHERE s.patient_id = %s ORDER BY s.screened_at DESC""", [pid])
    since = _years_before(as_of(), 1).isoformat()
    evidence = _evidence(prow, events, genomics, [n for n in notes if str(n["note_date"])[:10] >= since])

    latest, trends = {}, {}
    meds, dxs, procs = {}, {}, {}
    for e in events:
        code, day = e["lab_code"], str(e["event_date"])[:10]
        if code and e["lab_value"] is not None:
            latest[code] = {"code": code, "value": e["lab_value"], "unit": LAB_UNITS.get(code, ""), "date": day,
                            "event_id": e["event_id"], "type": e["event_type"]}
            if code in TREND_LABS:
                trends.setdefault(code, []).append({"date": day, "value": e["lab_value"]})
        for bucket, key in ((meds, "medication_code"), (dxs, "diagnosis_code"), (procs, "procedure_code")):
            c = e[key]
            if c:
                b = bucket.setdefault(c, {"code": c, "first": day, "last": day, "count": 0})
                b["last"], b["count"] = day, b["count"] + 1
    for k in trends:
        trends[k] = trends[k][-12:]
    for c, b in dxs.items():
        b["description"] = DX_NAMES.get(c, "")
    by_type = {}
    for e in events:
        by_type[e["event_type"]] = by_type.get(e["event_type"], 0) + 1
    p = _patient_out(prow)
    return {
        "patient": p,
        "as_of": as_of().isoformat(),
        "summary": {"encounters": enc_total, "events": len(events), "events_by_type": by_type, "notes": len(notes),
                    "genomic_results": len(genomics),
                    "first_seen": str(events[0]["event_date"])[:10] if events else None,
                    "last_seen": str(events[-1]["event_date"])[:10] if events else None},
        "evidence": evidence,
        "latest_labs": sorted(latest.values(), key=lambda x: (x["type"], x["code"])),
        "lab_trends": trends,
        "medications": sorted(meds.values(), key=lambda x: x["last"], reverse=True),
        "diagnoses": sorted(dxs.values(), key=lambda x: x["last"], reverse=True),
        "procedures": sorted(procs.values(), key=lambda x: x["last"], reverse=True),
        "genomics": [{"genomic_id": g["genomic_id"], "date": str(g["test_date"])[:10], "gene": g["gene"], "variant": g["variant"],
                      "result": g["result"], "test_type": g["test_type"], "lab": g["lab_name"]} for g in reversed(genomics)],
        "encounters": [{"encounter_id": e["encounter_id"], "date": e["encounter_date"], "type": e["encounter_type"],
                        "admission_source": e["admission_source"], "discharge_status": e["discharge_status"],
                        "facility": e["facility"], "provider": e["provider"], "specialty": e["specialty"]} for e in encounters],
        "notes": [{"note_id": n["note_id"], "date": n["note_date"], "type": n["note_type"], "text": n["note_text"]}
                  for n in list(reversed(notes))[:10]],
        "screenings": [{"screening_id": s["screening_id"], "protocol_code": s["protocol_code"], "title": s["title"],
                        "status": s["screening_status"], "match_score": s["match_score"], "screened_at": s["screened_at"],
                        "as_of": s["as_of"]} for s in screenings],
    }


def _cursor(before):
    """'YYYY-MM-DD HH:MM:SS|id' -> (timestamp, id)."""
    if not before:
        return None
    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\|(\d{1,12})", before)
    if not m:
        raise ValueError("Invalid cursor")
    return datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S"), int(m.group(2))


def _exists(q, pid):
    if not q("SELECT 1 AS x FROM patient WHERE patient_id = %s", [pid]):
        raise NotFound("Unknown patient")


def patient_events(pid, event_type=None, before=None, limit=100):
    pid = parse_patient_id(pid)
    if event_type and event_type not in EVENT_TYPES:
        raise ValueError("Unknown event type")
    cur = _cursor(before)
    where, args = ["patient_id = %s"], [pid]
    if event_type:
        where.append("event_type = %s"); args.append(event_type)
    if cur:
        where.append("(event_date < %s OR (event_date = %s AND event_id < %s))"); args += [cur[0], cur[0], cur[1]]
    with session() as q:
        _exists(q, pid)
        total = q("SELECT COUNT(*) AS n FROM clinical_event WHERE patient_id = %s" + (" AND event_type = %s" if event_type else ""),
                  [pid] + ([event_type] if event_type else []))[0]["n"]
        rows = q(f"""SELECT event_id, event_date, event_type, diagnosis_code, lab_code, lab_value, medication_code, procedure_code,
                            encounter_id FROM clinical_event WHERE {' AND '.join(where)}
                     ORDER BY event_date DESC, event_id DESC LIMIT %s""", args + [int(limit) + 1])
    more = len(rows) > limit
    rows = rows[:limit]
    for r in rows:
        r["unit"] = LAB_UNITS.get(r["lab_code"] or "", "")
        r["code"] = r["lab_code"] or r["diagnosis_code"] or r["medication_code"] or r["procedure_code"]
        if r["diagnosis_code"]:
            r["description"] = DX_NAMES.get(r["diagnosis_code"], "")
    nxt = f"{rows[-1]['event_date']}|{rows[-1]['event_id']}" if more and rows else None
    return {"events": rows, "total": total, "next_before": nxt}


def patient_notes(pid, before=None, limit=20):
    pid = parse_patient_id(pid)
    cur = _cursor(before)
    where, args = ["patient_id = %s"], [pid]
    if cur:
        where.append("(note_date < %s OR (note_date = %s AND note_id < %s))"); args += [cur[0], cur[0], cur[1]]
    with session() as q:
        _exists(q, pid)
        total = q("SELECT COUNT(*) AS n FROM clinical_note WHERE patient_id = %s", [pid])[0]["n"]
        rows = q(f"""SELECT note_id, note_date, note_type, note_text FROM clinical_note WHERE {' AND '.join(where)}
                     ORDER BY note_date DESC, note_id DESC LIMIT %s""", args + [int(limit) + 1])
    more = len(rows) > limit
    rows = rows[:limit]
    return {"notes": [{"note_id": r["note_id"], "date": r["note_date"], "type": r["note_type"], "text": r["note_text"]} for r in rows],
            "total": total, "next_before": f"{rows[-1]['note_date']}|{rows[-1]['note_id']}" if more and rows else None}


# ----------------------------------------------------------------------------- trials
TRIAL_COLS = "trial_id, nct_id, protocol_code, title, phase, condition, sponsor, start_date, end_date, status"


def _trial_out(r):
    return {"trial_id": r["trial_id"], "nct": r["nct_id"], "protocol_code": r["protocol_code"], "title": r["title"],
            "phase": r["phase"], "condition": r["condition"], "sponsor": r["sponsor"],
            "start_date": str(r["start_date"])[:10] if r["start_date"] else None,
            "end_date": str(r["end_date"])[:10] if r["end_date"] else None,
            "status_code": r["status"], "status": TRIAL_STATUS_LABEL.get(r["status"], r["status"])}


def _criteria_rows(q, trial_id):
    return q("""SELECT criterion_id, criterion_type, criterion_text, structured_field, operator, value, unit, max_age_days
                FROM eligibility_criterion WHERE trial_id = %s ORDER BY criterion_id""", [trial_id])


def engine_criteria(rows):
    return [criterion_from_row(c["structured_field"], c["operator"], str(c["value"]), c["unit"] or "", c["max_age_days"],
                               criterion_id=f"c{c['criterion_id']}", name=c["criterion_text"],
                               kind=(c["criterion_type"] or "").lower(), version="dataset-v2") for c in rows]


def list_trials(q="", status_code=None):
    where, args = [], []
    if q:
        where.append("(LOWER(title) LIKE %s ESCAPE '\\' OR LOWER(protocol_code) LIKE %s ESCAPE '\\' OR LOWER(nct_id) LIKE %s ESCAPE '\\' "
                     "OR LOWER(condition) LIKE %s ESCAPE '\\')")
        args += ["%" + _like_escape(q.strip().lower()) + "%"] * 4
    if status_code:
        where.append("status = %s"); args.append(status_code)
    with session() as qy:
        rows = qy(f"""SELECT {TRIAL_COLS},
                        (SELECT COUNT(*) FROM eligibility_criterion c WHERE c.trial_id = t.trial_id) AS criteria,
                        (SELECT COUNT(*) FROM screening_result s WHERE s.trial_id = t.trial_id) AS screened,
                        (SELECT COUNT(*) FROM screening_result s WHERE s.trial_id = t.trial_id AND s.screening_status = 'POTENTIAL_MATCH') AS potential
                      FROM trial t WHERE {' AND '.join(where) or '1=1'} ORDER BY trial_id""", args)
    return [dict(_trial_out(r), criteria=r["criteria"], screened=r["screened"], potential_matches=r["potential"]) for r in rows]


def trial(code):
    with session() as q:
        rows = q(f"SELECT {TRIAL_COLS} FROM trial WHERE protocol_code = %s", [str(code)])
        if not rows:
            raise NotFound("Unknown trial")
        t = _trial_out(rows[0])
        crit = _criteria_rows(q, t["trial_id"])
    t["criteria"] = [{"criterion_id": c["criterion_id"], "id": f"c{c['criterion_id']}", "kind": (c["criterion_type"] or "").lower(),
                      "text": c["criterion_text"], "field": c["structured_field"], "operator": c["operator"], "value": c["value"],
                      "unit": c["unit"], "max_age_days": c["max_age_days"]} for c in crit]
    t["engine_criteria"] = engine_criteria(crit)
    return t


def _rollup(results):
    statuses = [r["status"] for r in results]
    outcome = "NOT_MATCH" if "FAIL" in statuses else "REVIEW_REQUIRED" if "UNKNOWN" in statuses else "POTENTIAL_MATCH"
    return outcome, round(100 * statuses.count("PASS") / max(1, len(statuses)), 2)


def evaluate_with(evidence, t):
    results = engine_evaluate({"evidence": evidence}, {"criteria": t["engine_criteria"]}, as_of())
    for r in results:
        src = evidence.get(r["field"], {})
        r["source_table"], r["source_id"] = src.get("source_table"), src.get("source_id")
    return results


def evaluate(pid, code):
    pid = parse_patient_id(pid)
    t = trial(code)
    ev = evidence_for([pid]).get(pid)
    if ev is None:
        raise NotFound("Unknown patient")
    results = evaluate_with(ev, t)
    outcome, score = _rollup(results)
    return {"patient_id": pid, "mrn": mrn(pid), "protocol_code": t["protocol_code"], "as_of": as_of().isoformat(),
            "engine": ENGINE_VERSION, "outcome": outcome, "match_score": score, "criteria": results}


# ----------------------------------------------------------------------------- candidate search
def _population_filter(t, include_deceased):
    """SQL restricting patients to those the trial's diagnosis and age criteria could still pass or leave UNKNOWN.

    A patient is excluded only when the engine would certainly FAIL them:
      - diagnosis: a coded hematologic diagnosis in another group (primary_diagnosis mirrors the coded group) AND
        documented activity inside the criterion's freshness window (otherwise the diagnosis is stale -> UNKNOWN);
        patients with no coded hematologic diagnosis stay in (diagnosis UNKNOWN, needs review);
      - age: outside the criterion (age comes from date of birth, so it is always known and fresh)."""
    where, args = [], []
    end = as_of() + timedelta(days=1)
    for c in t["engine_criteria"]:
        if c["field"] == "diagnosis" and c["operator"] == "eq":
            fresh_from = as_of() - timedelta(days=int(c["max_age_days"]))
            where.append(f"""(p.primary_diagnosis = %s
                OR NOT EXISTS (SELECT 1 FROM clinical_event e WHERE e.patient_id = p.patient_id AND e.diagnosis_code IS NOT NULL
                               AND e.diagnosis_code <> %s AND SUBSTR(e.diagnosis_code, 1, 3) IN {_in(HEME_PREFIXES)})
                OR NOT EXISTS (SELECT 1 FROM clinical_event e WHERE e.patient_id = p.patient_id
                               AND e.event_date >= %s AND e.event_date < %s))""")
            args += [c["value"], CNS_CODE, *HEME_PREFIXES, fresh_from, end]
        elif c["field"] == "age" and c["operator"] in ("gte", "range"):
            lo, hi = (c["value"], None) if c["operator"] == "gte" else (c["value"][0], c["value"][1])
            upper, lower = _dob_bounds(int(lo), int(hi) if hi is not None else None)
            where.append("p.date_of_birth <= %s"); args.append(upper)
            if lower:
                where.append("p.date_of_birth > %s"); args.append(lower)
    if not include_deceased:
        where.append("(p.deceased_flag IS NULL OR p.deceased_flag = %s)"); args.append(False)
    return " AND ".join(where) or "1=1", args


_population_cache = {}


def candidates(code, after=0, scan=100, outcome=None, include_deceased=False):
    if outcome and outcome not in OUTCOMES:
        raise ValueError("Unknown outcome")
    t = trial(code)
    where, args = _population_filter(t, include_deceased)
    key = (_url(), t["trial_id"], include_deceased, as_of())
    with session() as q:
        if key not in _population_cache:
            _population_cache[key] = q(f"SELECT COUNT(*) AS n FROM patient p WHERE {where}", args)[0]["n"]
        page = q(f"""SELECT {PATIENT_COLS} FROM patient p WHERE {where} AND p.patient_id > %s
                     ORDER BY p.patient_id LIMIT %s""", args + [int(after or 0), int(scan)])
    evid = evidence_for([r["patient_id"] for r in page])
    rows, tally = [], {o: 0 for o in OUTCOMES}
    for r in page:
        results = evaluate_with(evid[r["patient_id"]], t)
        oc, score = _rollup(results)
        tally[oc] += 1
        if outcome and oc != outcome:
            continue
        counts = {s: sum(x["status"] == s for x in results) for s in ("PASS", "FAIL", "UNKNOWN")}
        rows.append(dict(_patient_out(r), outcome=oc, match_score=score, counts=counts,
                         criteria=[{"id": x["id"], "name": x["name"], "status": x["status"]} for x in results]))
    rows.sort(key=lambda x: (-x["match_score"], x["patient_id"]))
    full = len(page) == int(scan)
    return {"protocol_code": t["protocol_code"], "as_of": as_of().isoformat(), "population": _population_cache[key],
            "scanned": len(page), "tally": tally, "rows": rows,
            "next_after": page[-1]["patient_id"] if full and page else None}


def precomputed(code, status_=None, after=0, limit=50):
    if status_ and status_ not in OUTCOMES:
        raise ValueError("Unknown outcome")
    t = trial(code)
    where, args = ["s.trial_id = %s"], [t["trial_id"]]
    if status_:
        where.append("s.screening_status = %s"); args.append(status_)
    with session() as q:
        total = q(f"SELECT COUNT(*) AS n FROM screening_result s WHERE {' AND '.join(where)}", args)[0]["n"]
        rows = q(f"""SELECT s.screening_id, s.match_score, s.screening_status, s.screened_at, s.engine_version, s.as_of, {PATIENT_COLS}
                     FROM screening_result s JOIN patient p ON p.patient_id = s.patient_id
                     WHERE {' AND '.join(where)} AND s.screening_id > %s ORDER BY s.screening_id LIMIT %s""",
                 args + [int(after or 0), int(limit) + 1])
    more = len(rows) > limit
    rows = rows[:limit]
    return {"protocol_code": t["protocol_code"], "total": total,
            "rows": [dict(_patient_out(r), screening_id=r["screening_id"], outcome=r["screening_status"], match_score=r["match_score"],
                          screened_at=r["screened_at"], engine_version=r["engine_version"], as_of=r["as_of"]) for r in rows],
            "next_after": rows[-1]["screening_id"] if more and rows else None}


def precomputed_evidence(screening_id):
    with session() as q:
        return q("""SELECT v.criterion_id, v.result, v.evidence_text, v.source_type, v.source_id
                    FROM screening_evidence v WHERE v.screening_id = %s ORDER BY v.criterion_id""", [int(screening_id)])


# ----------------------------------------------------------------------------- workflow / copilot helpers
def snapshot(pid):
    """Patient payload in the workflow (trialmatch_app) format: summary strings + evidence frozen as of as_of()."""
    c = patient_chart(pid)
    p = c["patient"]
    labs = {x["code"]: x for x in c["latest_labs"]}
    lab_txt = " · ".join(f"{k.title()} {labs[k]['value']:g} {labs[k]['unit']} ({labs[k]['date']})"
                         for k in ("CREATININE", "BILIRUBIN", "PLATELETS", "WBC") if k in labs) or "No laboratory results"
    gen = {}
    for g in c["genomics"]:
        gen.setdefault(g["gene"], g)
    gen_txt = " · ".join(f"{k} {v['result'].lower()}" for k, v in sorted(gen.items())) or "No genomic results"
    return {"id": p["mrn"], "patient_id": p["patient_id"], "source": "trialmatch_project", "name": p["name"], "mrn": p["mrn"],
            "age": p["age"], "sex": p["sex"], "dob": p["dob"], "initials": _initials(p["name"]),
            "diagnosis": p["diagnosis_label"], "deceased": p["deceased"], "last": c["summary"]["last_seen"] or "No encounters",
            "encounters": c["summary"]["encounters"],
            "meds": " · ".join(m["code"].title() for m in c["medications"][:3]) or "No medications recorded",
            "labs": lab_txt, "genomics": gen_txt, "evidence": c["evidence"], "as_of": c["as_of"]}


def trial_snapshot(code):
    t = trial(code)
    return {"id": t["protocol_code"], "trial_id": t["trial_id"], "source": "trialmatch_project", "nct": t["nct"], "title": t["title"],
            "phase": t["phase"], "condition": t["condition"], "status": t["status"], "sponsor": t["sponsor"],
            "protocol_version": "dataset-v2", "synthetic": True, "matches": 0, "criteria": t["engine_criteria"]}


def copilot_context(pid, code, results):
    """Compact, bounded context for the local model (capped by main.fit_context at 12,000 JSON characters; fits OLLAMA_NUM_CTX, default 8192 tokens)."""
    c = patient_chart(pid)
    p = c["patient"]
    gen = {}
    for g in c["genomics"]:
        gen.setdefault(g["gene"], {"result": g["result"], "variant": g["variant"], "date": g["date"]})
    ctx = {"patient": {"mrn": p["mrn"], "name": p["name"], "age": p["age"], "sex": p["sex"], "diagnosis": p["diagnosis_label"],
                       "deceased": p["deceased"], "as_of": c["as_of"], "encounters": c["summary"]["encounters"],
                       "last_seen": c["summary"]["last_seen"]},
           "latest_labs": [{"code": x["code"], "value": x["value"], "unit": x["unit"], "date": x["date"]} for x in c["latest_labs"]
                           if x["type"] in ("LAB", "ASSESSMENT")],
           "genomics": gen,
           "medications": [{"code": m["code"], "last": m["last"]} for m in c["medications"][:6]],
           "diagnoses": [{"code": d["code"], "description": d["description"], "last": d["last"]} for d in c["diagnoses"][:6]],
           "procedures": [{"code": x["code"], "last": x["last"]} for x in c["procedures"][:6]],
           "recent_notes": [{"date": str(n["date"])[:10], "type": n["type"], "text": (n["text"] or "")[:400]} for n in c["notes"][:3]],
           "criteria": [{"id": r["id"], "criterion": r["name"], "status": r["status"], "evidence": r["detail"][:300],
                         "source": r["source"], "observed_at": r["date"]} for r in results],
           "protocol": code}
    return ctx
