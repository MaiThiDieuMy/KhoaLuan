"""Local MLOps boundaries: real optimization smoke, no weather skill claim."""
from datetime import datetime, timezone
from types import SimpleNamespace
import json
import numpy as np
import pytest
from pipelines.weather import surface_training as t


def test_split_purges_overlapping_labels_and_never_bridges_gaps():
    roles, mature=t.split_origins(range(0, 4*120*6, 6))
    assert mature==480-67
    assert all(roles.values())
    assert max(roles['train'])+360 < min(roles['validation'])+6
    assert max(roles['validation'])+360 < min(roles['test'])+6
    hours=list(range(0,480*6,6));hours.remove(1440)
    gapped,_=t.split_origins(hours)
    for h in sum(gapped.values(),[]): assert 1440 not in range(h-42,h+361,6)


def test_insufficient_future_labels_never_become_training_ready():
    roles, mature=t.split_origins(range(0, 15*4*6, 6))
    assert mature==0 and not any(roles.values())
    roles, mature=t.split_origins(range(0, 40*4*6,6))
    assert mature>0 and not all(roles.values())


def test_coverage_separates_advertised_pending_from_completed(tmp_path,monkeypatch):
    monkeypatch.setattr(t,'ROOT',tmp_path)
    monkeypatch.setattr(t,'selection_bindings',lambda:{})
    monkeypatch.setattr(t,'BASE',tmp_path/'base');monkeypatch.setattr(t,'LAKE',tmp_path/'lake');monkeypatch.setattr(t,'STATE',tmp_path/'training')
    monkeypatch.setattr(t.ops,'STATE',tmp_path/'operations')
    t.ops.save(t.ops.STATE/'era5_status.json',dict(status='PASS',work_state='WAITING',result=dict(latest_advertised_day='2026-11-22')))
    result=t.coverage()
    assert result['daily']['latest_advertised_day']=='2026-11-22'
    assert result['daily']['first_day'] is None and result['daily']['complete_days']==0
    assert not result['training']['ready']
    assert not (t.STATE/'jobs').exists() # polling cannot start work


def test_only_published_daily_state_counts_and_same_day_editions_do_not_double_count(tmp_path,monkeypatch):
    monkeypatch.setattr(t,'ROOT',tmp_path)
    monkeypatch.setattr(t,'selection_bindings',lambda:{})
    monkeypatch.setattr(t,'BASE',tmp_path/'base');monkeypatch.setattr(t,'LAKE',tmp_path/'lake');monkeypatch.setattr(t,'STATE',tmp_path/'training')
    monkeypatch.setattr(t.ops,'STATE',tmp_path/'ops')
    for edition in ['0001','0005']:
        folder=t.LAKE/'states/2026-11-22'/edition
        t.ops.save(folder/'receipt.json',dict(schema='surface_learning_states_v1',shape=[4,7,6,3],day='2026-11-22',expver=edition))
        (folder/'states.npz').write_bytes(b'test fixture: receipt inventory does not attest tensor QC')
    t.BASE.mkdir();np.save(t.BASE/'valid_hour.npy',np.array(t.ops.day_hours('2026-11-22')))
    result=t.coverage()
    assert result['daily']['complete_days']==1 and result['training']['mature_origins']==0
    assert result['daily']['editions']=={'0001':1,'0005':1}
    assert result['inventory']==dict(total_states=4,overlap_states=4)


def test_enqueue_refuses_missing_support_missing_worker_and_duplicate(tmp_path,monkeypatch):
    monkeypatch.setattr(t,'STATE',tmp_path)
    status=dict(training=dict(ready=False,reasons=['missing labels'],worker_online=True),jobs=[])
    monkeypatch.setattr(t,'coverage',lambda:status)
    monkeypatch.setattr(t,'training_plan',lambda:dict(ready=True,selection_id='legacy-fixed',_identity={'roles':'fixed'}))
    with pytest.raises(ValueError,match='missing labels'):t.enqueue('fine_tune')
    status['training'].update(ready=True,worker_online=False)
    with pytest.raises(ValueError,match='Worker'):t.enqueue('fine_tune')
    status['training']['worker_online']=True
    status['jobs']=[dict(status='RUNNING')]
    with pytest.raises(ValueError,match='Đã có'):t.enqueue('fine_tune')
    status['jobs']=[]
    result=t.enqueue('fine_tune',actor='test operator')
    assert result['status']=='QUEUED' and result['actor']=='test operator'
    stored=t.ops.read(tmp_path/'jobs'/(result['job_id']+'.json'))
    assert stored['selection']['_identity']=={'roles':'fixed'}
    assert t.public_job(stored)==result
    for mode in ['shell', '../train', {}, None]:
        with pytest.raises(ValueError):t.enqueue(mode)


