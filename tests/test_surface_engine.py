"""Shadow adapter/selection software fixtures, never acceptance evidence."""
from datetime import datetime,timedelta,timezone
import copy
import numpy as np
import pytest
from pipelines.weather import surface_forecast as f,surface_engine as e

ORIGIN=datetime(2026,1,1,tzinfo=timezone.utc)


def cube(name='ai',source='ERA5_AI',values=None,available=True,mode='shadow',receipt=None):
    x=np.ones(f.SHAPE);x[:,0]=290;x[:,1]=280;x[:,6]=-10
    return f.ForecastCube.create(run_id=name,issue_time=ORIGIN,produced_at=ORIGIN+timedelta(hours=1),
        available_at=ORIGIN+timedelta(hours=2) if available else None,mode=mode,values=x if values is None else values,
        provenance=f.Provenance(source,'v1',name,{'fixture':'a'*64},generation_receipt_sha256=receipt,
            independent_ai=source=='ERA5_AI',initial_state_source='ERA5_final' if source=='ERA5_AI' else None))


def policy(names=('ai','raw'),purpose='shadow',approved=False):
    evidence={name:e.ValidationEvidence(name,'ERA5_AI' if name=='ai' else 'ECMWF_RAW','prospective' if approved else 'validation',
        'a'*64,'b'*64,'c'*64,'d'*64,True,operational_approved=approved) for name in names}
    return e.SelectionPolicy('software_fixture_policy',{(t,h):names for t in f.TARGETS for h in f.LEADS},evidence,purpose)


def test_normalized_raw_adapter_complete_units_and_no_source_mutation():
    c=cube('raw','ECMWF_RAW');rows=list(c.rows());before=copy.deepcopy(rows)
    for row in rows:
        if row['target']=='tp':row['value']/=1000;row['unit']='m'
    snapshot=copy.deepcopy(rows)
    result=e.from_rows(rows,run_id='raw',issue_time=c.issue_time,produced_at=c.produced_at,available_at=c.available_at,
        mode=c.mode,provenance=c.provenance)
    assert np.array_equal(result.values,c.values) and rows==snapshot and len(before)==7560


@pytest.mark.parametrize('change',[lambda r:r.update(unit='W m-2'),lambda r:r.update(interval_start=ORIGIN.isoformat()),
    lambda r:r.update(issue_time=(ORIGIN+timedelta(hours=6)).isoformat()),lambda r:r.update(cumulative=True)])
def test_adapter_rejects_unverified_units_intervals_and_cycles(change):
    c=cube();rows=list(c.rows());row=next(r for r in rows if r['target']=='ssr' and r['lead_hours']==12);change(row)
    with pytest.raises(ValueError):e.from_rows(rows,run_id=c.run_id,issue_time=c.issue_time,produced_at=c.produced_at,available_at=c.available_at,mode=c.mode,provenance=c.provenance)


def test_duplicate_rejected_and_partial_explicit():
    c=cube();rows=list(c.rows())
    args=dict(run_id=c.run_id,issue_time=c.issue_time,produced_at=c.produced_at,available_at=c.available_at,mode=c.mode,provenance=c.provenance)
    with pytest.raises(ValueError,match='Duplicate'):e.from_rows(rows+[rows[0]],**args)
    with pytest.raises(ValueError,match='Incomplete'):e.from_rows(rows[:1],**args)
    partial=e.from_rows(rows[:1],allow_partial=True,**args)
    assert partial.summary()['usable_values']==1


def test_same_origin_qc_fallback_and_per_cell_source():
    primary=cube();x=primary.values.copy();x[0,4,0,0]=-1
    primary=cube(values=x);raw=cube('raw','ECMWF_RAW')
    result=e.select({'ai':primary,'raw':raw},policy(),issue_time=ORIGIN,cutoff=ORIGIN+timedelta(hours=3))
    assert result.status=='complete' and result.source_index[0,4,0,0]!=result.source_index[0,4,0,1]
    assert result.values[0,4,0,0]==1 and primary.values[0,4,0,0]==-1
    assert len(list(result.rows()))==7560 and result.purpose=='shadow'


def test_unavailable_and_future_forecasts_fail_closed():
    c=cube(available=False,mode='retrospective')
    result=e.select({'ai':c},policy(('ai',)),issue_time=ORIGIN,cutoff=ORIGIN+timedelta(hours=3))
    assert result.status=='missing' and result.trace[0]['reason']=='unavailable_at_cutoff'
    c=cube()
    result=e.select({'ai':c},policy(('ai',)),issue_time=ORIGIN,cutoff=ORIGIN+timedelta(hours=1))
    assert result.status=='missing'


def test_operational_requires_real_receipt_and_approval():
    c=cube('raw','ECMWF_RAW',mode='operational')
    result=e.select({'raw':c},policy(('raw',),purpose='operational',approved=True),issue_time=ORIGIN,cutoff=ORIGIN+timedelta(hours=3))
    assert result.trace[0]['reason']=='generation_receipt_missing' and result.status=='missing'
    result=e.select({'raw':cube('raw','ECMWF_RAW',mode='operational',receipt='e'*64)},policy(('raw',),purpose='operational',approved=True),issue_time=ORIGIN,cutoff=ORIGIN+timedelta(hours=3))
    assert result.status=='complete'


def test_test_set_and_weak_rain_warning_evidence_rejected():
    record=e.ValidationEvidence('ai','ERA5_AI','historical_test','a'*64,'b'*64,'c'*64,'d'*64,True)
    with pytest.raises(ValueError,match='historical'):record.validate()
    result=e.select({'ai':cube(mode='operational',receipt='e'*64)},policy(('ai',),purpose='warning',approved=True),issue_time=ORIGIN,cutoff=ORIGIN+timedelta(hours=3))
    assert result.status=='missing' and result.trace[0]['reason']=='no_warning_skill_approval'


def test_no_approved_policy_created_from_test_errors():
    pol=policy();bad=dict(pol.priorities);bad.pop(('2t',360))
    with pytest.raises(ValueError,match='420'):e.SelectionPolicy('p',bad,pol.evidence).validate()


def test_correction_controls_preserve_frozen_base_and_signed_STR():
    base=cube();x=base.values.copy();x[:,4]=-1;x[:,5]=-2;base=cube(values=x);before=base.sha256()
    args=dict(model_version='corrected',correction_sha256='b'*64,produced_at=ORIGIN+timedelta(hours=2),available_at=ORIGIN+timedelta(hours=3))
    support=e.correction_control(base,None,arm='C3',**args)
    assert np.all(support.values[:,4:6]==0) and np.array_equal(support.values[:,6],base.values[:,6])
    raw=e.correction_control(base,np.ones(f.SHAPE),arm='C2',**args)
    assert raw.values[0,4,0,0]==0 and base.sha256()==before
    assert support.provenance.generation_receipt_sha256 is None
