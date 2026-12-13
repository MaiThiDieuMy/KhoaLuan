"""Kaggle-only scientific evaluation, 18 figure families, export and reporting."""
from __future__ import annotations
import importlib.metadata
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time

import numpy as np
import pandas as pd
import torch

from weather_ai.phase2 import pipeline as base
from weather_ai.phase3.pipeline import EXPERIMENT, DATASET, FOLDER, CANONICAL, BUNDLE, REGISTRY, CODE, SPLITS, POINT, POLICIES, UPLOAD
from training.weather_ai_baseline.experiment import require_kaggle
from training.weather_ai_baseline.evaluation import continuous, rain_scores, block_bootstrap, rain_block_comparison
from training.weather_ai_phase3.model import CHANNELS, UNITS, LAT, LON, receptive_field, ResearchTCNPredictor, ForecastTCN
from training.weather_ai_phase3.experiment import CanonicalBatches, configure, smoke

GROUPS = {'6-24h': (0,4), 'day2-3': (4,12), 'day4-7': (12,28), 'day8-15': (28,60)}
FIGURE_NAMES = ['01_architecture','02_tensors','03_train_validation','04_epoch_diagnostics','05_model_errors',
    '06_skill_lead','07_bias_lead','08_forecast_reference','09_residuals','10_rain_detection','11_rain_extremes',
    '12_history','13_capacity_receptive_field','14_multi_seed','15_paired_ci','16_cost_skill','17_months','18_grid']
TABLES = ['metrics_by_lead','model_comparison','metrics_by_horizon','metrics_by_month','metrics_by_grid',
    'metrics_by_season','rain_event_metrics','rain_intensity_metrics','error_distribution','case_forecasts',
    'forecast_ranges','skill_scores','statistical_comparison','ablation_results','multi_seed_summary','stability_summary',
    'baseline_probability_metrics','complexity_metrics','architecture_table','tensor_schema','physical_validity','rain_amount_comparison']


def csv(path, rows):
    (rows if isinstance(rows,pd.DataFrame) else pd.DataFrame(rows)).to_csv(path,index=False,float_format='%.15g')


def point_arrays(root, out, split):
    root=Path(root);out=Path(out);bundle=root/BUNDLE
    if not bundle.is_dir(): bundle=out/BUNDLE
    arrays={n:np.load(bundle/f'point/{n}__{split}.npy',mmap_mode='r',allow_pickle=False) for n in POINT}
    registry=base.read(out/'models/model_registry.json')
    arrays.update({n:np.load(out/f'predictions/{n}__{split}.npy',mmap_mode='r',allow_pickle=False)
        for n in list(registry['models'])+['TCN_ensemble']})
    reference=np.load(bundle/f'reference_{split}.npy',mmap_mode='r',allow_pickle=False)
    return bundle,reference,arrays


def summarize_seeds(group):
    """Descriptive variability across fixed optimization seeds, not rain probabilities."""
    rows=[]
    for metric in ('MAE','RMSE','Bias'):
        values=group[metric].to_numpy(dtype=float)
        rows.append(dict(metric=metric,seed_count=len(values),mean=float(values.mean()),std=float(values.std(ddof=1)) if len(values)>1 else np.nan,
            minimum=float(values.min()),maximum=float(values.max()),status='EXPERIMENTAL' if len(values)>1 else 'NOT_AVAILABLE',
            reason='descriptive optimization-seed variation; not calibrated atmospheric uncertainty'))
    return rows


