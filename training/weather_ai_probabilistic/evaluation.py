"""Proper rainfall scoring, calendar-block uncertainty and Kaggle-only figures."""
from __future__ import annotations
from contextlib import ExitStack
from pathlib import Path
import json
import numpy as np
import pandas as pd
from scipy.special import expit
from scipy.optimize import minimize
from training.weather_ai_probabilistic import experiment as e


def binary_scores(p,y):
    p=np.asarray(p,float).ravel();y=np.asarray(y,bool).ravel();n=len(y);pos=int(y.sum());neg=n-pos
    if not n or not np.isfinite(p).all() or np.any((p<0)|(p>1)): raise ValueError('Probability cohort invalid')
    order=np.argsort(-p,kind='stable');s=p[order];yy=y[order].astype(np.int64)
    ends=np.r_[np.flatnonzero(np.diff(s)!=0),n-1];tp=np.cumsum(yy)[ends];fp=ends+1-tp
    recall=tp/pos if pos else np.full(len(tp),np.nan)
    ap=float(np.sum(np.diff(np.r_[0.,recall])*tp/(ends+1))) if pos else None
    # Tie-group trapezoids give pairwise ROC AUC, not trapezoidal PR-AUC.
    auc=float(np.sum(np.diff(np.r_[0.,fp/neg])*(np.r_[0.,recall][:-1]+recall)/2)) if pos and neg else None
    bins=np.minimum((p*10).astype(int),9);rel=[];ece=0.
    for b in range(10):
        mask=bins==b;count=int(mask.sum());mp=float(p[mask].mean()) if count else None;obs=float(y[mask].mean()) if count else None
        if count: ece+=count/n*abs(mp-obs)
        rel.append(dict(bin=b,lower=b/10,upper=(b+1)/10,N=count,mean_probability=mp,event_frequency=obs,sharpness=count/n,status='EXPERIMENTAL' if count else 'NOT_AVAILABLE',reason=None if count else 'empty_bin'))
    return dict(N=n,positives=pos,negatives=neg,Brier=float(np.mean((p-y)**2)),ROC_AUC=auc,AP=ap,ECE=ece),rel


def diagnostic_logistic(p,y):
    """Outer-only diagnostic, never used to transform forecasts."""
    p=np.asarray(p,float).ravel();y=np.asarray(y,float).ravel()
    if len(np.unique(y))<2 or len(np.unique(p))<2: return dict(intercept=None,slope=None,reason='single_class_or_constant_probability')
    # Detect complete separation before fitting a diagnostic.
    if p[y==1].min()>=p[y==0].max() or p[y==1].max()<=p[y==0].min(): return dict(intercept=None,slope=None,reason='complete_or_quasi_separation')
    z=np.log(np.clip(p,1e-7,1-1e-7)/np.clip(1-p,1e-7,1-1e-7))
    def f(ab):
        t=ab[0]+ab[1]*z;r=expit(t)-y
        return np.mean(np.logaddexp(0,t)-y*t),np.array([r.mean(),np.mean(r*z)])
    fit=minimize(f,[0.,1.],jac=True,method='BFGS',options={'gtol':1e-6})
    if not fit.success or not np.isfinite(fit.x).all(): return dict(intercept=None,slope=None,reason='diagnostic_nonconvergence')
    return dict(intercept=float(fit.x[0]),slope=float(fit.x[1]),reason=None)


def continuous(p,y):
    error=np.asarray(p,float)-np.asarray(y,float)
    return dict(N=int(error.size),MAE=float(np.abs(error).mean()),RMSE=float(np.sqrt(np.mean(error**2))),Bias=float(error.mean()))


def quantile_scores(q,y):
    q=np.asarray(q,float);y=np.asarray(y,float);a=np.array([.1,.5,.9]);diff=y[...,None]-q
    return dict(N=int(y.size),pinball=np.mean((a-(diff<0))*diff,axis=tuple(range(y.ndim))).tolist(),
                strict_coverage=np.mean(y[...,None]<q,axis=tuple(range(y.ndim))).tolist(),
                weak_coverage=np.mean(y[...,None]<=q,axis=tuple(range(y.ndim))).tolist(),
                interval_coverage=float(np.mean((y>=q[...,0])&(y<=q[...,2]))),width=float(np.mean(q[...,2]-q[...,0])),
                crossing_cases=int(np.any(np.diff(q,axis=-1)<0,axis=-1).sum()),negative_values=int((q<0).sum()))


