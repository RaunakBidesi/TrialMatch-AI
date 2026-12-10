from datetime import date
from copy import deepcopy
import pytest
from app.eligibility import evaluate
TODAY=date(2026,11,6)
def criterion(field='age',op='gte',value=18,kind='inclusion'):
    return {'id':'c1','name':'Synthetic criterion','field':field,'operator':op,'value':value,'kind':kind,'max_age_days':30,'version':'test'}
def result(value,crit=None,**extra):
    crit=crit or criterion();ev={'value':value,'source':'synthetic-source','observed_at':'2026-11-05',**extra}
    return evaluate({'evidence':{crit['field']:ev}},{'criteria':[crit]},TODAY)[0]
@pytest.mark.parametrize('value,status',[(17,'FAIL'),(18,'PASS'),(120,'PASS'),(121,'UNKNOWN'),(-1,'UNKNOWN'),(True,'UNKNOWN'),('64','UNKNOWN'),(None,'UNKNOWN')])
def test_age_boundaries(value,status):assert result(value)['status']==status
@pytest.mark.parametrize('extra',[{'observed_at':'2020-01-01'},{'observed_at':'2026-12-01'},{'observed_at':'nonsense'},{'contradictory':True},{'source':''}])
def test_unreliable_evidence_unknown(extra):assert result(64,**extra)['status']=='UNKNOWN'
@pytest.mark.parametrize('value,status',[(False,'PASS'),(True,'FAIL'),(None,'UNKNOWN'),('no','UNKNOWN'),(0,'UNKNOWN')])
def test_exclusion_boolean_semantics(value,status):assert result(value,criterion('prior_allogeneic_transplant','eq',False,'exclusion'))['status']==status
@pytest.mark.parametrize('value,status',[(0,'PASS'),(2,'PASS'),(3,'FAIL'),(-1,'UNKNOWN'),(6,'UNKNOWN')])
def test_ecog(value,status):assert result(value,criterion('ecog','range',[0,2]))['status']==status

def test_missing_criteria_and_missing_fields():
    assert evaluate({}, {'criteria':[]},TODAY)==[]
    assert evaluate({}, {'criteria':[criterion()]},TODAY)[0]['status']=='UNKNOWN'
def test_unknown_protocol():assert result(True,criterion('unsupported','unsupported',None))['status']=='UNKNOWN'
def test_traceability():
    r=result(64);assert r['id']=='c1' and r['version']=='test' and r['source']=='synthetic-source' and r['date']=='2026-11-05'

@pytest.mark.parametrize('observed,status',[('2026-10-07','PASS'),('2026-10-06','UNKNOWN')])
def test_exact_evidence_age_boundary(observed,status):assert result(64,observed_at=observed)['status']==status


# --- rules-2.1: 'lte' operator and per-field plausibility bounds
@pytest.mark.parametrize('value,status',[(1.5,'PASS'),(1.51,'FAIL'),(0.05,'UNKNOWN'),(31,'UNKNOWN'),(None,'UNKNOWN')])
def test_lte_creatinine(value,status):assert result(value,criterion('creatinine','lte',1.5))['status']==status
@pytest.mark.parametrize('value,status',[(150,'PASS'),(99,'FAIL'),(0,'UNKNOWN'),(5000,'UNKNOWN')])
def test_platelets_not_capped_at_five(value,status):assert result(value,criterion('platelets','gte',100))['status']==status
def test_unlisted_numeric_field_keeps_conservative_bound():assert result(6,criterion('something_new','gte',1))['status']=='UNKNOWN'