def aggregate(root,out,destination):
    require_kaggle();root=Path(root);out=Path(out);dst=Path(destination);dst.mkdir(parents=True,exist_ok=True)
    cfg=base.read(out/'config.json');registry=base.read(out/'models/model_registry.json');selected=registry['selected_seed_ids']
    primary=selected+['TCN_ensemble'];tables={k:[] for k in TABLES};moments={};rain_test={}
    for split in SPLITS:
        bundle,y,arrays=point_arrays(root,out,split);origins=pd.read_parquet(out/f'predictions/origins_{split}.parquet').origin_hour.to_numpy()
        valid=origins[:,None]+np.arange(1,61)[None]*6;dates=pd.to_datetime(valid.ravel()*3600,unit='s',utc=True)
        months=dates.strftime('%Y-%m').to_numpy().reshape(len(origins),60)
        season_map={12:'DJF',1:'DJF',2:'DJF',3:'MAM',4:'MAM',5:'MAM',6:'JJA',7:'JJA',8:'JJA',9:'SON',10:'SON',11:'SON'}
        seasons=np.array([season_map[int(m)] for m in dates.month]).reshape(len(origins),60)
        spans=[('individual_lead',k,k+1,(k+1)*6) for k in range(60)]+[(g,a,b,None) for g,(a,b) in GROUPS.items()]
        rain_amount={}
        for name,p in arrays.items():
            if p.shape!=y.shape or not np.isfinite(p).all():raise ValueError('Forecast contract '+name)
            tables['physical_validity'].append(dict(split=split,model=name,N_state_grid=p.shape[0]*60*18,
                dewpoint_above_temperature=int((p[:,:,1,:]>p[:,:,0,:]).sum()),reference_dewpoint_above_temperature=int((y[:,:,1,:]>y[:,:,0,:]).sum()),
                temperature_below_zero_K=int((p[:,:,0,:]<0).sum()),tp_negative=int((p[:,:,4,:]<0).sum()),ssr_negative=int((p[:,:,5,:]<0).sum()),
                STR_negative=int((p[:,:,6,:]<0).sum()),STR_note='signed physical variable; negatives are not automatically invalid',
                policy='QC diagnostic only, no forecast/label edits; softplus constrains only TCN tp/SSR',status='VERIFIED'))
            rain_amount[name]=p[:,:,4,:]
            for c,target in enumerate(CHANNELS):
                yy=y[:,:,c,:];pp=p[:,:,c,:];error=np.asarray(pp,dtype=float)-yy
                common=dict(split=split,model=name,target=target,unit=UNITS[c],experiment_id=EXPERIMENT,dataset_version=DATASET)
                tables['forecast_ranges'].append(dict(**common,N=pp.size,minimum=float(pp.min()),maximum=float(pp.max()),negative_count=int((pp<0).sum()),
                    reference_minimum=float(yy.min()),reference_maximum=float(yy.max()),reference_negative_count=int((yy<0).sum())))
                for group,a,b,lead in spans:
                    row=dict(**common,lead_group=group,lead_hours=lead,**continuous(yy[:,a:b],pp[:,a:b]))
                    tables['metrics_by_lead' if lead is not None else 'model_comparison'].append(row)
                    if split=='test' and lead is None:moments[(name,target,group)]=(np.abs(error[:,a:b]).mean(axis=(1,2)),np.square(error[:,a:b]).mean(axis=(1,2)))
                    if lead is None and name in list(POINT)+primary:
                        residual=error[:,a:b].ravel();hist,edges=np.histogram(residual,bins=np.r_[-np.inf,np.linspace(-8,8,65)*cfg_scale(root,out)[c],np.inf])
                        tables['error_distribution'] += [dict(**common,lead_group=group,bin=i,lower=lo,upper=hi,count=int(n),N=len(residual),fraction=n/len(residual)) for i,(lo,hi,n) in enumerate(zip(edges[:-1],edges[1:],hist))]
                        for grid in range(18):tables['metrics_by_grid'].append(dict(**common,lead_group=group,grid=grid,latitude=float(np.repeat(LAT,3)[grid]),longitude=float(np.tile(LON,6)[grid]),**continuous(yy[:,a:b,grid],pp[:,a:b,grid])))
                        for dimension,labels in [('month',months),('season',seasons)]:
                            for key in sorted(set(labels[:,a:b].ravel())):
                                mask=labels[:,a:b]==key
                                tables['metrics_by_'+dimension].append(dict(**common,lead_group=group,**{dimension:key},**continuous(yy[:,a:b][mask],pp[:,a:b][mask])))
                for h in cfg['horizons']:tables['metrics_by_horizon'].append(dict(**common,H=h,horizon_hours=h*6,**continuous(yy[:,:h],pp[:,:h])))
                if split=='test' and name in ['B0','B1','B2','TCN_ensemble']:
                    for oi in (0,len(origins)-1):
                        tables['case_forecasts'] += [dict(**common,origin_hour=int(origins[oi]),valid_hour=int(valid[oi,k]),lead_hours=(k+1)*6,
                            grid=0,latitude=float(LAT[0]),longitude=float(LON[0]),reference=float(yy[oi,k,0]),forecast=float(pp[oi,k,0])) for k in range(60)]
        # Point amount and event policies share reference cases; output types stay explicit.
        rain_amount['R2']=np.load(bundle/f'rain/R2__{split}.npy',mmap_mode='r')
        rain_amount['R3_median']=np.load(bundle/f'rain/R3_quantile__{split}.npy',mmap_mode='r')[...,1]
        for name,pp in rain_amount.items():
            for group,a,b,lead in spans:
                yy=y[:,a:b,4,:];pred=pp[:,a:b]
                tables['rain_amount_comparison'].append(dict(split=split,model=name,lead_group=group,lead_hours=lead,target='tp',unit='mm/6h',**continuous(yy,pred)))
                for q in cfg['rain_thresholds']:
                    tables['rain_event_metrics'].append(dict(split=split,model=name,lead_group=group,lead_hours=lead,forecast_type='point_amount_threshold',unit='1',**rain_scores(yy,pred,q)))
                if lead is None:
                    bounds=[0,.1,1,5,10,np.inf]
                    for lo,hi in zip(bounds[:-1],bounds[1:]):
                        mask=(yy>=lo)&(yy<hi);scores=continuous(yy[mask],pred[mask])
                        tables['rain_intensity_metrics'].append(dict(split=split,model=name,lead_group=group,lower_mm_6h=lo,upper_mm_6h=hi,unit='mm/6h',**scores,
                            underprediction_count=int((pred[mask]<yy[mask]).sum()),conditional_reason='' if mask.any() else 'NOT_AVAILABLE; no reference cases in intensity bin'))
            if split=='test':rain_test[name]=pp
        for policy in POLICIES:
            d=np.load(bundle/f'policy/{policy}__{split}.npy',mmap_mode='r',allow_pickle=False)
            for group,a,b,lead in spans:
                for qi,q in enumerate(cfg['rain_thresholds']):
                    row=rain_scores(y[:,a:b,4,:]>=q,d[:,a:b,:,qi],.5);row['threshold_mm_6h']=q
                    tables['rain_event_metrics'].append(dict(split=split,model='Phase2C_'+policy,lead_group=group,lead_hours=lead,
                        forecast_type='frozen_probability_policy',unit='1',**row))
        # Probability scores are baseline context only; TCN has no probability head.
        for name in ('R1','Phase2C_selected'):
            prob=np.load(bundle/f'probability/{name}__{split}.npy',mmap_mode='r',allow_pickle=False)
            for group,(a,b) in GROUPS.items():
                for qi,q in enumerate(cfg['rain_thresholds']):
                    obs=y[:,a:b,4,:]>=q;loss=float(np.square(prob[:,a:b,:,qi].astype(float)-obs).mean())
                    tables['baseline_probability_metrics'].append(dict(split=split,model=name,lead_group=group,threshold_mm_6h=q,N=obs.size,events=int(obs.sum()),Brier_Score=loss,unit='1',status='EXPERIMENTAL',TCN_probability_score='NOT_AVAILABLE; point regression only'))
        print('Metrics',split,'models',len(arrays),flush=True)
    # Skill at every lead and grouped lead against all four appropriate frozen point baselines.
    for table_name in ('metrics_by_lead','model_comparison'):
        d=pd.DataFrame(tables[table_name]);keys=['split','target','lead_group','lead_hours']
        for baseline in POINT:
            ref=d[d.model.eq(baseline)][keys+['MAE','RMSE','Bias']]
            pairs=d[~d.model.isin(POINT)].merge(ref,on=keys,suffixes=('','_baseline'),validate='many_to_one')
            for row in pairs.to_dict('records'):
                for metric in ('MAE','RMSE'):
                    loss=row[metric];reference=row[metric+'_baseline']
                    tables['skill_scores'].append({k:row[k] for k in keys+['model','unit','N']}|dict(baseline=baseline,metric=metric,model_loss=loss,baseline_loss=reference,
                        absolute_improvement=reference-loss,skill=1-loss/reference if reference else np.nan,status='EXPERIMENTAL' if reference else 'NOT_AVAILABLE',reason='' if reference else 'zero baseline loss'))
    # Seed-by-seed paired differences, selected mean and matched architectural ablations.
    hours=pd.read_parquet(out/'predictions/origins_test.parquet').origin_hour.to_numpy()
    y=np.load((root/BUNDLE if (root/BUNDLE).is_dir() else out/BUNDLE)/'reference_test.npy',mmap_mode='r',allow_pickle=False)
    base_seed=cfg['seed'];model_ids=list(registry['models']);pairs=[(a,b,'baseline') for a in primary for b in POINT]
    fixed='L28_w32_s'+str(base_seed)
    pairs += [(name,fixed,'ablation') for name in model_ids if name!=fixed and name.endswith('_s'+str(base_seed))]
    for name,baseline,kind in pairs:
        for target in CHANNELS:
            for group in GROUPS:
                a,sq=moments[(name,target,group)];b,bsq=moments[(baseline,target,group)]
                for days in cfg['bootstrap_block_days']:
                    for row in block_bootstrap(hours,a,sq,b,bsq,days,cfg['bootstrap_replicates'],cfg['seed']):
                        tables['statistical_comparison'].append(dict(split='test',model=name,baseline=baseline,contrast=kind,target=target,lead_group=group,unit=UNITS[CHANNELS.index(target)],N=len(hours)*(GROUPS[group][1]-GROUPS[group][0])*18,**row))
    for name in primary:
        for baseline in POINT:
            for group,(a,b) in GROUPS.items():
                for q in cfg['rain_thresholds']:
                    for days in cfg['bootstrap_block_days']:
                        for row in rain_block_comparison(hours,y[:,a:b,4,:],rain_test[name][:,a:b],rain_test[baseline][:,a:b],q,days,cfg['bootstrap_replicates'],cfg['seed']):
                            tables['statistical_comparison'].append(dict(split='test',model=name,baseline=baseline,contrast='rain_amount_decisions',target='tp',lead_group=group,threshold_mm_6h=q,**row))
    tables['ablation_results']=[r for r in tables['statistical_comparison'] if r['contrast']=='ablation']
    grouped=pd.DataFrame(tables['model_comparison']);seeds=grouped[grouped.model.isin(selected)]
    for key,group in seeds.groupby(['split','target','unit','lead_group']):
        if group.N.nunique()!=1:raise ValueError('Seed cohorts differ')
        tables['multi_seed_summary'] += [dict(zip(['split','target','unit','lead_group'],key))|dict(N=int(group.N.iloc[0]),models=','.join(sorted(group.model)))|r for r in summarize_seeds(group)]
    for dim in ('month','grid','season'):
        d=pd.DataFrame(tables['metrics_by_'+dim]);d=d[d.split.eq('test')];keys=['target','lead_group',dim]
        aa=d[d.model.eq('TCN_ensemble')];bb=d[d.model.eq('B2')]
        paired=aa.merge(bb,on=keys,suffixes=('','_baseline'),validate='one_to_one')
        for (target,group),v in paired.groupby(['target','lead_group']):
            delta=v.MAE-v.MAE_baseline
            tables['stability_summary'].append(dict(dimension=dim,target=target,lead_group=group,cells=len(v),improved_cells=int((delta<0).sum()),not_improved_cells=int((delta>=0).sum()),
                minimum_difference=float(delta.min()),maximum_difference=float(delta.max()),unit=UNITS[CHANNELS.index(target)],status='EXPERIMENTAL; descriptive correlated strata'))
    for name,r in registry['models'].items():
        a=r['architecture'];tables['architecture_table'].append(dict(model=name,model_version=EXPERIMENT+'__'+name,L=a['L'],width=a['width'],kernel_size=a['kernel_size'],
            dilations=','.join(map(str,a['dilations'])),residual_blocks=len(a['dilations']),convolutions_per_block=2,receptive_field=receptive_field(a['kernel_size'],a['dilations']),
            available_history_steps=a['L'],padding='left zeros per convolution',normalization='channel LayerNorm at each time',parameters=r['parameters'],spatial_encoder=False,decoder='direct shared lead-conditioned MLP'))
    tables['tensor_schema']=[dict(name='X',layout='[batch,L,7,6,3]',history='L=4/8/28',timing='oldest to forecast origin, 6h',unit='physical channel units',kind='design schematic'),
        dict(name='Y',layout='[batch,60,7,6,3]',history='H prefixes=1/4/12/28/60',timing='origin+6h..origin+360h',unit='physical channel units',kind='design schematic')]
    # Latency measurements are committed separately once, so deterministic metric replay does not remeasure hardware.
    tables['complexity_metrics']=pd.read_csv(out/'runtime_metrics.csv').to_dict('records')
    for name,rows in tables.items():csv(dst/(name+'.csv'),rows)
    return {name:len(rows) for name,rows in tables.items()}