def strata(hours):
    t=pd.to_datetime(hours,unit='h',utc=True);n=len(hours)
    result=[('lead_group',g,np.ones(n,bool),slice(lo,hi),slice(None)) for g,(lo,hi) in e.GROUPS.items()]
    result += [('lead',str(k*6),np.ones(n,bool),slice(k-1,k),slice(None)) for k in range(1,61)]
    for value in np.unique(t.strftime('%Y-%m')): result.append(('origin_month',value,t.strftime('%Y-%m')==value,slice(None),slice(None)))
    seasons=np.array(['DJF' if m in [12,1,2] else 'MAM' if m<6 else 'JJA' if m<9 else 'SON' for m in t.month])
    for s in ['DJF','MAM','JJA','SON']:
        if np.any(seasons==s): result.append(('calendar_season',s,seasons==s,slice(None),slice(None)))
    result += [('grid',str(g),np.ones(n,bool),slice(None),slice(g,g+1)) for g in range(18)]
    return result


def streams(stack,folder,lock):
    load=lambda n:stack.enter_context(e.mapped(folder/(n+'.npy')))
    raw=load('raw');p0=load('P0_probability');pi=load('selected_pi')[...,0]
    four={m:load('four_'+m) for m in e.METHODS};cal={m:load('cal_'+m) for m in ['platt','isotonic']}
    probability={'P0':p0[...,1:],'P2_selected':four[lock['threshold_method']], 'P2_joint_diagnostic':load('selected_joint_diagnostic')[...,1:],
                 'P2_raw':raw[...,1:5],'P2_platt':cal['platt'][...,1:],'P2_isotonic':cal['isotonic'][...,1:],
                 **{'P2_'+m+'_PAVA4':four[m] for m in e.METHODS},'P5_ZIE':e.zie(pi,raw[...,5],thresholds=[.1,1,5,10])}
    amounts={name:load(name) for name in ['P3_mean','P0_amount','B2_OOF','TCN_mean','DailyPersistence']}
    amounts={k:(v[...,0] if v.ndim==4 else v) for k,v in amounts.items()}
    quantiles={'P4_raw':raw[...,6:9],'P4_adjusted':load('quantiles_adjusted'),'P0':load('P0_quantiles'),'P5_ZIE':e.zie(pi,raw[...,5],alpha=[.1,.5,.9])}
    return raw,p0,pi,probability,amounts,quantiles