def test_validation_selects_checkpoint_even_if_later_test_score_would_look_better(tmp_path):
    import torch
    class Model(torch.nn.Module):
        def __init__(self):
            super().__init__();self.weight=torch.nn.Parameter(torch.tensor(0.));self.register_buffer('scale',torch.ones(7))
        def forward(self,x,past,future):return self.weight.expand(1,1,7,1,1)
    model=Model();baseline=Model(); calls=[]; validation=iter([.2,.4,.5])
    def score(network,role):
        calls.append((network is baseline,role,float(network.weight)))
        return dict(scaled_mae=next(validation) if role=='validation' else 1.)
    target=torch.ones((1,1,7,1,1));batches=lambda:iter([(target,target,target,target)])
    result=t.fit_models(model,baseline,batches,score,epochs=3,learning_rate=.1,folder=tmp_path)
    assert result['best_epoch']==1 and len(result['history'])==3
    assert [c[1] for c in calls]==['test','validation','validation','validation','test']
    assert float(model.weight)>0 and float(baseline.weight)==0
    assert float(model.weight)==pytest.approx(calls[1][2])


def test_failed_child_is_failed_job_not_completed_candidate(tmp_path,monkeypatch):
    monkeypatch.setattr(t,'STATE',tmp_path)
    t.ops.save(tmp_path/'jobs/fixture.json',dict(job_id='fixture',mode='fine_tune',status='QUEUED'))
    monkeypatch.setattr(t.subprocess,'run',lambda *a,**k:SimpleNamespace(returncode=1))
    assert t.work_once()['status']=='FAILED'
    assert 'result' not in t.ops.read(tmp_path/'jobs/fixture.json')


def test_worker_preserves_actionable_data_change_and_timeout_reasons(tmp_path,monkeypatch):
    monkeypatch.setattr(t,'STATE',tmp_path)
    t.ops.save(tmp_path/'jobs/fixture.json',dict(job_id='fixture',mode='fine_tune',status='QUEUED'))
    def failed(*args,**kwargs):
        kwargs['stdout'].write('ValueError: SELECTED_DATA_CHANGED_BEFORE_TRAINING\n')
        kwargs['stdout'].flush()
        return SimpleNamespace(returncode=1)
    monkeypatch.setattr(t.subprocess,'run',failed)
    assert t.work_once()['error']=='SELECTED_DATA_CHANGED_BEFORE_TRAINING'
    t.ops.save(tmp_path/'jobs/second.json',dict(job_id='second',mode='fine_tune',status='QUEUED'))
    def timeout(*args,**kwargs):raise t.subprocess.TimeoutExpired('fixture',1)
    monkeypatch.setattr(t.subprocess,'run',timeout)
    assert t.work_once()['error']=='TRAINING_TIMEOUT'


def test_admin_training_needs_explicit_confirmation_and_rejects_extra_flags(monkeypatch):
    from fastapi import HTTPException
    from app.api.routes.admin import weather_training
    called=[]
    monkeypatch.setattr(t,'enqueue',lambda mode,actor:called.append((mode,actor)) or {'status':'QUEUED'})
    for payload in [{'mode':'fine_tune'},{'mode':'fine_tune','confirm':False},{'mode':'fine_tune','confirm':True,'shell':'arbitrary'}]:
        with pytest.raises(HTTPException) as error:weather_training(payload,actor='operator')
        assert error.value.status_code==422
    assert not called
    assert weather_training({'mode':'fine_tune','confirm':True},actor='operator')['status']=='QUEUED'
    assert called==[('fine_tune','operator')]