def cfg_scale(root,out):
    return np.asarray(base.read(Path(out)/'models/inference_contract.json')['scale'])


def benchmark_runtime(root,out,device_name):
    require_kaggle();root=Path(root);out=Path(out);cfg,device=configure(root,device_name)
    if (out/'runtime_metrics.csv').is_file():return
    data=CanonicalBatches(root);origin=int(data.origins('validation')[0]);registry=base.read(out/'models/model_registry.json');rows=[]
    # Same fixture/measurement scope for TCN models and frozen LightGBM; no comparison of historical training times across different machines.
    for name in registry['models']:
        for dev in (['cpu','cuda'] if device.type=='cuda' else ['cpu']):
            predictor=ResearchTCNPredictor(out,name,dev);c=predictor.contract;l=predictor.record['architecture']['L'];history=np.array(data.states[origin-l+1:origin+1]);hours=data.hours[origin-l+1:origin+1]
            args=dict(channels=c['channels'],units=c['units'],latitude=c['latitude'],longitude=c['longitude'],qc=np.zeros(history.shape,dtype=np.uint8),source='ERA5_final_compatible_6h')
            for _ in range(cfg['latency']['warmups']):predictor.predict(history,hours,**args)
            measurements=[]
            for _ in range(cfg['latency']['repeats']):
                start=time.perf_counter();predictor.predict(history,hours,**args);measurements.append(1000*(time.perf_counter()-start))
            record=registry['models'][name];status=base.read(out/'trials'/name/'status.json')
            rows.append(dict(model=name,device=dev,batch_origins=1,parameters=record['parameters'],model_bytes=(out/'models'/record['weights']).stat().st_size,
                latency_median_ms=float(np.median(measurements)),latency_p95_ms=float(np.quantile(measurements,.95)),warmups=cfg['latency']['warmups'],repeats=len(measurements),
                training_seconds=status['seconds'],epochs=status['epochs'],scope='preprocess+transfer+forward+CPU return; exclude disk load; research fixture, no operational SLA',status='EXPERIMENTAL'))
            from training.weather_ai_phase3.model import contexts
            for batch_size in cfg['latency']['batch_origins']:
                if batch_size==1:continue
                ids=data.origins('validation')[:batch_size]
                def batch_call():
                    x,pa,fu=data.batch(ids,l,torch.device(dev),targets=False)
                    with torch.inference_mode():return predictor.model(x,pa,fu).cpu().numpy()
                for _ in range(cfg['latency']['warmups']):batch_call()
                measurements=[]
                for _ in range(cfg['latency']['repeats']):
                    start=time.perf_counter();batch_call();measurements.append(1000*(time.perf_counter()-start))
                rows.append(dict(model=name,device=dev,batch_origins=batch_size,parameters=record['parameters'],model_bytes=(out/'models'/record['weights']).stat().st_size,
                    latency_median_ms=float(np.median(measurements)),latency_p95_ms=float(np.quantile(measurements,.95)),warmups=cfg['latency']['warmups'],repeats=len(measurements),
                    training_seconds=status['seconds'],epochs=status['epochs'],scope='full physical-batch preprocessing+transfer+forward+CPU return; no disk load; no operational SLA',status='EXPERIMENTAL'))
    from weather_ai.phase2.inference import ResearchPredictor
    pred=ResearchPredictor(root/BUNDLE/'lightgbm');c=pred.contract;history=np.array(data.states[origin-27:origin+1]);hours=data.hours[origin-27:origin+1]
    args=dict(channels=c['channels'],units=c['units'],latitude=c['latitude'],longitude=c['longitude'],qc=np.zeros(history.shape,dtype=np.uint8),source='ERA5_final_compatible_6h')
    # Existing LightGBM adapter loads trees per call: disclose this and keep separate from TCN cached-forward numbers.
    for _ in range(cfg['latency']['warmups']):pred.predict(history,hours,**args)
    measurements=[]
    for _ in range(cfg['latency']['repeats']):
        start=time.perf_counter();pred.predict(history,hours,**args);measurements.append(1000*(time.perf_counter()-start))
    rows.append(dict(model='B2',device='cpu',batch_origins=1,parameters=None,model_bytes=sum(p.stat().st_size for p in (root/BUNDLE/'lightgbm/models').rglob('*.txt')),
        latency_median_ms=float(np.median(measurements)),latency_p95_ms=float(np.quantile(measurements,.95)),warmups=cfg['latency']['warmups'],repeats=len(measurements),training_seconds=None,epochs=None,
        scope='existing adapter includes tree disk loading per call; not directly comparable to cached TCN; historical training hardware/time incomparable',status='EXPERIMENTAL'))
    # A cached-tree arm supplies a comparable preload-excluded CPU timing scope.
    import lightgbm as lgb
    from training.weather_ai_baseline.experiment import features
    records=base.read(root/BUNDLE/'lightgbm/models/model_registry.json')['heads'];trees={}
    for target in CHANNELS:
        r=records['B2_selected__'+target];trees[target]=lgb.Booster(model_file=str(root/BUNDLE/'lightgbm'/r['artifact']))
    for batch_size in cfg['latency']['batch_origins']:
        ids=data.origins('validation')[:batch_size]
        def cached_call():
            history=np.stack([np.array(data.states[i-27:i+1],dtype=np.float64) for i in ids]).reshape(batch_size*28,7,18)
            stamps=np.concatenate([data.hours[i-27:i+1] for i in ids]);oi=np.repeat(np.arange(batch_size)*28+27,1080)
            leads=np.tile(np.repeat(np.arange(1,61),18),batch_size);grid=np.tile(np.arange(18),batch_size*60)
            cache={};outputs=[]
            for target in CHANNELS:
                r=records['B2_selected__'+target];key=(r['L'],r['rolling'],r['calendar'])
                if key not in cache:cache[key]=features(history,stamps,oi,leads,grid,*key)
                value=trees[target].predict(cache[key],num_threads=cfg['threads'])*r['target_scale']+r['target_mean']
                if target=='tp':value=np.maximum(value,0)
                outputs.append(value.reshape(batch_size,60,18))
            return np.stack(outputs,axis=2)
        reference=np.load(root/BUNDLE/'point/B2__validation.npy',mmap_mode='r',allow_pickle=False)[:batch_size]
        actual=cached_call();scaler=np.asarray(data.normalization['scale'])[None,None,:,None]
        if not np.allclose(actual/scaler,reference/scaler,atol=1e-5,rtol=1e-6):raise ValueError('Cached LightGBM timing arm changed saved predictions')
        for _ in range(cfg['latency']['warmups']):cached_call()
        measurements=[]
        for _ in range(cfg['latency']['repeats']):
            start=time.perf_counter();cached_call();measurements.append(1000*(time.perf_counter()-start))
        rows.append(dict(model='B2_cached',device='cpu',batch_origins=batch_size,parameters=None,
            model_bytes=sum(p.stat().st_size for p in (root/BUNDLE/'lightgbm/models').rglob('*.txt')),
            latency_median_ms=float(np.median(measurements)),latency_p95_ms=float(np.quantile(measurements,.95)),warmups=cfg['latency']['warmups'],repeats=len(measurements),
            training_seconds=None,epochs=None,scope='cached frozen trees; physical history+features+forward+CPU return, excludes disk load; same validation fixtures as TCN CPU; hardware-specific',status='EXPERIMENTAL'))
    csv(out/'runtime_metrics.csv',rows)