def metrics(root,out,cfg,destination=None):
    e.require_kaggle(root)
    out=Path(out);dest=Path(destination) if destination else out/'metrics';dest.mkdir(parents=True,exist_ok=True)
    tables={n:[] for n in ['probability','reliability','amount','intensity','quantiles','distribution','policies','calibration_diagnostics','physical','cohorts','missing_metrics','tail_diagnostics','positive_occurrence']}
    for fold in cfg['outer_years']:
        e.deadline();folder=out/f'predictions/{fold}/outer_evaluation';lock=e.read(out/f'locks/{fold}/calibration.json');policy=e.read(out/f'locks/{fold}/policy.json')
        with ExitStack() as stack:
            y=stack.enter_context(e.mapped(folder/'reference.npy'));h=stack.enter_context(e.mapped(folder/'origin_hour.npy'))
            raw,p0,pi,prob,amount,q=streams(stack,folder,lock)
            crps5=e.zie(pi,raw[...,5],y=y);crps0=stack.enter_context(e.mapped(folder/'P0_CRPS.npy'))[...,0]
            tables['cohorts'].append(dict(fold=fold,role='outer_evaluation',origins=len(h),origin_sha256=e.identity(h),reference_sha256=e.sha(folder/'reference.npy'),N=y.size,grid=18,leads=60,unit='mm/6h',status='VERIFIED',exposure='Retrospective; not a new blind test'))
            flags=dict(fold=fold,raw5_crossings=int(np.any(np.diff(raw[...,:5],axis=-1)>0,axis=-1).sum()),selected_joint_crossings=int(np.any(np.diff(stack.enter_context(e.mapped(folder/'selected_joint_diagnostic.npy')),axis=-1)>0,axis=-1).sum()),selected_separate_pi_below_first_threshold=int((pi<prob['P2_selected'][...,0]).sum()),raw_quantile_crossings=int(np.any(np.diff(raw[...,6:9],axis=-1)<0,axis=-1).sum()),raw_quantile_negative=int((raw[...,6:9]<0).sum()),zero_reference=int((y==0).sum()),trace_reference=int(((y>0)&(y<.1)).sum()))
            for method in ['platt','isotonic']:
                bank=stack.enter_context(e.mapped(folder/('cal_'+method+'.npy')))
                flags[method+'_unprojected5_crossings']=int(np.any(np.diff(bank,axis=-1)>0,axis=-1).sum())
            for method in e.METHODS:flags[method+'_PAVA4_crossings']=int(np.any(np.diff(prob['P2_'+method+'_PAVA4'],axis=-1)>0,axis=-1).sum())
            tables['physical'].append(flags)
            sr,rr=binary_scores(pi,y>0);tables['positive_occurrence'].append(dict(fold=fold,model='P3_pi',event='Y>0',**sr))
            for dim,cell,om,lead,grid in strata(h):
                yy=y[om,lead,grid];common=dict(fold=fold,role='outer_evaluation',target='tp',dimension=dim,cell=cell,status='EXPERIMENTAL',dataset=cfg['dataset'],model_version=out.name,target_unit='mm/6h')
                for model,p in prob.items():
                    pp=p[om,lead,grid]
                    for i,key in enumerate(e.EVENTS[1:]):
                        label=e.event(yy,key);scores,rel=binary_scores(pp[...,i],label)
                        base=float(np.mean((p0[om,lead,grid,i+1].astype(np.float64)-label)**2));scores['Brier_skill']=1-scores['Brier']/base if base else None;scores['P0_Brier']=base
                        tables['probability'].append(dict(**common,model=model,event=key,probability_unit='1',**scores))
                        if dim=='lead_group':
                            tables['reliability'] += [dict(**common,model=model,event=key,**{k:v for k,v in r.items() if k!='status'},bin_status=r['status']) for r in rel]
                            if model in ['P2_selected','P0','P5_ZIE']: tables['calibration_diagnostics'].append(dict(**common,model=model,event=key,**diagnostic_logistic(pp[...,i],label)))
                for model,p in amount.items():
                    pp=p[om,lead,grid];tables['amount'].append(dict(**common,model=model,**continuous(pp,yy)))
                    if dim=='lead_group':
                        for lo,hi in [(0,.1),(.1,1),(1,5),(5,10),(10,np.inf)]:
                            mask=(yy>=lo)&(yy<hi);count=int(mask.sum())
                            score=continuous(pp[mask],yy[mask]) if count else dict(N=0,MAE=None,RMSE=None,Bias=None)
                            tables['intensity'].append(dict(**common,model=model,lower=lo,upper=hi if np.isfinite(hi) else None,**score))
                for model,p in q.items():
                    score=quantile_scores(p[om,lead,grid],yy)
                    for i,alpha in enumerate([.1,.5,.9]):
                        tables['quantiles'].append(dict(**common,model=model,alpha=alpha,N=score['N'],pinball=score['pinball'][i],strict_coverage=score['strict_coverage'][i],weak_coverage=score['weak_coverage'][i],interval_coverage=score['interval_coverage'],interval_width=score['width'],crossing_cases=score['crossing_cases'],negative_values=score['negative_values']))
                for model,p in [('P5_ZIE',crps5),('P0_empirical',crps0)]: tables['distribution'].append(dict(**common,model=model,N=yy.size,CRPS=float(p[om,lead,grid].mean())))
                # Policies apply to probabilities and point amounts on the same cases.
                primary=prob['P2_selected'][om,lead,grid]
                decision_arms={'fixed_0.5':e.decisions(primary,[.5]*4),'selected_independent':e.decisions(primary,policy['cutoffs']),
                               'selected_nested_OR':e.decisions(primary,policy['cutoffs'],True),'always_alert':np.ones(primary.shape,bool),'never_alert':np.zeros(primary.shape,bool)}
                decision_arms.update({name:np.stack([p[om,lead,grid]>=t for t in [.1,1,5,10]],axis=-1) for name,p in amount.items()})
                decision_arms.update({'cost_'+str(r):e.decisions(primary,policy['cost_cutoffs'][str(r)]) for r in cfg['policy_cost_ratios']})
                for model,dd in decision_arms.items():
                    for i,key in enumerate(e.EVENTS[1:]):
                        ct=e.contingency(dd[...,i],e.event(yy,key));scores=e.event_scores(ct)
                        row=dict(**common,model=model,event=key,N=int(ct.sum()),hits=int(ct[0]),misses=int(ct[1]),false_alarms=int(ct[2]),correct_negatives=int(ct[3]),**scores)
                        for ratio in cfg['policy_cost_ratios']: row['cost_L_over_C_'+str(ratio)]=float(((ct[0]+ct[2])/ratio+ct[1])/ct.sum())
                        tables['policies'].append(row)
            for group,(lo,hi) in e.GROUPS.items():
                yy=y[:,lo:hi];pp=pi[:,lo:hi];mu=raw[:,lo:hi,:,5]
                tables['tail_diagnostics'].append(dict(fold=fold,lead_group=group,N=int(yy.size),reference_zero_fraction=float((yy==0).mean()),predicted_zero_mass=float((1-pp).mean()),reference_trace_fraction=float(((yy>0)&(yy<.1)).mean()),predicted_trace_mass=float((pp*(-np.expm1(-.1/mu))).mean()),reference_max=float(yy.max()),mu_max=float(mu.max()),interpretation='Descriptive tail/zero-atom adequacy; no assumed exponential success'))
    for name,rows in tables.items():
        if name!='missing_metrics':
            for i,row in enumerate(rows):
                for k,v in row.items():
                    if v is None and k not in ['reason','upper']:
                        tables['missing_metrics'].append(dict(table=name,row=i,metric=k,fold=row.get('fold'),model=row.get('model'),N=row.get('N'),positives=row.get('positives'),negatives=row.get('negatives'),hits=row.get('hits'),false_alarms=row.get('false_alarms'),misses=row.get('misses'),status='NOT_AVAILABLE',reason=row.get('reason') or 'Undefined denominator, absent class or empty intensity bin; inspect counts'))
        e.csv(dest/(name+'.csv'),rows)
    # Compatible same-cohort skill and every non-improvement, not a new winner.
    effects=[]
    for table,metric,baseline in [('probability','Brier','P0'),('amount','MAE','P0_amount'),('distribution','CRPS','P0_empirical')]:
        df=pd.DataFrame(tables[table]);keys=['fold','dimension','cell']+(['event'] if table=='probability' else [])
        base=df[df.model==baseline][keys+[metric]].rename(columns={metric:'baseline_loss'})
        joined=df.merge(base,on=keys,validate='many_to_one')
        for r in joined.to_dict('records'):
            effects.append(dict(table=table,metric=metric,baseline=baseline,model=r['model'],fold=r['fold'],dimension=r['dimension'],cell=r['cell'],event=r.get('event'),loss=r[metric],baseline_loss=r['baseline_loss'],difference=r[metric]-r['baseline_loss'],skill=1-r[metric]/r['baseline_loss'] if r['baseline_loss'] else None,improved=r[metric]<r['baseline_loss'],N=r['N'],status='EXPERIMENTAL'))
    e.csv(dest/'comparisons.csv',effects)


