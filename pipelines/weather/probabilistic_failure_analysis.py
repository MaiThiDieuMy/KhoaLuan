"""Phase6C read-only failure audit. No fit, full forecast scoring, bootstrap or PNG."""
from __future__ import annotations
from contextlib import ExitStack
from pathlib import Path
import argparse
import hashlib
import importlib.metadata
import json
import platform
import shutil
import subprocess
import sys
import time

import numpy as np
import pandas as pd
from scipy import ndimage, sparse
from scipy.sparse.csgraph import connected_components

ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT),str(ROOT/'kaggle')]
from weather_ai.phase6b import pipeline as b
from training.weather_ai_probabilistic import experiment as e
RUN='phase6c_diagnostic_v3_20261123'
OUT=Path('reports/weather_ai/phase6c')/RUN
CONFIG=Path('configs/weather_ai_phase6c.json')
PREVIOUS=Path('reports/weather_ai/phase6b')/'phase6b_probabilistic_v1_20261123_run01'
REVIEW=Path('reports/weather_ai/phase6b_reviews')/PREVIOUS.name
HISTORICAL={'phase2':'phase2_kaggle_v2_20261122','phase2b':'phase2b_kaggle_v1_20261122','phase2c':'phase2c_kaggle_v1_20261122','phase3':'phase3_kaggle_v1_20261122','phase3b':'phase3b_kaggle_v1_20261122','phase5a':'phase5a_readiness_v4_20261122','phase5a1':'phase5a1_oof_v1_20261122_run01','phase5a2':'phase5a2_acceptance_v1_20261123','phase5b':'phase5b_correction_v2_20261123_run01','phase5c':'phase5c_transfer_v1_20261123_run01'}


def digest(a):return hashlib.sha256(np.asarray(a).tobytes()).hexdigest()