def test_local_training_end_to_end_on_synthetic_tensors_saves_real_evidence(tmp_path,monkeypatch):
    """Integration fixture only: its numbers are never Weather research results."""
    import pandas as pd
    import torch
    from training.weather_ai_surface.model import SurfaceTCN
    from training.weather_ai_phase3.model import save_weights
    root=tmp_path
    for attr,relative in [('ROOT','.'),('BASE','base'),('MODEL','model'),('STATE','local'),('LAKE','lake'),('POLICY','config.json')]:
        monkeypatch.setattr(t,attr,root/relative)
    t.BASE.mkdir();t.MODEL.mkdir()
    config=dict(automatic_promotion=False,replay_origins=2,threads=1,seed=20261129,batch_size=32,epochs=1,learning_rate=.0001)
    t.ops.save(t.POLICY,config)
    norm=dict(mean=[300,290,1,1,1,100,-20],scale=[10,10,1,1,1,100,20])
    np.save(t.BASE/'valid_hour.npy',np.arange(120)*6)
    np.save(t.BASE/'states.npy',np.broadcast_to(np.array(norm['mean'])[None,:,None,None],(120,7,6,3)).astype('float32'))
    np.save(t.BASE/'qc.npy',np.zeros((120,7,6,3),dtype='uint8'))
    pd.DataFrame([dict(L=28,H=60,split='train',origin_index=28,target_end_hour=528)]).to_parquet(t.BASE/'windows.parquet')
    t.ops.save(t.BASE/'normalization.json',{'L28_H60':norm});t.ops.save(t.BASE/'manifest.json',{'fixture':True})
    architecture=dict(trial_id='L8_neighbor',L=8,spatial=True,width=2,dilations=[1],kernel_size=2,dropout=0.,decoder_width=4)
    net=SurfaceTCN(architecture,norm['mean'],norm['scale']);save_weights(net,t.MODEL/'weights.npz')
    member=dict(seed=20261124,trial_id='L8_neighbor',architecture=architecture,weights='weights.npz',weights_sha256=t.sha(t.MODEL/'weights.npz'))
    t.ops.save(t.MODEL/'model_registry.json',{'models':[member]});t.ops.save(t.MODEL/'selection_lock.json',{})
    for name in ['pipelines/weather/surface_training.py','training/weather_ai_surface/model.py','training/weather_ai_phase3/model.py','configs/weather_surface_training.json','configs/weather_model_release.json','configs/weather_contract.yaml','data/weather/geography/binh_dinh_geography_metadata.json']:
        target=root/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_text('synthetic fixture',encoding='utf-8')
    rows=[]
    first=datetime(2030,1,1,tzinfo=timezone.utc)
    for n in range(120):
        from datetime import timedelta
        date=(first+timedelta(days=n)).date().isoformat();folder=t.LAKE/'states'/date/'0005'
        folder.mkdir(parents=True)
        values=np.broadcast_to(np.array(norm['mean'])[None,:,None,None],(4,7,6,3)).astype('float32').copy();values[:,0]+=1
        np.savez_compressed(folder/'states.npz',values=values,valid_hours=np.array(t.ops.day_hours(date)),qc=np.zeros_like(values,dtype='uint8'))
        r=dict(schema='surface_learning_states_v1',shape=[4,7,6,3],day=date,expver='0005',states_sha256=t.sha(folder/'states.npz'),targets=list(t.ops.daily_rows(date)[0]['short_names']))
        # Strict existing verifier requires the real target/unit contract.
        from pipelines.weather.surface_forecast import TARGETS,UNITS
        r.update(targets=list(TARGETS),units=list(UNITS))
        t.ops.save(folder/'receipt.json',r);rows.append((folder/'receipt.json',r))
    monkeypatch.setattr(t,'records',lambda:rows)
    selection=t.training_plan('2030-01-01','2030-04-30')
    assert selection['ready'] and all(row['count'] for row in selection['splits'].values())
    key='20261129T000000Z_abcdef';t.ops.save(t.STATE/'jobs'/(key+'.json'),dict(status='RUNNING',mode='fine_tune',selection=selection))
    result=t.train(key);folder=t.STATE/'runs'/key
    assert result['best_epoch']==1 and result['automatic_promotion'] is False
    assert all((folder/name).is_file() for name in ['weights.npz','metrics.csv','comparison.png','METHODS.md','test_candidate_predictions.npz','test_baseline_predictions.npz'])
    evidence=t.ops.read(folder/'evidence_manifest.json')
    assert all(t.sha(folder/name)==digest for name,digest in evidence.items())
    before=member['weights_sha256'];assert t.sha(t.MODEL/'weights.npz')==before
    assert t.ops.read(folder/'snapshot.json')['old_validation_test_used_for_training'] is False
    assert t.ops.read(folder/'snapshot.json')['roles']==selection['_identity']['roles']
    assert result['evaluation_cohort_id']==selection['selection_id']
    assert result['assessment']['promotion_allowed'] is False
    assert len(result['assessment']['metrics'])==7


