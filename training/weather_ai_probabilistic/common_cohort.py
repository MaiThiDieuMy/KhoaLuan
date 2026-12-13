"""Frozen probability component on accepted Phase7 common00Z masks.

Local preparation aligns cached values only. Real losses/bootstrap/rendering
are Kaggle-only. There are no fit, inference, tuning or selection stages.
"""
from pathlib import Path
import argparse
import json
import shutil
import sys
import time
import tempfile

import numpy as np
import pandas as pd

from training.weather_ai_probabilistic import surface_l8 as s
from pipelines.weather import surface_l8_transfer as t
from pipelines.weather.forecast_engine import ForecastEngine

ID='phase7_probability_common_v1_20261124'
SOURCE=list(dict.fromkeys(['training/weather_ai_probabilistic/common_cohort.py','pipelines/weather/forecast_engine.py','pipelines/weather/surface_runtime.py',*t.SOURCE,'tests/test_forecast_pipeline.py']))
PROTOCOL='''# Frozen probability component, Phase7 exact common00Z support
No training,base inference,recalibration,selection or probability cutoff fitting.
Keep diagnostic2024=351 and historical2025-26=531 universe origins separate.
Use accepted Phase7 all20 common target masks without deleting zero-support
origins; retain all60leads/7targets/18grids,all84112MOS missing and key lists.
Reference float64 exact Phase5C authority. Cached final L8 M0, selected and
empirical Q/P arrays come from accepted frozen transfer; explicit origin index
maps preserve exact00Z selection from native4cycles. No new parameter values.
Primary: selected minus empirical pinball,7targets x4groups x2roles; Brier,
5events x4groups x2roles,only shared common rain mask AND both probabilities
finite. Report availability/universe separately. ge10 remains NaN6..300h.
Per-lead/group/month/calendarseason/grid MAE/RMSE/Bias,point rain contingency,
pinball strict/weak/inclusive coverage,width,Brier/reliability/AP/AUC/ECE.
Paired moving calendar-origin30/60day blocks,2000replicates,stable role-specific
keys and original seed20261124; all grid/lead values stay with their origin.
Missing-case origins retain zero sufficient counts,not zero forecasts. Save
raw replicates/block indices/seeds/undefined counts; nominal unadjusted CIs,
no significance or blind-holdout claim. Preserve regressions and denominator0NA.
No pseudo-MOS/RAW probabilities,no CRPS from three quantiles,no operational
approval. This is the probability component on the point benchmark mask,not a
complete20-stream probabilistic benchmark or full agricultural final acceptance.
'''


def verify_members(root,names):
    manifest=s.read(root/'experiment_manifest.json')
    for name in names:
        if s.sha(root/name)!=manifest['files'].get(name):raise ValueError('Accepted point benchmark source changed: '+name)


