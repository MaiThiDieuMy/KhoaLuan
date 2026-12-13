"""Kaggle-only verification, clustered intervals, figures and report export."""
from __future__ import annotations
from pathlib import Path
import importlib.metadata
import json
import platform
import shutil
import subprocess
import sys
import tempfile
import textwrap

import numpy as np
import pandas as pd

from weather_ai.phase2 import pipeline as base
from weather_ai.phase2c.pipeline import EXPERIMENT,DATASET,FOLDER,P2,P2B,REGISTRY,CODE
from training.weather_ai_phase2c.experiment import VARIANTS,COHERENT,GROUPS,SPLITS,roles
from training.weather_ai_baseline.experiment import require_kaggle
from training.weather_ai_baseline.evaluation import continuous,block_bootstrap,rain_block_comparison
from training.weather_ai_phase2b.evaluation import event_scores,reliability


def csv(path,data):
    d=data if isinstance(data,pd.DataFrame) else pd.DataFrame(data)
    d.to_csv(path,index=False,float_format='%.15g')


def ranking(y,p,display_points=101):
    """Exact tie-group ROC AUC and noninterpolated average precision.

    Display curves are deterministically reduced; exact metrics use all ties.
    """
    labels=np.asarray(y)
    if not np.isin(labels,[0,1]).all():raise ValueError('Ranking labels must be binary')
    y=labels.astype(bool).ravel();p=np.asarray(p,dtype=float).ravel()
    if y.shape!=p.shape or not np.isfinite(p).all():raise ValueError('Ranking inputs')
    n=len(y);pos=int(y.sum());neg=n-pos
    if not pos or not neg:
        return dict(N=n,events=pos,negatives=neg,ROC_AUC=np.nan,PR_AUC_AP=np.nan,status='NOT_AVAILABLE',reason='both classes required'),[]
    order=np.argsort(-p,kind='stable');s=p[order];z=y[order]
    ends=np.r_[np.flatnonzero(np.diff(s)!=0),n-1]
    tp=np.cumsum(z,dtype=np.int64)[ends];fp=ends+1-tp
    recall=np.r_[0,tp/pos];fpr=np.r_[0,fp/neg];precision=np.r_[1,tp/(tp+fp)]
    auc=float(np.trapz(recall,fpr));ap=float(np.sum(np.diff(recall)*precision[1:]))
    ids=np.unique(np.r_[0,np.searchsorted(recall,np.linspace(0,1,display_points)),np.searchsorted(fpr,np.linspace(0,1,display_points)),len(recall)-1])
    rows=[dict(recall=float(recall[i]),precision=float(precision[i]),false_positive_rate=float(fpr[i]),
        probability_cutoff=float(s[ends[i-1]]) if i else None,curve_point=int(i),
        sampling='deterministic recall/FPR coordinate grid; exact AUC uses all tie groups') for i in ids]
    return dict(N=n,events=pos,negatives=neg,event_frequency=pos/n,ROC_AUC=auc,PR_AUC_AP=ap,
        AP_no_skill=pos/n,status='EXPERIMENTAL',reason=''),rows


def histogram(y,p,bins=20):
    y=np.asarray(y,dtype=bool).ravel();p=np.asarray(p,dtype=float).ravel();edges=np.linspace(0,1,bins+1);rows=[]
    for label in (False,True):
        ids=y==label;n=int(ids.sum());hist,_=np.histogram(p[ids],bins=edges)
        for i,count in enumerate(hist):rows.append(dict(reference_class='positive' if label else 'negative',bin=i,
            bin_left=edges[i],bin_right=edges[i+1],count=int(count),class_N=n,density_fraction=count/n if n else np.nan,
            status='VERIFIED' if n else 'NOT_AVAILABLE',reason='' if n else 'empty reference class'))
    return rows


def source_arrays(root,out,split):
    root=Path(root);out=Path(out);old=root/P2/'predictions'
    if not old.is_dir():old=out/'frozen_baseline'
    reference=np.load(old/f'reference_{split}.npy',mmap_mode='r',allow_pickle=False)[:,:,4,:]
    climatology=np.load(old/f'B1_rain_probability__{split}.npy',mmap_mode='r',allow_pickle=False)
    return reference,climatology