def render(out):
    require_kaggle()
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    out=Path(out);(out/'figures').mkdir(exist_ok=True);index=[];qa=[]
    cfg=base.read(out/'config.json');registry=base.read(out/'models/model_registry.json');selected=registry['selected_seed_ids'][0]
    def read(name):return pd.read_csv(out/(name+'.csv'))
    def finish(fig,number,title,sources,caption,unit,split='historical exploratory test',schematic=False):
        text=title+'\nDataset: '+DATASET+'\nModel: '+EXPERIMENT+' | Split: '+split
        fig.suptitle(text,fontsize=8,y=.99)
        fig.text(.5,.01,textwrap.fill(caption,135),ha='center',va='bottom',fontsize=7)
        fig.tight_layout(rect=(.01,.14,.99,.80));fig.canvas.draw();r=fig.canvas.get_renderer();w,h=fig.canvas.get_width_height()
        box=fig._suptitle.get_window_extent(r)
        if not (0<=box.x0<=box.x1<=w and 0<=box.y0<=box.y1<=h):raise ValueError('Title bounds '+title)
        name=FIGURE_NAMES[number-1]+'.png';fig.savefig(out/'figures'/name,dpi=300);plt.close(fig)
        index.append(dict(figure=name,title=title,source_csv=';'.join(s+'.csv' for s in sources),caption=caption,units=unit,
            split=split,dataset_version=DATASET,model_version=EXPERIMENT,script='training/weather_ai_phase3/evaluation.py:render',
            dpi=300,kind='DESIGN_SCHEMATIC' if schematic else 'EXPERIMENTAL',status='VERIFIED'))
        qa.append(dict(figure=name,title_within_canvas=True,visual_qa='NOT_AVAILABLE; independent visual review after download'))
    a=read('architecture_table');chosen=a[a.model.eq(selected)].iloc[0]
    fig,ax=plt.subplots(figsize=(12,5));ax.axis('off')
    stages=[f'History L={chosen.L}\n7 channels per grid',f'Causal residual blocks\nwidth={chosen.width}\ndilations={chosen.dilations}',
        f'Last causal state\nRF={chosen.receptive_field} steps', 'Known lead/calendar\nlatitude/longitude', 'Shared decoder\n60 x 7 outputs per grid']
    for i,label in enumerate(stages):
        x=.10+i*.20;ax.text(x,.5,label,ha='center',va='center',fontsize=9,bbox=dict(boxstyle='round',facecolor='#e8eff7',edgecolor='#315878'))
        if i<4:ax.annotate('',xy=(x+.13,.5),xytext=(x+.08,.5),arrowprops=dict(arrowstyle='->'))
    finish(fig,1,'TCN design schematic (validation-selected configuration)',['architecture_table'],'Design schematic, not evidence of forecast skill. Own-grid temporal model; no spatial encoder or cross-grid advection.','steps/parameters','design; validation-selected architecture',True)
    fig,ax=plt.subplots(figsize=(11,5));ax.axis('off')
    ax.text(.08,.65,'X [B,L,7,6,3]\noldest ... origin',fontsize=13);ax.annotate('',xy=(.65,.65),xytext=(.4,.65),arrowprops=dict(arrowstyle='->'))
    ax.text(.68,.65,'Y [B,60,7,6,3]\norigin+6h ... +360h',fontsize=13)
    ax.text(.15,.22,'Internal: [B*18,11,L] -> causal encoder -> known-lead decoder\nH=1/4/12/28/60 are prefixes of the same 60-step direct output.',fontsize=11)
    finish(fig,2,'Input/output tensor contract schematic',['tensor_schema'],'Design schematic. First four channels instantaneous; tp/ssr/str complete six-hour intervals. Physical units retained.','channel-specific physical units','design',True)
    curves=read('learning_curves');g=curves[curves.model.eq(selected)]
    fig,axes=plt.subplots(1,2,figsize=(12,5))
    for ax,train_col,val_col,label in [(axes[0],'train_diagnostic_objective','validation_objective','Selected strategy objective [1]'),
        (axes[1],'train_diagnostic_scaled_MAE','validation_scaled_MAE','Mean channel MAE/train scale [1]')]:
        ax.plot(g.epoch,g[train_col],label='Train diagnostic (512 origins)');ax.plot(g.epoch,g[val_col],label='Full validation');ax.set(xlabel='Epoch',ylabel=label);ax.legend(fontsize=7)
    finish(fig,3,'Train versus validation loss and common selection metric',['learning_curves'],'Both curves in evaluation mode; train diagnostic is512 origins, not all train. Objective MSE/Huber depends on selected strategy; common scaled MAE selects models.','1','train diagnostic / validation')
    fig,axes=plt.subplots(1,3,figsize=(13,5))
    for ax,column,label in zip(axes,['train_objective','gradient_norm_mean','gradient_norm_max'],['Training objective [1]','Mean pre-clip gradient norm [1]','Max pre-clip gradient norm [1]']):
        for name,d in curves.groupby('model'):ax.plot(d.epoch,d[column],label=name,alpha=.75)
        ax.set(xlabel='Epoch',ylabel=label)
    axes[0].legend(fontsize=5,ncol=2)
    finish(fig,4,'Epoch learning and numerical diagnostics',['learning_curves'],'Objectives are strategy-specific; never compare loss values across MSE/Huber as identical estimands. Near-zero/zero-gradient diagnostics stay in CSV.','dimensionless diagnostics','train / validation')
    grouped=read('model_comparison');grouped=grouped[grouped.split.eq('test')];lead=read('metrics_by_lead');lead=lead[lead.split.eq('test')]
    names=['B0','B0D','B1','B2','TCN_ensemble'];fig,axes=plt.subplots(2,4,figsize=(14,8))
    for c,(ax,target) in enumerate(zip(axes.ravel(),CHANNELS)):
        d=grouped[grouped.target.eq(target)&grouped.lead_group.eq('6-24h')&grouped.model.isin(names)].set_index('model').reindex(names)
        x=np.arange(len(names));ax.bar(x-.18,d.MAE,.36,label='MAE');ax.bar(x+.18,d.RMSE,.36,label='RMSE');ax.set_xticks(x,names,rotation=35,fontsize=7);ax.set(title=target,ylabel=UNITS[c]);ax.legend(fontsize=6)
    axes.ravel()[-1].axis('off')
    finish(fig,5,'Short-lead continuous errors by target',['model_comparison'],'Separate physical units per panel. Same origins, targets, interval and grid for every model.','channel-specific physical units')
    skill=read('skill_scores');skill=skill[skill.split.eq('test')&skill.model.eq('TCN_ensemble')&skill.metric.eq('MAE')&skill.lead_group.eq('individual_lead')]
    for number,column,title,ylabel in [(6,'skill','MAE skill versus frozen baselines','Skill [1]'),(7,'Bias','Bias by forecast lead','Bias')]:
        fig,axes=plt.subplots(2,4,figsize=(14,8))
        for c,(ax,target) in enumerate(zip(axes.ravel(),CHANNELS)):
            d=skill[skill.target.eq(target)] if number==6 else lead[lead.target.eq(target)&lead.model.isin(['B1','B2','TCN_ensemble'])]
            for name,v in d.groupby('baseline' if number==6 else 'model'):ax.plot(v.lead_hours,v[column],label=name)
            ax.axhline(0,color='black',lw=.5);ax.set(title=target,xlabel='Lead [h]',ylabel=ylabel if number==6 else 'forecast-reference ['+UNITS[c]+']');ax.legend(fontsize=6)
        axes.ravel()[-1].axis('off');finish(fig,number,title,['skill_scores' if number==6 else 'metrics_by_lead'],'Numerical lead-dependent comparison; no blanket 15-day or operational claim.','1' if number==6 else 'channel units')
    traces=read('case_forecasts');origin=traces.origin_hour.min();fig,axes=plt.subplots(2,4,figsize=(14,8))
    for c,(ax,target) in enumerate(zip(axes.ravel(),CHANNELS)):
        d=traces[traces.origin_hour.eq(origin)&traces.target.eq(target)]
        reference=d[d.model.eq('TCN_ensemble')];ax.plot(reference.lead_hours,reference.reference,color='black',label='ERA5')
        for name,v in d.groupby('model'):ax.plot(v.lead_hours,v.forecast,label=name,alpha=.8)
        ax.set(title=target,xlabel='Lead [h]',ylabel=UNITS[c]);ax.legend(fontsize=6)
    axes.ravel()[-1].axis('off');finish(fig,8,'First locked test origin, grid (14.75,108.75)',['case_forecasts'],'Fixed first-origin/grid0 case, not chosen by forecast quality. Final-origin trace also retained in CSV.','channel units')
    residual=read('error_distribution');fig,axes=plt.subplots(2,4,figsize=(14,8))
    for c,(ax,target) in enumerate(zip(axes.ravel(),CHANNELS)):
        d=residual[residual.split.eq('test')&residual.target.eq(target)&residual.lead_group.eq('6-24h')&residual.model.isin(['B2','TCN_ensemble'])]
        for name,v in d.groupby('model'):
            v=v[np.isfinite(v.lower)&np.isfinite(v.upper)];ax.plot((v.lower+v.upper)/2,v.fraction,label=name)
        ax.set(title=target,xlabel='forecast-reference ['+UNITS[c]+']',ylabel='Bin fraction [1]');ax.legend(fontsize=6)
    axes.ravel()[-1].axis('off');finish(fig,9,'Short-lead residual distribution',['error_distribution'],'Overflow bins retained in CSV; finite display bounds equal eight train scales, fixed before test.','channel units / fraction1')
    rain=read('rain_event_metrics');rr=rain[rain.split.eq('test')&rain.lead_group.eq('6-24h')&rain.model.isin(['B2','TCN_ensemble','R2','R3_median','Phase2C_P1_replay','Phase2C_P1_selected'])]
    fig,axes=plt.subplots(1,4,figsize=(14,5))
    for ax,metric in zip(axes,['POD','FAR','CSI','ETS']):
        for name,d in rr.groupby('model'):ax.plot(d.threshold_mm_6h,d[metric],'o-',label=name)
        ax.set(xlabel='Threshold [mm/6h]',ylabel=metric+' [1]');ax.legend(fontsize=5)
    finish(fig,10,'Point-amount versus frozen probability-policy rain decisions',['rain_event_metrics'],'Output types labelled in CSV. Undefined denominators stay missing; improving POD alone is insufficient.','1')
    intensity=read('rain_intensity_metrics');fig,axes=plt.subplots(1,3,figsize=(13,5))
    d=intensity[intensity.split.eq('test')&intensity.lead_group.eq('6-24h')&intensity.model.isin(['B2','TCN_ensemble','R2','R3_median'])]
    for ax,metric in zip(axes,['MAE','RMSE','Bias']):
        for name,v in d.groupby('model'):ax.plot(v.lower_mm_6h,v[metric],'o-',label=name)
        ax.set(xlabel='Reference intensity bin lower bound [mm/6h]',ylabel=metric+' [mm/6h]');ax.legend(fontsize=6)
    finish(fig,11,'Extreme rainfall underprediction by reference intensity',['rain_intensity_metrics'],'Bins [0,.1,1,5,10,infinity); conditioning uses reference only. Counts and underprediction cases retained.','mm/6h')
    arch=read('architecture_table');validation=read('model_comparison');validation=validation[validation.split.eq('validation')&validation.lead_group.eq('6-24h')&validation.target.eq('tp')]
    merged=validation.merge(arch,on='model',validate='one_to_one')
    fig,ax=plt.subplots(figsize=(10,5))
    for width,v in merged[merged.model.str.match('L(4|8|28)_w(32|64)_s'+str(cfg['seed'])+'$')].groupby('width'):
        v=v.sort_values('L');ax.plot(v.L,v.MAE,'o-',label='width '+str(width))
    ax.set(xlabel='History L [6h steps]',ylabel='Rain MAE [mm/6h]');ax.legend()
    finish(fig,12,'History L ablation under matched capacity and loss',['model_comparison','architecture_table'],'Validation-only display; all targets/leads and paired test contrasts retained. No test-based history reselection.','mm/6h','validation')
    fig,axes=plt.subplots(1,2,figsize=(12,5));d=merged[merged.model.str.startswith('L28_')&merged.model.str.endswith('_s'+str(cfg['seed']))]
    for ax,x,label in [(axes[0],'parameters','Trainable parameters [count]'),(axes[1],'receptive_field','Nominal receptive field [6h steps]')]:
        ax.scatter(d[x],d.MAE)
        for i,r in enumerate(d.itertuples()):ax.annotate(r.model.split('_s')[0],(getattr(r,x),r.MAE),xytext=(3,5+i%3*8),textcoords='offset points',fontsize=6)
        ax.set(xlabel=label,ylabel='Rain MAE [mm/6h]')
    finish(fig,13,'Capacity, receptive field and loss challengers',['model_comparison','architecture_table'],'Controlled pairs are identified by config and ablation_results; not every scatter pair differs in only one factor.','mm/6h / counts','validation')
    seeds=read('multi_seed_summary');d=seeds[seeds.split.eq('test')&seeds.metric.eq('MAE')&seeds.lead_group.eq('6-24h')]
    fig,axes=plt.subplots(2,4,figsize=(14,8))
    for c,(ax,target) in enumerate(zip(axes.ravel(),CHANNELS)):
        v=d[d.target.eq(target)];ax.errorbar([0],v['mean'],yerr=v['std'],fmt='o');ax.set_xticks([0],['3 fixed seeds']);ax.set(title=target,ylabel='MAE ['+UNITS[c]+']')
    axes.ravel()[-1].axis('off');finish(fig,14,'Three-seed variability of validation-selected architecture',['multi_seed_summary'],'Mean +/- sample standard deviation (ddof1), not confidence intervals or calibrated forecast uncertainty. No best seed selected by test.','channel units')
    stats=read('statistical_comparison');d=stats[stats.model.eq('TCN_ensemble')&stats.baseline.eq('B2')&stats.metric.eq('MAE')&stats.block_days.eq(30)]
    fig,axes=plt.subplots(2,4,figsize=(14,8))
    for c,(ax,target) in enumerate(zip(axes.ravel(),CHANNELS)):
        v=d[d.target.eq(target)].set_index('lead_group').reindex(GROUPS)
        for i,r in enumerate(v.itertuples()):ax.plot([r.ci_low,r.ci_high],[i,i]);ax.plot(r.difference,i,'o',color='black')
        ax.set_yticks(range(4),list(GROUPS),fontsize=7);ax.axvline(0,color='black',lw=.5);ax.set(title=target,xlabel='MAE difference ['+UNITS[c]+']')
    axes.ravel()[-1].axis('off');finish(fig,15,'Paired TCN mean minus LightGBM uncertainty',['statistical_comparison'],'Negative MAE difference favors TCN. Nominal 30-day origin-block CIs; 60-day sensitivity in CSV, no multiplicity adjustment.','channel units')
    cost=read('complexity_metrics');d=cost[cost.device.eq('cpu')&cost.batch_origins.eq(1)&cost.model.isin(registry['models'])].merge(merged[['model','MAE']],on='model')
    fig,axes=plt.subplots(1,2,figsize=(12,5))
    for ax,x,label in [(axes[0],'latency_median_ms','CPU single-origin latency [ms]'),(axes[1],'model_bytes','Saved weight bytes [byte]')]:
        ax.scatter(d[x],d.MAE);ax.set(xlabel=label,ylabel='Validation short rain MAE [mm/6h]')
    finish(fig,16,'Model complexity and measured fixture cost versus loss',['complexity_metrics','model_comparison'],'Same Kaggle CPU fixture for TCN models; historical LightGBM train runtime is not hardware-matched. Adapter loading scopes disclosed.','ms / bytes / mm/6h','validation / fixture benchmark')
    monthly=read('metrics_by_month');fig,axes=plt.subplots(2,4,figsize=(14,8))
    for c,(ax,target) in enumerate(zip(axes.ravel(),CHANNELS)):
        d=monthly[monthly.split.eq('test')&monthly.target.eq(target)&monthly.lead_group.eq('6-24h')&monthly.model.isin(['B1','B2','TCN_ensemble'])]
        for name,v in d.groupby('model'):ax.plot(v.month,v.MAE,label=name)
        ax.tick_params(axis='x',rotation=80,labelsize=5);ax.set(title=target,ylabel='MAE ['+UNITS[c]+']',xlabel='Valid-time month [UTC]');ax.legend(fontsize=6)
    axes.ravel()[-1].axis('off');finish(fig,17,'Monthly stability on identical short-lead cases',['metrics_by_month'],'Months have different support. Calendar DJF/MAM/JJA/SON is available separately and does not define local climate seasons.','channel units')
    grid=read('metrics_by_grid');fig,axes=plt.subplots(2,4,figsize=(14,8))
    for c,(ax,target) in enumerate(zip(axes.ravel(),CHANNELS)):
        d=grid[grid.split.eq('test')&grid.target.eq(target)&grid.model.eq('TCN_ensemble')&grid.lead_group.eq('6-24h')]
        artist=ax.scatter(d.longitude,d.latitude,c=d.MAE,cmap='viridis',s=70);fig.colorbar(artist,ax=ax,label='MAE ['+UNITS[c]+']',shrink=.7)
        ax.set(title=target,xlabel='Longitude [degrees E]',ylabel='Latitude [degrees N]')
    axes.ravel()[-1].axis('off');finish(fig,18,'Grid errors at exact audited coordinates',['metrics_by_grid'],'18 original 0.25-degree grid cells; scatter only, no spatial interpolation or geographic skill extrapolation.','degrees / channel units')
    csv(out/'figure_index.csv',index);base.write(out/'figure_qa.json',dict(status='VERIFIED',automated_title_checks=qa,visual_qa='NOT_AVAILABLE; inspect after download'))