def prepare(destination):
    engine=ForecastEngine.accepted();dest=Path(destination).resolve()
    if dest.exists():raise FileExistsError('Fresh component workspace required')
    folder=dest/'input';folder.mkdir(parents=True);rows=[];bindings={}
    for role,count in zip(t.ROLES,[351,531]):
        source=t.ROOT/'reports/weather_ai/final_point_runs'/('phase7_full20_v1_20261124_'+role)
        receipt=s.read(source/'import_receipt.json')
        if not receipt['imported'] or receipt['streams']!=20:raise ValueError('Accepted20stream point receipt required')
        names=['origin_hours.npy','reference.npy','common_mask.npy','native_masks.npz','MOS_missing_keys.csv','benchmark_config.json']
        verify_members(source,names)
        hours=np.load(source/'origin_hours.npy',allow_pickle=False);mask=np.load(source/'common_mask.npy',allow_pickle=False)
        if len(hours)!=count or np.any(hours%24) or np.any(np.diff(hours)!=24) or mask.shape!=(count,60,7,18) or mask.dtype!=bool:raise ValueError('Exact Phase7 universe/mask')
        ix=np.searchsorted(engine.hours[role],hours)
        if np.any(ix>=len(engine.hours[role])) or not np.array_equal(engine.hours[role][ix],hours):raise ValueError('Origin alignment; no nearest match')
        pointcfg=s.read(source/'benchmark_config.json');stream=next(x for x in pointcfg['streams'] if x['model']=='Surface_L8_neighbor')
        pointname='predictions/'+Path(stream['prediction']['path']).parent.name+'.npy';verify_members(source,[pointname])
        out=folder/'data'/role;out.mkdir(parents=True)
        for name,target in [('origin_hours.npy','origin_hour.npy'),('common_mask.npy','common_mask.npy'),('reference.npy','reference.npy'),('MOS_missing_keys.csv','MOS_missing_keys.csv')]:shutil.copy2(source/name,out/target)
        for name,subfolder in [('point','inputs'),('Q_selected','predictions'),('Q_empirical','predictions'),('P_selected','predictions'),('P_empirical','predictions')]:
            relative=f'{subfolder}/{role}/{name}.npy';engine.verify(relative)
            with s.mapped(engine.root/relative) as array:s.save(out/(name+'.npy'),array[ix])
        engine.verify(f'inputs/{role}/reference.npy')
        with s.mapped(engine.root/f'inputs/{role}/reference.npy') as native,s.mapped(source/'reference.npy') as canonical:
            if not np.array_equal(native[ix],canonical):raise ValueError('Reference authority mismatch')
        with s.mapped(source/pointname) as prior,s.mapped(out/'point.npy') as actual:
            if not np.array_equal(prior,actual,equal_nan=True):raise ValueError('Selected Surface mean differs on Phase7 universe')
        with np.load(source/'native_masks.npz',allow_pickle=False) as masks:mos_missing=int((~masks['MOS_V14']).sum())
        if mos_missing!=[28588,55524][t.ROLES.index(role)] or int(mask.sum())!=receipt['common_cases']:raise ValueError('Missing/common support changed')
        q=np.load(out/'Q_selected.npy',mmap_mode='r');p=np.load(out/'P_selected.npy',mmap_mode='r')
        try:t.contract(q,p)
        finally:q._mmap.close();p._mmap.close()
        pd.DataFrame(dict(origin_hour=hours,native_origin_index=ix)).to_csv(out/'origin_mapping.csv',index=False)
        rows.append(dict(role=role,origins=count,origins_with_common_cases=int(mask.any((1,2,3)).sum()),common_target_values=int(mask.sum()),common_rain_cases=int(mask[:,:,4].sum()),MOS_missing=mos_missing,matching='PASS',scientific_evaluation='NOT_RUN_LOCAL'))
        bindings[role]=dict(point_manifest_sha256=s.sha(source/'experiment_manifest.json'),point_receipt_sha256=s.sha(source/'import_receipt.json'),transfer_manifest_sha256=s.sha(engine.root/'experiment_manifest.json'),common_mask_sha256=s.sha(source/'common_mask.npy'))
    cfg=s.config();cfg.update(id=ID,source_model=t.FINAL_M0,roles=t.ROLES,role_counts=[351,531],cohort='accepted Phase7 all20 common00Z mask; native universe retained',no_fitting=True)
    s.write(folder/'config.json',cfg);s.write(folder/'binding.json',bindings);s.csv(folder/'matching_checks.csv',rows)
    (folder/'PROTOCOL.md').write_text(PROTOCOL,encoding='utf-8')
    for name in SOURCE:
        target=folder/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(t.ROOT/name,target)
    shutil.copy2(t.ROOT/'.runtime/weather_ai_surface_l8_transfer/handoff_v1_20261124/input/requirements.txt',folder/'requirements.txt')
    s.write(folder/'input_manifest.json',dict(id=ID,files={p.relative_to(folder).as_posix():s.sha(p) for p in folder.rglob('*') if p.is_file()}))
    from training.weather_ai_surface.ai_mos_oof import archive_tree
    archive=dest/(ID+'_input.zip');archive_tree(folder,archive)
    nb=t.notebook_content(s.sha(folder/'input_manifest.json'),archive.name)
    for cell in nb['cells']:
        text=''.join(cell['source']).replace(t.ID,ID).replace('training.weather_ai_probabilistic.final_transfer','training.weather_ai_probabilistic.common_cohort').replace("args=['--root'","args=['worker','--root'").replace('weather_ai_surface_l8_transfer_results','weather_ai_probability_common_results')
        cell['source']=text.splitlines(True)
    notebook=t.ROOT/'kaggle/weather_ai/probability_common/v1/weather_ai_probability_common.ipynb';notebook.parent.mkdir(parents=True,exist_ok=True);notebook.write_text(json.dumps(nb,indent=1),encoding='utf-8')
    result=dict(status='MATCHED_CACHES_PREPARED_FOR_KAGGLE_NOT_SCORED',input_zip=str(archive),notebook=str(notebook),input_manifest_sha256=s.sha(folder/'input_manifest.json'),bytes=archive.stat().st_size,sha256=s.sha(archive),matching=rows,full_evaluation=False)
    s.write(dest/'preparation_receipt.json',result);return result