def episode_counts(wet,valid_rows,gap_hours,spatial):
    """Connected-component proxy, never a count of certified independent storms."""
    wet=np.asarray(wet,bool);valid=np.asarray(valid_rows,bool)
    if wet.ndim!=3 or wet.shape[1:]!=(6,3) or valid.shape!=(len(wet),) or gap_hours not in [6,12,24] or spatial not in ['rook','queen','domain']:raise ValueError('Episode contract')
    if np.any(wet[~valid]):raise ValueError('Positive nodes outside observed support')
    if spatial=='domain':wet=wet.any(axis=(1,2))[:,None,None]
    structure=np.zeros((3,3,3),bool)
    if spatial in ['queen','domain']:structure[:]=True
    else:
        for a,c in [(0,0),(1,0),(-1,0),(0,1),(0,-1)]:structure[:,1+a,1+c]=True
    labels,n=ndimage.label(wet,structure=structure)
    if not n:return dict(episodes=0,positive_nodes=0,max_episode_span_hours=None,max_episode_positive_nodes=None)
    pairs=[];bad=np.r_[0,np.cumsum(~valid)]
    offsets=[(0,0)] if spatial=='domain' else [(a,c) for a in [-1,0,1] for c in [-1,0,1] if spatial=='queen' or abs(a)+abs(c)<=1]
    for lag in range(2,gap_hours//6+1):
        if lag>=len(wet):continue
        path_ok=(bad[lag+1:]-bad[:-(lag+1)])==0
        for dr,dc in offsets:
            r1=slice(max(0,dr),min(wet.shape[1],wet.shape[1]+dr));r2=slice(max(0,-dr),min(wet.shape[1],wet.shape[1]-dr))
            c1=slice(max(0,dc),min(wet.shape[2],wet.shape[2]+dc));c2=slice(max(0,-dc),min(wet.shape[2],wet.shape[2]-dc))
            a=labels[lag:,r1,c1];c=labels[:-lag,r2,c2];mask=(a>0)&(c>0)&(a!=c)&path_ok[:,None,None]
            if mask.any():pairs.append(np.unique(np.c_[a[mask]-1,c[mask]-1],axis=0))
    edges=np.concatenate(pairs) if pairs else np.empty((0,2),np.int32)
    graph=sparse.coo_matrix((np.ones(len(edges),bool),(edges[:,0],edges[:,1])),shape=(n,n)).tocsr()
    count,membership=connected_components(graph,directed=False)
    t,_,_=np.nonzero(wet);component=membership[labels[wet]-1]
    first=np.full(count,len(wet),np.int64);last=np.zeros(count,np.int64);np.minimum.at(first,component,t);np.maximum.at(last,component,t)
    sizes=np.bincount(component,minlength=count)
    return dict(episodes=int(count),positive_nodes=int(wet.sum()),max_episode_span_hours=int(((last-first)*6+6).max()),max_episode_positive_nodes=int(sizes.max()))


def sample_positions(n,limit):
    if n<1 or limit<1:raise ValueError('Empty sample')
    return np.unique(np.rint(np.linspace(0,n-1,min(n,limit))).astype(np.int64))


def moments(values):
    a=np.asarray(values,float).ravel();pos=a[a>0]
    return dict(N=len(a),zero_cases=int((a==0).sum()),trace_cases=int(((a>0)&(a<.1)).sum()),positive_cases=len(pos),positive_mean=float(pos.mean()) if len(pos) else None,positive_variance=float(pos.var()) if len(pos) else None,positive_q50=float(np.quantile(pos,.5)) if len(pos) else None,positive_q90=float(np.quantile(pos,.9)) if len(pos) else None,positive_q99=float(np.quantile(pos,.99)) if len(pos) else None,maximum=float(a.max()) if len(a) else None)


def score_diagnostics(scores,label):
    p=np.asarray(scores,float).ravel();y=np.asarray(label,bool).ravel()
    if p.shape!=y.shape or not np.isfinite(p).all() or np.any((p<0)|(p>1)):raise ValueError('Sample score contract')
    values,counts=np.unique(p,return_counts=True)
    result=dict(N=len(p),positive_cases=int(y.sum()),negative_cases=int((~y).sum()),unique_scores=len(values),largest_tie_fraction=float(counts.max()/len(p)),constant=bool(len(values)==1),separated=None)
    if y.any() and (~y).any():result['separated']=bool(p[y].min()>=p[~y].max() or p[y].max()<=p[~y].min())
    for tag,mask in [('positive',y),('negative',~y)]:
        for name,q in [('min',0),('q01',.01),('median',.5),('q99',.99),('max',1)]:result[tag+'_'+name]=float(np.quantile(p[mask],q)) if mask.any() else None
    return result


def mixture_math(pi,w,mu1,mu2,y=None,x=None):
    """PROPOSED two-scale CDF numerical fixture only. No model/fitting interface."""
    pi,w,m1,m2=np.broadcast_arrays(*[np.asarray(v,float) for v in [pi,w,mu1,mu2]])
    if not all(np.isfinite(v).all() for v in [pi,w,m1,m2]) or np.any((pi<0)|(pi>1)|(w<0)|(w>1)|(m1<=0)|(m2<m1)):raise ValueError('Mixture math domain')
    a=pi*w;c=pi*(1-w)
    if x is not None:
        z=np.asarray(x,float);return np.where(z<0,0.,1-a*np.exp(-np.maximum(z,0)/m1)-c*np.exp(-np.maximum(z,0)/m2))
    yy=np.asarray(y,float)
    if not np.isfinite(yy).all() or np.any(yy<0):raise ValueError('Nonnegative reference')
    score=yy+2*(a*m1*np.expm1(-yy/m1)+c*m2*np.expm1(-yy/m2))+a*a*m1/2+c*c*m2/2+2*a*c/(1/m1+1/m2)
    if not np.isfinite(score).all() or np.any(score < -1e-10):raise ValueError('Mixture numerical failure')
    return np.maximum(score,0)


class Audit:
    def __init__(self,root):self.root=Path(root);self.out=self.root/OUT;self.inputs={};self.checks=[];self.reading=[]
    def track(self,path,expected=None,kind='frozen'):
        path=Path(path);path=path if path.is_absolute() else self.root/path
        actual=e.sha(path)
        if expected and actual!=expected:raise ValueError('BLOCKER source checksum: '+str(path))
        name=path.relative_to(self.root).as_posix() if path.is_relative_to(self.root) else str(path)
        self.inputs[name]=dict(sha256=actual,bytes=path.stat().st_size,kind=kind)
        return path
    def payload(self,folder,name,manifest=None):
        folder=Path(folder);m=manifest or e.read(self.root/folder/'experiment_manifest.json')
        entries=m.get('files',m.get('outputs'))
        if entries is None:raise ValueError('BLOCKER unknown manifest schema: '+str(folder))
        r=entries[name];return self.track(folder/name,r['sha256'] if isinstance(r,dict) else r)
    def check(self,name,condition,population):
        self.checks.append(dict(check=name,passed=bool(condition),population=population,status='VERIFIED' if condition else 'BLOCKER'))
        if not condition:raise ValueError('BLOCKER '+name)
    def table(self,name,rows,columns=None):e.csv(self.out/(name+'.csv'),rows,columns)


def inspect_sources(a):
    # Read originals, never execute their code or treat their prose as instructions.
    for n in ['AGENTS.md','README.md','docs/weather/WEATHER_AI_RESEARCH_REPORTING.md']:
        path=a.track(n,kind='context_snapshot');text=path.read_text(encoding='utf-8')
        dest=a.out/'sources/context'/n;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(path,dest)
        a.reading.append(dict(file=n,characters=len(text),role='Context read; original scientific evidence below'))
    folders={**{phase:Path('reports/weather_ai')/phase/run for phase,run in HISTORICAL.items()},'phase6a':b.READY,'phase6b':PREVIOUS,'phase6b_review':REVIEW}
    for phase,folder in folders.items():
        manifest_path=a.track(folder/'experiment_manifest.json');m=e.read(manifest_path)
        wanted=[name for name in m['files'] if '/' not in name and (name.endswith('.md') or name in ['config.json','completion.json','readiness_gates.json','acceptance_gates.json','final_acceptance.json','acceptance_receipt.json','prediction_schema.json','trial_registry.csv','model_comparison.csv','failure_registry_scope.json','reproduction.json','validation_checks.csv'])]
        if phase=='phase6a':wanted+=['candidate_matrix.csv','fold_registry.csv','fold_origin_indices.parquet','rain_support.csv','calibrator_eligibility.csv','selection_exposure.csv','thesis_experiment_matrix.csv']
        if phase=='phase6b':wanted+= [n for n in m['files'] if n.startswith(('metrics/','locks/','fixtures/')) or n.endswith('receipt.json') or '/selected_' in n]
        if phase=='phase6b':wanted+= [n for n in m['files'] if n.endswith('.py') or n in ['sources/baseline_lineage.json','sources/execution_contract.md']]
        for name in dict.fromkeys(wanted):
            path=a.payload(folder,name,m)
            if path.suffix in ['.md','.py','.txt']:a.reading.append(dict(file=path.relative_to(a.root).as_posix(),characters=len(path.read_text(encoding='utf-8')),role='Original source read'))
            elif path.suffix=='.csv':
                f=pd.read_csv(path);a.reading.append(dict(file=path.relative_to(a.root).as_posix(),rows=len(f),columns='|'.join(f.columns),role='Original table read'))
            elif path.suffix=='.json':e.read(path)
    cm=e.read(a.track(b.CANONICAL/'manifest.json'))
    for name,r in cm['files'].items():a.track(b.CANONICAL/name,r['sha256'])
    upload=a.root/b.UPLOAD/'payload';b.input_info(upload)
    im=e.read(a.track(upload/'dataset_upload_manifest.json'))
    for name,r in im['files'].items():a.track(upload/name,r['sha256'])
    for name in ['pilot_wait_status.json','pause_checkpoint_pointer.json','acquisition_state.json']:
        path=Path('reports/weather_ai/phase4a1/phase4a1_pilot_v1_20261122')/name
        if (a.root/path).exists():e.read(a.track(path,kind='paused_pilot_state'))
    readiness=Path('reports/weather_ai/phase4a/phase4a_readiness_v4_20261122');rm=e.read(a.track(readiness/'experiment_manifest.json'))
    for name in ['phase4b_protocol.md','results_report.md','initial_state_sources.csv']:
        path=a.payload(readiness,name,rm)
        if path.suffix=='.md':path.read_text(encoding='utf-8')
        else:pd.read_csv(path)
    for name in ['dataset_report.md','grib_sample_checks.json','validation.json','verification.json','final_acceptance.json','rejected_samples.csv']:
        path=a.track(Path('reports/weather_ai/phase1/era5_surface_6h_v1_20261121')/name)
        if path.suffix=='.md':a.reading.append(dict(file=str(path.relative_to(a.root)),characters=len(path.read_text(encoding='utf-8')),role='Phase1 target/QC/interval provenance'))
        elif path.suffix=='.csv':pd.read_csv(path)
        else:e.read(path)
    # Complete Phase6B original hashes (not a fresh scientific evaluation).
    b.verify_manifest(a.root/PREVIOUS,allow_receipt=True);b.verify_manifest(a.root/REVIEW)
    side=Path(r'C:\Users\user\Downloads\weather_ai_phase6b_results_checksum.json');arc=side.with_name('weather_ai_phase6b_results.zip')
    meta=e.read(a.track(side));a.track(arc,meta['sha256']);a.check('archive_size',arc.stat().st_size==meta['bytes'],'Original user ZIP')
    request=Path(r'C:\Users\user\.codex\attachments\70b48098-14b2-45c6-9fbe-7b999be85d18\pasted-text-1.txt');a.track(request,kind='user_request');shutil.copyfile(request,a.out/'sources/user_request.txt')
    a.table('source_reading_index',a.reading)


def support(a,cfg):
    source=a.payload(b.READY,'rain_support.csv');f=pd.read_csv(source)
    a.table('event_support_by_role',f.assign(source=str(source.relative_to(a.root)),source_sha256=e.sha(source),population='Origin-lead-grid cases; not storms'))
    episode=[];physical=[];sampled=[];chronology=[];qcrows=[];months=[]
    with e.Data(a.root/b.UPLOAD/'payload') as d:
        # Data constructor verifies every required history/target, all channels/grid.
        for fold in [2020,2021,2022,2023]:
            previous=None
            for role in e.ROLES:
                part=d.part(fold,role);oi=part.origin_index.to_numpy(np.int64);oh=part.origin_hour.to_numpy(np.int64)
                chronology.append(dict(fold=fold,role=role,origins=len(part),first_origin_hour=int(oh[0]),last_origin_hour=int(oh[-1]),max_label_hour=int(oh[-1]+360),previous_label_to_origin_gap_hours=int(oh[0]-previous) if previous is not None else None,origin_hash=e.identity(oh),available_at=None,status='VERIFIED',availability_status='NOT_AVAILABLE',reason='ERA5 final; timestamps do not prove real-time availability'))
                if previous is not None:a.check(f'{fold}_{role}_purge',previous<oh[0],'Label interval ends before next role origin')
                previous=int(oh[-1]+360)
                pos=sample_positions(len(part),cfg['samples_origins_per_role']);sampled += [dict(fold=fold,role=role,role_position=int(j),origin_index=int(oi[j]),origin_hour=int(oh[j]),policy=cfg['sample_rule']) for j in pos]
                qcrows.append(dict(fold=fold,role=role,required_origins=len(part),invalid_accepted_windows=0,status='VERIFIED',population='Frozen accepted L28/H60 origins; constructor full QC/continuity checks; raw/excluded universe recorded separately'))
                y=d.rain(fold,role);dates=pd.to_datetime(oh,unit='h',utc=True)
                for group,(lo,hi) in cfg['lead_groups'].items():
                    yy=y[:,lo:hi];vh=oh[:,None]+np.arange(lo+1,hi+1)*6
                    for month in np.unique(dates.strftime('%Y-%m')):
                        mask=dates.strftime('%Y-%m')==month;v=yy[mask]
                        for key in cfg['events']:
                            sr=e.support(v,oh[mask,None,None],key);months.append(dict(fold=fold,role=role,lead_group=group,origin_month=month,N=int(v.size),event=key,**sr,status='VERIFIED',time_basis='origin UTC month'))
                    ix=np.unique((oi[:,None]+np.arange(lo+1,hi+1)).ravel());values=np.asarray(d.flat[ix,4]);stats=moments(values)
                    physical.append(dict(fold=fold,role=role,lead_group=group,population='Unique physical valid-time/grid cells, deduplicated within role/group',**stats,unit='mm/6h',status='VERIFIED'))
                    start,end=int(ix[0]),int(ix[-1]);valid=np.zeros(end-start+1,bool);valid[ix-start]=True
                    grid=np.zeros((len(valid),6,3),float);grid[ix-start]=values.reshape(-1,6,3)
                    a.check(f'{fold}_{role}_{group}_zero_trace_partition',stats['zero_cases']+stats['trace_cases']+int((values>=.1).sum())==values.size,'Unique physical source cells')
                    for key in cfg['events']:
                        wet=e.event(grid,key)&valid[:,None,None]
                        for spatial_rule in cfg['episode_spatial_rules']:
                            for gap in cfg['episode_gaps_hours']:
                                r=episode_counts(wet,valid,gap,spatial_rule)
                                episode.append(dict(fold=fold,role=role,lead_group=group,event=key,gap_hours=gap,spatial_rule=spatial_rule,primary=gap==cfg['episode_primary']['gap_hours'] and spatial_rule==cfg['episode_primary']['spatial_rule'],**r,node_unit='positive valid times after domain collapse' if spatial_rule=='domain' else 'positive valid-time/grid nodes',physical_valid_time_count=len(ix),physical_index_sha256=digest(ix.astype('<i8')),status='VERIFIED_PROXY_COUNT',interpretation='Deterministic connected components, not independently labelled storms; do not add roles/groups'))
                print('support/episodes',fold,role,len(part),flush=True)
    a.table('episode_sensitivity',episode);a.table('physical_label_distribution',physical);a.table('monthly_support_by_role',months);a.table('diagnostic_sample_origins',sampled);a.table('chronology_availability',chronology);a.table('qc_exclusions',qcrows)
    rejection=pd.read_csv(a.root/'reports/weather_ai/phase1/era5_surface_6h_v1_20261121/rejected_samples.csv')
    a.table('canonical_L28_H60_rejections',rejection[(rejection.L==28)&(rejection.H==60)].assign(scope='Original Phase1 split/config population; not attributed to Phase6B roles'))
    return pd.DataFrame(sampled)


def saved_metrics(a):
    folder=a.root/PREVIOUS;rows=[]
    for name,kind in [('probability','probability_metrics'),('policies','policy_metrics')]:
        path=a.payload(PREVIOUS,'metrics/'+name+'.csv');f=pd.read_csv(path);f=f[f.dimension=='lead_group'].copy()
        f['record_type']=kind;f['source']='metrics/'+name+'.csv';f['source_sha256']=e.sha(path);f['evidence_scope']='Existing full outer metrics, no local recomputation';rows.append(f)
    a.table('discrimination_calibration_policy',pd.concat(rows,ignore_index=True))
    for name in ['intensity','quantiles','tail_diagnostics','bootstrap_summary','physical','calibration_diagnostics','positive_occurrence','amount','distribution']:
        path=a.payload(PREVIOUS,'metrics/'+name+'.csv');f=pd.read_csv(path)
        a.table('saved_'+name,f.assign(source='metrics/'+name+'.csv',source_sha256=e.sha(path)))
    original=pd.read_csv(folder/'metrics/physical.csv');coherence=[]
    for r in original.to_dict('records'):
        for k,v in r.items():
            if k!='fold':coherence.append(dict(fold=r['fold'],metric=k,value=v,status='VERIFIED_FROM_SAVED_TABLE',source='metrics/physical.csv',meaning='Separate pi+primary4 is not a jointly coherent survival vector; joint5 remains diagnostic'))
    a.table('coherence_audit',coherence)


def sampled_predictions(a,cfg,origins):
    summary=[];tails=[];records=[];sampling=[];calibration=[];coherence=[]
    folder=a.root/PREVIOUS
    for fold in [2020,2021,2022,2023]:
        lock=e.read(a.payload(PREVIOUS,f'locks/{fold}/calibration.json'))
        for method in ['platt','isotonic']:
            for key,r in zip(e.EVENTS,lock['bank'][method]):calibration.append(dict(fold=fold,event=key,method=method,**{k:v for k,v in r.items() if k not in ['method','x','y','fallback_record','counts']},**r['counts'],coefficients_or_knots_source=f'locks/{fold}/calibration.json'))
        for head in e.HEADS:
            selected=e.read(a.payload(PREVIOUS,f'models/{fold}/selected_{head}.json'))
            for L in [4,28]:
                base=f'models/{fold}/{head}/L{L}';r=e.read(a.payload(PREVIOUS,base+'/receipt.json'))
                for role,filename,labelkey in [('base_fit','fit_case_ids.npy','fit_support'),('base_tune','tune_case_ids.npy','tune_support')]:
                    path=a.payload(PREVIOUS,base+'/'+filename)
                    with e.mapped(path) as ids:
                        sampling.append(dict(fold=fold,head=head,L=L,role=role,sampled_cases=len(ids),case_ids_sha256=e.sha(path),selected=L==selected['L'],trial_status=r['status'],reason=r['fallback_reason'],**r[labelkey],status='VERIFIED'))
                if head in e.EVENTS and L==selected['L']:
                    with e.mapped(a.payload(PREVIOUS,base+'/tune_prediction.npy')) as pred,e.mapped(a.payload(PREVIOUS,base+'/tune_reference.npy')) as label:
                        summary.append(dict(fold=fold,role='base_tune',event=head,lead_group='sampled_all_60',model='selected_head_tune',population='Actual registered sampled tuning cases, not uniform origin diagnostic sample',**score_diagnostics(pred,label>0),status='VERIFIED_DESCRIPTIVE',source=base+'/tune_prediction.npy'))
        for role in e.ROLES[2:]:
            f=folder/f'predictions/{fold}/{role}';take=origins[(origins.fold==fold)&(origins.role==role)].role_position.to_numpy(np.int64)
            with ExitStack() as stack:
                def load(name):
                    path=a.payload(PREVIOUS,f'predictions/{fold}/{role}/{name}.npy');return stack.enter_context(e.mapped(path))[take]
                raw=load('raw');y=load('reference');pi=load('selected_pi')[...,0];p0=load('P0_probability');mu=raw[...,5]
                arrays={'raw5':raw[...,:5],'cal_platt5':load('cal_platt'),'cal_isotonic5':load('cal_isotonic'),'selected_joint5':load('selected_joint_diagnostic')}
                four=load('four_'+lock['threshold_method']);arrays['primary4_plus_separate_pi']=np.concatenate([pi[...,None],four],axis=-1)
                arrays['P5_CDF5']=np.concatenate([pi[...,None],e.zie(pi,mu,thresholds=[.1,1,5,10])],axis=-1);arrays['P0_CDF5']=p0
                for name,v in arrays.items():
                    crossing=int(np.any(np.diff(v,axis=-1)>0,axis=-1).sum());coherence.append(dict(fold=fold,role=role,arm=name,sample_origins=len(take),N=int(y.size),crossing_cases=crossing,status='VERIFIED_SAMPLE_ONLY',source=f'predictions/{fold}/{role}',sample_positions_sha256=digest(take.astype('<i8'))))
                    if name in ['selected_joint5','P5_CDF5','P0_CDF5']:a.check(f'{fold}_{role}_{name}_sample_coherence',crossing==0,'Fixed chronological origin samples')
                for group,(lo,hi) in cfg['lead_groups'].items():
                    yy=y[:,lo:hi];pp=pi[:,lo:hi].astype(np.float64);mm=mu[:,lo:hi].astype(np.float64);base=p0[:,lo:hi].astype(np.float64);N=yy.size;mass=float(pp.sum())
                    observed=moments(yy)
                    pred_pos_mean=float(np.sum(pp*mm)/mass) if mass else None
                    pred_pos_var=float(2*np.sum(pp*mm*mm)/mass-pred_pos_mean**2) if mass else None
                    tails.append(dict(fold=fold,role=role,lead_group=group,record_type='sample_CDF_moments',population='Same fixed sampled origin/lead/grid cases for observed and predicted mixture moments',sample_origins=len(take),**observed,observed_dry_fraction=float((yy==0).mean()),predicted_dry_mass=float((1-pp).mean()),observed_trace_fraction=float(((yy>0)&(yy<.1)).mean()),predicted_trace_mass=float(np.mean(pp*(-np.expm1(-.1/mm)))),predicted_positive_mean=pred_pos_mean,predicted_positive_variance=pred_pos_var,predicted_positive_tail_ge1=float(np.sum(pp*np.exp(-1/mm))/mass) if mass else None,predicted_positive_tail_ge5=float(np.sum(pp*np.exp(-5/mm))/mass) if mass else None,predicted_positive_tail_ge10=float(np.sum(pp*np.exp(-10/mm))/mass) if mass else None,observed_positive_tail_ge1=float((yy[yy>0]>=1).mean()) if (yy>0).any() else None,observed_positive_tail_ge5=float((yy[yy>0]>=5).mean()) if (yy>0).any() else None,observed_positive_tail_ge10=float((yy[yy>0]>=10).mean()) if (yy>0).any() else None,P0_dry_mass=float((1-base[...,0]).mean()),P0_trace_mass=float((base[...,0]-base[...,1]).mean()),P0_positive_tail_ge10=float(base[...,4].sum()/base[...,0].sum()) if base[...,0].sum() else None,mu_mean=float(mm.mean()),mu_min=float(mm.min()),mu_max=float(mm.max()),unit='mm/6h; variance(mm/6h)^2; probabilities1',status='VERIFIED_SAMPLE_DIAGNOSTIC_NOT_FULL_METRIC',source=f'predictions/{fold}/{role}',sample_positions_sha256=digest(take.astype('<i8'))))
                    for name,v in arrays.items():
                        for i,key in enumerate(e.EVENTS):summary.append(dict(fold=fold,role=role,event=key,lead_group=group,model=name,population='Fixed chronological samples; no new AUC/AP/BS computed',**score_diagnostics(v[:,lo:hi,...,i],e.event(yy,key)),status='VERIFIED_SAMPLE_ONLY',source=f'predictions/{fold}/{role}'))
                records.append(dict(fold=fold,role=role,sample_origins=len(take),cases=int(y.size),raw_hash=digest(raw),reference_hash=digest(y),primary4_hash=digest(four),pi_hash=digest(pi),mu_hash=digest(mu),sample_selection='Prespecified chronological linspace, no labels/errors'))
    a.table('score_distribution_samples',summary);a.table('zero_trace_tail_diagnostics',tails);a.table('sample_array_provenance',records);a.table('sampling_identities_audit',sampling);a.table('calibration_contract_audit',calibration);a.table('coherence_sample_checks',coherence)


def recheck_samples(a,cfg):
    rows=[];prefix=[]
    with e.Data(a.root/b.UPLOAD/'payload') as d:
        for fold in [2020,2021,2022,2023]:
            source=e.read(a.payload(PREVIOUS,'sources/baseline_lineage.json'))
            for baseline in [r for r in source if r['fold']==fold]:
                prefix.append(dict(fold=fold,baseline=baseline['model'],baseline_train_cutoffs=json.dumps(baseline['model_train_cutoffs']),new_base_fit_max_label_hour=int(d.part(fold,'base_fit').origin_hour.max()+360),comparison='Same outer cohort but different accepted training prefixes; not causal architecture comparison',source='sources/baseline_lineage.json'))
            for head in e.HEADS:
                for L in [4,28]:
                    base=f'models/{fold}/{head}/L{L}';rec=e.read(a.payload(PREVIOUS,base+'/receipt.json'))
                    for role,filename,rkey in [('base_fit','fit_case_ids.npy','fit_support'),('base_tune','tune_case_ids.npy','tune_support')]:
                        with e.mapped(a.payload(PREVIOUS,base+'/'+filename)) as ids:
                            a.check(f'{fold}_{head}_{L}_{role}_sorted_unique',ids.dtype.kind in 'iu' and np.all(np.diff(ids)>0),'Saved sampled identities')
                            oi,lead,grid=d.keys(fold,role,ids);y=d.flat[oi+lead,4,grid];h=d.hours[oi];key=head if head in e.EVENTS else 'gt0'
                            sup=e.support(y,h,key);a.check(f'{fold}_{head}_{L}_{role}_support',sup==rec[rkey],'Independent canonical label lookup at saved sample keys')
                            if head=='mean_positive':a.check(f'{fold}_{L}_{role}_positive_mean_trace',np.all(y>0),'Positive-only includes trace, not >=.1')
                            for group,(lo,hi) in cfg['lead_groups'].items():
                                mask=(lead>lo)&(lead<=hi);rows.append(dict(fold=fold,head=head,L=L,role=role,lead_group=group,N=int(mask.sum()),event=key,**e.support(y[mask],h[mask],key),status='VERIFIED',source=base+'/'+filename))
    a.table('sample_support_by_lead_group',rows);a.table('baseline_prefix_comparison',prefix)


def role_exclusions(a):
    """All canonical six-hour ticks within declared roles, before window filtering."""
    rows=[]
    h=lambda x:int(pd.Timestamp(x,tz='UTC').timestamp()//3600)
    with e.Data(a.root/b.UPLOAD/'payload') as d:
        complete=np.isfinite(d.states).all(axis=(1,2,3))&(~np.any(d.qc,axis=(1,2,3)))
        bad=np.r_[0,np.cumsum(~complete)];N=len(complete)
        for fold in [2020,2021,2022,2023]:
            y=fold-1;bounds=[(None,f'{y}-01-01'),(f'{y}-01-16',f'{y}-04-01'),(f'{y}-04-16',f'{y}-07-01'),(f'{y}-07-16',f'{y}-10-01'),(f'{y}-10-16',f'{fold}-01-01'),(f'{fold}-01-16',f'{fold+1}-01-01')]
            for role,(lo,hi) in zip(e.ROLES,bounds):
                ix=np.flatnonzero((d.hours<h(hi))&((d.hours>=h(lo)) if lo else True));reason=np.full(len(ix),'accepted',object)
                reason[ix<27]='insufficient_history_at_archive_start'
                mask=(reason=='accepted')&(ix+60>=N);reason[mask]='insufficient_future_at_archive_end'
                mask=reason=='accepted';eligible=np.flatnonzero(mask);ii=ix[mask]
                reason[eligible[bad[ii+1]-bad[ii-27]>0]]='invalid_or_missing_history'
                mask=reason=='accepted';eligible=np.flatnonzero(mask);ii=ix[mask]
                reason[eligible[bad[ii+61]-bad[ii+1]>0]]='invalid_or_missing_target'
                a.check(f'{fold}_{role}_candidate_reconciliation',np.array_equal(ix[reason=='accepted'],d.part(fold,role).origin_index.to_numpy()),'Every canonical tick in frozen role bounds before QC/window filtering')
                dates=pd.to_datetime(d.hours[ix],unit='h',utc=True).strftime('%Y-%m')
                for period in ['all']+list(np.unique(dates)):
                    m=np.ones(len(ix),bool) if period=='all' else dates==period
                    for label in ['accepted','insufficient_history_at_archive_start','insufficient_future_at_archive_end','invalid_or_missing_history','invalid_or_missing_target']:
                        rows.append(dict(fold=fold,role=role,origin_month=period,reason=label,count=int(np.sum(m&(reason==label))),candidate_origin_ticks=int(m.sum()),status='VERIFIED',precedence='archive history bounds, future bounds, historyQC, targetQC; mutually exclusive',availability='Actual available_at NOT_AVAILABLE; this is retrospective QC eligibility'))
    a.table('role_candidate_exclusions',rows)


def planning(a):
    """Scientific directions remain proposals. This function cannot create a handoff."""
    candidates=[
        ('A',1,'Chronological support/calibration design','Season-specific sparse tune/calibration roles limit identifiable rare-event fits and policy transfer','11 fallback slots,5 selected fallback heads;29 label-only cells but27 calibration fits; frozen2023 all-alert','Cannot infer a new split will improve skill; changing roles changes estimand and leaves old outer exposed','Existing canonical labels suffice for feasibility; independent later period needed for confirmation','Purge actual labels; freeze family/roles before future fit; no old outer cutoff search','0fits for design; any future replay8GiB/4threads, streaming, measured reserve; runtime NOT_AVAILABLE','Brier/CRPS vs prefixP0; AP/prevalence; policy contingency/support','Support/episode/season tables, chronology; later reliability and paired effects only under separate Kaggle GO','Highest: directly observed guard/selection issue','High for software/support causes; weather-year transfer remains confounded','High without new acquisition','Prioritize bounded diagnostic protocol, stop model proliferation','GO design only; Phase6D execution NOT_APPROVED'),
        ('B',2,'Alternative positive CDF, mathematical candidate only','A two-scale exponential mixture might represent trace and tail jointly better than fixed shape1','P5 loses CRPS16/16; trace and upper coverage mismatch; see mixture_contract.md','Pi/mu/shape/meteorology errors not causally separated; more flexible can overfit and loseP0','No new data for feasibility; enough positive episodes per dev/cal role and later confirmation required','Order scales and record degeneracy; train/cal-only parameters; no outer family/shape selection','PROPOSED at most8 joint candidates(2histories*4folds),240iterations cap if fitter approved; parameter planes96,837,120bytes for5604outer origins; optimizer/runtime/weight bytes NOT_AVAILABLE','Full-CDF CRPS/Brier, zero/trace/tail, coverage; compare full empiricalP0','CDF numerical fixtures; later score-by-intensity, coverage, tail and non-improvements','Conditional: mathematical validity precedes meteorological experiment','Limited until controlled same-pi/mu ablation is separately authorized','Medium; no joint fitter implemented or approved','Only afterA; no evidence this family wins','CONDITIONAL mathematical study; no executable handoff'),
        ('C',3,'Event classifier representation/objective controls','Discrimination and cross-event bank tradeoffs may require representation or selection-objective study','2023 short>=10 AUC/AP belowP0 despite Brier gain;>=5 calibration worsens; training curves vary','AUC/AP not calibrated probabilities; changing sample/prefix/features together prevents attribution','Existing surface can test controlled representation; multi-level inputs belongD','Keep natural-prevalence proper-loss baseline, same cohorts and compute; weighting changes probability interpretation','PROPOSED cap72slots/180kfit/40ktune/240rounds; RAM8GiB planning floor, actual bytes/preflight required; no fits authorized','AUC/AP plus Brier/ECE and paired loss, not POD/CSI alone','Feature/objective ablation, discrimination vs policy, learning curves and failures','Medium; current scalar policies do not prove representation is sole problem','Medium with matched-prefix/compute protocol','Medium; engineering/training budget still absent','Defer untilA identifies support and transfer failures','NO-GO execution; candidate protocol only'),
        ('D',4,'Phase4B multi-level/spatial state inputs','Upper-air and wider context may add dynamical information','Surface models miss extremes;4A documents data gaps, pilot paused','No matched upper-air ablation; absence not proven cause; preliminary bytes do not form dataset','Joint continuous surface+850/500 and compatible grids/static/pressure data; acquisition separately approved','No future TIGGE/Gold/MOS features; source-time/unit/regrid contracts; same-cohort ablation','NOT_AVAILABLE compatible dataset/training bytes; use Phase4A acquisition budget then measured preflight; no new download','Matched point/probability skill and extremes with uncertainty','Data/QC/spatial coverage first; later surface/850/500 ablation','Potentially high, conditional on data and scope','Low now; no intervention dataset','Blocked by acquisition/pilot state','Do not expand thesis scope without data gate','NO-GO training;4B PENDING DATA, CDS PAUSED'),
        ('E',5,'Operational initial-state and prospective replay','Availability, latency and distribution may dominate offline-to-operation transfer','All finalERA5 available_at null; no station/prospective confirmation','Retrospective reanalysis skill does not establish deployability; no real-time delivery logs','Approved analysis feed with availability/provenance, prospective observations/rights, runtime infrastructure','Use actual delivery cutoff; separate state-time/served-time; hold future labels out','NOT_AVAILABLE ingestion volume/delivery latency/runtime; Phase8 requires its own contract and measured budget','Effective-lead skill vs operational baselines, latency/missing/drift','Source delivery registry, availability/drift and prospective verification','High practical value, outside current rain-model thesis core','Requires prospective data, no retrospective substitute','Blocked for execution; source design possible','Document limitations and future work, do not silently promote','GO source-contract design only;7/8 remain PLANNED')]
    fields=['candidate','priority','direction','hypothesis','evidence','limitations','required_additional_data','leakage_risks','compute_storage_budget','target_metric','expected_tables_figures','scientific_value','identifiability','feasibility','thesis_scope','gate']
    a.table('proposed_experiments',[dict(zip(fields,r),status='PROPOSED_NOT_APPROVED') for r in candidates])
    taxonomy=[
        ('DATA','VERIFIED','Canonical target/QC/interval and frozen accepted keys pass source checks','Phase1 manifest +6A support +6B original import; validation_checks.csv','No source corruption/leakage found in inspected scope; not a proof every historical operation was correct','No corrective raw edit justified'),
        ('SUPPORT','VERIFIED','Selected rare-event fallbacks triggered by sampled tune support','sampling_identities_audit.csv; sample_support_by_lead_group.csv','Guard failure is deterministic; cannot equate row count to independent episodes','A: wider chronological coverage proposal, preserve existing guards'),
        ('CALIBRATION_SUPPORT','VERIFIED','Constant score/diversity reduces actual fits below label-only eligibility','calibration_contract_audit.csv','Labels alone cannot prove a calibrator identifiable','Keep documented Platt/isotonic/identity fallbacks'),
        ('CALIBRATION_TRANSFER','EXPERIMENTAL','Global selected bank worsens some outer event cells','saved probability, calibration/coherence ablation in Phase6B review','Cannot isolate meteorology, base prefix, calibration role and score support simultaneously','A then controlled calibration study'),
        ('POLICY_DEGENERACY','VERIFIED','2023short>=10 selected policy equals always-alert contingency','discrimination_calibration_policy.csv; saved policy_selection locks','Given scores/cutoff mapping is deterministic; another cutoff is not proven to transfer','Do not optimize outer thresholds; compare always/never'),
        ('DISCRIMINATION','EXPERIMENTAL','Proper score gain can coexist with lower AUC/AP and weak policy','P2_selected vsP0 existing outer metrics','Poor cutoff alone cannot explain all score/ranking behavior','Read AP/prevalence, ECE and contingency separately'),
        ('TAIL_FAMILY','PROPOSED','Shape1 may be too restrictive for trace and tail','zero_trace_tail_diagnostics.csv; saved_tail_diagnostics.csv; P5CRPS16/16 losses','Mu/pi errors and temporal shift confounded; no causal family ablation','B conditional mathematics/diagnostic contract, no automatic fit'),
        ('MATH_IMPLEMENTATION','VERIFIED','Original fullCDF/CRPS numerical fixtures pass; mathematical validity differs from skill','Phase6B saved fixtures/import receipt, synthetic tests','No demonstrated formula bug accounting for observed CRPS loss','Do not patch frozen score/predictions'),
        ('COMPARATOR_PREFIX','VERIFIED','Accepted point OOF prefixes differ from probability fit/calibration design','baseline_prefix_comparison.csv','Same cohort supports performance comparison, not pure architecture attribution','Disclose prefix/compute; matched control only in new protocol'),
        ('EPISODE_TRUTH','NOT_AVAILABLE','No independently labelled meteorological storm catalogue','episode_sensitivity.csv uses declared connected components only','Counts depend on spatial/time rule and may merge long gt0 spells','Report proxy sensitivity; no iid storm significance'),
        ('BINNED_PROPER_LOSSES','NOT_AVAILABLE','Full intensity-bin CRPS/Brier/pinball not saved in Phase6B','Existing intensity table stores point MAE/RMSE/Bias only','BLOCKER_FOR_FULL_TAIL_SCORE_ATTRIBUTION; do not fill0 or compute full evaluator locally','Separate Kaggle-only diagnostic gate if scientifically necessary'),
        ('CAUSAL_UPPER_AIR','NOT_AVAILABLE','No matched upper-air intervention dataset','Phase4A protocol and paused pilot state','BLOCKER_FOR_MULTILEVEL_CAUSAL_CLAIM','4B PENDING DATA; no acquisition/resume'),
        ('AVAILABILITY','NOT_AVAILABLE','Actual available_at/prospective/station evidence absent','Phase1 metadata, chronology_availability.csv','BLOCKER_FOR_OPERATIONAL_PROMOTION','E/Phase8 separate scope'),
        ('ENGINEERING','VERIFIED','v1 manifest-schema andv2 CSV assembly failures retained','engineering_attempts.csv and failed markers','Not scientific fit failures; v2 exact originally-loaded bytecode not snapshotted','Current source/tests/snapshots retained before seal')]
    a.table('failure_taxonomy',[dict(category=k,status=s,observation=o,evidence=v,causal_limit=l,next_action=n) for k,s,o,v,l,n in taxonomy])
    a.table('model_limitations',[dict(model=m,limitation=l,status=s,evidence=v) for m,l,s,v in [
        ('P0','Prefix empirical CDF seasonal/hour/grid support and fallback, not dynamical forecast','VERIFIED','Phase6B P0_support CSVs/indices'),('P2','Independent heads +bank4 selection; separatepi not jointly coherent; rare fallback support','VERIFIED','Coherence/selection locks'),('P3','Pi*mu conditional mean may trade MAE/RMSE and bias; point comparators have different prefixes','EXPERIMENTAL','Saved amount +baseline_prefix_comparison'),('P4','Only3unconditional quantiles; cannot identify fullCDF; zero atom needs strict/weak coverage','VERIFIED','Quantile target/source contract'),('P5','Exponential shape1; poor observed CRPS; mathematical coherence not adequacy','EXPERIMENTAL','FullCDF scores and zero/trace diagnostics'),('ALL','FinalERA5 availability/stations/prospective confirmation absent; seven-target probability not complete','NOT_AVAILABLE','Chronology/roadmap')]])
    risks=[('R1','BLOCKER','New full binned proper losses unavailable','Do not create a local evaluator; separate Kaggle audit approval'),('R2','MAJOR','Historical outer/calibration/2024/oldtest exposed','No new blind holdout claim or test-based direction winner'),('R3','MAJOR','Proxy episode count treated as iid storm sample','Report9rule range and lack of independent labels'),('R4','MAJOR','More flexible distribution overfits few positive episodes','Require support/identifiability/fallback and prefixP0 proper-score control'),('R5','BLOCKER','Compatible joint upper-air dataset absent and CDS paused','No training/download/resume'),('R6','BLOCKER','Operational initial-state availability and independent truth absent','No promote or forecast-warning SLA'),('R7','MAJOR','Point/probability prefixes and compute differ','No causal representation conclusion'),('R8','MAJOR','Missing metrics or failed source records silently zeroed','Numeric blank plus NOT_AVAILABLE and scope; source/hash contradiction stops build')]
    a.table('risk_register',[dict(risk_id=i,severity=s,risk=r,mitigation=m,status='OPEN_LIMITATION') for i,s,r,m in risks])
    a.table('thesis_evidence_matrix',[dict(question=q,evidence=v,conclusion=c,status=s,remaining=r) for q,v,c,s,r in [
        ('Can historical surface state support a reproducible offline benchmark?','Phase1/6A/6B sources,24roles, exact hashes and frozen arrays','Yes within accepted chronology/QC','VERIFIED','No operational availability or station validation'),('Did the new probability model consistently improve?','P2Brier25/64; nominal both-block favorable5/64; full CSV preserved','No consistent improvement established','EXPERIMENTAL','Multiple comparisons/single seed/exposed periods'),('Did a valid parametric CDF improve full-distribution forecast?','P5CRPS worse16/16; numerical CDF fixtures pass','Mathematical correctness does not establish empirical superiority','EXPERIMENTAL','Conditional tail mechanisms not isolated'),('Does high POD prove useful warning?','2023>=10short all-alert withFAR98.35%','No; include alert frequency and always/never contingency','VERIFIED','Event CI not in fixed primary budget'),('Are the support cases independent storms?','Unique physical nodes and episode_sensitivity','No; component counts are rule-dependent proxies','VERIFIED','Independent episode catalogue NOT_AVAILABLE'),('Can the thesis report negative results now?','Accepted original CSV/PNG +diagnostic provenance and limitations','GO retrospective research reporting; report failures honestly','PROPOSED','Final typography/print-size QA and thesis writing separate'),('What should a next experiment test?','proposed_experiments.csv, mixture_contract.md','Afirst, B/Cconditional, D/Edata/availability gates','PROPOSED','No training/Kaggle preparation approved')]])
    # Only descriptive processing/validation counts; no fake weather/model metrics.
    ep=pd.read_csv(a.out/'episode_sensitivity.csv');samples=pd.read_csv(a.out/'diagnostic_sample_origins.csv')
    a.table('processing_metrics',[dict(metric='episode_rule_cells',value=len(ep),unit='fold-role-event-group-rule rows',status='VERIFIED',population='Rule-dependent proxies; not iid'),dict(metric='diagnostic_origin_samples',value=len(samples),unit='role-origin selections with repetition across folds',status='VERIFIED',population='8chronological origins/role; no label-based selection'),dict(metric='new_model_metrics',value=None,unit='1',status='NOT_AVAILABLE',population='No new forecasting experiment or full local evaluator')])
    a.table('resource_budget',[dict(stage=s,budget=v,unit=u,status=t,basis=x) for s,v,u,t,x in [
        ('current raw canonical tensor',18379*7*18*8,'bytes','VERIFIED_SHAPE','Existing float64 states, not new materialization'),('current per-role prediction sample cap',8*60*18*9*4,'bytes','PROPOSED_BOUND','One raw9head float32 sample; arrays streamed one role/fold'),('current full forecast scoring/training',None,'seconds','NOT_AVAILABLE','Forbidden; not executed'),('candidateA diagnostic-only replay',8,'GiB RAM','PROPOSED','0fits; any full new scoring/figures requires separate Kaggle GO'),('candidateB4parameter outer array',5604*60*18*4*4,'bytes','PROPOSED_SHAPE','Only parameter lower bound; model/metric/export/checkpoint costs additional'),('future runtime true peak',None,'bytes','NOT_AVAILABLE','No new experiment; current6B start samples do not prove peak')]])
    a.table('metric_dictionary',[dict(metric=m,definition=d,unit=u,population=p,status='VERIFIED_DEFINITION') for m,d,u,p in [('positive_cases','sum(event(Y))','cases','Origin/lead/grid; correlated'),('positive_origin_days','distinct UTC days containing any positive case','days','Not independent storms'),('episode_count','connected components under named gap/spatial rule after physical dedupe','proxy components','Within fold/role/group, not additive across overlapping groups'),('positive_variance','population variance,ddof0, Y|Y>0','(mm/6h)^2','Declared physical or fixed-sample population'),('conditional_tail','count(Y>=q)/count(Y>0); predicted sumP(Y>=q)/sumP(Y>0)','1','Same declared sample for observed/predicted comparison'),('largest_tie_fraction','max identical-score frequency/N','1','Fixed chronological sample only'),('Brier/AP/AUC/CRPS/pinball/event_scores','Reuse original Phase6B metric dictionary and exact source rows','see source','No new full metric computation')]])
    a.table('configuration_comparison',ep.groupby(['gap_hours','spatial_rule']).agg(rows=('episodes','size'),minimum_components=('episodes','min'),maximum_components=('episodes','max')).reset_index().assign(status='VERIFIED_DESCRIPTIVE',meaning='Different overlapping role/group populations; never sum components across rows'))
    a.table('model_comparison',[dict(model='P2/P3/P4/P5/P0',value=None,status='NOT_AVAILABLE_NEW_METRICS',reason='Existing scientific metrics reused in discrimination_calibration_policy.csv and saved_*; no new model/forecast scores')])
    a.table('figure_index',[dict(file=None,status='NOT_AVAILABLE_NEW_FIGURES',reason='Task forbids local scientific rendering; existing original8PNG remain bound by Phase6B manifest/figure index')])
    (a.out/'figures').mkdir(exist_ok=True);(a.out/'figures/README.md').write_text('No local scientific rendering. Existing Phase6B PNGs remain at '+str(PREVIOUS/'figures')+'. Their source CSV/hash/index and prior visual QA are immutable. New episode/score-distribution or binned-score plots require a separately gated Kaggle-only diagnostic run.\n',encoding='utf-8')


def reports(root=ROOT):
    a=Audit(root);cfg=e.read(a.root/CONFIG)
    if (a.out/'experiment_manifest.json').exists():raise ValueError('Sealed audit; verify only')
    if not (a.out/'audit_stage_receipt.json').exists() or (a.out/'failed_run.json').exists():raise ValueError('Successful data/source audit required first')
    a.inputs=e.read(a.out/'input_hashes.json');a.checks=pd.read_csv(a.out/'validation_checks.csv').to_dict('records')
    planning(a)
    ep=pd.read_csv(a.out/'episode_sensitivity.csv');primary=ep[(ep.role=='outer_evaluation')&(ep.event=='ge10')&(ep.lead_group=='6_24h')]
    summary=primary.groupby('fold').episodes.agg(['min','max']).reset_index()
    a.table('outer_episode_range',summary.assign(population='Unique >=10mm/6h physical nodes in short-lead support;9proxy rules, not storms'))
    mixed=pd.read_csv(a.out/'coherence_sample_checks.csv');sc=pd.read_csv(a.out/'score_distribution_samples.csv');tail=pd.read_csv(a.out/'zero_trace_tail_diagnostics.csv')
    exclusions=pd.read_csv(a.out/'role_candidate_exclusions.csv');samples=pd.read_csv(a.out/'sampling_identities_audit.csv');cal=pd.read_csv(a.out/'calibration_contract_audit.csv')
    attempts=[]
    for version,reason in [('v1','Manifest schema4A uses outputs rather than files; preserved failed source inspection'),('v2','Duplicate method key in calibration CSV assembly after support/episode counts; no scientific model execution')]:
        folder=a.root/'reports/weather_ai/phase6c'/f'phase6c_diagnostic_{version}_20261123'
        if (folder/'failed_run.json').exists():attempts.append(dict(run=folder.name,status='FAILED_AUDIT_ENGINEERING',reason=reason,marker_sha256=e.sha(folder/'failed_run.json'),originally_loaded_bytecode='NOT_AVAILABLE forv2; saved file named after_extension is later source, not asserted exact executed bytes' if version=='v2' else 'Source snapshot retained'))
    a.table('engineering_attempts',attempts)
    source=b.PREP/'sources/config.json'
    e.write(a.out/'config.json',cfg)
    for name in [CONFIG,Path(__file__).relative_to(a.root),Path('tests/test_weather_ai_phase6c.py')]:
        path=a.track(name,kind='audit_code_config');dest=a.out/'sources/snapshot'/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(path,dest)
    for name in ['training/weather_ai_probabilistic/experiment.py','kaggle/weather_ai/phase6b/pipeline.py']:
        path=a.track(name,kind='trusted_local_dependency');dest=a.out/'sources/snapshot'/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(path,dest)
    e.write(a.out/'environment.json',dict(at_utc=e.stamp(),python=sys.version,platform=platform.platform(),command=sys.argv,packages={d.metadata['Name']:d.version for d in importlib.metadata.distributions() if d.metadata['Name']},scope='Local diagnostic report; original Kaggle environments remain in source artifacts'))
    (a.out/'mixture_contract.md').write_text('''# PROPOSED CDF candidate B — mathematics only, NOT APPROVED

This is not a training handoff or a fitted model. Existing Phase6B predictions
and selections remain frozen. No evidence says this family beats empiricalP0.

Let pi=P(Y>0), w in[0,1], 0<mu1<=mu2, a=pi*w, b=pi*(1-w).
F(x)=0 for x<0; F(x)=1-a exp(-x/mu1)-b exp(-x/mu2) for x>=0.
The atom at0 is1-pi, positive density integrates topi; the CDF is monotone,
right-continuous, normalized and has an exponential ultimate tail atmu2.
Trace mass=pi-a exp(-.1/mu1)-b exp(-.1/mu2). Forq>0,
P(Y>=q)=a exp(-q/mu1)+b exp(-q/mu2); P(Y>=0)=1, distinct frompi.
Positive mean=w*mu1+(1-w)*mu2; variance=2*(w*mu1²+(1-w)*mu2²)-mean².
Qalpha=0 whenalpha<=1-pi; otherwise find the unique positive rootF(q)=alpha.
This family still has thin exponential tails and does not assume physically correct extremes.

For nonnegativey, analytic CRPS:
`y+2*a*mu1*expm1(-y/mu1)+2*b*mu2*expm1(-y/mu2)
 +a²*mu1/2+b²*mu2/2+2*a*b/(1/mu1+1/mu2)`.
It follows E|X-y|-.5E|X-X'|, with cross survival integral
mu1*mu2/(mu1+mu2). Dimension ismm/6h; probability/Brier is dimensionless.
Proper CRPS and compatible Brier, zero/trace/tail/coverage must be compared toP0.
A future likelihood must include the zero atom and positive mixture density with
explicit1mm reference scale, not a continuous density atzero.

Ordering removes label swapping only for an identifiable interior mixture.
Pi=0, w=0/1, ormu1=mu2 makes some parameters unidentified; narrow positive support
and similar scales are weak identification even in the interior. A future fit
must constrain/order scales, detect boundary/near-degenerate solutions and record
single-exponential/empirical fallback, with train/calibration-only selection.
No dispersion/shape/mixture weight may be chosen on outer labels. No optimizer,
feature architecture, regularization or final fit budget has been approved.

Current `mixture_math` is a pure numerical fixture helper, not an inference model.
Tests cover zero atom/normalization, pi0/pi1, weight boundaries, equal-scale limit,
tiny/large scales and quadrature equality. Passing tests proves mathematics only.
Selection of a future distribution requires an additional scientific gate afterA.
''',encoding='utf-8')
    (a.out/'methods_report.md').write_text('''# Phase6C — phương pháp diagnostic read-only

Ngày23/11/2026, Asia/Saigon. Config khóa trước đếm tại configs/weather_ai_phase6c.json.
Versionv3 giữ failedv1/v2 với marker; lỗi schema/CSV assembly không là scientific fits.
Nguồn chính là original manifests/artifacts, canonical Phase1 và accepted Phase6B,
không dùng README/summary thay original. input_hashes.json và source_reading_index.csv
ghi file, hash, kích thước, vai trò đọc; context README được snapshot riêng.
Canonical payload10files, sealed input206files và full original6B manifest được
verify; downloaded Python/pickle không execute. Production/pilot guard chỉ đọc file,
không pollCDS. Môi trường local và source code snapshot được lưu, seed=null deterministic.

Các số score/CI lấy nguyên từ CSV cũ với source path/SHA. Không chạy lại full weather
evaluator, bootstrap hay PNG tại local. Rows typeprobability vàpolicy giữ task riêng.
Thiếu full proper losses theo intensity hoặc full scores trên development roles
ghi NOT_AVAILABLE/BLOCKER_FOR_ATTRIBUTION, không tự chấm hoặc điềnzero.

Full canonical label/support counts được phép trong data audit: event_support_by_role
tái dùng6A cho6roles/4folds/events/4leadgroups, đồng thời kiểm zero/trace partition.
Monthly year-month theo origin và seasonal support từ nguồn dùng UTC, calendar labels
không tự là mùa địa phương. role_candidate_exclusions duyệt mọi canonical6h tick
trong prescribed role bounds trướcfilter; lý do mutually exclusive theo archive
history/future bounds, historyQC, targetQC. Accepted indices phải exact frozen role.
qc_exclusions ghi accepted-window QC, không suy raw archive không missing.
Kiểm toàn bộ sampled identities/sorted uniqueness/bounds/support bằng independent
canonical lookups, gồm sampled support theo leadgroup. Không resample hoặc đổi guard.
Available_atnull vẫn NOT_AVAILABLE dù valid_time đủ và label purge đạt.

Episode proxy: dedupe physical validtime/grid nodes trước khi nhóm. Rook4/queen8
kết nối cùng giờ và temporal cùng/neighbor grid, elapsed6/12/24h; domain collapse
mọi grid tại giờwet. Dry observed slots có thể được bridge theo gap; invalid hoặc
không thuộc selected support chặn liên kết. Primary12h/rook prespecified, cả9rule
đều báo. Giữ actual canonical6h calendar kể cả gap, không nối đầu/cuối đoạn.
Connected components không là independent labelled storms; GT0 trace có thể tạo
cụm dài. Không cộng role/group/fold overlapping components thành số storms toàn kỳ.
Node units của domain là positivevalidtimes, khác nodegrid của rook/queen.
Synthetic graph reference độc lập kiểm đúng components và sensitivity/QC behavior.

Frozen prediction sample:8origin positions linspace đầu→cuối mỗi role, chọn trước
nhìn label/error, giữ60leads/18grid, không inference. Score distributions/ties/
separation và pi/mu moments chỉ descriptive sample, không thay AUC/AP/BS full.
Observed và predicted moments dùng cùng sample; physical_label_distribution dùng
unique physical cells riêng, không trộn population. Predicted positive mean/variance
và tail được pi-weight khi aggregate; average(mu) không thay E[Y|Y>0] của mixture.
P0 tail comparator dùng exact saved empirical probabilities; fullCDF support vẫn
trong immutable input. Pi/primary4/joint5 vàP5CDF được tách rõ.

Future candidateB chỉ có mathematics/identifiability/fixtures, không có trainer.
Mọi candidate/ranking trong proposed_experiments là PROPOSED, chưa có skill mới.
Episode/score histogram mới cần riêng Kaggle-only diagnostic gate nếu thật sự cần.
''',encoding='utf-8')
    lines=['# Phase6C — kết quả failure analysis và gate tiếp theo','', '**Ngày23/11/2026, Asia/Saigon.** Diagnostic read-only; chưa training/refit/retune hoặc tạo Kaggle handoff.', '',f'**VERIFIED:** {len(a.inputs)} consulted source records được hash; {len(a.checks)} structural/data checks PASS ở data stage. {len(ep)} episode-rule rows, {len(samples)} saved fit/tune sample identity records, {len(tail)} bounded CDF moment rows. CSV giữ numerator/denominator/population; không phải số mẫu iid.',
        '', '## Những gì kiểm chứng được', '', '**VERIFIED:** unitTPmm/6h, zero/trace/events,18grid và6–360h đúng frozen contract. Role-candidate exclusions reconcile exact accepted origins; missing archive không được fill. Sampled support và guards được giữ. Không có bằng chứng source corruption hoặc future observations trong feature function đã inspect; đây không chứng minh mọi lịch sử vận hành đúng.',
        '', '**VERIFIED:** episode counts dưới đây là proxy, không certified storms. Dedupe label overlap trước nhóm. Range qua9rules cho≥10mm/6h trên physical support của short outer:', '', '| Fold | Minimum components | Maximum components |','|---|---:|---:|']
    for r in summary.itertuples():lines.append(f'|{r.fold}|{r.min}|{r.max}|')
    lines += ['', 'Độ nhạy không là uncertainty CI. Primary12h/rook không được chọn vì forecast skill. Xem episode_sensitivity, physical_label_distribution và monthly_support_by_role. Countstheo groups không additive; positive origin-days cũng không tự là independent storm days.',
        '', '**VERIFIED/EXPERIMENTAL:** fallback rare-event heads,27calibration fits so29label-only cells, và constant/diversity failures có bằng chứng trực tiếp từ receipts. Support data không tự bảo đảm learnability. Actual saved samples theo L khác nhau do seed contract; không phải một controlled pure-history causal study.',
        '', '**EXPERIMENTAL từ score cũ:** P2Brier tốt25/64, nominal CI cả30/60days thuận5/64 và bất lợi20/64. P5CRPS thua16/16, nominal CI bất lợi15/16. P3 thua frozenTCN MAE/RMSE16/16, nhưng point OOF prefixes khác probability fit/calibration design. Không quy ranking đó thành pure architecture causality. Originals/sourcepaths giữ trong saved_* và discrimination_calibration_policy.csv.',
        '', '**VERIFIED:**2023short≥10 selected policy phát100800/100800alerts,1664hits/99136falsealarms, bằng always-alert. Mapping score/cutoff giải thích quyết định trong cell này, không chứng minh cutoff mới sẽ transfer. Giữ cutoffs, no outer tuning. Brier/AUC/AP/ECE và policy đo các khía cạnh khác nhau; calibration projection không luôn cải thiện từngevent.',
        '', '**VERIFIED:** primary4PAVA và separatepi được phân biệt với joint5diagnostic; separatepi không được gắn nhãn jointcoherent. Frozen physical table giữ31825cross-boundary cases, joint5zero. Bounded samples kiểm numericalCDF/projection contract nhưng không là full new probability evaluation. user-approvedjoint5 không thayselection.',
        '', '**VERIFIED descriptive / PROPOSED mechanism:** zero_trace_tail_diagnostics dùng cùng sampled cases cho observed/predicted mass/moments/tails, có cohort hash. Physical unique-label moments có population riêng. Shape1 có positive conditional variance=mu² tại từngx; aggregated variance không phải average(mu)². Poortrace/tail cùngCRPSbad phù hợp nhưng không tách pi/mu error, temporal support shift và CDF family. Thiếu causal ablation nên chỉ hypothesis.',
        '', '## Missing evidence và BLOCKERs đúng phạm vi', '', '- **NOT_AVAILABLE / BLOCKER_FOR_FULL_TAIL_SCORE_ATTRIBUTION:** full binned CRPS/Brier/pinball không được xuất; intensitytable cũ là point errors. Không tạo fullmetric/CI/PNG mới tại local. Một diagnostic Kaggle-only run riêng có thể được đề xuất, chưa được cấp GO.', '- **NOT_AVAILABLE:** independent storm catalogue, trueavailable_at, prospective/station confirmation, native independent retraining/fullmetricreplay và model gains mới. Không đổi missing thành0.', '- **VERIFIED:** pilot file hiện tạiPAUSED_WAITING_FOR_CDS, polling_activefalse; preliminary upper-air bytes không là complete compatible joint dataset. Phase4B training vẫnPENDINGDATA, không poll/download/resume.',
        '', '## Quyết định nghiên cứu', '', '**GO:** hoàn tất diagnostic trong authorized data/source/sample/saved-metric scope khi test và integrity seal đạt. **GO thesis reporting** bằng bằng chứng retrospective đã có, gồm negative results; typography/full printQA và viết luận là phần riêng. Không cần một model mới chỉ để có kết quả đẹp hơn.', '', '**PROPOSED priority A:** thiết kế lại chronological support/calibration coverage và matched-prefix controls trước. **B/C conditional:** mathematicalCDF hoặc representation study có động cơ nhưng chưa chứng minh hữu ích; phải có protocol, identifiability, proper loss, budget vàGO riêng. Mixture contract chỉ mathematics; không tự gọi Gamma/Tweedie/GPD/mixture tốt hơnP0.', '', '**NO-GO hiện tại Phase6D execution/preparation:** chưa có separate GO. Không tạoZIP/notebook/training handoff. 6all-seven-targetprobability **NOT_COMPLETED**. **Phase7:** chỉ có thể tiếp tục protocol/lineage design; finalfullbenchmark vẫnPLANNED vìMOSV14 lineage và model/cohort coverage chưa đủ. **Phase8:** source-contract design có thể đề xuất; operational execution/promotion NO-GO khi thiếu availability/prospective sources.', '', '**NO-GO** vận hành, cảnh báo mưa lớn, thayMOSV14/RAG, hoặc blanket15-dayskill. CDS vẫnpaused,4Bpendingdata,AuroraconditionalNO-GO. Fullroadmap đi kèm; no soil.']
    (a.out/'results_report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    original=pd.read_csv(a.root/REVIEW/'roadmap.csv',dtype=str);road=original.to_dict('records');road += [dict(phase='6C',content='Probabilistic failure diagnostic',status='CURRENT diagnostic; completion requires seal'),dict(phase='6D',content='Any new rain model/distribution experiment',status='CONDITIONAL_NOT_APPROVED'),dict(phase='6',content='All-seven-target probabilistic forecasting',status='NOT_COMPLETED')]
    a.table('roadmap',road)
    (a.out/'roadmap.md').write_text('# Full Weather AI roadmap\n\n23/11/2026, Asia/Saigon. Offline completion is not operational approval.\n\n| Phase | Content | Status |\n|---|---|---|\n'+'\n'.join(f'|{r["phase"]}|{r["content"]}|{r["status"]}|' for r in road)+'\n\nMOSV14/RAG unchanged; CDS paused; no soil. Phase6C final status follows acceptance_gates.json.\n',encoding='utf-8')
    e.write(a.out/'acceptance_gates.json',dict(diagnostic='COMPLETE_PENDING_TEST_AND_SEAL',phase6d='CONDITIONAL_NOT_APPROVED_NO_HANDOFF',phase4b='PENDING_DATA_PAUSED_ACQUISITION',all_seven_variables='NOT_COMPLETED',thesis='GO_EXISTING_RETROSPECTIVE_EVIDENCE_WITH_LIMITATIONS',phase7='PLANNED_PROTOCOL_ONLY_NOT_FULL_EXECUTION',phase8='PLANNED_SOURCE_DESIGN_ONLY_NO_OPERATIONAL_EXECUTION',production='NO_GO',full_tail_score_attribution='BLOCKER_MISSING_BINNED_PROPER_LOSS_ARTIFACTS',independent_storm_labels='NOT_AVAILABLE'))
    a.table('requirement_audit',[dict(section=n,requirement=r,evidence=v,status='VERIFIED_SCOPED',limit=l) for n,r,v,l in [(1,'Source/hash/original inspection','input_hashes.json,source_reading_index.csv','Only consulted historical payloads hashed; complete original6B and input verified'),(2,'Support/episodes/sampling/QC/purge/availability','event_support_by_role,episode_sensitivity,role_candidate_exclusions,sample_support_by_lead_group,chronology_availability','Episode proxies not storm truth; available_at unavailable'),(3,'Discrimination/calibration/policy','discrimination_calibration_policy,score_distribution_samples,calibration_contract_audit','Outer full metrics reused; development full metrics not saved, sample diagnostics only'),(4,'Zero/trace/tail/CDF','zero_trace_tail_diagnostics,physical_label_distribution,saved_* +mixture_contract.md','Full new binned proper scores unavailable, no causal attribution'),(5,'Coherence contracts','coherence_audit,coherence_sample_checks,originalsource','Primary4+pi never called jointcoherent; joint5diagnostic frozen'),(6,'Five directions and scientific gate','proposed_experiments.csv,resource_budget.csv','All future fits/costs proposed, not measured or approved'),(7,'Reports/tables/manifest/tests','methods_report/results_report,requiredCSV,sources/test_log.txt,experiment_manifest.json','New PNG forbidden; figures/README preserves original references'),(8,'Research decisions','acceptance_gates.json,results_report.md','Open blockers prevent specific scientific/operational claims, not honest diagnostic completion'),(9,'Complete roadmap','roadmap.csv,roadmap.md','CDS paused;6D notapproved;6incomplete;7/8planned'),(10,'Handoff without new model experiment','results_report,risk_register,acceptance_gates','No Kaggle handoff created')]])
    e.write(a.out/'input_hashes.json',a.inputs);a.table('validation_checks',a.checks)
    print('Reports written; tests and final requirement audit/seal pending.',flush=True)


def run(root=ROOT):
    root=Path(root);a=Audit(root)
    if a.out.exists():raise FileExistsError('Immutable audit run exists; verify or choose explicitly new version')
    a.out.mkdir(parents=True);(a.out/'sources').mkdir();e.write(a.out/'RUN_INCOMPLETE.json',dict(status='RUNNING_READ_ONLY_DIAGNOSTIC',at_utc=e.stamp()))
    before=b.guard(root);e.write(a.out/'protection_before.json',before);cfg=e.read(a.track(CONFIG,kind='audit_config'))
    started=time.perf_counter();code_sha=e.sha(__file__)
    try:
        inspect_sources(a);origins=support(a,cfg);saved_metrics(a);sampled_predictions(a,cfg,origins);recheck_samples(a,cfg);role_exclusions(a)
        e.write(a.out/'input_hashes.json',a.inputs);a.table('validation_checks',a.checks)
        if e.sha(__file__)!=code_sha:raise ValueError('BLOCKER audit source changed during execution')
        e.write(a.out/'audit_stage_receipt.json',dict(status='DATA_AND_SAVED_METRIC_AUDIT_DONE_PENDING_REPORT_TEST_SEAL',seconds=time.perf_counter()-started,at_utc=e.stamp(),scientific_execution=False,source_sha256=code_sha))
        if b.guard(root)!=before:raise ValueError('BLOCKER production/pilot guard changed')
        print('Data/source audit complete. Reports/tests/seal still required.',flush=True)
    except Exception as exc:
        e.write(a.out/'failed_run.json',dict(status='BLOCKER_FAILED_DIAGNOSTIC',reason=str(exc),at_utc=e.stamp()));raise


REQUIRED=['methods_report.md','results_report.md','failure_taxonomy.csv','event_support_by_role.csv','episode_sensitivity.csv','zero_trace_tail_diagnostics.csv','discrimination_calibration_policy.csv','coherence_audit.csv','model_limitations.csv','proposed_experiments.csv','thesis_evidence_matrix.csv','risk_register.csv','resource_budget.csv','roadmap.md','input_hashes.json','environment.json','config.json','validation_checks.csv','requirement_audit.csv','acceptance_gates.json','mixture_contract.md']


def seal(root=ROOT):
    root=Path(root);out=root/OUT
    if (out/'experiment_manifest.json').exists():raise FileExistsError('Sealed audit')
    if (out/'failed_run.json').exists():raise ValueError('Failed audit cannot be sealed successful')
    for name in REQUIRED:
        if not (out/name).is_file():raise ValueError('BLOCKER missing required deliverable '+name)
    if e.sha(__file__)!=e.read(out/'audit_stage_receipt.json')['source_sha256']:raise ValueError('Audit source changed since count execution; source provenance incomplete')
    result=subprocess.run([sys.executable,'-X','utf8','-m','pytest','-q','tests/test_weather_ai_phase6c.py'],cwd=root,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8')
    (out/'sources/test_log.txt').write_text(result.stdout,encoding='utf-8');e.write(out/'sources/test_execution.json',dict(exit_code=result.returncode,at_utc=e.stamp(),scope='Lightweight synthetic software/CDF/component tests; no weather-model fit/evaluation/bootstrap/render'))
    if result.returncode:raise ValueError('BLOCKER audit unit tests failed')
    checks=pd.read_csv(out/'validation_checks.csv')
    if not checks.passed.all():raise ValueError('BLOCKER failed validation check')
    inputs=e.read(out/'input_hashes.json')
    for name,r in inputs.items():
        if r['kind']=='context_snapshot':continue
        if e.sha(root/name)!=r['sha256']:raise ValueError('BLOCKER consulted input changed '+name)
    b.verify_manifest(root/PREVIOUS,allow_receipt=True);b.verify_manifest(root/REVIEW)
    if b.guard(root)!=e.read(out/'protection_before.json'):raise ValueError('BLOCKER production/pilot changed')
    gates=e.read(out/'acceptance_gates.json');gates['diagnostic']='GO_COMPLETED_READ_ONLY_FAILURE_ANALYSIS';e.write(out/'acceptance_gates.json',gates)
    road=pd.read_csv(out/'roadmap.csv',dtype=str);road.loc[road.phase=='6C','status']='COMPLETED read-only diagnostic; no training authorization';e.csv(out/'roadmap.csv',road)
    (out/'roadmap.md').write_text('# Full Weather AI roadmap\n\n23/11/2026, Asia/Saigon. Offline completion is not operational approval.\n\n| Phase | Content | Status |\n|---|---|---|\n'+'\n'.join(f'|{r.phase}|{r.content}|{r.status}|' for r in road.itertuples())+'\n\nMOSV14/RAG unchanged; CDS paused; no soil. Phase6D remains CONDITIONAL_NOT_APPROVED.\n',encoding='utf-8')
    e.write(out/'completion.json',dict(status='COMPLETED_READ_ONLY_DIAGNOSTIC',at_utc=e.stamp(),checks=len(checks),inputs=len(inputs),new_training=False,new_full_metrics=False,new_bootstrap=False,new_PNG=False,kaggle_handoff=False,operational='NO_GO'))
    (out/'RUN_INCOMPLETE.json').unlink();e.write(out/'experiment_manifest.json',dict(status='COMPLETED_READ_ONLY_DIAGNOSTIC',files=b.b.files(out)))
    print('SEALED',len(b.verify_manifest(out)['files']),flush=True)


def verify(root=ROOT):
    root=Path(root);out=root/OUT;m=b.verify_manifest(out)
    inputs=e.read(out/'input_hashes.json')
    for name,r in inputs.items():
        if r['kind']!='context_snapshot' and e.sha(root/name)!=r['sha256']:raise ValueError('Input checksum '+name)
    b.verify_manifest(root/PREVIOUS,allow_receipt=True);b.verify_manifest(root/REVIEW)
    if b.guard(root)!=e.read(out/'protection_before.json'):raise ValueError('Protected state differs')
    print(m['status'],'files',len(m['files']),'inputs',len(inputs),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=['build','reports','seal','verify']);args=parser.parse_args()
    {'build':run,'reports':reports,'seal':seal,'verify':verify}[args.command]()