def ranking_intervals(origins,y,a,b,days,replicates,seed):
    require_kaggle()
    origins=np.asarray(origins);block=((origins-origins.min())//(days*24)).astype(int)
    keys=np.unique(block);members=[np.flatnonzero(block==k) for k in keys]
    rng=np.random.default_rng(seed+days);values={k:[] for k in ('ROC_AUC','PR_AUC_AP')}
    absolute={k:dict(model_metric=[],baseline_metric=[]) for k in values}
    for _ in range(replicates):
        selected=np.concatenate([members[i] for i in rng.integers(0,len(keys),len(keys))])
        aa,_=ranking(y[selected],a[selected]);bb,_=ranking(y[selected],b[selected])
        for metric in values:
            d=aa[metric]-bb[metric]
            if np.isfinite(d):
                values[metric].append(d)
                absolute[metric]['model_metric'].append(aa[metric]);absolute[metric]['baseline_metric'].append(bb[metric])
    aa,_=ranking(y,a);bb,_=ranking(y,b);rows=[]
    for metric,v in values.items():
        lo,hi=np.quantile(v,[.025,.975]) if v else (np.nan,np.nan)
        rows.append(dict(metric=metric,estimand='difference',estimate=aa[metric]-bb[metric],model_metric=aa[metric],baseline_metric=bb[metric],difference=aa[metric]-bb[metric],
            ci_low=lo,ci_high=hi,valid_bootstrap_replicates=len(v),replicates=replicates,block_days=days,blocks=len(keys),
            origins=len(origins),N=y.size,events=int(y.sum()),unit='1',status='EXPERIMENTAL' if v else 'NOT_AVAILABLE',
            reason='' if v else 'no valid two-class resamples',interpretation='nominal exploratory origin-block interval, no multiplicity correction'))
        for which,point in [('model_metric',aa[metric]),('baseline_metric',bb[metric])]:
            values_abs=absolute[metric][which]
            lo,hi=np.quantile(values_abs,[.025,.975]) if values_abs else (np.nan,np.nan)
            rows.append(dict(metric=metric,estimand=which,estimate=point,model_metric=aa[metric],baseline_metric=bb[metric],difference=np.nan,
                ci_low=lo,ci_high=hi,valid_bootstrap_replicates=len(values_abs),replicates=replicates,block_days=days,blocks=len(keys),
                origins=len(origins),N=y.size,events=int(y.sum()),unit='1',status='EXPERIMENTAL' if values_abs else 'NOT_AVAILABLE',
                reason='' if values_abs else 'no valid two-class resamples',interpretation='absolute clustered ranking CI; estimand identifies raw baseline or selected model'))
    return rows


def aggregate(root,out,destination):
    require_kaggle();root=Path(root);out=Path(out);dst=Path(destination);dst.mkdir(parents=True,exist_ok=True)
    cfg=base.read(out/'config.json');bank=base.read(out/'models/policy_calibration_registry.json')
    names=['calibration_metrics','rain_event_metrics','ranking_metrics','ranking_curves','probability_distributions',
        'reliability','sharpness','coherence_checks','stratified_metrics','missed_event_characteristics','cutoff_diagnostics','validation_max_CSI','model_comparison']
    tables={n:[] for n in names};moments={};ranking_selections={}
    for split in SPLITS:
        y,clim=source_arrays(root,out,split)
        origins=pd.read_parquet(out/f'predictions/origins_{split}.parquet');hours=origins.origin_hour.to_numpy()
        variants={n:np.load(out/f'probabilities/{n}__{split}.npy',mmap_mode='r',allow_pickle=False) for n in VARIANTS+['C_selected']}
        decisions={n:np.load(out/f'decisions/{n}__{split}.npy',mmap_mode='r',allow_pickle=False) for n in bank['policies']}
        spans=[('individual_lead',k,k+1,(k+1)*6) for k in range(60)]+[(g,a,b,None) for g,(a,b) in GROUPS.items()]
        for group,a,b,lead in spans:
            common=dict(split=split,lead_group=group,lead_hours=lead,experiment_id=EXPERIMENT,dataset_version=DATASET)
            for qi,q in enumerate(cfg['rain_thresholds']):
                obs=y[:,a:b]>=q;cl=np.asarray(clim[:,a:b,:,qi],dtype=float);baseline_loss=float(np.square(cl-obs).mean())
                if split=='test' and lead is None:moments[('B1_probability',q,group)]=np.square(cl-obs).mean(axis=(1,2))
                for name,p in variants.items():
                    prob=np.asarray(p[:,a:b,:,qi],dtype=float);loss=np.square(prob-obs);rel,ece=reliability(obs,prob,cfg['reliability_bins'])
                    tables['calibration_metrics'].append(dict(**common,model=name,threshold_mm_6h=q,N=obs.size,events=int(obs.sum()),
                        event_frequency=float(obs.mean()),Brier_Score=float(loss.mean()),Brier_baseline=baseline_loss,
                        Brier_Skill_Score=1-float(loss.mean())/baseline_loss if baseline_loss else np.nan,ECE=ece,unit='1',
                        status='EXPERIMENTAL' if baseline_loss else 'NOT_AVAILABLE',reason='' if baseline_loss else 'zero baseline Brier'))
                    if lead is None:
                        tables['reliability'] += [dict(**common,model=name,threshold_mm_6h=q,unit='1',**r) for r in rel]
                        edges=np.linspace(0,1,cfg['probability_histogram_bins']+1);hist,_=np.histogram(prob,bins=edges)
                        tables['sharpness'] += [dict(**common,model=name,threshold_mm_6h=q,bin_left=lo,bin_right=hi,count=int(n),N=obs.size,fraction=n/obs.size,unit='1') for lo,hi,n in zip(edges,edges[1:],hist)]
                        if split=='test':moments[(name,q,group)]=loss.mean(axis=(1,2))
                    if name in cfg['ranking_per_lead_variants']:
                        score,curve=ranking(obs,prob,cfg['curve_display_points'])
                        tables['ranking_metrics'].append(dict(**common,model=name,threshold_mm_6h=q,unit='1',**score))
                        if lead is None:
                            tables['ranking_curves'] += [dict(**common,model=name,threshold_mm_6h=q,unit='1',**r) for r in curve]
                            tables['probability_distributions'] += [dict(**common,model=name,threshold_mm_6h=q,unit='1',**r) for r in histogram(obs,prob,cfg['probability_histogram_bins'])]
                for name,d in decisions.items():
                    chosen=d[:,a:b,:,qi];scores=event_scores(y[:,a:b],chosen,q);cost=bank['policies'][name].get('cost')
                    tables['rain_event_metrics'].append(dict(**common,model=name,unit='1',
                        alert_frequency=float(chosen.mean()),cutoff=bank['policies'][name]['cutoffs'][qi],
                        scenario_cost=(scores['false_alarms']*cost['false_alarm']+scores['misses']*cost['miss'])/scores['N'] if cost else np.nan,
                        scenario_cost_status='EXPERIMENTAL hypothetical' if cost else 'NOT_AVAILABLE; not a cost policy',**scores))
                    if lead is None and name in ('P0','P1_replay','P1_selected','P3_selected') and q>=5:
                        mask=obs&~chosen;n=int(mask.sum());probs=variants[bank['policies'][name]['probability_variant']][:,a:b,:,qi]
                        tables['missed_event_characteristics'].append(dict(**common,model=name,threshold_mm_6h=q,N=obs.size,events=int(obs.sum()),misses=n,
                            missed_reference_mean=float(y[:,a:b][mask].mean()) if n else np.nan,
                            missed_probability_mean=float(probs[mask].mean()) if n else np.nan,
                            missed_reference_q90=float(np.quantile(y[:,a:b][mask],.9)) if n else np.nan,
                            unit='reference mm/6h; probability1',status='EXPERIMENTAL' if n else 'NOT_AVAILABLE',reason='' if n else 'no misses; conditional statistics unavailable'))
        # Probability coherence is different from decision nesting.
        for name,p in variants.items():
            crossing=np.any(np.diff(p,axis=-1)>1e-7,axis=-1)
            tables['coherence_checks'].append(dict(split=split,model=name,kind='probability',N=crossing.size,violations=int(crossing.sum()),rate=float(crossing.mean()),required=name in COHERENT+['C_selected'],unit='1'))
        for name,d in decisions.items():
            crossing=np.any(np.diff(d.astype(np.int8),axis=-1)>0,axis=-1)
            if bank['policies'][name]['nested'] and crossing.any():raise ValueError('Nested contract failed')
            tables['coherence_checks'].append(dict(split=split,model=name,kind='decision',N=crossing.size,violations=int(crossing.sum()),rate=float(crossing.mean()),required=bank['policies'][name]['nested'],unit='1'))
        valid=hours[:,None]+np.arange(1,61)[None,:]*6;dates=pd.to_datetime(valid.ravel()*3600,unit='s',utc=True)
        season_map={12:'DJF',1:'DJF',2:'DJF',3:'MAM',4:'MAM',5:'MAM',6:'JJA',7:'JJA',8:'JJA',9:'SON',10:'SON',11:'SON'}
        dimensions={'month':dates.strftime('%Y-%m').to_numpy().reshape(len(hours),60),
            'season':np.array([season_map[m] for m in dates.month]).reshape(len(hours),60),'hour':valid%24}
        masks=[(dim,str(key),lab==key,None) for dim,lab in dimensions.items() for key in sorted(set(lab.ravel()))]
        masks += [('grid',str(g),None,g) for g in range(18)]
        for dim,key,mask,grid in masks:
            sub=lambda a:a[:,:,grid] if grid is not None else a[mask]
            yy=sub(y)
            for qi,q in enumerate(cfg['rain_thresholds']):
                for name,d in decisions.items():
                    dd=sub(d[...,qi]);prob=sub(variants[bank['policies'][name]['probability_variant']][...,qi]);obs=yy>=q
                    tables['stratified_metrics'].append(dict(split=split,dimension=dim,key=key,model=name,
                        alert_frequency=float(dd.mean()),Brier_Score=float(np.square(prob-obs).mean()),**event_scores(yy,dd,q)))
        # Fixed cutoff sweep: maximal CSI is reported ONLY on policy validation.
        if split in ('validation','test'):
            ids=roles(hours,cfg)['policy_selection'] if split=='validation' else np.arange(len(hours))
            for group,(a,b) in GROUPS.items():
                for name in cfg['ranking_per_lead_variants']:
                    for qi,q in enumerate(cfg['rain_thresholds']):
                        yy=y[ids,a:b];prob=variants[name][ids,a:b,:,qi];rows=[]
                        for cutoff in cfg['probability_cutoffs']:
                            d=prob>=cutoff;r=dict(split=split,role='policy_selection' if split=='validation' else 'historical_exploratory_test',model=name,
                                lead_group=group,unit='1',cutoff=cutoff,alert_frequency=float(d.mean()),**event_scores(yy,d,q))
                            tables['cutoff_diagnostics'].append(r);rows.append(r)
                        if split=='validation':
                            defined=[r for r in rows if np.isfinite(r['CSI'])]
                            if defined:
                                best=max(defined,key=lambda r:(r['CSI'],r['cutoff']))
                                tables['validation_max_CSI'].append(dict(**best,status='EXPERIMENTAL; best on declared validation grid, not a test oracle'))
        # Frozen point-amount baselines are not scored as probability models.
        old=root/P2/'predictions';old=old if old.is_dir() else out/'frozen_baseline'
        point={n:np.load(old/f'{key}__{split}.npy',mmap_mode='r')[:,:,4,:] for n,key in [('B0','B0'),('B0_daily','B0_daily'),('B1','B1'),('R0','B2_selected')]}
        bsrc=root/P2B/'predictions';bsrc=bsrc if bsrc.is_dir() else out/'frozen_amount'
        point['R2']=np.load(bsrc/f'R2__{split}.npy',mmap_mode='r');point['R3_median']=np.load(bsrc/f'R3_quantile__{split}.npy',mmap_mode='r')[...,1]
        for name,p in point.items():
            for group,a,b,lead in spans:
                tables['model_comparison'].append(dict(split=split,model=name,target='tp',unit='mm/6h',lead_group=group,lead_hours=lead,**continuous(y[:,a:b],p[:,a:b])))
        print('Phase2C metrics',split,flush=True)
    for name,rows in tables.items():csv(dst/(name+'.csv'),rows)
    policy=pd.DataFrame(tables['rain_event_metrics']);csv(dst/'policy_comparison.csv',policy[policy.lead_group.isin(GROUPS)])
    # Paired source-compatible comparisons; no model picked using test scores.
    stats=[];hours=pd.read_parquet(out/'predictions/origins_test.parquet').origin_hour.to_numpy();y,clim=source_arrays(root,out,'test')
    for a_name,b_name in [('C_selected','C1_frozen'),('C_selected','B1_probability'),('C0_raw','B1_probability'),
        ('C5_sigmoid_then_project','C2_sigmoid'),('C6_isotonic_then_project','C3_isotonic'),('C4_project_then_sigmoid','C2_sigmoid')]:
        for group,(a,b) in GROUPS.items():
            for q in cfg['rain_thresholds']:
                aa=moments[(a_name,q,group)];bb=moments[(b_name,q,group)]
                for days in cfg['bootstrap_block_days']:
                    row=block_bootstrap(hours,aa,aa,bb,bb,days,cfg['bootstrap_replicates'],cfg['seed'])[0];row['metric']='Brier_Score'
                    stats.append(dict(split='test',model=a_name,baseline=b_name,lead_group=group,threshold_mm_6h=q,
                        N=len(hours)*(b-a)*18,events=int((y[:,a:b]>=q).sum()),unit='1',**row))
    pairs=[('P1_replay','P0'),('P1_frozen','P0_reselected'),('P3_frozen','P1_frozen'),('P1_selected','P1_frozen'),('P3_selected','P1_selected')]
    pairs += [(f'P2_selected_{i}','P1_selected') for i in range(4)]
    for name,old in pairs:
        aa=np.load(out/f'decisions/{name}__test.npy',mmap_mode='r');bb=np.load(out/f'decisions/{old}__test.npy',mmap_mode='r')
        for group,(a,b) in GROUPS.items():
            for qi,q in enumerate(cfg['rain_thresholds']):
                for days in cfg['bootstrap_block_days']:
                    for row in rain_block_comparison(hours,y[:,a:b]>=q,aa[:,a:b,:,qi],bb[:,a:b,:,qi],.5,days,cfg['bootstrap_replicates'],cfg['seed']):
                        stats.append(dict(split='test',model=name,baseline=old,lead_group=group,threshold_mm_6h=q,**row))
    raw=np.load(out/'probabilities/C0_raw__test.npy',mmap_mode='r');selected=np.load(out/'probabilities/C_selected__test.npy',mmap_mode='r')
    for qi,q in enumerate(cfg['rain_thresholds']):
        if q<5:continue
        for days in cfg['bootstrap_block_days']:
            for row in ranking_intervals(hours,y[:,:4]>=q,selected[:,:4,:,qi],raw[:,:4,:,qi],days,cfg['ranking_bootstrap_replicates'],cfg['seed']):
                stats.append(dict(split='test',model='C_selected',baseline='C0_raw',lead_group='6-24h',threshold_mm_6h=q,**row))
    csv(dst/'statistical_comparison.csv',stats);csv(dst/'ablation_results.csv',pd.DataFrame(stats).query('block_days==30'))
    return {k:len(v) for k,v in tables.items()}


def render(out):
    require_kaggle()
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    out=Path(out);(out/'figures').mkdir(exist_ok=True);index=[];qa=[]
    def table(n):return pd.read_csv(out/(n+'.csv'))
    def finish(fig,name,title,sources,caption,unit):
        fig.suptitle(title+'\nDataset: '+DATASET+'\nModel: '+EXPERIMENT+' | Split: historical exploratory test',fontsize=9,y=.995)
        fig.text(.5,.008,textwrap.fill(caption,140),ha='center',va='bottom',fontsize=7)
        fig.tight_layout(rect=(.01,.10,.99,.83));fig.canvas.draw()
        renderer=fig.canvas.get_renderer();w,h=fig.canvas.get_width_height();bbox=fig._suptitle.get_window_extent(renderer)
        title_ok=bbox.x0>=0 and bbox.x1<=w and bbox.y0>=0 and bbox.y1<=h
        if not title_ok:raise ValueError('Suptitle clipping '+name)
        fig.savefig(out/'figures'/name,dpi=300);plt.close(fig)
        qa.append(dict(figure=name,title_bounds_within_canvas=True,method='renderer text extent; not a replacement for human visual review'))
        index.append(dict(figure=name,title=title,source_csv=';'.join(n+'.csv' for n in sources),caption=caption,unit=unit,
            split='historical_exploratory_test',model_version=EXPERIMENT,dataset_version=DATASET,dpi=300,
            script='training/weather_ai_phase2c/evaluation.py:render',status='VERIFIED'))
    cut=table('cutoff_diagnostics');cut=cut[cut.split.eq('test')&cut.model.eq('C1_frozen')&cut.lead_group.eq('6-24h')]
    fig,axes=plt.subplots(1,3,figsize=(13,5))
    for ax,metric in zip(axes,['CSI','POD','FAR']):
        for q,g in cut.groupby('threshold_mm_6h'):ax.plot(g.cutoff,g[metric],label=str(q)+' mm/6h')
        ax.set(xlabel='Probability cutoff [1]',ylabel=metric+' [1]');ax.legend(fontsize=7)
    finish(fig,'01_cutoff_tradeoffs.png','Cutoff sensitivity on fixed frozen probabilities',['cutoff_diagnostics'],'Test curves are diagnostic only; all policy cutoffs were chosen on validation or fixed costs.','1')
    curves=table('ranking_curves');curves=curves[curves.split.eq('test')&curves.lead_group.eq('6-24h')]
    for filename,metric,xcol,ycol in [('02_precision_recall.png','Precision–Recall','recall','precision'),('03_roc.png','ROC','false_positive_rate','recall')]:
        fig,axes=plt.subplots(1,4,figsize=(13,5))
        for ax,q in zip(axes,[.1,1,5,10]):
            for name,g in curves[curves.threshold_mm_6h.eq(q)].groupby('model'):ax.plot(g[xcol],g[ycol],label=name)
            ax.set(title=str(q)+' mm/6h',xlabel=xcol+' [1]',ylabel=ycol+' [1]');ax.legend(fontsize=6)
        finish(fig,filename,metric+' at short leads',['ranking_curves','ranking_metrics'],'Displayed curves use deterministic coordinate sampling. AUC/AP use all tie groups; AP is not trapezoidal PR area.','1')
    hist=table('probability_distributions');hist=hist[hist.split.eq('test')&hist.model.eq('C0_raw')&hist.lead_group.eq('6-24h')]
    fig,axes=plt.subplots(1,2,figsize=(10,5))
    for ax,q in zip(axes,[5,10]):
        for label,g in hist[hist.threshold_mm_6h.eq(q)].groupby('reference_class'):ax.plot((g.bin_left+g.bin_right)/2,g.density_fraction,label=label)
        ax.set(title=str(q)+' mm/6h',xlabel='Predicted probability [1]',ylabel='Within-class bin fraction [1]');ax.legend()
    finish(fig,'04_probability_classes.png','Raw rare-event probability distributions',['probability_distributions'],'Each class normalized separately; class counts are saved, not balanced for training.','1')
    rel=table('reliability');rel=rel[rel.split.eq('test')&rel.lead_group.eq('6-24h')&rel.N.gt(0)]
    fig,axes=plt.subplots(1,4,figsize=(13,5))
    for ax,q in zip(axes,[.1,1,5,10]):
        for name in ['C0_raw','C1_frozen','C_selected']:
            g=rel[rel.threshold_mm_6h.eq(q)&rel.model.eq(name)];ax.plot(g.mean_probability,g.event_frequency,'o-',ms=3,label=name)
        ax.plot([0,1],[0,1],'k--');ax.set(title=str(q)+' mm/6h',xlabel='Mean p [1]',ylabel='Observed frequency [1]');ax.legend(fontsize=6)
    finish(fig,'05_reliability.png','Before/after calibration reliability',['reliability'],'Ten fixed equal-width bins; empty bins omitted; class support preserved in CSV.','1')
    cal=table('calibration_metrics');fig,axes=plt.subplots(1,4,figsize=(13,5))
    for ax,q in zip(axes,[.1,1,5,10]):
        for name in ['C0_raw','C1_frozen','C_selected']:
            g=cal[cal.split.eq('test')&cal.threshold_mm_6h.eq(q)&cal.model.eq(name)&cal.lead_group.eq('individual_lead')]
            ax.plot(g.lead_hours,g.Brier_Skill_Score,label=name)
        ax.axhline(0,color='black',lw=.5);ax.set(title=str(q)+' mm/6h',xlabel='Lead [h]',ylabel='Brier skill [1]');ax.legend(fontsize=6)
    finish(fig,'06_brier_skill.png','Brier skill at every lead',['calibration_metrics'],'Baseline is frozen train-only climatology probability; negative skill means worse.','1')
    fig,axes=plt.subplots(1,2,figsize=(11,5));g=cal[cal.split.eq('test')&cal.lead_group.eq('6-24h')]
    for ax,metric in zip(axes,['Brier_Score','ECE']):
        for name,d in g.groupby('model'):ax.plot(d.threshold_mm_6h,d[metric],label=name)
        ax.set(xlabel='Threshold [mm/6h]',ylabel=metric+' [1]');ax.legend(fontsize=5,ncol=2)
    finish(fig,'07_calibration_comparison.png','Calibration method comparison',['calibration_metrics'],'No method selected by test. ECE is bin-dependent; lower ECE does not guarantee lower Brier loss.','1')
    co=table('coherence_checks');co=co[co.split.eq('test')];fig,axes=plt.subplots(1,2,figsize=(13,5))
    for ax,kind in zip(axes,['probability','decision']):
        g=co[co.kind.eq(kind)];ax.bar(g.model,g.rate);ax.tick_params(axis='x',rotation=80,labelsize=6);ax.set(title=kind,xlabel='Variant',ylabel='Cross-threshold violation fraction [1]')
    finish(fig,'08_coherence.png','Probability coherence versus decision nesting',['coherence_checks'],'Independent decisions need not be nested. Required-coherent/nested variants fail verification on any violation.','1')
    events=table('rain_event_metrics');events=events[events.split.eq('test')&events.lead_group.eq('6-24h')]
    fig,axes=plt.subplots(1,4,figsize=(13,5))
    for ax,q in zip(axes,[.1,1,5,10]):
        g=events[events.threshold_mm_6h.eq(q)];ax.scatter(g.alert_frequency,g.POD)
        for r in g.itertuples():
            if r.model in ('P0','P1_replay','P1_selected','P3_selected'):ax.annotate(r.model,(r.alert_frequency,r.POD),fontsize=6)
        ax.set(title=str(q)+' mm/6h',xlabel='Alert fraction [1]',ylabel='POD [1]')
    finish(fig,'09_alert_tradeoffs.png','Alert frequency and detection tradeoffs',['rain_event_metrics'],'All prespecified policies shown; four primary policies labelled. Cost ratios are hypothetical scenarios, not agronomic or monetary truth.','1')
    miss=table('missed_event_characteristics');miss=miss[miss.split.eq('test')&miss.lead_group.eq('6-24h')]
    fig,axes=plt.subplots(1,2,figsize=(11,5))
    for ax,q in zip(axes,[5,10]):
        g=miss[miss.threshold_mm_6h.eq(q)];ax.bar(g.model,g.misses/g.events);ax.tick_params(axis='x',rotation=30);ax.set(title=str(q)+' mm/6h',ylabel='Miss fraction among reference positives [1]')
    finish(fig,'10_rare_misses.png','Rare-event misses',['missed_event_characteristics'],'Denominator is positive origin/lead/grid cases, not independent storms; zero support stays unavailable.','1')
    stats=table('statistical_comparison');fig,ax=plt.subplots(figsize=(11,7));g=stats[stats.model.eq('P1_replay')&stats.baseline.eq('P0')&stats.metric.eq('CSI')&stats.block_days.eq(30)]
    for i,r in enumerate(g.itertuples()):ax.plot([r.ci_low,r.ci_high],[i,i],color='C0');ax.plot(r.difference,i,'o',color='C0')
    ax.set_yticks(range(len(g)),g.lead_group+' q='+g.threshold_mm_6h.astype(str),fontsize=7);ax.axvline(0,color='black',lw=.5);ax.set(xlabel='Paired CSI difference [1]')
    finish(fig,'11_paired_ci.png','Controlled old-policy ablation uncertainty',['statistical_comparison'],'P1 replay and P0 share frozen probabilities and original validation optima; nominal 30-day block CIs, 60-day sensitivity in CSV.','1')
    fig,axes=plt.subplots(1,2,figsize=(12,5));g=events[events.model.isin(['P0','P1_replay','P0_reselected','P1_frozen','P3_frozen','P1_selected','P3_selected'])]
    for ax,metric in zip(axes,['CSI','FAR']):
        for name,d in g.groupby('model'):ax.plot(d.threshold_mm_6h,d[metric],'o-',label=name)
        ax.set(xlabel='Threshold [mm/6h]',ylabel=metric+' [1]');ax.legend(fontsize=6)
    finish(fig,'12_policy_ablation.png','Model/calibration/policy ablations',['rain_event_metrics'],'Separate policy-only contrasts from selected-calibration contrasts. Inspect POD and support alongside CSI/FAR.','1')
    csv(out/'figure_index.csv',index)
    base.write(out/'figure_qa.json',dict(status='VERIFIED',automated_checks=qa,visual_qa='NOT_AVAILABLE; independent visual review after download'))


def rerender_phase2b(root,out):
    require_kaggle()
    import matplotlib.pyplot as plt
    from matplotlib.figure import Figure
    from training.weather_ai_phase2b.evaluation import render as old_render
    root=Path(root);out=Path(out);src=root/P2B;dst=out/'phase2b_report_render_v2';dst.mkdir();(dst/'figures').mkdir();(dst/'models').mkdir()
    for f in src.glob('*.csv'):shutil.copy2(f,dst/f.name)
    for n in ['config.json','models/model_registry.json']:shutil.copy2(src/n,dst/n)
    old_title=Figure.suptitle;old_save=Figure.savefig;qa=[]
    def title(fig,text,*args,**kwargs):
        fig.set_figheight(fig.get_figheight()+1)
        text='\n'.join(textwrap.fill(line,95) for line in text.splitlines())
        kwargs.update(fontsize=8,y=.997)
        return old_title(fig,text,*args,**kwargs)
    def save(fig,fname,*args,**kwargs):
        fig.canvas.draw();r=fig.canvas.get_renderer();w,h=fig.canvas.get_width_height();b=fig._suptitle.get_window_extent(r)
        valid=b.x0>=0 and b.x1<=w and b.y0>=0 and b.y1<=h
        if not valid:raise ValueError('Re-render title clipped '+str(fname))
        qa.append(dict(figure=Path(fname).name,title_bounds_within_canvas=True))
        return old_save(fig,fname,*args,**kwargs)
    Figure.suptitle=title;Figure.savefig=save
    try:old_render(dst)
    finally:Figure.suptitle=old_title;Figure.savefig=old_save
    hashes={f.name:base.sha(f) for f in dst.glob('*.csv') if f.name!='figure_index.csv'}
    for n,h in hashes.items():
        if h!=base.sha(src/n):raise ValueError('Layout rerender changed CSV')
    base.write(dst/'render_manifest.json',dict(status='VERIFIED',render_version='phase2b_layout_v2_in_phase2c',
        source_experiment=src.name,original_renderer_sha256=base.sha(root/'training/weather_ai_phase2b/evaluation.py'),
        layout_wrapper_sha256=base.sha(Path(__file__)),csv_sha256=hashes,qa=qa,original_pngs_unchanged=True,
        visual_qa='NOT_AVAILABLE; review after download'))


METRIC_DEFINITIONS=[
    ('Brier_Score','mean((p-I(y>=q))^2)','1','lower'),('Brier_Skill_Score','1-BS_model/BS_frozen_climatology','1','higher'),
    ('ECE','sum_bin(N_bin/N)*abs(mean_p-bin_event_frequency); fixed10bins','1','lower; descriptive bin-dependent'),
    ('ROC_AUC','trapezoid TPR against FPR over every distinct probability tie group','1','higher; requires two classes'),
    ('PR_AUC_AP','sum(delta_recall*precision) over every tie group, not trapezoidal PR area','1','higher; compare to event frequency'),
    ('POD','hits/(hits+misses)','1','higher'),('Recall','POD','1','higher'),('Precision','hits/(hits+false_alarms)','1','higher'),
    ('FAR','false_alarms/(hits+false_alarms)','1','lower; inspect POD'),('CSI','hits/(hits+misses+false_alarms)','1','higher'),
    ('ETS','(hits-random)/(hits+misses+false_alarms-random); random=(hits+misses)*(hits+false_alarms)/N','1','higher'),
    ('alert_frequency','(hits+false_alarms)/N','1','descriptive'),('scenario_cost','(C_FA*false_alarms+C_miss*misses)/N','dimensionless hypothetical','lower within same scenario'),
    ('MAE','mean(abs(forecast-reference))','mm/6h','lower'),('RMSE','sqrt(mean((forecast-reference)^2))','mm/6h','lower'),
    ('Bias','mean(forecast-reference)','mm/6h','signed; positive overforecast'),('violation_rate','cross-threshold violations/N','1','lower'),
    ('sharpness','histogram count/N without reference labels','1','descriptive, not calibration')]


def reports(root,out):
    require_kaggle();root=Path(root);out=Path(out)
    csv(out/'metric_dictionary.csv',[dict(metric=m,formula=f,unit=u,direction=d,aggregation='same valid origin/lead/grid/threshold cohort',
        zero_denominator='numeric blank with NOT_AVAILABLE reason',sign='forecast-reference; paired difference=model-baseline') for m,f,u,d in METRIC_DEFINITIONS])
    limitations=[('prospective_skill','Historical test already viewed; no confirmatory prospective evaluation'),('multiple_testing','Nominal exploratory CIs, no multiplicity adjustment'),
        ('ranking_CI_scope','Origin-block AP/ROC CI only thresholds5/10 at6-24h; other ranking CIs unavailable by declared compute budget'),
        ('independent_storm_count','No event declustering; correlated cases are not independent storms or effective iid sample size'),
        ('upper_air_causal_effect','No verified upper-air ablation'),('classifier_architecture','Frozen classifier only, no architecture improvement tested'),
        ('operational_available_at','ERA5-final retrospective states; no actual real-time delivery feed'),('full_probabilistic_Phase6','Rain event calibration is not a full predictive distribution/CRPS study'),
        ('multi_seed','One fixed seed'),('visual_QA','Automated title-bounds check only; independent human PNG review after download required'),
        ('learning_curves','No new iterative tree training; preserve calibration fit diagnostics and all trials instead of fake learning curves'),
        ('validation_dependence','Calibration-method and policy validation seasons differ; full validation includes fit/selection roles')]
    csv(out/'limitations.csv',[dict(item=k,status='NOT_AVAILABLE',reason=v) for k,v in limitations])
    shutil.copy2(root/FOLDER/'PROTOCOL.md',out/'methods_report.md')
    events=pd.read_csv(out/'policy_comparison.csv');events=events[events.split.eq('test')]
    p0=events[events.model.eq('P0')][['lead_group','threshold_mm_6h','CSI','POD','FAR','alert_frequency']]
    controlled=events[events.model.eq('P1_replay')].merge(p0,on=['lead_group','threshold_mm_6h'],suffixes=('','_P0'),validate='one_to_one')
    controlled['CSI_difference']=controlled.CSI-controlled.CSI_P0
    controlled['POD_difference']=controlled.POD-controlled.POD_P0
    controlled['FAR_difference']=controlled.FAR-controlled.FAR_P0
    csv(out/'controlled_policy_answers.csv',controlled)
    csv(out/'non_improvements.csv',controlled[controlled.CSI_difference.le(0)])
    cal=pd.read_csv(out/'calibration_metrics.csv');cal=cal[cal.split.eq('test')&cal.lead_group.isin(GROUPS)&cal.model.eq('C_selected')]
    rank=pd.read_csv(out/'ranking_metrics.csv');rank=rank[rank.split.eq('test')&rank.lead_group.isin(GROUPS)&rank.threshold_mm_6h.ge(5)]
    bank=base.read(out/'models/policy_calibration_registry.json')
    text=f'''# Phase 2C — experimental results

Experiment `{EXPERIMENT}`; dataset `{DATASET}`; report date22/11/2026 Asia/Saigon.
**EXPERIMENTAL** historical exploratory test; no blind holdout or production approval.
Calibration chosen on its selection role: `{bank['selected_variant']}`. Policies selected on later
purged policy-validation origins. No classifier retraining or new global winner selected by test.

RQ1 controlled old-policy contrast has positive numerical CSI difference in
{int(controlled.CSI_difference.gt(0).sum())}/{len(controlled)} threshold×lead groups.
Inspect POD/FAR deltas, alerts and paired CIs; a false-alarm reduction alone is not an unqualified improvement.
P1 replay versus P0 isolates cumulative-max using identical frozen probabilities and original validation
optima. P1_frozen versus P0_reselected isolates that rule under the new validation segment. Selected
calibration comparisons additionally change probabilities; do not attribute all changes to cutoff.

RQ2: compare Brier/ECE/reliability/sharpness before/after. Projection enforces coherence but does not
guarantee per-threshold or finite-sample improvement. Isotonic may overfit; global fallbacks and support
are in trial_registry. Equal-score isotonic ties can alter AP; ROC/AP must be read with class frequency.
RQ3: nested OR preserves higher-threshold flags while adding lower-threshold alerts; extra false alarms
are a possible cost of coherence. P2 cost ratios are hypothetical scenarios, not expert agronomic truth.
RQ4/5: ranking_metrics, probability_distributions, missed_event_characteristics and validation_max_CSI
distinguish lack of ranking from calibration and action-threshold effects. Only validation grid maxima
are exported; do not choose a test cutoff or claim cutoff is the primary cause without these controls.
No causal upper-air or architecture conclusion is possible without the corresponding experiments.

Actual controlled differences (unit1; N counts correlated origin/lead/grid cases):
```csv
{controlled[['lead_group','threshold_mm_6h','N','events','CSI_difference','POD_difference','FAR_difference','alert_frequency']].to_csv(index=False)}```
Selected-probability Brier evidence:
```csv
{cal[['lead_group','threshold_mm_6h','N','events','Brier_Score','Brier_Skill_Score','ECE']].to_csv(index=False)}```
Rare-event ranking evidence:
```csv
{rank[['model','lead_group','threshold_mm_6h','N','events','ROC_AUC','PR_AUC_AP','AP_no_skill']].to_csv(index=False)}```
Stratified_metrics retains lead/calendar/grid support; seasonal bins DJF/MAM/JJA/SON are not a claim of
local climatic seasons. Nominal block CIs and failures/non-improvements stay visible. Reproduction and
fixtures verify implementation, not weather skill. No iterative learning curves invented.
'''
    (out/'results_report.md').write_text(text,encoding='utf-8')
    conclusion='''# Phase 2C — conclusion and gates

**EXPERIMENTAL:** answers require controlled_policy_answers, calibration_metrics, ranking_metrics,
stratified_metrics and statistical_comparison together. Read actual tables, including negative deltas;
do not equate a fixture/reproduction PASS with improved forecasting or operational reliability.
GO technical completion only after manifest, reproduction, tests and smoke PASS.
**PROPOSED — GO with conditions** for a Phase3 surface-TCN pilot after reviewing ranking/policy
evidence and locking a new protocol/cohort/budget; no claim TCN or upper-air already solves rare rain.
**NO-GO operational rainfall use**, production replacement or blanket15day skill: historical viewed
test, missing delivery verification, prospective confirmation and independent operational assessment.
Phase2C targeted event calibration does not complete Phase6 probabilistic forecasting.

'''+(root/FOLDER/'ROADMAP.md').read_text(encoding='utf-8')
    (out/'phase2c_conclusion.md').write_text(conclusion,encoding='utf-8')


def evaluate(root,out):
    require_kaggle();root=Path(root);out=Path(out)
    if not (out/'fit_complete.json').is_file():raise ValueError('Calibration/policy fit incomplete')
    base.write(out/'RUN_INCOMPLETE.json',dict(status='INCOMPLETE',stage='evaluation'))
    aggregate(root,out,out);reports(root,out);render(out)
    result=subprocess.run([sys.executable,'-m','pytest','tests/test_weather_ai_phase2c.py','-q'],cwd=root,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    (out/'sources/tests.log').write_text(result.stdout,encoding='utf-8')
    if result.returncode:raise RuntimeError('Kaggle unit tests failed')
    with tempfile.TemporaryDirectory(prefix='phase2c_reproduce_',dir=out.parent) as tmp:
        tmp=Path(tmp);shutil.copy2(out/'config.json',tmp/'config.json')
        aggregate(root,out,tmp)
        table_names=[]
        for p in tmp.glob('*.csv'):
            if base.sha(p)!=base.sha(out/p.name):raise ValueError('Metric reproduction mismatch '+p.name)
            table_names.append(p.name)
        render(tmp)
        for p in (tmp/'figures').glob('*.png'):
            if base.sha(p)!=base.sha(out/'figures'/p.name):raise ValueError('Figure reproduction mismatch '+p.name)
    rerender_phase2b(root,out)
    base.write(out/'reproduction.json',dict(status='VERIFIED',metric_tables=table_names,metric_tables_byte_identical=True,
        figures_regenerated=12,figure_bytes_identical=True,phase2b_rerender='separate layout-only version; CSVs identical, original PNGs untouched',
        classifier_retraining='NOT_AVAILABLE; not performed'))
    base.write(out/'verification.json',dict(status='VERIFIED',tests='sources/tests.log',scope='Kaggle metric/figure reproduction; automated title QA'))
    (out/'RUN_INCOMPLETE.json').unlink()


def package(root,out):
    require_kaggle();root=Path(root);out=Path(out)
    if any((out/n).exists() for n in ('RUN_INCOMPLETE.json','failed_run.json')):raise ValueError('Failed/incomplete run')
    if base.read(out/'verification.json')['status']!='VERIFIED':raise ValueError('Unverified evaluation')
    from training.weather_ai_phase2c.experiment import smoke
    base.write(out/'models/smoke_verification.json',smoke(out));base.capture_runtime_logs(out)
    for split in SPLITS:
        for n in [f'reference_{split}.npy',f'B0__{split}.npy',f'B0_daily__{split}.npy',f'B1__{split}.npy',f'B2_selected__{split}.npy',f'B1_rain_probability__{split}.npy']:
            dst=out/'frozen_baseline'/n;dst.parent.mkdir(exist_ok=True);shutil.copy2(root/P2/'predictions'/n,dst)
        for n in [f'R2__{split}.npy',f'R3_quantile__{split}.npy']:
            dst=out/'frozen_amount'/n;dst.parent.mkdir(exist_ok=True);shutil.copy2(root/P2B/'predictions'/n,dst)
    for folder in (FOLDER,Path('training/weather_ai_phase2c'),Path('kaggle/weather_ai/phase2'),Path('kaggle/weather_ai/phase2b'),Path('training/weather_ai_baseline'),Path('training/weather_ai_phase2b')):
        shutil.copytree(root/folder,out/'sources/code_snapshot'/folder,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    for n in ['pipelines/weather/era5_state_dataset.py','pipelines/weather/research_reporting.py','tests/test_weather_ai_phase2c.py','docs/weather/WEATHER_AI_RESEARCH_REPORTING.md']:
        dst=out/'sources/code_snapshot'/n;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/n,dst)
    shutil.copy2(root/REGISTRY,out/'sources/frozen_registry.json');shutil.copy2(root/'dataset_upload_manifest.json',out/'sources/input_manifest.json')
    base.write(out/'prediction_schema.json',dict(experiment_id=EXPERIMENT,dataset=DATASET,probability_shape='[origin,60,18,4]',
        decision_shape='same shape, boolean',thresholds=[.1,1,5,10],unit='probability1; target mm/6h',interval='(valid-6h,valid]',
        identity='origins_<split>.origin_hour + lead6..360h + latitude-major grid6x3 + threshold; valid=origin+lead',
        available_at=None,source='immutable ERA5-final references and Phase2B frozen raw classifier probabilities'))
    base.write(out/'completion.json',dict(status='PHASE2C_COMPLETED',at=base.stamp(),operational_release='NOT_AVAILABLE'))
    lock=base.read(out/'protocol_lock.json')
    base.write(out/'experiment_manifest.json',dict(status='PHASE2C_COMPLETED',experiment_id=EXPERIMENT,dataset=DATASET,
        frozen_registry_sha256=base.sha(root/REGISTRY),code_sha256=lock['code_sha256'],files=base.files(out,exclude=('experiment_manifest.json',)),
        scope='historical exploratory rainfall calibration/policy research; no promotion'))
    from weather_ai.phase2c.pipeline import validate_result
    validate_result(out,root)


def preparation_report(root,out):
    root=Path(root);out=Path(out)
    if out.exists():raise FileExistsError('New preparation report required')
    upload=root/'.runtime/weather_ai_kaggle/phase2c_upload_v2_20261122';info=base.read(upload/'zip_checksum.json');verified=base.read(upload/'verification.json')
    if base.sha(info['path'])!=info['sha256']:raise ValueError('Upload ZIP changed')
    sealed=base.read(upload/'postseal_verification.json')
    if sealed['status']!='VERIFIED' or sealed['zip']['sha256']!=info['sha256']:raise ValueError('Run verify-archive first')
    out.mkdir(parents=True);(out/'sources').mkdir();(out/'figures').mkdir()
    for n in ('config.json','PROTOCOL.md','ROADMAP.md'):shutil.copy2(root/FOLDER/n,out/('methods_report.md' if n=='PROTOCOL.md' else n))
    shutil.copy2(root/'.runtime/weather_ai_kaggle/phase2c_local_tests.log',out/'sources/local_tests.log')
    shutil.copy2(root/REGISTRY,out/'sources/baseline_registry.json')
    shutil.copy2(upload/'payload/dataset_upload_manifest.json',out/'sources/input_manifest.json')
    shutil.copy2(upload/'postseal_verification.json',out/'sources/postseal_verification.json')
    prior=root/'.runtime/weather_ai_kaggle/phase2c_upload_v1_20261122/zip_checksum.json'
    if prior.is_file():
        old=base.read(prior)
        csv(out/'prior_preparations.csv',[dict(version='upload_v1',sha256=old['sha256'],status='SUPERSEDED_PREPARATION_NOT_RUN',
            reason='Added direct frozen weights/calibrators/rule/fixture anchoring and reproducible postseal ZIP verification before Kaggle; old ZIP preserved')])
    for n in ('tests/test_weather_ai_phase2c.py','README.md'):
        dst=out/'sources/code_snapshot'/n;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/n,dst)
    for folder in (FOLDER,Path('training/weather_ai_phase2c')):shutil.copytree(root/folder,out/'sources/code_snapshot'/folder,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    csv(out/'processing_metrics.csv',[dict(metric='prepared_files',value=verified['files'],unit='file',status='VERIFIED'),dict(metric='zip_bytes',value=info['bytes'],unit='byte',status='VERIFIED'),
        dict(metric='phase2c_forecast_metrics',value=None,unit='NOT_AVAILABLE',status='NOT_AVAILABLE; Kaggle not run')])
    csv(out/'model_comparison.csv',[dict(model='Phase2C calibration/policies',value=None,metric='forecast skill',status='NOT_AVAILABLE',reason='local preparation only')])
    csv(out/'configuration_comparison.csv',[dict(configuration=k,origins=v['origins'],split=k,status='VERIFIED',
        cohort_sha256=v['sha256'],note='frozen diagnostic cohorts, not new Phase2C forecasting results')
        for k,v in base.read(root/REGISTRY)['cohorts'].items()])
    csv(out/'metric_dictionary.csv',[dict(metric='prepared_files',formula='count unique manifest entries',unit='file'),dict(metric='zip_bytes',formula='actual ZIP file size',unit='byte')])
    csv(out/'limitations.csv',[dict(item='Kaggle_execution',status='NOT_AVAILABLE',reason='No local fit/evaluation/bootstrap/render; runtime numerical integration not executed yet'),
        dict(item='prospective',status='NOT_AVAILABLE',reason='Historical test viewed'),dict(item='figures',status='NOT_AVAILABLE',reason='New Phase2C and corrected Phase2B rendering execute on Kaggle only')])
    csv(out/'figure_index.csv',pd.DataFrame(columns=['figure','caption','source_csv','dpi','status']))
    (out/'figures/README.md').write_text('NOT_AVAILABLE until Kaggle execution; no synthetic scientific plots.\n',encoding='utf-8')
    base.write(out/'environment.json',dict(at=base.stamp(),python=sys.version,executable=sys.executable,platform=platform.platform(),command=sys.argv,
        packages=dict(sorted((d.metadata['Name'],d.version) for d in importlib.metadata.distributions() if d.metadata['Name'])),seed=None,
        seed_reason='deterministic preparation; no scientific fitting/resampling',candidate_seed=20261122))
    result=f'''# Phase 2C preparation results

**VERIFIED:** Phase2/2B artifacts pinned by new registry, input{verified['files']} files,
ZIP{info['bytes']} bytes, SHA256 `{info['sha256']}`. Local lightweight test log archived.
**PREPARED_FOR_KAGGLE / PROPOSED:** calibration, controlled P0–P3 policies and P4 diagnostics,
clustered CIs,12 new figure families and separate Phase2B layout-v2 renderer implemented.
**NOT_AVAILABLE:** numerical improvement, new candidate calibration/policy parameters, Kaggle runtime
validation, full rendering and prospective skill. No classifier/calibrator training or full evaluation
on local weather data. No fabricated learning curves, predictions or figures.
**GO** Kaggle execution after input/tests PASS; **NO-GO** claiming Phase2C completed or promoting production.

'''+(root/FOLDER/'ROADMAP.md').read_text(encoding='utf-8')
    (out/'results_report.md').write_text(result,encoding='utf-8');(out/'phase2c_conclusion.md').write_text(result,encoding='utf-8')
    base.write(out/'experiment_manifest.json',dict(status='PREPARED_FOR_KAGGLE',experiment_id=EXPERIMENT,at=base.stamp(),
        archive=info,frozen_registry_sha256=base.sha(root/REGISTRY),files=base.files(out),
        numerical_results='NOT_AVAILABLE',new_local_training=False,new_local_full_evaluation=False))
    base.check_files(out,base.read(out/'experiment_manifest.json')['files'],'experiment_manifest.json')
    return dict(status='PREPARED_FOR_KAGGLE',report=str(out),archive=info)