def evaluate(root,out,cfg):
    s.require_kaggle(root);tables={k:[] for k in ['quantile_metrics','probability_metrics','probability_comparison','point_metrics','rain_contingency','reliability','paired_CI','bootstrap_index','missing_metrics','non_improvements']}
    for role in t.ROLES:
        folder=root/'data'/role;load=lambda n:np.load(folder/(n+'.npy'),allow_pickle=False)
        h=load('origin_hour');y=load('reference');point=load('point');mask=load('common_mask')
        qs={n:load(n) for n in ['Q_empirical','Q_selected']};ps={n:load(n) for n in ['P_empirical','P_selected']}
        for dim,label,origins,leads,grids in s.scores.strata(h):
            for c,target in enumerate(cfg['channels']):
                truth=y[origins,leads,c,grids];valid=mask[origins,leads,c,grids];fields=dict(role=role,target=target,dimension=dim,stratum=label,unit=cfg['units'][c],universe=int(valid.size),matched=int(valid.sum()))
                for name,array in qs.items():
                    q=array[origins,leads,c,grids,:][valid]
                    metrics=s.scores.quantile_scores(q,truth[valid]) if valid.any() else dict(N=0,status='NOT_AVAILABLE_EMPTY_MATCH')
                    for field in ['pinball','strict_coverage','weak_coverage']:
                        if field in metrics:
                            values=metrics.pop(field)
                            if field=='pinball':metrics['pinball_mean']=float(np.mean(values))
                            metrics.update({field+'_'+str(a):v for a,v in zip(s.ALPHAS,values)})
                    tables['quantile_metrics'].append(dict(**fields,model=name,**metrics))
                tables['point_metrics'].append(dict(**fields,model='M0',**(s.a.v.continuous(point[origins,leads,c,grids][valid],truth[valid]) if valid.any() else dict(N=0,status='NOT_AVAILABLE'))))
            common=mask[origins,leads,4,grids];rain=y[origins,leads,4,grids]
            for q in [.1,1,5,10]:tables['rain_contingency'].append(dict(role=role,dimension=dim,stratum=label,q=q,**s.a.v.rain(point[origins,leads,4,grids][common],rain[common],q)))
            for k,event in enumerate(s.EVENTS):
                a=ps['P_selected'][origins,leads,grids,k];b=ps['P_empirical'][origins,leads,grids,k];valid=common&np.isfinite(a)&np.isfinite(b);truth=s.event(rain,event)
                fields=dict(role=role,event=event,dimension=dim,stratum=label,universe=int(common.size),common=int(common.sum()),available=int(valid.sum()),abstained_in_common=int((common&~valid).sum()))
                for name,p in [('P_empirical',b),('P_selected',a)]:
                    metric,reliability=s.scores.binary_scores(p[valid],truth[valid]) if valid.any() else (dict(N=0,Brier=None,ECE=None,status='NOT_AVAILABLE'),[])
                    tables['probability_metrics'].append(dict(**fields,model=name,**metric));tables['reliability'].extend(dict(**fields,model=name,**r) for r in reliability)
                    for metric_name in ['ROC_AUC','AP']:
                        if valid.any() and metric.get(metric_name) is None:tables['missing_metrics'].append(dict(**fields,model=name,metric=metric_name,reason='single_class_or_no_positive',status='NOT_AVAILABLE'))
                if valid.any():
                    bs=float(np.mean((a[valid]-truth[valid])**2));b0=float(np.mean((b[valid]-truth[valid])**2))
                    tables['probability_comparison'].append(dict(**fields,Brier=bs,baseline_Brier=b0,Brier_delta=bs-b0,Brier_skill=1-bs/b0 if b0 else None))
                    if not b0:tables['missing_metrics'].append(dict(**fields,metric='Brier_skill',reason='zero_baseline_denominator',status='NOT_AVAILABLE'))
                    if bs>b0:tables['non_improvements'].append(dict(**fields,metric='Brier',delta=bs-b0))
                else:tables['missing_metrics'].append(dict(**fields,metric='probability',reason='frozen_abstention_or_no_common_cases',status='NOT_AVAILABLE'))
        for group,(lo,hi) in s.a.e.GROUPS.items():
            for c,target in enumerate(cfg['channels']):
                valid=mask[:,lo:hi,c];truth=y[:,lo:hi,c];loss=[s.pinball(q[:,lo:hi,c],truth).mean(-1) for q in [qs['Q_selected'],qs['Q_empirical']]]
                sums=np.c_[valid.sum((1,2)),np.where(valid,loss[0],0).sum((1,2)),np.where(valid,loss[1],0).sum((1,2))]
                s.save_blocks(h,sums,out,cfg,tables,dict(role=role,metric='pinball',target=target,group=group))
            for k,event in enumerate(s.EVENTS):
                a=ps['P_selected'][:,lo:hi,:,k];b=ps['P_empirical'][:,lo:hi,:,k];valid=mask[:,lo:hi,4]&np.isfinite(a)&np.isfinite(b);truth=s.event(y[:,lo:hi,4],event)
                sums=np.c_[valid.sum((1,2)),np.where(valid,(a-truth)**2,0).sum((1,2)),np.where(valid,(b-truth)**2,0).sum((1,2))]
                s.save_blocks(h,sums,out,cfg,tables,dict(role=role,metric='Brier',target=event,group=group))
    q=pd.DataFrame(tables['quantile_metrics']);keys=['role','target','dimension','stratum']
    a=q[q.model=='Q_selected'].set_index(keys);b=q[q.model=='Q_empirical'].set_index(keys)
    for key,row in a.iterrows():
        if row.get('pinball_mean',np.nan)>b.loc[key,'pinball_mean']:tables['non_improvements'].append(dict(zip(keys,key),metric='pinball',delta=row.pinball_mean-b.loc[key,'pinball_mean']))
    for name,rows in tables.items():s.csv(out/(name+'.csv'),rows or [dict(status='NOT_AVAILABLE',reason='no applicable rows')])
    render(out,cfg)


