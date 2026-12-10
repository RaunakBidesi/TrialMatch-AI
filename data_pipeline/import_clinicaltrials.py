#!/usr/bin/env python3
"""Fetch public AML study records and eligibility text from ClinicalTrials.gov API v2.

REFERENCE ONLY. Real protocols publish criteria as free text, which the rule engine cannot evaluate, and the
generated screenings reference the synthetic trial/criterion ids. Output therefore goes to
data_pipeline/output-reference/ and is never loaded by load_postgres.py.
"""
import argparse, csv, json, re, time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT=Path(__file__).resolve().parents[1]
TRIAL_COLS=["trial_id","nct_id","protocol_code","title","phase","condition","sponsor","start_date","end_date","status","created_at"]
CRIT_COLS=["criterion_id","trial_id","criterion_type","criterion_text","structured_field","operator","value","unit","max_age_days","created_at"]
def fetch(url):
    req=Request(url,headers={"User-Agent":"TrialMatchAI-course-project/1.0 contact: coursework"})
    with urlopen(req,timeout=30) as r: return json.loads(r.read().decode("utf-8"))
def date_or_empty(value):
    if not value: return ""
    # ClinicalTrials.gov date strings are commonly YYYY-MM or YYYY-MM-DD.
    return value[:10] if re.match(r"^\d{4}-\d{2}-\d{2}$",value) else (value+"-01" if re.match(r"^\d{4}-\d{2}$",value) else "")
def split_criteria(text):
    if not text: return []
    lines=[x.strip(" •\t-") for x in text.splitlines() if x.strip()]
    kind="UNCLASSIFIED"; out=[]
    for line in lines:
        low=line.lower().strip(" :")
        if low in ("inclusion criteria","inclusion criteria:","inclusion"):
            kind="INCLUSION"; continue
        if low in ("exclusion criteria","exclusion criteria:","exclusion"):
            kind="EXCLUSION"; continue
        if len(line)>3: out.append((kind,line))
    if not out: out=[("UNCLASSIFIED",text.strip())]
    return out
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",default=str(ROOT/"data_pipeline"/"output-reference"))
    p.add_argument("--condition",default="Acute Myeloid Leukemia")
    p.add_argument("--max-studies",type=int,default=100)
    a=p.parse_args(); out=Path(a.out); out.mkdir(parents=True,exist_ok=True)
    studies=[]; token=None
    while len(studies)<a.max_studies:
        params={"format":"json","pageSize":min(100,a.max_studies-len(studies)),"query.cond":a.condition}
        if token: params["pageToken"]=token
        url="https://clinicaltrials.gov/api/v2/studies?"+urlencode(params)
        payload=fetch(url); batch=payload.get("studies",[])
        if not batch: break
        studies.extend(batch); token=payload.get("nextPageToken")
        if not token: break
        time.sleep(0.25)
    trial_rows=[]; criterion_rows=[]; criterion_id=1
    now=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    for trial_id,study in enumerate(studies[:a.max_studies],1):
        ps=study.get("protocolSection",{})
        ident=ps.get("identificationModule",{})
        status=ps.get("statusModule",{})
        design=ps.get("designModule",{})
        cond=ps.get("conditionsModule",{})
        sponsor=ps.get("sponsorCollaboratorsModule",{}).get("leadSponsor",{})
        elig=ps.get("eligibilityModule",{})
        phases=", ".join(design.get("phases",[]) or [])
        conditions=", ".join(cond.get("conditions",[]) or []) or a.condition
        trial_rows.append([trial_id,ident.get("nctId",""),ident.get("nctId",""),ident.get("briefTitle") or ident.get("officialTitle",""),
            phases,conditions,sponsor.get("name",""),date_or_empty(status.get("studyFirstSubmitDate")),
            date_or_empty(status.get("completionDateStruct",{}).get("date")),
            status.get("overallStatus",""),now])
        for kind,text in split_criteria(elig.get("eligibilityCriteria","")):
            criterion_rows.append([criterion_id,trial_id,kind,text,"","","","","",now]); criterion_id+=1
    if not trial_rows: raise SystemExit("ClinicalTrials.gov returned no study records; no files were changed.")
    with (out/"trial.csv").open("w",newline="",encoding="utf-8") as f:
        w=csv.writer(f);w.writerow(TRIAL_COLS);w.writerows(trial_rows)
    with (out/"eligibility_criterion.csv").open("w",newline="",encoding="utf-8") as f:
        w=csv.writer(f);w.writerow(CRIT_COLS);w.writerows(criterion_rows)
    manifest_path=out/"manifest.json"
    if manifest_path.exists():
        m=json.loads(manifest_path.read_text())
        m["counts"]["trial"]=len(trial_rows);m["counts"]["eligibility_criterion"]=len(criterion_rows)
        m["trial_source"]="ClinicalTrials.gov API v2";m["trial_condition_query"]=a.condition
        m["synthetic_trial_records"]=False
        manifest_path.write_text(json.dumps(m,indent=2)+"\n")
    print(f"Imported {len(trial_rows)} public studies and {len(criterion_rows)} eligibility text rows.")
    print("Review trial.csv and eligibility_criterion.csv before loading; criteria are retained as text and are not automatically clinically structured.")
if __name__=="__main__": main()