def calendar_blocks(hours,days,reps,random_seed):
    h=np.asarray(hours,dtype=np.int64);e.identity(h);lo=int(h[0]//24);length=int(h[-1]//24-lo+1)
    if length<2*days: raise ValueError('Insufficient calendar extent')
    starts=np.random.default_rng(random_seed).integers(0,length-days+1,size=(reps,int(np.ceil(length/days))),dtype=np.int32)
    # Truncate the final block to length, rather than overweighting extra sampled days.
    sizes=np.minimum(days,length-np.arange(starts.shape[1])*days).astype(np.int32)
    return starts,sizes,lo,length


def bootstrap_difference(hours,per_origin,days,starts,sizes,lo,length):
    stats=np.asarray(per_origin,float)
    if stats.shape!=(len(hours),3) or not np.isfinite(stats).all(): raise ValueError('Expected origin N/loss_model_sum/loss_baseline_sum')
    daily=np.zeros((length,3));np.add.at(daily,np.asarray(hours)//24-lo,stats)
    cum=np.vstack([np.zeros((1,3)),daily.cumsum(axis=0)])
    sums=(cum[starts+sizes]-cum[starts]).sum(axis=1)
    return np.divide(sums[:,1]-sums[:,2],sums[:,0],out=np.full(len(starts),np.nan),where=sums[:,0]>0)


def bootstrap(root,out,cfg):
    e.require_kaggle(root);out=Path(out);dest=out/'bootstrap';dest.mkdir(exist_ok=True);rows=[]
    for fold in cfg['outer_years']:
        folder=out/f'predictions/{fold}/outer_evaluation';lock=e.read(out/f'locks/{fold}/calibration.json')
        with ExitStack() as stack:
            y=stack.enter_context(e.mapped(folder/'reference.npy'));h=stack.enter_context(e.mapped(folder/'origin_hour.npy'))
            p=stack.enter_context(e.mapped(folder/('four_'+lock['threshold_method']+'.npy')));p0=stack.enter_context(e.mapped(folder/'P0_probability.npy'))
            raw=stack.enter_context(e.mapped(folder/'raw.npy'));pi=stack.enter_context(e.mapped(folder/'selected_pi.npy'))[...,0];c0=stack.enter_context(e.mapped(folder/'P0_CRPS.npy'))[...,0]
            for group,(lo,hi) in e.GROUPS.items():
                yy=y[:,lo:hi]
                pairs=[('Brier',key,(p[:,lo:hi,...,i].astype(np.float64)-e.event(yy,key))**2,(p0[:,lo:hi,...,i+1].astype(np.float64)-e.event(yy,key))**2) for i,key in enumerate(e.EVENTS[1:])]
                pairs.append(('CRPS','full_CDF',e.zie(pi[:,lo:hi],raw[:,lo:hi,:,5],y=yy),c0[:,lo:hi]))
                for metric,key,a,b in pairs:
                    origin=np.c_[np.full(len(h),a.shape[1]*a.shape[2]),a.sum(axis=(1,2)),b.sum(axis=(1,2))]
                    for days in [30,60]:
                        e.deadline();name=f'{fold}_{group}_{metric}_{key}_{days}';path=dest/(name+'.npz')
                        ss=e.seed(cfg,fold,group,metric,key,days,'paired_calendar')
                        if path.exists():
                            with np.load(path,allow_pickle=False) as z: reps=z['replicates'];starts=z['starts'];sizes=z['sizes']
                        else:
                            starts,sizes,first,length=calendar_blocks(h,days,2000,ss);reps=bootstrap_difference(h,origin,days,starts,sizes,first,length)
                            temporary=path.with_suffix('.partial')
                            with temporary.open('wb') as stream:np.savez_compressed(stream,origin_hour=np.asarray(h),origin_sufficient_sums=origin,starts=starts,sizes=sizes,replicates=reps,first_day=first,calendar_length=length,seed=ss)
                            temporary.replace(path)
                        good=reps[np.isfinite(reps)];ci=np.quantile(good,[.025,.975]) if len(good) else [None,None]
                        rows.append(dict(fold=fold,lead_group=group,metric=metric,event=key,model='P2_selected' if metric=='Brier' else 'P5_ZIE',baseline='P0',block_days=days,replicates=2000,defined=len(good),undefined=2000-len(good),point_difference=float((origin[:,1].sum()-origin[:,2].sum())/origin[:,0].sum()),CI_low=ci[0],CI_high=ci[1],N=int(origin[:,0].sum()),seed=ss,artifact=path.relative_to(out).as_posix(),status='EXPERIMENTAL',multiplicity='Nominal/unadjusted; not confirmatory; cross-fold dependent'))
    e.csv(out/'metrics/bootstrap_summary.csv',rows)


def learning_curves(out):
    """Collect saved trial logs; never manufacture curves for fallback trials."""
    out=Path(out);curves=[]
    for path in sorted((out/'models').glob('*/*/L*/learning_curve.csv')):
        f=pd.read_csv(path)
        if len(f):f['trial']=path.parent.relative_to(out).as_posix();f['head']=path.parent.parent.name;curves.append(f)
    e.csv(out/'metrics/learning_curves.csv',pd.concat(curves,ignore_index=True) if curves else [],columns=None if curves else ['iteration','role','loss_name','value','trial','head'])


def render(root,out,destination=None,table_source=None):
    e.require_kaggle(root)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    out=Path(out);dest=Path(destination) if destination else out/'figures';dest.mkdir(parents=True,exist_ok=True)
    source=Path(table_source) if table_source else out/'metrics';index=[]
    def finish(fig,name,table,caption,xlabel,ylabel):
        for ax in fig.axes:
            ax.set_xlabel(xlabel);ax.set_ylabel(ylabel)
        fig.suptitle('Phase6B '+out.name+' | retrospective outer2020-23 | ERA5 surface6h v1',fontsize=9)
        fig.tight_layout(rect=(0,0,1,.94));fig.savefig(dest/name,dpi=300);plt.close(fig)
        index.append(dict(file=name,source='metrics/'+table,source_sha256=e.sha(source/table),caption=caption,split='outer_evaluation; retrospective',model_version=out.name,unit=ylabel,dpi=300,status='EXPERIMENTAL'))
    prob=pd.read_csv(source/'probability.csv');lead=prob[(prob.dimension=='lead')&prob.model.isin(['P0','P2_selected','P5_ZIE'])]
    fig,axes=plt.subplots(2,2,figsize=(11,8))
    for ax,key in zip(axes.ravel(),e.EVENTS[1:]):
        for model,f in lead[lead.event==key].groupby('model'):
            g=f.groupby('cell',sort=False).apply(lambda d:np.average(d.Brier,weights=d.N));g.index=g.index.astype(int);g=g.sort_index();ax.plot(g.index,g.values,label=model)
        ax.set_title(key+' mm/6h');ax.legend(fontsize=7)
    finish(fig,'01_brier.png','probability.csv','N-weighted descriptive fold aggregation; folds not independent; no new blind test.','Lead (h)','Brier score (1)')
    rel=pd.read_csv(source/'reliability.csv');fig,axes=plt.subplots(2,2,figsize=(11,8))
    for ax,key in zip(axes.ravel(),e.EVENTS[1:]):
        ax.plot([0,1],[0,1],':',color='gray')
        for model,f in rel[(rel.event==key)&(rel.cell=='6_24h')&rel.model.isin(['P0','P2_selected','P5_ZIE'])].groupby('model'):
            pts=[]
            for _,g in f.groupby('bin'):
                g=g[g.N>0]
                if len(g):pts.append([np.average(g.mean_probability,weights=g.N),np.average(g.event_frequency,weights=g.N)])
            if pts: ax.plot(np.array(pts)[:,0],np.array(pts)[:,1],marker='o',label=model)
        ax.set_title(key+' mm/6h, leads6-24h');ax.legend(fontsize=7)
    finish(fig,'02_reliability.png','reliability.csv','Fixed10 bins; empty bins omitted, not filled with zero; fold counts pooled descriptively.','Mean forecast probability (1)','Observed frequency (1)')
    amount=pd.read_csv(source/'amount.csv');short=amount[(amount.dimension=='lead_group')&(amount.cell=='6_24h')]
    fig,axes=plt.subplots(1,3,figsize=(13,5))
    for ax,metric in zip(axes,['MAE','RMSE','Bias']):
        for model,g in short.groupby('model'): ax.plot(g.fold,g[metric],marker='o',label=model)
        ax.set_title(metric);ax.legend(fontsize=6)
    finish(fig,'03_amount.png','amount.csv','Short lead point amounts: MAE/RMSE/Bias tradeoffs; lower MAE does not prove extreme detection.','Outer year','Error (mm/6h)')
    qu=pd.read_csv(source/'quantiles.csv');qu=qu[(qu.dimension=='lead_group')&(qu.cell=='6_24h')]
    fig,ax=plt.subplots(figsize=(10,5))
    for model,g in qu.groupby('model'):
        h=g.groupby('alpha').mean(numeric_only=True);ax.plot(h.index,h.weak_coverage,label=model+' weak');ax.plot(h.index,h.strict_coverage,linestyle=':',label=model+' strict')
    ax.plot([.1,.9],[.1,.9],'--',color='gray');ax.legend(fontsize=7);ax.set_title('Quantile coverage with a zero atom, leads6-24h')
    finish(fig,'04_quantiles.png','quantiles.csv','Strict/weak coverage brackets are distinct with atoms; finite quantiles do not identify a full CDF.','Nominal alpha (1)','Empirical coverage (1)')
    dist=pd.read_csv(source/'distribution.csv');dist=dist[dist.dimension=='lead'];fig,ax=plt.subplots(figsize=(10,5))
    for model,g in dist.groupby('model'):
        z=g.groupby('cell').apply(lambda d:np.average(d.CRPS,weights=d.N));z.index=z.index.astype(int);z=z.sort_index();ax.plot(z.index,z,label=model)
    ax.legend();ax.set_title('Full-CDF proper score: empirical P0 vs zero-inflated exponential')
    finish(fig,'05_crps.png','distribution.csv','Complete prefix empirical CDF and analytic ZIE only; exponential tail adequacy remains empirical.','Lead (h)','CRPS (mm/6h)')
    ci=pd.read_csv(source/'bootstrap_summary.csv');fig,axes=plt.subplots(2,4,figsize=(17,11))
    for ax,(metric,fold) in zip(axes.ravel(),[(m,f) for m in ['Brier','CRPS'] for f in [2020,2021,2022,2023]]):
        f=ci[(ci.metric==metric)&(ci.fold==fold)&(ci.block_days==60)].reset_index(drop=True);ax.axvline(0,color='gray')
        for i,r in f.iterrows():ax.plot([r.CI_low,r.CI_high],[i,i],color='#497d9c');ax.plot(r.point_difference,i,'.',color='#a84237')
        ax.set_title(f'{metric} ({"1" if metric=="Brier" else "mm/6h"}), outer{fold},60-day blocks');ax.set_yticks(range(len(f)),[str(r.lead_group)+' '+str(r.event) for r in f.itertuples()],fontsize=6)
    finish(fig,'06_uncertainty.png','bootstrap_summary.csv','Every primary cell shown; nominal95% intervals/unadjusted, no significance stars; exact identities in CSV.','Model minus P0 loss','Comparison cell index')
    policy=pd.read_csv(source/'policies.csv');f=policy[(policy.dimension=='lead_group')&(policy.cell=='6_24h')&(policy.event=='ge10')];fig,axes=plt.subplots(1,3,figsize=(13,5))
    for ax,metric in zip(axes,['POD','FAR','CSI']):
        for model,g in f[f.model.isin(['fixed_0.5','selected_independent','selected_nested_OR','B2_OOF','TCN_mean'])].groupby('model'): ax.plot(g.fold,g[metric],marker='o',label=model)
        ax.set_title(metric+' at10mm/6h, short lead');ax.legend(fontsize=6)
    finish(fig,'07_policy.png','policies.csv','NA FAR remains gaps; decisions selected only on policy_selection; correlated cases are not storms.','Outer year','Event score (1)')
    frame=pd.read_csv(source/'learning_curves.csv')
    fig,axes=plt.subplots(3,3,figsize=(13,10))
    if len(frame):
        for ax,head in zip(axes.ravel(),e.HEADS):
            for (_,role),g in frame[frame['head']==head].groupby(['trial','role']):ax.plot(g.iteration,g.value,alpha=.4,color='#416a90' if role=='train' else '#b86e40')
            ax.plot([],[],color='#416a90',label='train');ax.plot([],[],color='#b86e40',label='base tune');ax.legend(fontsize=6);ax.set_title(head)
    finish(fig,'08_learning_curves.png','learning_curves.csv','Separate head panels: binary logloss and positive exponential NLL dimensionless under1mm reference scale; quantile pinball in mm/6h. Do not compare heights across tasks. Fallbacks have no fabricated curve.','Boosting iteration','Head selection loss (see caption for units)')
    e.csv(dest.parent/'figure_index.csv',index)


def reproduce(root,out,cfg):
    """Kaggle-only same-runtime metric/PNG replay. Bootstrap is retained, not resampled."""
    e.require_kaggle(root)
    import shutil
    out=Path(out);work=out/'sources/reproduction_work'
    if work.exists():
        if not work.resolve().is_relative_to(out.resolve()):raise ValueError('Unsafe reproduction cleanup')
        shutil.rmtree(work)
    work.mkdir(parents=True)
    metrics(root,out,cfg,destination=work/'metrics')
    for name in ['bootstrap_summary.csv','learning_curves.csv']:shutil.copyfile(out/'metrics'/name,work/'metrics'/name)
    render(root,out,destination=work/'figures',table_source=work/'metrics')
    checks=[]
    for folder in ['metrics','figures']:
        for path in sorted((work/folder).glob('*')):
            if path.is_file():checks.append(dict(file=f'{folder}/{path.name}',sha256=e.sha(path),original_sha256=e.sha(out/folder/path.name),equal=e.sha(path)==e.sha(out/folder/path.name),mode='locked_source_copy' if path.name in ['bootstrap_summary.csv','learning_curves.csv'] else 'recomputed_from_saved_predictions' if folder=='metrics' else 'rerendered_from_locked_CSV'))
    checks.append(dict(file='figure_index.csv',sha256=e.sha(work/'figure_index.csv'),original_sha256=e.sha(out/'figure_index.csv'),equal=e.sha(work/'figure_index.csv')==e.sha(out/'figure_index.csv'),mode='regenerated_index'))
    e.csv(out/'reproduction_checks.csv',checks)
    e.write(out/'reproduction.json',dict(status='PASS' if all(r['equal'] for r in checks) else 'FAIL',checks=len(checks),scope='Same runtime full metric/PNG replay from saved predictions. No retraining, independent replication or bootstrap resampling; bootstrap blocks/replicates retained separately.'))
    if not all(r['equal'] for r in checks):raise ValueError('Metric/figure reproduction differs; retain work and failure')
    shutil.rmtree(work)


def reports(root,out,cfg):
    e.require_kaggle(root);out=Path(out)
    import shutil
    shutil.copyfile(Path(root)/'inputs/readiness/metric_dictionary.csv',out/'metric_dictionary.csv')
    df=pd.read_csv(out/'metrics/comparisons.csv');f=df[(df.model.isin(['P2_selected','P5_ZIE','P3_mean']))&(df.dimension=='lead_group')]
    e.csv(out/'non_improvements.csv',f[~f.improved].to_dict('records'))
    (out/'methods_report.md').write_text((Path(root)/'inputs/readiness/probabilistic_protocol.md').read_text(encoding='utf-8')+'\n\nExecution-specific contract: see sources/execution_contract.md, config.json, candidate receipts and locks.\n',encoding='utf-8')
    lines=['# Phase6B experimental results','', '**EXPERIMENTAL** retrospective2020-2023, final ERA5; not a blind or operational test. No winner is reselected using outer errors.','']
    for (table,model),g in f.groupby(['table','model']): lines.append(f'- {table}/{model}: lower native loss than its registered P0 in {int(g.improved.sum())}/{len(g)} fold/group/event cells; cells are correlated, not independent trials.')
    amount=pd.read_csv(out/'metrics/amount.csv');short=amount[(amount.dimension=='lead_group')&(amount.cell=='6_24h')]
    lines += ['', '## Measured amount tradeoffs (mm/6h)', '', '| outer year | model | MAE | RMSE | Bias |','|---|---|---:|---:|---:|']
    for r in short.itertuples():lines.append(f'| {r.fold} | {r.model} | {r.MAE:.6g} | {r.RMSE:.6g} | {r.Bias:.6g} |')
    prob=pd.read_csv(out/'metrics/probability.csv');diag=pd.read_csv(out/'metrics/tail_diagnostics.csv')
    lines += ['', '## Probability and tail checks', '']
    for fold in cfg['outer_years']:
        selected=prob[(prob.fold==fold)&(prob.model=='P2_selected')&(prob.dimension=='lead_group')]
        lock=e.read(out/f'locks/{fold}/calibration.json')
        tail=diag[(diag.fold==fold)&(diag.lead_group=='6_24h')].iloc[0]
        lines.append(f'- Outer{fold}: selected bank={lock["threshold_method"]}, positive-occurrence bank={lock["positive_method"]}; Brier skill range across the16 event/group cells={selected.Brier_skill.min():.6g} to {selected.Brier_skill.max():.6g}. Short reference/predicted zero mass={tail.reference_zero_fraction:.6g}/{tail.predicted_zero_mass:.6g}, trace mass={tail.reference_trace_fraction:.6g}/{tail.predicted_trace_mass:.6g}. These are diagnostics, not tail adequacy or calibration guarantees.')
    trials=[e.read(p) for p in sorted((out/'models').glob('*/*/L*/receipt.json'))]
    e.csv(out/'configuration_comparison.csv',[{k:r[k] for k in ['fold','head','L','status','fallback_reason','score','best_iteration','seconds','fit_origin_sha256','tune_origin_sha256']} for r in trials])
    e.csv(out/'processing_metrics.csv',[dict(fold=r['fold'],head=r['head'],L=r['L'],role=role,**r[key],status='VERIFIED',population='sampled case identities; correlated, not independent events') for r in trials for role,key in [('base_fit','fit_support'),('base_tune','tune_support')]])
    lines += ['', 'These counts do not establish universal improvement. Read all losses, bias, tails, event contingency, calibration, coverage and nominal block intervals together. Lower rain MAE can sacrifice extremes; report every non-improvement.',
              '', 'Calibration_fit is in-fit for calibrators; bank and policy selection roles are exposed. Only outer scores assess chronological transfer. Rare-event fallbacks and failed trials are in receipts/locks. No learned calibration is claimed where identity fallback was used.',
              '', 'P5 has a complete mathematical CDF, but exponential-tail adequacy is not assumed. Compare its CRPS, Brier, zero/trace mass, interval coverage and extreme misses; finite P4 quantiles do not receive full-CDF CRPS.',
              '', 'NOT_AVAILABLE: prospective independent holdout, actual_available_at, station verification, MOSV14 matched prediction lineage, seven-target probabilistic completion and operational runtime guarantees.',
              '', 'GO for independent artifact acceptance/review only after checksum, fixtures and cohort checks. NO-GO promote, warning service, CDS resume, replacing MOSV14/RAG or blanket15-day skill. Completion requires local import and independent review.']
    (out/'results_report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    e.csv(out/'limitations.csv',[dict(item=k,status='NOT_AVAILABLE',reason=v) for k,v in [('prospective','Historical periods already inspected'),('availability','Final ERA5 has no true operational available_at'),('independent_reference','ERA5 reanalysis, not stations'),('MOSV14','Generation lineage blocked'),('six_other_targets','Rain-priority only'),('event_CI','Primary bootstrap BS/CRPS only; event scores descriptive'),('tails','No assumed adequacy of exponential model'),('multi_seed','One registered optimization seed'),('historical_failures','No logged marker does not prove no unlogged attempt')]])