def render(out,cfg):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    q=pd.read_csv(out/'quantile_metrics.csv',low_memory=False);p=pd.read_csv(out/'reliability.csv',low_memory=False);index=[]
    for role in t.ROLES:
        fig,axes=plt.subplots(2,4,figsize=(14,7));axes=axes.ravel()
        for c,target in enumerate(cfg['channels']):
            for name in ['Q_empirical','Q_selected']:
                d=q[(q.role==role)&(q.target==target)&(q.dimension=='lead')&(q.model==name)];axes[c].plot(d.stratum.astype(int),d.pinball_mean,label=name)
            axes[c].set(title=target,xlabel='Lead(h)',ylabel='Pinball '+cfg['units'][c]);axes[c].legend(fontsize=7)
        axes[-1].axis('off');fig.suptitle('Phase7 common00Z '+role+' | exposed; matched masks');fig.tight_layout()
        path=out/'figures'/('pinball_'+role+'.png');path.parent.mkdir(exist_ok=True);fig.savefig(path,dpi=300);plt.close(fig)
        index.append(dict(path=path.relative_to(out).as_posix(),source='quantile_metrics.csv',source_sha256=s.sha(out/'quantile_metrics.csv'),dpi=300,caption='Selected vs frozen empirical baseline on exact all20 mask,not20probability streams'))
        fig,axes=plt.subplots(1,5,figsize=(16,3.5))
        for k,event in enumerate(s.EVENTS):
            d=p[(p.role==role)&(p.event==event)&(p.model=='P_selected')&(p.dimension=='lead_group')]
            for group,g in d.groupby('stratum'):axes[k].plot(g.mean_probability,g.event_frequency,marker='o',label=group)
            axes[k].plot([0,1],[0,1],'--',color='gray');axes[k].set(title=event,xlabel='Probability',ylabel='Observed frequency');axes[k].legend(fontsize=6)
        fig.suptitle(role+' | common rain cases; ge10 abstention preserved');fig.tight_layout();path=out/'figures'/('reliability_'+role+'.png');fig.savefig(path,dpi=300);plt.close(fig)
        index.append(dict(path=path.relative_to(out).as_posix(),source='reliability.csv',source_sha256=s.sha(out/'reliability.csv'),dpi=300,caption='Fixed10-bin matched reliability; missing probabilities excluded with explicit counts'))
    s.csv(out/'figure_index.csv',index)