def inventory_fixture(tmp_path,monkeypatch,days=120):
    from datetime import timedelta
    monkeypatch.setattr(t,'ROOT',tmp_path)
    monkeypatch.setattr(t,'BASE',tmp_path/'base');monkeypatch.setattr(t,'LAKE',tmp_path/'lake')
    monkeypatch.setattr(t,'STATE',tmp_path/'jobs-root');monkeypatch.setattr(t,'POLICY',tmp_path/'policy.json')
    monkeypatch.setattr(t,'selection_bindings',lambda:{'policy.json':t.sha(t.POLICY),'baseline':'frozen'})
    t.BASE.mkdir();np.save(t.BASE/'valid_hour.npy',np.array([0]))
    t.ops.save(t.POLICY,dict(automatic_promotion=False,replay_origins=256))
    first=datetime(2030,1,1,tzinfo=timezone.utc)
    for n in range(days):
        d=(first+timedelta(days=n)).date().isoformat();folder=t.LAKE/'states'/d/'0005'
        t.ops.save(folder/'receipt.json',dict(schema='surface_learning_states_v1',shape=[4,7,6,3],day=d,expver='0005',states_sha256='fixture-not-tensor-QC'))
        (folder/'states.npz').write_bytes(b'preview fixture')


def test_preview_date_boundaries_and_exact_sample_roles(tmp_path,monkeypatch):
    inventory_fixture(tmp_path,monkeypatch)
    for start,end in [('2030-02-01','2030-01-01'),('2030-1-01','2030-01-04'),('bad','2030-01-04'),(None,'2030-01-04')]:
        with pytest.raises(ValueError):t.preview(start,end)
    result=t.preview('2030-01-01','2030-04-30')
    assert result['ready'] and result['days']==120 and result['states']==480
    assert result['values']==480*126 and result['mature_origins']==413
    assert result['minimum_contiguous_days']==92
    assert all(s['count'] for s in result['splits'].values())
    assert '_identity' not in result and not t.STATE.exists()
    short=t.preview('2030-01-01','2030-01-13')
    assert short['days']==13 and short['mature_origins']==0 and not short['ready']
    assert t.preview('2030-01-01','2030-04-01')['selection_id']!=result['selection_id']


def test_preview_identity_stable_outside_window_and_changes_with_receipt_policy_or_baseline(tmp_path,monkeypatch):
    inventory_fixture(tmp_path,monkeypatch)
    preview=lambda:t.preview('2030-01-01','2030-04-01')
    original=preview()['selection_id'];assert preview()['selection_id']==original
    outside=t.LAKE/'states/2030-04-30/0005/receipt.json'
    row=t.ops.read(outside);row['retrieved_at']='new outside date';t.ops.save(outside,row)
    assert preview()['selection_id']==original
    inside=t.LAKE/'states/2030-01-01/0005/receipt.json';row=t.ops.read(inside)
    row['retrieved_at']='changed selected receipt';t.ops.save(inside,row)
    changed=preview()['selection_id'];assert changed!=original
    t.ops.save(t.POLICY,dict(automatic_promotion=False,replay_origins=128))
    assert preview()['selection_id']!=changed
    before=preview()['selection_id'];monkeypatch.setattr(t,'selection_bindings',lambda:{'baseline':'different'})
    assert preview()['selection_id']!=before


def test_submission_freezes_exact_selection_and_rejects_stale_or_unready(tmp_path,monkeypatch):
    inventory_fixture(tmp_path,monkeypatch)
    status=dict(training=dict(ready=True,worker_online=True),jobs=[])
    monkeypatch.setattr(t,'coverage',lambda:status)
    p=t.preview('2030-01-01','2030-04-30')
    with pytest.raises(ValueError,match='đã đổi'):
        t.enqueue('fine_tune',start_day=p['start_day'],end_day=p['end_day'],selection_id='stale')
    short=t.preview('2030-01-01','2030-01-13')
    with pytest.raises(ValueError,match='Chưa có mẫu'):
        t.enqueue('fine_tune',start_day=short['start_day'],end_day=short['end_day'],selection_id=short['selection_id'])
    public=t.enqueue('fine_tune',start_day=p['start_day'],end_day=p['end_day'],selection_id=p['selection_id'])
    assert '_identity' not in public['selection']
    private=t.ops.read(t.STATE/'jobs'/(public['job_id']+'.json'))
    assert private['selection']['_identity']['roles']==t.training_plan(p['start_day'],p['end_day'])['_identity']['roles']
    # Old queued jobs remain blockers even outside the most recent ten shown in UI.
    with pytest.raises(ValueError,match='Đã có'):
        t.enqueue('retrain',start_day=p['start_day'],end_day=p['end_day'],selection_id=p['selection_id'])