METRICS=[('MAE','mean(abs(forecast-reference))','target unit','lower'),('RMSE','sqrt(mean((forecast-reference)^2))','target unit','lower'),
    ('Bias','mean(forecast-reference)','target unit','signed; positive overforecast'),('skill','1-loss_model/loss_baseline','1','higher'),
    ('POD','hits/(hits+misses)','1','higher'),('FAR','false_alarms/(hits+false_alarms)','1','lower jointly with POD'),
    ('CSI','hits/(hits+misses+false_alarms)','1','higher'),('ETS','(hits-r)/(hits+misses+false_alarms-r);r=(hits+misses)*(hits+false_alarms)/N','1','higher'),
    ('Brier_Score','mean((p-I(reference>=q))^2); frozen probability baseline only','1','lower'),
    ('seed_std','sample std across three fixed optimization seeds; ddof1','target unit','descriptive, not atmospheric uncertainty'),
    ('latency_median_ms','median elapsed_ms across declared repeats after warmups','ms','lower within same measurement scope'),
    ('normalized_selection_MAE','mean_channel(MAE_channel/train_X_scale_channel)','1','lower; validation only'),
    ('gradient_norm','L2 gradient norm over parameters before clipping','1','diagnostic, not forecast skill')]


def reports(root,out):
    require_kaggle();root=Path(root);out=Path(out);cfg=base.read(out/'config.json');registry=base.read(out/'models/model_registry.json')
    csv(out/'metric_dictionary.csv',[dict(metric=m,formula=f,unit=u,direction=d,sign='forecast-reference; paired model-baseline',
        aggregation='identical split/origin/lead/target/grid/unit/interval',zero_denominator='numeric blank, NOT_AVAILABLE with counts/reason') for m,f,u,d in METRICS])
    comparison=pd.read_csv(out/'model_comparison.csv');d=comparison[comparison.split.eq('test')&comparison.model.eq('TCN_ensemble')]
    skill=pd.read_csv(out/'skill_scores.csv');g=skill[skill.split.eq('test')&skill.model.eq('TCN_ensemble')&skill.baseline.eq('B2')&skill.metric.eq('MAE')&skill.lead_group.isin(GROUPS)]
    csv(out/'non_improvements.csv',skill[skill.skill.le(0)|skill.skill.isna()])
    trials=pd.read_csv(out/'trial_registry.csv');success=int(trials.status.eq('COMPLETE').sum());failures=list((out/'failures').glob('*.json'))+list((out/'trials').glob('*/failures/*.json'))
    csv(out/'failed_trials.csv',pd.DataFrame([dict(path=p.relative_to(out).as_posix(),sha256=base.sha(p),status='RECORDED_FAILURE') for p in failures],columns=['path','sha256','status']))
    source=base.read(root/REGISTRY);csv(out/'processing_metrics.csv',[dict(split=s,origins=v['origins'],grid_points=18,leads=60,targets=7,
        reference_values=v['origins']*60*7*18,cohort_sha256=v['sha256'],status='VERIFIED') for s,v in source['cohorts'].items()])
    limits=[('historical_test','Already viewed in Phase2/2B/2C; exploratory, never confirmatory blind holdout'),
        ('operational_initial_state','No real available_at or verified operational ingestion/latency/drift archive'),
        ('upper_air','No compatible upper-air dataset/causal ablation; Phase4 data gate remains'),
        ('spatial_dynamics','Own-grid temporal encoder with shared weights, no spatial encoder/advection'),
        ('probabilistic_TCN','No probabilistic head/calibration, no TCN Brier/CRPS/P10/P50/P90; seed mean is point forecast'),
        ('compute_budget_fairness','TCN full origins/all leads per epoch vs historical LightGBM180000 sampled cases; predictive same-cohort comparison is not a compute-matched architecture-only causal claim'),
        ('multiple_comparisons','Nominal exploratory30/60day block intervals, no multiplicity-adjusted significance'),
        ('effective_sample_size','Grid/windows/60 leads overlap; row count not iid storms/effective sample size'),
        ('independent_retraining','Metric/figure deterministic replay and saved-weight fixtures, not independent full retraining'),
        ('prospective_confirmation','No future untouched holdout or multi-year operational confirmation'),
        ('visual_QA','Automated title bounds only; independent inspection of all PNGs after download required'),
        ('hardware_generalization','Latency fixture/device/version specific; historical baseline training time not same hardware'),
        ('unlogged_failures','Only recorded failure markers count; unavailable historical failure logs do not imply zero failures'),
        ('RAW_MOS','No common-cohort ECMWF RAW/MOSV14 benchmark in Phase3; no claim of superiority')]
    csv(out/'limitations.csv',[dict(item=k,status='NOT_AVAILABLE',reason=v) for k,v in limits])
    shutil.copy2(root/FOLDER/'PROTOCOL.md',out/'methods_report.md')
    roadmap=(root/FOLDER/'ROADMAP.md').read_text(encoding='utf-8').replace('CURRENT / PREPARE FOR KAGGLE','COMPLETED — scoped Kaggle research; operational approval NOT_AVAILABLE')
    seed=pd.read_csv(out/'multi_seed_summary.csv');rain=pd.read_csv(out/'rain_event_metrics.csv')
    rain=rain[rain.split.eq('test')&rain.model.isin(['B2','TCN_ensemble','R2','Phase2C_P1_replay'])&rain.lead_group.eq('6-24h')]
    result=f'''# Phase3 — experimental results

Report date {cfg['report_date']}, Asia/Saigon; experiment `{EXPERIMENT}`; dataset `{DATASET}`.
**EXPERIMENTAL:** historical ERA5-final perfect-initial-condition forecast; test already viewed.
**VERIFIED from run artifacts:** {success}/{cfg['scientific_fits']} scientific fits complete;
{len(failures)} recorded failure markers (not proof of zero unlogged attempts). Engineering smoke excluded.
Validation-selected architecture: `{registry['selected_seed_ids'][0]}` and all three fixed seeds
`{registry['selected_seed_ids']}`. Never select a best seed or architecture using test.

RQ1/2: TCN fixed seed mean has positive numerical MAE skill versus selected LightGBM in
{int(g.skill.gt(0).sum())}/{len(g)} target x lead-group cells. Read every baseline, target, lead,
MAE/RMSE/Bias, paired intervals and non_improvements; numerical gain is not confirmatory significance.
Native-unit errors below, no cross-unit RMSE average:
```csv
{d[['target','unit','lead_group','N','MAE','RMSE','Bias']].to_csv(index=False)}```
RQ3: matched L4/L8/L28 at width32/64, L28 RF13/29, width16/32/64 and MSE/Huber/rain2
contrasts are in ablation_results and architecture_table; history/RF/capacity cannot all be attributed
to one mechanism when several parameters differ. Compare validation selection with paired exploratory
test effects. Larger history or capacity can increase variance/overfitting; this is a hypothesis unless
actual curves/contrasts support it. No test-based retuning.

RQ4: rain regression losses may shrink extremes; nonnegative support alone does not fix detection.
Rain-intensity errors, bias, underprediction counts and full contingency reveal whether that hypothesis
fits this run. Point amount thresholds and frozen probability-policy decisions are distinct outputs:
```csv
{rain[['model','threshold_mm_6h','N','hits','misses','false_alarms','correct_negatives','POD','FAR','CSI','ETS']].to_csv(index=False)}```
RQ5: multi_seed_summary retains mean/sample std across3 fixed seeds and seed-wise paired baseline
differences. Three optimization seeds do not span atmospheric uncertainty or prove stability. Month,
calendar season and exact18grid tables include non-improvements; DJF/MAM/JJA/SON are calendar bins.
RQ6: complexity_metrics and actual epoch seconds/parameter counts report compute versus skill.
TCN uses full9274 origins/all60 leads per epoch, unlike historical LightGBM180k sampled cases;
therefore same-cohort scores are fair predictive comparisons but not a compute-matched causal study.
CPU/GPU latency scopes and loading differences must accompany any efficiency claim. No universal SLA.

Train/validation comparable scaled MAE and objective-specific loss are separate in learning_curves.
Gradient norms are pre-clip, near-zero counts descriptive, nonfinite gradients fail; these diagnostics
cannot independently prove absence of overfitting or vanishing gradients. Physical output constrains
tp/ssr>=0 by softplus; STR stays signed. ERA5 is a reanalysis proxy, not station truth.

**GO** technical completion only when all twelve fits, cohorts, selection locks, tests, deterministic
metric/figure replay and saved-weight fixture verify. **PROPOSED — conditional GO Phase5** design
for AI residual correction if validation/test evidence warrants a separate protocol; retain only
supported improvements. **NO-GO Phase4 training with absent compatible upper-air**, conditional GO
for data feasibility planning only. **NO-GO operational promotion/blanket15day skill**: state supply,
available_at, prospective confirmation and full RAW/MOS benchmark remain unavailable.

'''+roadmap
    (out/'results_report.md').write_text(result,encoding='utf-8')
    (out/'phase3_conclusion.md').write_text('# Phase3 — gates\n\n'+result,encoding='utf-8')