def software_tests(root):
    import subprocess
    return subprocess.run([sys.executable,'-m','pytest','-q','tests/test_forecast_pipeline.py'],cwd=root,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)


def worker(root,run_id,stage,checkpoint=None):
    from pipelines.weather import surface_artifacts as transport
    from training.weather_ai_probabilistic.final_transfer import _link_or_copy
    from training.weather_ai_surface.ai_mos_oof import archive_tree
    root=Path(root);s.require_kaggle(root);s.a.verify_files(root);cfg=s.read(root/'config.json');out=root/'runs'/run_id
    if not run_id.startswith(ID+'_') or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-' for c in run_id):raise ValueError('Run identity')
    if stage=='restore':return transport.restore_checkpoint(checkpoint,out,input_manifest=root/'input_manifest.json',config=root/'config.json')
    if stage=='checkpoint':return transport.checkpoint(out,checkpoint,input_manifest=root/'input_manifest.json',config=root/'config.json')
    if stage=='package':s.a.verify_files(out,'experiment_manifest.json');return archive_tree(out,root.parent/'weather_ai_probability_common_results.zip')
    if stage not in ['preflight','evaluate','seal']:raise ValueError('No model execution stages')
    out.mkdir(parents=True,exist_ok=True)
    if (out/'experiment_manifest.json').exists():s.a.verify_files(out,'experiment_manifest.json');return
    if s.a.check_commit(out,stage):return
    previous={'evaluate':'preflight','seal':'evaluate'}
    if stage in previous and not s.a.check_commit(out,previous[stage]):raise ValueError('Missing preceding commit')
    started=time.perf_counter()
    try:
        s.budget(root)
        if stage=='preflight':
            import psutil
            resources=dict(available_ram=psutil.virtual_memory().available,free_disk=shutil.disk_usage(root).free,required_ram=8*2**30,required_disk=2*2**30,actual_peak=None)
            if resources['available_ram']<resources['required_ram'] or resources['free_disk']<resources['required_disk']:raise s.a.e.Pause('Resources insufficient;checkpoint,no scope reduction')
            s.write(out/'resources.json',resources)
            result=software_tests(root)
            (out/'test_log.txt').write_text(result.stdout,encoding='utf-8');print(result.stdout,flush=True)
            if result.returncode:raise RuntimeError('Fixture tests failed')
            shutil.copytree(root/'data',out/'data',copy_function=_link_or_copy)
            for name in ['config.json','binding.json','matching_checks.csv','PROTOCOL.md','input_manifest.json']:shutil.copy2(root/name,out/name)
            for name in SOURCE+['requirements.txt']:
                target=out/'sources'/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/name,target)
            s.write(out/'preflight.json',dict(input_sha256=s.sha(root/'input_manifest.json'),config_sha256=s.sha(root/'config.json')))
            import platform,importlib.metadata
            s.write(out/'environment.json',dict(python=sys.version,platform=platform.platform(),packages={n:importlib.metadata.version(n) for n in ['numpy','pandas','scipy','matplotlib']},execution='Kaggle cached-only common-cohort metrics;no model fitting/inference'))
        elif stage=='evaluate':evaluate(root,out,cfg)
        else:
            s.write(out/'scientific_receipt.json',dict(status='PROBABILITY_COMMON_EVALUATED_PENDING_IMPORT',input_manifest_sha256=s.sha(root/'input_manifest.json'),run_id=run_id,training=False,inference=False,selection=False,CRPS=None,full_Phase7_complete=False,operational=False))
            (out/'methods_report.md').write_text(PROTOCOL,encoding='utf-8')
            (out/'results_report.md').write_text('EXPERIMENTAL common00Z probability component. See all proper scores,regressions,availability and nominal CIs. Not a blind test or full20probability/operational acceptance.',encoding='utf-8')
        s.write(out/'runtime'/f'{stage}.json',dict(seconds=time.perf_counter()-started));s.a.commit(out,stage)
        if stage=='seal':s.write(out/'experiment_manifest.json',dict(id=ID,files={p.relative_to(out).as_posix():s.sha(p) for p in out.rglob('*') if p.is_file()}))
    except BaseException as ex:s.write(out/'failures'/f'{time.time_ns()}.json',dict(stage=stage,type=type(ex).__name__,message=str(ex)));raise