def test_snapshot_rejects_changed_selection_before_copy(tmp_path,monkeypatch):
    inventory_fixture(tmp_path,monkeypatch)
    p=t.training_plan('2030-01-01','2030-04-30')
    receipt=t.LAKE/'states/2030-01-01/0005/receipt.json'
    row=t.ops.read(receipt);row['states_sha256']='changed';t.ops.save(receipt,row)
    with pytest.raises(ValueError,match='SELECTED_DATA_CHANGED_BEFORE_TRAINING'):t.prepare(tmp_path/'run',p)


def test_missing_day_never_becomes_synthetic_support_and_final_edition_changes_selection(tmp_path,monkeypatch):
    inventory_fixture(tmp_path,monkeypatch)
    p=t.training_plan('2030-01-01','2030-04-30')
    path=t.LAKE/'states/2030-02-15/0005/receipt.json'
    path.unlink()
    gapped=t.training_plan('2030-01-01','2030-04-30')
    assert gapped['missing_days_between']==1 and gapped['mature_origins']<p['mature_origins']
    for h in sum(gapped['_identity']['roles'].values(),[]):
        assert not set(t.ops.day_hours('2030-02-15')).intersection(range(h-42,h+361,6))
    folder=t.LAKE/'states/2030-01-01/0001';row=t.ops.read(t.LAKE/'states/2030-01-01/0005/receipt.json')
    row['expver']='0001';t.ops.save(folder/'receipt.json',row);(folder/'states.npz').write_bytes(b'final fixture')
    final=t.training_plan('2030-01-01','2030-04-30')
    assert final['days']==gapped['days'] and final['selection_id']!=gapped['selection_id']
    assert final['_identity']['receipts'][0]['edition']=='0001'


def test_comparison_does_not_promote_from_aggregate_improvement_or_zero_samples():
    import copy
    baseline=dict(n_per_target=100,scaled_mae=1.,mae=[1.]*7,rmse=[2.]*7,bias=[0.]*7)
    candidate=dict(n_per_target=100,scaled_mae=.8,mae=[.8]*7,rmse=[1.8]*7,bias=[.1]*7)
    result=t.comparison_assessment(dict(baseline=baseline,candidate=candidate),'fixed')
    assert result['comparison_status']=='BETTER' and not result['promotion_allowed']
    assert [r['status'] for r in result['checks']][-3:]==['NOT_EVALUATED']*3
    regression=copy.deepcopy(candidate);regression['rmse'][4]=2.1
    result=t.comparison_assessment(dict(baseline=baseline,candidate=regression),'fixed')
    assert result['comparison_status']=='NOT_BETTER' and result['checks'][2]['status']=='FAIL'
    candidate['n_per_target']=0
    assert t.comparison_assessment(dict(baseline=baseline,candidate=candidate))['comparison_status']=='NOT_BETTER'


def test_admin_range_api_requires_complete_selection_and_returns_preview(monkeypatch):
    from fastapi import HTTPException
    from app.api.routes.admin import weather_training,weather_training_preview
    called=[]
    monkeypatch.setattr(t,'enqueue',lambda mode,actor,**kw:called.append(kw) or {'status':'QUEUED'})
    for fields in [{'start_day':'2030-01-01'},{'start_day':'2030-01-01','end_day':'2030-04-30'},
                   {'start_day':123,'end_day':'2030-04-30','selection_id':'id'}]:
        with pytest.raises(HTTPException) as error:weather_training(dict(mode='fine_tune',confirm=True,**fields),actor='operator')
        assert error.value.status_code==422
    fields=dict(start_day='2030-01-01',end_day='2030-04-30',selection_id='id')
    assert weather_training(dict(mode='fine_tune',confirm=True,**fields),actor='operator')['status']=='QUEUED'
    assert called==[fields]
    with pytest.raises(HTTPException) as error:weather_training_preview('bad','2030-04-30')
    assert error.value.status_code==422