def evaluate(root,out,device_name):
    require_kaggle();root=Path(root);out=Path(out)
    if not (out/'predictions_lock.json').is_file():raise ValueError('Predictions not locked')
    base.write(out/'RUN_INCOMPLETE.json',dict(status='INCOMPLETE',stage='evaluation'))
    benchmark_runtime(root,out,device_name);aggregate(root,out,out);reports(root,out);render(out)
    cmd=[sys.executable,'-m','pytest','tests/test_weather_ai_phase3.py','-q'];result=subprocess.run(cmd,cwd=root,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    (out/'sources/kaggle_tests.log').write_text(result.stdout,encoding='utf-8')
    if result.returncode:raise RuntimeError('Kaggle software tests failed')
    with tempfile.TemporaryDirectory(prefix='phase3_reproduce_',dir=out.parent) as tmp:
        tmp=Path(tmp);shutil.copytree(out/'models',tmp/'models');shutil.copy2(out/'config.json',tmp/'config.json')
        aggregate(root,out,tmp)
        for n in ['learning_curves.csv','runtime_metrics.csv']:shutil.copy2(out/n,tmp/n)
        # Render uses copied immutable curves/models and freshly reproduced scientific tables.
        for name in TABLES:
            if base.sha(out/(name+'.csv'))!=base.sha(tmp/(name+'.csv')):raise ValueError('Metric reproduction differs '+name)
        render(tmp)
        for n in FIGURE_NAMES:
            if base.sha(out/'figures'/(n+'.png'))!=base.sha(tmp/'figures'/(n+'.png')):raise ValueError('Figure reproduction differs '+n)
    base.write(out/'reproduction.json',dict(status='VERIFIED',metric_tables=TABLES,metric_tables_byte_identical=True,
        figures_regenerated=18,figure_bytes_identical=True,training_repeated=False,latency_remeasured=False))
    base.write(out/'verification.json',dict(status='VERIFIED',tests='sources/kaggle_tests.log',scope='Kaggle deterministic metric/figure replay; no retraining',smoke=smoke(out)))
    (out/'RUN_INCOMPLETE.json').unlink()


def package(root,out):
    require_kaggle();root=Path(root);out=Path(out)
    if (out/'RUN_INCOMPLETE.json').exists() or base.read(out/'verification.json')['status']!='VERIFIED':raise ValueError('Incomplete experiment')
    if base.read(out/'training_complete.json')['scientific_fits']!=12:raise ValueError('Partial scientific scope')
    if not (out/BUNDLE).exists():shutil.copytree(root/BUNDLE,out/BUNDLE)
    if not (out/CANONICAL).exists():shutil.copytree(root/CANONICAL,out/CANONICAL)
    # Full source snapshot allows evaluation/render from the result package, without Windows paths.
    for folder in (FOLDER,Path('training/weather_ai_phase3'),Path('training/weather_ai_baseline'),Path('training/weather_ai_phase2b'),Path('kaggle/weather_ai/phase2'),Path('kaggle/weather_ai/phase2b')):
        shutil.copytree(root/folder,out/'sources/code_snapshot'/folder,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    for n in ['pipelines/weather/era5_state_dataset.py','pipelines/weather/research_reporting.py','tests/test_weather_ai_phase3.py','docs/weather/WEATHER_AI_RESEARCH_REPORTING.md','AGENTS.md']:
        dst=out/'sources/code_snapshot'/n;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/n,dst)
    shutil.copy2(root/REGISTRY,out/'sources/frozen_registry.json');shutil.copy2(root/'dataset_upload_manifest.json',out/'sources/input_manifest.json')
    resource_sources=out/'sources/resource_preflight';resource_sources.mkdir(exist_ok=True)
    for path in root.glob('phase3_preflight*.json'):shutil.copy2(path,resource_sources/path.name)
    base.capture_runtime_logs(out);base.write(out/'models/smoke_verification.json',smoke(out))
    base.write(out/'prediction_schema.json',dict(experiment_id=EXPERIMENT,dataset=DATASET,shape='[origin,60,7,18]',
        channels=list(CHANNELS),units=list(UNITS),latitude=LAT.tolist(),longitude=LON.tolist(),
        interval='instant first4; complete (valid-6h,valid] last3',identity='origins_<split>.origin_hour + lead6..360h + channel + latitude-major grid6x3; valid=origin+lead',
        available_at=None,reference='canonical final ERA5; exact frozen reference bytes',probabilistic_head=False))
    base.write(out/'completion.json',dict(status='PHASE3_COMPLETED',at=base.stamp(),operational_release='NOT_AVAILABLE'))
    lock=base.read(out/'protocol_lock.json')
    base.write(out/'experiment_manifest.json',dict(status='PHASE3_COMPLETED',experiment_id=EXPERIMENT,dataset=DATASET,
        frozen_registry_sha256=base.sha(root/REGISTRY),code_sha256=lock['code_sha256'],files=base.files(out,exclude=('experiment_manifest.json',)),scope='historical exploratory research only'))
    from weather_ai.phase3.pipeline import validate_result
    validate_result(out,root)


def preparation_report(root,out):
    root=Path(root);out=Path(out)
    if out.exists():raise FileExistsError('New preparation report version required')
    upload=root/UPLOAD;info=base.read(upload/'zip_checksum.json');check=base.read(upload/'postseal_verification.json')
    if check['status']!='VERIFIED' or base.sha(root/Path(info['path']))!=info['sha256']:raise ValueError('Sealed upload verification required')
    out.mkdir(parents=True);(out/'sources').mkdir();(out/'figures').mkdir()
    for n in ('config.json','PROTOCOL.md','ROADMAP.md'):shutil.copy2(root/FOLDER/n,out/('methods_report.md' if n=='PROTOCOL.md' else n))
    for folder in (FOLDER,Path('training/weather_ai_phase3')):shutil.copytree(root/folder,out/'sources/code_snapshot'/folder,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    for n in ['tests/test_weather_ai_phase3.py','README.md']:
        dst=out/'sources/code_snapshot'/n;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/n,dst)
    for src,dst in [(root/REGISTRY,'frozen_registry.json'),(upload/'postseal_verification.json','postseal_verification.json'),
        (upload/'payload/dataset_upload_manifest.json','input_manifest.json'),(root/'.runtime/weather_ai_kaggle/phase3_local_tests.log','local_tests.log')]:shutil.copy2(src,out/'sources'/dst)
    failed_logs=list((root/'.runtime/weather_ai_kaggle').glob('phase3_local_tests_attempt*_failed.log'))
    for f in failed_logs:shutil.copy2(f,out/'sources'/f.name)
    csv(out/'preparation_attempts.csv',pd.DataFrame([dict(path=f.name,status='FAILED_SOFTWARE_TEST_ATTEMPT',sha256=base.sha(f),
        scope='synthetic unit tests only; no scientific weather training',reason='Fixture assertions/setup corrected; original log retained') for f in failed_logs],columns=['path','status','sha256','scope','reason']))
    registry=base.read(root/REGISTRY);cfg=base.read(out/'config.json');rows=[]
    from weather_ai.phase3.pipeline import storage_estimate
    base.write(out/'resource_budget.json',dict(policy=cfg['resource_preflight'],estimate=storage_estimate(root,cfg)))
    for s,v in registry['cohorts'].items():rows.append(dict(metric='frozen_origins',split=s,value=v['origins'],unit='origin',status='VERIFIED',cohort_sha256=v['sha256']))
    rows += [dict(metric='prepared_files',split='all',value=check['files'],unit='file',status='VERIFIED'),dict(metric='zip_bytes',split='all',value=info['bytes'],unit='byte',status='VERIFIED'),
        dict(metric='new_scientific_fits',split='all',value=None,unit='fit',status='NOT_AVAILABLE; Kaggle not run')]
    configurations=[]
    for r in cfg['trials']:
        a=dict(L=r['L'],width=r['width'],dilations=r['dilations'],kernel_size=cfg['kernel_size'],dropout=cfg['dropout'],decoder_width=cfg['decoder_width'])
        net=ForecastTCN(a,registry['normalization']['mean'],registry['normalization']['scale'])
        configurations.append(dict(**r,status='PROPOSED; architecture count VERIFIED without training',seed=cfg['seed'],
            trainable_parameters=sum(p.numel() for p in net.parameters() if p.requires_grad),receptive_field=receptive_field(a['kernel_size'],a['dilations'])))
    csv(out/'processing_metrics.csv',rows);csv(out/'configuration_comparison.csv',configurations)
    csv(out/'model_comparison.csv',[dict(model='TCN',metric='forecast skill',value=None,status='NOT_AVAILABLE',reason='Local preparation; no weather-data training/evaluation')])
    csv(out/'metric_dictionary.csv',[dict(metric='prepared_files',formula='count unique input manifest entries',unit='file'),dict(metric='zip_bytes',formula='actual sealed ZIP size',unit='byte'),dict(metric='frozen_origins',formula='rows in frozen cohort keys',unit='origin')])
    csv(out/'limitations.csv',[dict(item=k,status='NOT_AVAILABLE',reason=v) for k,v in [('training','All scientific fits run on Kaggle only'),('figures','All18 scientific figure families render on Kaggle; no fake local learning curves'),('operational','No true available_at/prospective validation'),('GPU','Kaggle GPU assignment/runtime not verified locally')]])
    csv(out/'figure_index.csv',pd.DataFrame(columns=['figure','source_csv','caption','dpi','status']))
    evidence=[('A','Canonical and1154 accepted artifacts, exact reference/cohort/scaler verification','pipeline.freeze; sources/frozen_registry.json','VERIFIED'),
        ('B','Six research questions and output-type separation','methods_report.md; sources/code_snapshot/training/weather_ai_phase3/evaluation.py','PROPOSED scientific hypotheses'),
        ('C','L4/8/28,Hprefix1/4/12/28/60,7vars18grid6h,split/purge/no future input','config.json; sources/local_tests.log; frozen registry dataset checks','VERIFIED preparation contract'),
        ('D','Causal residual TCN, timewise LayerNorm, RF/loss/support/parameter count','sources/code_snapshot/training/weather_ai_phase3/model.py; configuration_comparison.csv; tests','VERIFIED software fixtures'),
        ('E','Smoke,10trials,2seed repeats,epoch NPZ optimizer resume,selection lock','sources/code_snapshot/training/weather_ai_phase3/experiment.py; tests','IMPLEMENTED; Kaggle execution NOT_AVAILABLE'),
        ('F','B0/B0D/B1/B2,R2/R3/R1/Phase2C compatible frozen benchmark contracts','sources/frozen_registry.json; input_manifest.json','VERIFIED hashes/cohorts'),
        ('G','Continuous/rain/intensity/paired blockCI/multiseed/runtime metrics','sources/code_snapshot/training/weather_ai_phase3/evaluation.py','IMPLEMENTED; actual metrics NOT_AVAILABLE'),
        ('H','18 scientific figure families,CSV provenance,300DPI,schematic labels,QA','sources/code_snapshot/training/weather_ai_phase3/evaluation.py:render','IMPLEMENTED; Kaggle rendering NOT_AVAILABLE'),
        ('I','Config/env/code/source/trial/curve/prediction/checkpoint/manifest reports','experiment/evaluation/pipeline source snapshots','VERIFIED preparation archive; run artifacts NOT_AVAILABLE'),
        ('J','Kaggle notebook,privateupload,isolatedbinary runtime,worker/checkpoints','input ZIP/postseal_verification.json; notebook; README_KAGGLE.md','VERIFIED preparation; Kaggle runtime NOT_AVAILABLE'),
        ('K','Trusted importer hashes/12fits/selection/schema/fixture/no promotion','sources/code_snapshot/kaggle/weather_ai/phase3/pipeline.py:validate_result/import_result; tests','IMPLEMENTED; no actual Phase3 result to import yet'),
        ('L','Full roadmap0/1/2/2B/2C/3/4/5/6/7/8 preserved','ROADMAP.md; results_report.md; phase3_conclusion.md; rootREADME','VERIFIED'),
        ('M','Preparation deliverables,lightweighttests,actualinputpackage,GO/NO-GO','sources/postseal_verification.json; sources/local_tests.log; experiment_manifest.json','VERIFIED preparation only')]
    csv(out/'requirement_audit.csv',[dict(section=k,requirement=r,evidence=e,status=s) for k,r,e,s in evidence])
    (out/'figures/README.md').write_text('NOT_AVAILABLE until Kaggle execution. No fake forecasts, curves or scientific PNGs.\n',encoding='utf-8')
    base.write(out/'environment.json',dict(at=base.stamp(),python=sys.version,platform=platform.platform(),command=sys.argv,
        packages=dict(sorted((d.metadata['Name'],d.version) for d in importlib.metadata.distributions() if d.metadata['Name'])),seed=None,seed_reason='deterministic preparation; tiny software tests are not weather training',candidate_seeds=cfg['repetition_seeds']))
    roadmap=(root/FOLDER/'ROADMAP.md').read_text(encoding='utf-8')
    report=f'''# Phase3 — preparation results

**VERIFIED:** {registry['original_artifacts_verified']} original Phase2/2B/2C artifacts verified;
canonical10 files and45 loader configurations PASS, exact references match ERA5 and cohort/purge/train-only scaler.
Input {check['files']} files, ZIP {info['bytes']} bytes; SHA256 `{info['sha256']}`.
Handoff v3 resource policy: 4 GiB available RAM, 10 GiB free disk after setup;
see resource_budget.json for the planning estimate, exclusions and provenance.
Actual peak disk and success on the user's Kaggle session remain NOT_AVAILABLE.
Local software tests in sources/local_tests.log; no local weather-data training, full evaluation,
bootstrap or scientific rendering. Small deterministic software fixtures are not research metrics.
**PROPOSED / PREPARED_FOR_KAGGLE:**10 base trials plus2 fixed-seed repeats, L4/8/28, all60 direct
steps scored at H1/4/12/28/60, loss/capacity/RF ablations, checkpoints, full raw predictions,
paired clustered CIs,18figure families and trusted NPZ saved-weight importer implemented.
**NOT_AVAILABLE:** actual selected architecture/parameters/skill, training successes/failures,
Kaggle runtime/GPU latency and numerical integration validation until a real run. No completion claim.
**GO** Kaggle execution after sealed input/software tests PASS. **NO-GO** calling Phase3 complete,
promoting, operational rainfall use or15day skill. Phase4 remains conditional on compatible data;
Phase5 requires a separate validation-supported protocol after actual Phase3 evidence.

'''+roadmap
    (out/'results_report.md').write_text(report,encoding='utf-8');(out/'phase3_conclusion.md').write_text(report,encoding='utf-8')
    base.write(out/'experiment_manifest.json',dict(status='PREPARED_FOR_KAGGLE',experiment_id=EXPERIMENT,at=base.stamp(),archive=info,
        frozen_registry_sha256=base.sha(root/REGISTRY),files=base.files(out),new_local_weather_training=False,new_local_full_evaluation=False,numerical_results='NOT_AVAILABLE'))
    base.check_files(out,base.read(out/'experiment_manifest.json')['files'],'experiment_manifest.json')
    return dict(status='PREPARED_FOR_KAGGLE',report=str(out),archive=info)