def import_result(archive,checksum,trusted,pin,destination=None,execute=False):
    from pipelines.weather.surface_artifacts import extract_verified
    archive=Path(archive);trusted=Path(trusted);side=s.read(checksum)
    if s.sha(archive)!=side['sha256'] or archive.stat().st_size!=side['bytes'] or s.sha(trusted/'input_manifest.json')!=pin:raise ValueError('ZIP/input checksum')
    s.a.verify_files(trusted);t.mos.check_production_guard()
    with tempfile.TemporaryDirectory(prefix='probability_common_import_') as tmp:
        out=Path(tmp)/'result';extract_verified(archive,out);receipt=s.read(out/'scientific_receipt.json')
        if receipt['input_manifest_sha256']!=pin or receipt['status']!='PROBABILITY_COMMON_EVALUATED_PENDING_IMPORT' or any(receipt[k] for k in ['training','inference','selection','operational']):raise ValueError('Scientific result binding')
        for name in ['config.json','binding.json','matching_checks.csv','PROTOCOL.md','input_manifest.json']:
            if s.sha(out/name)!=s.sha(trusted/name):raise ValueError('Frozen input altered')
        for path in (trusted/'data').rglob('*'):
            if path.is_file() and s.sha(path)!=s.sha(out/path.relative_to(trusted)):raise ValueError('Aligned cache/mask altered')
        for name in SOURCE+['requirements.txt']:
            if s.sha(out/'sources'/name)!=s.sha(trusted/name):raise ValueError('Source changed')
        if execute:
            if destination is None or Path(destination).exists():raise ValueError('Fresh destination required')
            shutil.copytree(out,destination)
    result=dict(status='PROBABILITY_COMMON_IMPORTED_CACHED_IDENTITY_VERIFIED' if execute else 'DRY_RUN_PASS',imported=execute,cleanup='PASS',production_guard=t.mos.check_production_guard(),full_metric_recomputation=False,operational=False)
    if execute:s.write(Path(destination)/'import_receipt.json',result)
    return result


def main():
    parser=argparse.ArgumentParser();sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('prepare');p.add_argument('--destination',type=Path,required=True)
    p=sub.add_parser('worker');p.add_argument('--root',type=Path,required=True);p.add_argument('--run-id',required=True);p.add_argument('--stage',required=True);p.add_argument('--checkpoint',type=Path)
    p=sub.add_parser('import');p.add_argument('--archive',type=Path,required=True);p.add_argument('--checksum',type=Path,required=True);p.add_argument('--trusted-input-dir',type=Path,required=True);p.add_argument('--input-sha256',required=True);p.add_argument('--destination',type=Path);p.add_argument('--execute-import',action='store_true')
    a=parser.parse_args()
    try:
        if a.command=='prepare':print(json.dumps(prepare(a.destination),indent=2))
        elif a.command=='worker':worker(a.root,a.run_id,a.stage,a.checkpoint)
        else:print(json.dumps(import_result(a.archive,a.checksum,a.trusted_input_dir,a.input_sha256,a.destination,a.execute_import),indent=2))
    except s.a.e.Pause as exc:print(str(exc),flush=True);raise SystemExit(75)


if __name__=='__main__':main()
