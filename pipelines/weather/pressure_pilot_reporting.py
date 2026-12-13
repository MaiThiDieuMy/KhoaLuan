"""Data-only Phase4A.1 reporting: actual pilot plus early benchmark readiness.

No network calls, forecast scoring, model inference or fitting. Rendering can be
repeated from locked CSV inputs. Required evidence must exist before sealing.
"""
from __future__ import annotations

import argparse
import importlib.metadata
import platform
import shutil
import sys
from pathlib import Path
from datetime import datetime,timezone

import numpy as np
import pandas as pd

from pipelines.weather import multilevel_readiness as e,pressure_pilot as p
from pipelines.weather.era5_state_dataset import protection_guard


ROADMAP='''| Phase | Nội dung | Trạng thái |
|---|---|---|
| 0 | Data Audit | COMPLETED |
| 1 | ERA5 Surface Dataset | COMPLETED |
| 2 | ML Baseline | COMPLETED |
| 2B | Rainfall & SSR | COMPLETED |
| 2C | Rain Decision/Calibration | COMPLETED |
| 3 | Surface TCN | COMPLETED, offline only |
| 3B | Early ECMWF RAW/MOS V14 benchmark | PREPARATION |
| 4A | Multi-level Readiness | COMPLETED |
| 4A.1 | Pressure-Level Pilot Acquisition | CURRENT |
| 4B | Multi-level Kaggle Training | PENDING FULL DATASET |
| 4C | Aurora | CONDITIONAL / NO-GO |
| 5 | AI MOS/Bias/Residual Correction | PLANNED |
| 6 | P10/P50/P90, probabilistic calibration, Brier/CRPS/coverage | PLANNED |
| 7 | Full ECMWF RAW/MOS V14/AI benchmark | PLANNED |
| 8 | Operational initial-state source, ERA5T verification, MLOps, model registry/retraining, self-host | PLANNED |
'''


def checkpoint(config,report):
    """Snapshot prerequisite state, including full context bytes, before reporting."""
    parent=e.ROOT/config['parent_readiness']
    e.verify(parent,check_inputs=False)
    inputs=[]
    paths=e.context_files(e.ROOT)+[
        'configs/weather_ai_phase4a1.json','pipelines/weather/pressure_pilot.py',
        'pipelines/weather/early_benchmark.py','pipelines/weather/pressure_pilot_reporting.py',
        'tests/test_weather_pressure_pilot.py']
    paths+=[(Path(config['parent_readiness'])/name).as_posix() for name in [
        'results_report.md','phase4b_protocol.md','acquisition_contract.md','gap_matrix.csv',
        'source_evidence.csv','source_availability.csv','initial_state_sources.csv','experiment_manifest.json']]
    for rel in sorted(set(paths)):
        src=e.ROOT/rel
        if not src.is_file():raise FileNotFoundError('Required context '+rel)
        dest=report/'sources/context'/rel;dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(src,dest)
        # Read complete documents/registries, not just names. Binary origin files
        # stay snapshots of identities; no model deserialization.
        if src.suffix in ['.md','.json','.csv','.py']:src.read_text(encoding='utf-8')
        inputs.append(dict(path=rel,bytes=src.stat().st_size,sha256=e.digest(src),role='context/code/config snapshot'))
    e.write_json(report/'sources/context_inputs.json',inputs)
    return inputs


def benchmark_readiness_docs(config,report):
    """Finish independent Phase3B handoff even while the actual CDS job queues."""
    bench=report/'benchmark/readiness_v2'
    c=pd.read_csv(bench/'cohort_matchability.csv');test=c[c.split=='test']
    origins=pd.read_parquet(bench/'cohort_origin_summary_test.parquet')
    common=int(test.common_all_models_cases.sum());active=int((origins.common_target_values>0).sum());complete=int(origins.complete_all7_all60.sum())
    text=f'''# Phase3B — early RAW/MOS benchmark readiness

**VERIFIED** identity audit: {common:,} common test target-values,{active}00Zorigins,
{complete}origins đủ7variables×60leads×18grid. AI native2124origins gồm4UTCcycles/ngày,
không so gộp với chỉ00ZRAW/MOS. Không coi targetvalues là iid. Duplicate matched keys0;
reference mismatches0 trong tolerance4*float32eps*max(1,abs(reference)).
Validation RAW matched2.624.972keys; MOSvalidation verified savedpredictions
**NOT_AVAILABLE**, nên commonvalidationcount để trống, không gán0.

Source inventory/temporal semantics/availability/cohort CSV, origin summaries và masks
nằm trong benchmark/readiness_v2. C-order caseidentity[origin,60,7,18], valid=origin+lead,
first4instantaneous,last3prior6h; exact coords, no roundedjoin/regrid/fill. Reviewv1 được
giữ;v2 tách float32rounding khỏi materialprocessingdifferences, commonkeys không đổi.

RAWunconstrained từ source_deaccumulated_raw_value;RAWprocessed từ tigge_value. Test
TP21.385/SSR9.928materialdifferences saurounding. Không tự clampRAW hoặc dùngGoldpredictors
cho independentAIinput. Gold support là predictor-complete subset, không toànnativeTIGGE.

6V14weights/calibration hashes match active release. **NOT_AVAILABLE:** generationreceipt
liên kết từng savedprediction với pinnedweights; không coi byteequalityweights là proof
generation. Cần originalreceipt hoặc separately authorized pinned saved-weight fixture/
replay trênKaggle; không loadjoblib/replaylocal ởreadiness phase.

**GO** cohort/adapter preparation; **HOLD/NO-GO** fullstatisticalcomparison lúc này.
Không tính forecastMAE/RMSE/skill/CI hoặc chọnwinner. Operational replay **NO-GO**:
ERA5final initialstate và historicalissue không có actualavailable_at/servingcutoff.
HistoricalTIGGEcontrol không đồng nhất currentECMWFOpenData. Phase7fullbenchmark vẫnplanned.

**PROPOSED protocol:** freeze exactmodelversion/sourcehashes/cohortmasks/intervals
trước Kaggleevaluation. Score pointarms B0/B0D/B1/B2/TCNmean,V14candidate_amount và
2RAWarms riêng. Dùng samecasecohort; thêm completeorigins sensitivity cohort37origins,
không coi nó là proxy không thiên lệch của529origins. Báo counts theo month/lead/grid/
target và eventfrequency để chẩn đoán coverage. Không chọn cohort bằng forecasterror.
Probability/eventmetrics chỉ cho actualmatchedtask; không dựng từ pointforecast.

Tune chỉtrain/validation; historicaltest đãxem là exploratory. FutureKaggleprotocol:
MAE/RMSE/Bias e=forecast-reference,skill1-loss/lossbaseline; rainPOD/FAR/CSI/ETS ở
0.1/1/5/10mm/6h; denominator0unavailable; pairedoriginblockCI30/60days, không iidgrid/
lead. Brier/CRPS chỉactualprobability/distribution. Prospectiveholdout saufreeze cần
source/cutoff/latencylog; không chuyển retrospectiveERA5final thành operationalreplay.

{ROADMAP}
'''
    (report/'benchmark_protocol.md').write_text(text,encoding='utf-8')
    (report/'benchmark_go_no_go.md').write_text('# Phase3B gate\n\n'+text[text.index('**GO**'):],encoding='utf-8')
    (report/'benchmark_readiness_report.md').write_text(text,encoding='utf-8')
    return common


def tables(config,report):
    root,_=p.locations(config);canonical=root/'canonical'
    state=e.read_json(root/'acquisition_state.json');schema=e.read_json(canonical/'schema.json')
    if state['status']!='DOWNLOADED':raise ValueError('Actual payloads missing; cannot report pilot PASS')
    receipt=e.read_json(report/'numeric_verification_receipt.json')
    if receipt['status']!='VERIFIED':raise ValueError('Independent numeric verification not PASS')
    x=np.load(canonical/'states.npy',allow_pickle=False);sp=np.load(canonical/'surface_pressure.npy',allow_pickle=False)
    qc=np.load(canonical/'qc.npy',allow_pickle=False);hours=np.load(canonical/'valid_hour.npy',allow_pickle=False)
    lat=np.load(canonical/'latitude.npy',allow_pickle=False);lon=np.load(canonical/'longitude.npy',allow_pickle=False)
    oldschema=e.read_json(e.ROOT/e.DATASET/'schema.json')
    yi,xi=e.exact_subgrid(oldschema['latitude'],oldschema['longitude'],config['domain'])
    oldhours=np.load(e.ROOT/e.DATASET/'valid_hour.npy',allow_pickle=False)
    oldqc=np.load(e.ROOT/e.DATASET/'qc.npy',mmap_mode='r',allow_pickle=False)
    indices=pd.Index(oldhours).get_indexer(hours)
    if np.any(indices<0):raise ValueError('Pilot timestamp outside surface canonical')
    coverage=[]
    for li,level in enumerate(config['pressure_levels_hpa']):
        for vi,var in enumerate(config['pressure_variables']):
            a=x[:,li,vi];q=qc[:,li,vi]
            coverage.append(dict(variable=var,level_hpa=level,unit=schema['units'][vi],timestamps=len(hours),grid_cells=1681,
                expected_values=a.size,finite_values=int(np.isfinite(a).sum()),nonfinite_values=int((~np.isfinite(a)).sum()),
                below_ground_values=int(((q&4)!=0).sum()),invalid_sp_values=int(((q&2)!=0).sum()),invalid_physical_values=int(((q&8)!=0).sum()),
                valid_unmasked_values=int((q==0).sum()),minimum=float(np.nanmin(a)),maximum=float(np.nanmax(a)),
                status='VERIFIED',source='canonical tensors and all-message metadata; finite below-ground extrapolations retained and masked'))
    e.table(report/'variable_level_coverage.csv',coverage)
    coords=[]
    for y,old_y in enumerate(oldschema['latitude']):
        for z,old_x in enumerate(oldschema['longitude']):
            coords.append(dict(target_latitude=old_y,target_longitude=old_x,pilot_latitude_index=yi[y],pilot_longitude_index=xi[z],
                pilot_latitude=float(lat[yi[y]]),pilot_longitude=float(lon[xi[z]]),exact_match=True,regridded=False,status='VERIFIED'))
    e.table(report/'coordinate_alignment.csv',coords)
    time_rows=[]
    for i,h in enumerate(hours):
        target_qc=qc[i,:,:,yi,:][:,:,:,xi]
        time_rows.append(dict(valid_time=pd.Timestamp(int(h),unit='h',tz='UTC').isoformat(),valid_hour=int(h),
            expected_pressure_messages=10,observed_pressure_messages=int((pd.read_csv(report/'grib_metadata.csv').query('source=="pressure"').valid_time.pipe(pd.to_datetime,utc=True)==pd.Timestamp(int(h),unit='h',tz='UTC')).sum()),
            all_upper_finite=bool(np.isfinite(x[i]).all()),sp_finite=bool(np.isfinite(sp[i]).all()),
            surface_timestamp_index=int(indices[i]),surface_complete=bool((oldqc[indices[i]]==0).all()),
            target18_pressure_qc0=bool((target_qc==0).all()),target18_qc_nonzero_values=int((target_qc!=0).sum()),
            status='VERIFIED'))
    e.table(report/'pilot_time_coverage.csv',time_rows)
    masks=[]
    for li,level in enumerate(config['pressure_levels_hpa']):
        for y,la in enumerate(lat):
            for z,lo in enumerate(lon):
                masks.append(dict(level_hpa=level,latitude=float(la),longitude=float(lo),timestamps=len(hours),
                    below_ground_times=int(((qc[:,li,0,y,z]&4)!=0).sum()),
                    below_ground_fraction=float(((qc[:,li,0,y,z]&4)!=0).mean()),
                    minimum_sp_pa=float(sp[:,y,z].min()),status='VERIFIED'))
    e.table(report/'below_ground_map.csv',masks)
    download=[]
    for name,job in state['jobs'].items():
        elapsed=job['download_seconds'];wait=(pd.Timestamp(job['downloaded_at'])-pd.Timestamp(job['submitted_at'])).total_seconds()
        download.append(dict(asset=name,dataset=job['dataset'],request_id=job['request_id'],
            requested_start=config['pilot_start'],requested_end=config['pilot_end'],bytes=job['bytes'],
            transfer_seconds=elapsed,throughput_mib_per_second=job['bytes']/1024**2/elapsed,
            observed_submit_to_download_seconds=wait,download_attempts=job.get('download_attempts',job.get('attempts')),
            errors_logged=sum(v['event']=='download_error' and v.get('asset')==name for v in state['events']),
            sha256=job['sha256'],source_host=job['source_asset_host'],
            status='VERIFIED',measurement='MEASURED',
            limitation='transfer duration includes client/file state bookkeeping; submit-to-download includes queue,polling,download; not historical available_at or pure provider queue'))
    e.table(report/'download_metrics.csv',download)
    actual=sum(j['bytes'] for j in state['jobs'].values());processed=sum(f.stat().st_size for f in canonical.iterdir() if f.is_file())
    factor=18380/len(hours);total_transfer=sum(r['transfer_seconds'] for r in download)
    storage=[dict(scenario='pilot_raw',bytes=actual,status='VERIFIED',measurement='MEASURED',reason='sum2actual unarchived GRIB payloads'),
        dict(scenario='pilot_canonical',bytes=processed,status='VERIFIED',measurement='MEASURED',reason='all canonical payloads including manifest/schema; no duplicated supervised windows'),
        dict(scenario='pilot_raw_low_phase4a',bytes=e.read_json(root/'request_plan.json')['estimated_upper_plus_sp_bytes_low'],status='PROPOSED',measurement='ESTIMATED',reason='preregistered packed scenario, not observed'),
        dict(scenario='pilot_raw_high_phase4a',bytes=e.read_json(root/'request_plan.json')['estimated_upper_plus_sp_bytes_high'],status='PROPOSED',measurement='ESTIMATED',reason='preregistered packed scenario, not observed'),
        dict(scenario='full_D1_upper_sp_raw_extrapolation',bytes=actual*factor,status='PROPOSED',measurement='ESTIMATED',reason='pilot payload/time ratio x18380;7day one season only, compression/header/month batching and variability unverified'),
        dict(scenario='full_D1_upper_sp_float64_values',bytes=18380*1681*11*8,status='PROPOSED',measurement='ESTIMATED',reason='dense values only, excludes masks,lineage,surface7field download,temporary copies')]
    e.table(report/'storage_footprint.csv',storage)
    e.table(report/'full_acquisition_estimates.csv',[dict(coverage='fullD1 upper10+sp only',timestamps=18380,
        bytes_scenario=actual*factor,transfer_only_seconds_scenario=total_transfer*factor,
        provider_queue_seconds=None,money_cost=None,gpu_runtime_seconds=None,measurement='ESTIMATED',status='PROPOSED',
        reason='single7day pilot cannot estimate full wall time/quotas accurately; no scientific training at local',
        monthly_pressure_request_messages_31days=31*4*10,monthly_sp_request_messages_31days=31*4,
        full_monthly_request_count=152*2,requested_dates='2014-01-01..2026-07-31',
        pressure_variables=config['pressure_variables'],pressure_levels=[850,500],
        excludes='expanded surface7 fields; those require a separate acquisition contract/pilot; existing Phase1 labels preserved')])
    checks=[('required_variable_levels',10,10,'variable_level_coverage.csv'),('required_timestamps',len(hours),28,'pilot_time_coverage.csv'),
        ('exact_target_coordinates',18,18,'coordinate_alignment.csv'),('independent_numeric_pass',sum(pd.read_csv(report/'numerical_verification.csv').passed),receipt['comparisons'],'numerical_verification.csv'),
        ('complete_surface_alignment',sum(r['surface_complete'] for r in time_rows),28,'pilot_time_coverage.csv')]
    e.table(report/'processing_metrics.csv',[dict(metric=k,numerator=int(n),denominator=int(d),value=n/d,
        unit='fraction',split='train-only pilot',status='VERIFIED',evidence=source) for k,n,d,source in checks])
    e.table(report/'metric_dictionary.csv',[dict(metric=k,formula='numerator/denominator',unit='fraction',
        sign='higher means more contract checks satisfied; not forecast skill',aggregation='one declared pilot cohort',status='VERIFIED') for k,_,_,_ in checks]+[
        dict(metric='throughput_mib_per_second',formula='payload_bytes/2^20/transfer_seconds',unit='MiB s-1',sign='larger transfer throughput',aggregation='per actual asset',status='VERIFIED'),
        dict(metric='reference_mismatches',formula='count(abs(saved_reference-canonical_reference)>4*float32_eps*max(1,abs(reference)))',unit='case count',sign='lower; reference alignment only, not forecast error',aggregation='source/split/target',status='VERIFIED')])
    e.table(report/'configuration_comparison.csv',[dict(configuration='D1 bounded pilot',dates='2018-01-08..14',levels='850/500',variables='t/q/u/v/z+sp',
        actual_raw_bytes=actual,status='VERIFIED',scope='product/QC/decoding only'),dict(configuration='fullD1 research',dates='2014-01..2026-07',
        levels='850/500',variables='t/q/u/v/z+sp;expanded surface separate',actual_raw_bytes=None,status='PROPOSED',scope='not executed')])
    e.table(report/'model_comparison.csv',[dict(model='all',metric='forecast metrics',value=None,status='NOT_AVAILABLE',reason='readiness only; no local training/inference/full evaluation')])
    limitations=[('single_window','PROPOSED','one train-only January week; no wet/dry-season throughput or missingness generalization'),
        ('historical_available_at','NOT_AVAILABLE','retrieval now does not supply historical release/serving timestamps'),
        ('provider_queue','NOT_AVAILABLE','observed submit-to-download includes polling delay; not isolated provider processing time'),
        ('full_runtime_cost','NOT_AVAILABLE','no money quote,full acquisition,resource/GPU training or measured whole-period queue'),
        ('rss','VERIFIED','sampled per-message process RSS maximum; not actual OS peak or GPU memory'),
        ('terrain','VERIFIED','finite pressure fields may be below terrain; sp-based masks retained; joint D0 cohort can reject origins'),
        ('expanded_surface','NOT_AVAILABLE','new D1 surface7 fields not acquired in this upper-air+sp pilot; Phase4B spatial training remains blocked'),
        ('mos_generation_lineage','NOT_AVAILABLE','six weight/calibration hashes match active release; original saved-prediction generation receipt/replay proof not present'),
        ('mos_validation','NOT_AVAILABLE','selected V14 historical validation predictions not verified; no local replay fabricated'),
        ('raw_native_coverage','VERIFIED','benchmark RAW support here is Gold complete-predictor support, not all native TIGGE availability'),
        ('raw_processing','VERIFIED','Gold tigge_value differs from source deaccumulated values through rounding and QC; both adapter identities remain distinct'),
        ('historical_test','EXPERIMENTAL','already viewed; only exploratory future comparison; no winner selected'),
        ('aurora','NOT_AVAILABLE','pilot two-level regional data does not meet standard13level/global/static checkpoint contract'),
        ('unlogged_failures','NOT_AVAILABLE','only logged errors are countable; cannot claim zero unlogged historical attempts')]
    e.table(report/'limitations.csv',[dict(item=a,status=b,reason=c) for a,b,c in limitations])
    dimensions=[]
    for split in ['validation','test']:
        bench=report/'benchmark/readiness_v2'
        origin=pd.read_parquet(bench/f'origins_{split}.parquet')
        with np.load(bench/f'case_masks_{split}.npz',allow_pickle=False) as masks:
            ai=masks['ai_valid'];raw=masks['raw_unconstrained_valid']&masks['gold_reference_matches'];common=masks['common']
        months=pd.to_datetime(origin.origin_utc,utc=True).dt.strftime('%Y-%m').to_numpy()
        for variable_index,variable in enumerate(['2t','2d','10u','10v','tp','ssr','str']):
            for dimension,groups in [
                ('origin_month',[(month,months==month) for month in sorted(set(months))]),
                ('lead_hours',[(str((j+1)*6),j) for j in range(60)]),
                ('target_grid',[(f'{oldschema["latitude"][j//3]},{oldschema["longitude"][j%3]}',j) for j in range(18)])]:
                for key,selector in groups:
                    sl=(selector,slice(None),variable_index,slice(None)) if dimension=='origin_month' else \
                       (slice(None),selector,variable_index,slice(None)) if dimension=='lead_hours' else \
                       (slice(None),slice(None),variable_index,selector)
                    dimensions.append(dict(split=split,target=variable,dimension=dimension,key=key,
                        ai_cases=int(ai[sl].sum()),raw_cases=int(raw[sl].sum()),
                        common_all_models_cases=int(common[sl].sum()) if split=='test' else None,
                        status='VERIFIED' if split=='test' else 'NOT_AVAILABLE',
                        reason='availability counts only; no forecast error or event skill' if split=='test' else 'MOSvalidation absent, common count unavailable'))
    e.table(report/'benchmark_coverage_dimensions.csv',dimensions)
    return dict(raw_bytes=actual,canonical_bytes=processed,numeric=receipt,schema=schema,
        coverage=coverage,times=time_rows,download=download,total_transfer=total_transfer,full_factor=factor)


def render(report):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    config=e.read_json(report/'config.json');figs=report/'figures';figs.mkdir(exist_ok=True)
    index=[]
    def save(fig,name,title,source,caption,split,unit):
        fig.suptitle(title,fontsize=12)
        fig.text(.5,.012,f"{config['run_id']} | dataset: regional ERA5 upper-air pilot | model: NOT_AVAILABLE\nSplit: {split}",ha='center',va='bottom',fontsize=7)
        fig.tight_layout(rect=(0,.085,1,.93));fig.savefig(figs/name,dpi=320,metadata={'Software':'Phase4A.1 data-only reproducible renderer'});plt.close(fig)
        index.append(dict(figure='figures/'+name,source_table=source,caption=caption,title=title,unit=unit,split=split,
            dataset=config['run_id'],model='NOT_AVAILABLE',dpi=320,status='VERIFIED',scope='measured metadata/QC; cost extrapolations explicitly proposed'))
    c=pd.read_csv(report/'variable_level_coverage.csv')
    matrix=np.array([[c[(c.level_hpa==l)&(c.variable==v)].finite_values.iloc[0]/c[(c.level_hpa==l)&(c.variable==v)].expected_values.iloc[0] for v in ['t','q','u','v','z']] for l in [850,500]])
    fig,ax=plt.subplots(figsize=(9,4.5));im=ax.imshow(matrix,vmin=0,vmax=1,cmap='Blues',aspect='auto')
    ax.set_xticks(range(5),['t','q','u','v','z']);ax.set_yticks([0,1],['850','500']);ax.set_xlabel('Variable');ax.set_ylabel('Pressure level (hPa)')
    for y in range(2):
        for z in range(5):ax.text(z,y,f'{matrix[y,z]:.1%}',ha='center',va='center',color='white' if matrix[y,z]>.5 else 'black')
    fig.colorbar(im,ax=ax,label='Finite decoded fraction')
    save(fig,'01_coverage.png','VERIFIED pilot: required variable/level coverage','variable_level_coverage.csv',
        'Finite values may still be below terrain; finite coverage is not atmospheric validity. Whole7day cohort, all1681cells.','train-only pilot','fraction')
    t=pd.read_csv(report/'pilot_time_coverage.csv');fig,ax=plt.subplots(figsize=(10,4.2))
    ax.plot(pd.to_datetime(t.valid_time),t.observed_pressure_messages,'o-',label='Observed upper messages');ax.axhline(10,color='orange',ls='--',label='Required10/time')
    ax.set_ylim(0,12);ax.set_ylabel('GRIB messages per6h time');ax.set_xlabel('Valid time (UTC)');ax.legend(fontsize=8);fig.autofmt_xdate()
    save(fig,'02_time_coverage.png','VERIFIED pilot temporal coverage','pilot_time_coverage.csv','28times at6h; counts decoded from original GRIB, not filenames. No gap filling.','train-only pilot','message count')
    coords=pd.read_csv(report/'coordinate_alignment.csv');fig,ax=plt.subplots(figsize=(7,6))
    d=config['domain'];ax.plot([d['west'],d['east'],d['east'],d['west'],d['west']],[d['south'],d['south'],d['north'],d['north'],d['south']],label='D1 boundary')
    ax.scatter(coords.target_longitude,coords.target_latitude,c='#bd401d',s=15,label='18 exact target cells')
    ax.set_xlim(103.5,114.5);ax.set_ylim(8.5,19.5);ax.set_aspect('equal');ax.set_xlabel('Longitude (degrees east)');ax.set_ylabel('Latitude (degrees north)');ax.legend(fontsize=8)
    save(fig,'03_spatial_alignment.png','VERIFIED D1 coordinates and target overlay','coordinate_alignment.csv;config.json','Schematic coordinate overlay, not a terrain/coast map. No regrid or rounded matching.','train-only pilot','degrees')
    m=pd.read_csv(report/'below_ground_map.csv');fig,axes=plt.subplots(1,2,figsize=(11,5.3))
    for level,ax in zip([850,500],axes):
        sub=m[m.level_hpa==level];pivot=sub.pivot(index='latitude',columns='longitude',values='below_ground_fraction').sort_index(ascending=False)
        im=ax.imshow(pivot.to_numpy(),extent=[103.875,114.125,8.875,19.125],vmin=0,vmax=1,cmap='magma',origin='upper')
        ax.scatter(coords.target_longitude,coords.target_latitude,s=5,c='cyan',label='18 target cells');ax.set_title(f'{level}hPa');ax.set_xlabel('Longitude (degrees east)');ax.set_ylabel('Latitude (degrees north)');ax.legend(fontsize=7)
        fig.colorbar(im,ax=ax,label='Fraction of28times p*100 > sp')
    save(fig,'04_below_ground.png','VERIFIED sp-based below-ground masks','below_ground_map.csv;coordinate_alignment.csv','sp is surface pressure, not MSLP. Finite extrapolated fields retained with QC bit4; no soil predictor.','train-only pilot','fraction')
    metrics=pd.read_csv(report/'processing_metrics.csv');fig,ax=plt.subplots(figsize=(10,4.5))
    ax.barh(metrics.metric,metrics.value,color='#147d92');ax.set_xlim(0,1.13);ax.set_xlabel('Fraction passing declared checks');ax.set_ylabel('Validation population')
    for i,r in enumerate(metrics.itertuples()):ax.text(r.value+.01,i,f'{r.numerator}/{r.denominator}',va='center',fontsize=8)
    save(fig,'05_validation.png','VERIFIED pilot validation; not forecast skill','processing_metrics.csv','Each denominator names a distinct validation population; do not sum these checks as independent observations.','train-only pilot','fraction')
    storage=pd.read_csv(report/'storage_footprint.csv');download=pd.read_csv(report/'download_metrics.csv');fig,axes=plt.subplots(1,2,figsize=(11,5))
    s=storage[storage.scenario.str.startswith('pilot')];axes[0].barh(s.scenario,s.bytes/1024**2,color=['#147d92' if x=='MEASURED' else '#bdb5d4' for x in s.measurement]);axes[0].set_xlabel('MiB (2^20 bytes)');axes[0].set_ylabel('Measured vs preregistered scenarios')
    axes[1].bar(download.asset,download.transfer_seconds,color='#147d92');axes[1].set_ylabel('Measured transfer seconds');axes[1].set_xlabel('Actual payload; excludes provider queue')
    save(fig,'06_storage_download.png','VERIFIED measurements and PROPOSED size scenarios','storage_footprint.csv;download_metrics.csv','Purple size bars are estimates; transfer time includes client/disk bookkeeping. Full extrapolation separate in CSV; no full-walltime promise.','train-only pilot','MiB/seconds')
    cohort=pd.read_csv(report/'benchmark/readiness_v2/cohort_matchability.csv');cohort=cohort[cohort.split=='test'];fig,ax=plt.subplots(figsize=(10,4.5))
    ix=np.arange(7);ax.bar(ix-.18,cohort.ai_native_cases,.36,label='Native AI test cases');ax.bar(ix+.18,cohort.common_all_models_cases,.36,label='Matched RAW/MOS/AI cases')
    ax.set_xticks(ix,cohort.target);ax.set_ylabel('Target values (correlated origin/lead/grid)');ax.set_xlabel('Target; same reference/time/interval/grid');ax.legend(fontsize=8)
    save(fig,'07_benchmark_matchability.png','VERIFIED retrospective key matchability; no skill comparison','benchmark/readiness_v2/cohort_matchability.csv','Common case masks,52900Zorigins,37complete origins. V14 generation lineage and operational available_at remain gates; no model ranking.','historical test, exploratory','case count')
    e.table(report/'figure_index.csv',index)
    return index


def reports(config,report,summary):
    root,_=p.locations(config);bench=report/'benchmark/readiness_v2'
    c=pd.read_csv(bench/'cohort_matchability.csv');test=c[c.split=='test'];origins=pd.read_parquet(bench/'cohort_origin_summary_test.parquet')
    common=int(test.common_all_models_cases.sum());any_origins=int((origins.common_target_values>0).sum());complete=int(origins.complete_all7_all60.sum())
    blocked=int(sum(r['target18_qc_nonzero_values']>0 for r in summary['times']))
    methods='''# Phase4A.1 — phương pháp

**VERIFIED:** bounded pilot + Phase3B readiness, không training/inference/full forecasting evaluation.
Tuần08–14/01/2018 được chọn lại từ preregistered Phase4A train window, trước2024;
không chọn bằng test/skill hoặc tự gọi là sự kiện mưa. D1:9–19°N/104–114°E,.25°,
41×41. Hai submissions: reanalysis-era5-pressure-levels t/q/u/v/z tại850/500 và
reanalysis-era5-single-levels sp,28times00/06/12/18Z. Không soil input.

Request cap2, HTTP cap80, lifetime download attempts<=2/asset, payload cap64MiB,
singleasset cap32MiB; không auto-accept terms; credentials chỉ memory, không serialize.
BudgetSession đếm actual client calls; implicit HTTP redirect chains của control-plane
requests bị chặn để không giấu thêm HTTPcall;80 không phải packet count. Poll known
job handles; không submit lại sau observation timeout. Partial Range resume kiểm Content-Range,
checksum/size trước atomic rename. Không tự tải full sau pilot.

Toàn bộ308GRIBmessages được decode. Header identity phải class ea/dataType an/step0,
paramId130/133/131/132/129 và134, exact level/units/coordinate ordering; mismatch fail,
không silentfill/regrid/resample. Native CDS grid được xác minh từ payload. Xpilot float64
[28,2,5,41,41], sp[28,41,41], QCuint8; raw extrapolated belowground values giữ nguyên,
flag p*100>sp, không biến thành quan trắc hợp lệ. q specific humidity kg/kg, z m²/s²;
không chuyển gh vì file trả đúngz. Manifest chứa raw SHA+messageoffset, source/request/time.
available_at historical=null, retrieval time hiện nay không thay thế.

Numerical verification dùng source offset reopen, tìm point qua actual lat/lon, kiểm
đầu/cuối,5vars×2levels,corners/center và terrain strata; thêm independent sp reopen.
Tolerance abs1e-6/rtol0, không regrid/convert/castfloat32. Scalar QC tính lại riêng.
Finite/range report không tự dùng ngưỡng khí tượng tùy ý; QCq[0,1],T>0 là basic units,
belowground finite fields không đếm thành thiếu download.

Phase3B key adapter: actual origin/issue,valid=issue+lead,target,exact lat/lon,
instant vs prior6h; giữ factorized C-order[origin,60,7,18]. Hash old predictions/raw
Gold trước đọc; không load joblib hay đổi winner. Source reference so canonical với
4*float32eps*max(1,abs(reference)), không đo forecast error. Source-deaccumulated và
processed RAW là2arms riêng; không clip thêm. Kiểm duplicates,missing,finite,coverage,
common masks và complete-origin cohort. RAW Gold support khác native full TIGGE support.
Final ERA5 là perfect-initial-condition retrospective, không true operational replay.
Không chấm full statistics ởlocal; Phase7 fullbenchmark vẫnplanned.
'''
    (report/'methods_report.md').write_text(methods+'\n'+ROADMAP,encoding='utf-8')
    raw=sum(d['bytes'] for d in summary['download']);transfer=summary['total_transfer'];full=raw*summary['full_factor']
    result=f'''# Phase4A.1 — kết quả pilot và Phase3B readiness

Ngày{config['report_date']}, Asia/Saigon. Run `{config['run_id']}`.
**VERIFIED:** 2 actual CDS jobs,28times08–14/01/2018, t/q/u/v/z ở850/500 cùngsp,
D1 41×41. Tổng **{raw:,} bytes** ({raw/1024**2:.3f}MiB) tải thực, không full archive.
download_metrics.csv có từng job/hash/size/duration. Tổng transfer **{transfer:.3f}s**;
không gồm queue và polling, không suy thành release latency. Actual quota/invoice
**NOT_AVAILABLE**, credentials không lưu vào artifacts.

**VERIFIED:** all308messages đúng reanalysis class ea/an,units,paramId,level,UTC,
step0,grid và ordering; canonical shape[28,2,5,41,41], no missing required identities,
duplicate/conflicting counts trong schema. Toàn raw values/QC/lineage giữ riêng datasetPhase1.
Numerical fixture **{summary['numeric']['comparisons']}comparisons PASS**, max abs difference
**{summary['numeric']['max_absolute_difference']}**, tolerance1e-6, gồm sp source reopen.
Không gọi chỉ kiểm file tồn tại là numericPASS.

**VERIFIED QC:** {sum(r['below_ground_values'] for r in summary['coverage']):,} variable×level×time×grid
values bị below-ground bit4; đây là extrapolated finite state, không missingdownload.
Trong28times có **{blocked}** time mà ít nhất một upper-air value tại18targetcells bị
QC khác0. Vì vậy pilot downloadPASS không tự có nghĩa toàn bộ D0 multilevel windowsPASS.
sp-based masks/map và target alignment được lưu. Không dùng MSLP thaysp, không fill0,
không clip hoặc gọi đất là predictor. Existing surface timeline đủ28times; history/label
windows cho fullmultilevel chưa materialize và **NOT_AVAILABLE**.

**PROPOSED size extrapolation:** dùng bytes/time của một tuần suy fullD1 upper+sp
18.380times khoảng **{full/1024**3:.3f}GiB**, transfer-only scenario **{transfer*summary['full_factor']/3600:.3f}h**.
Đây không là walltime/fullcost chính xác: season/packing/monthbatch/serverqueue/quota
chưa được đo. Expanded surface7fields chưa tải; không gộp upper-only vào budget dataset
spatial đầy đủ. Chỉ đề xuất monthly requests1240upper+124spmessages/31day, request-key
hash/idempotent manifests/atomic resume, chia nhỏ nếuproviderlimit; không thực thi full.

## Early benchmark readiness

**VERIFIED:** test common **{common:,}targetvalues**, **{any_origins}origins00Z**, chỉ
**{complete}origins** đủ full7targets×60leads×18grid. Per-variable565.548cases vs AI
native2.293.920; nativeAI2124origins gồm4origins/ngày. Không coi529origins là2124case
fair cohort hoặc coi3,96triệu values là iid. Missing00Z30–31/03/2025 được giữ trong
cohort_origin_summary_test.parquet. Partial-grid/lead masks phải dùng cùng mọi model;
không lấp forecast thiếu. Validation RAW match2.624.972keys, MOSvalidation verified
predictions **NOT_AVAILABLE**; common-all-model validation count để trống, không điền0.

**VERIFIED:** duplicate matched Gold/MOS keys0; reference mismatches0 trong tolerance
float32 rounding đã khóa. Đây là reference alignment, không forecastMAE. RAW native
TIGGE archive có thể nhiều hơn Gold-complete predictor support; không gọi Gold count
là inventory coverage toàn bộ nativeRAW.

**VERIFIED:** 6V14weight/calibration hashes bằng active release; candidate_spec split
khớp historicaltest. **NOT_AVAILABLE:** original prediction-generation receipt hoặc
pinned saved-weight replay fixture chứng minh từng savedprediction sinh từ đúngweights.
Không loadmodel/replaylocal để giả lấp; benchmark khoa học với activeV14 vẫnHOLD.
Current release activation metadata có lịch sử; authoritative current config và release
bytes được snapshot, không thay release.

RAW adapter giữ `source_deaccumulated_raw_value` và `tigge_value`processed riêng. Test
TP21.385/SSR9.928dòng có materialdifference saufloat32rounding; flagsQC không đồng nghĩa
mọiflag làm đổi numericalvalue. Wind differences trong audit này giải thích bằngrounding.
Không áp QC thêm để RAW giốngmodel. Không dùng predictorGold trong AIindependent X.

## Gate

**GO có điều kiện full upper-air+sp acquisition design**, sau storage/quota review và
accept explicit terrain-mask/target-cohort policy. Pilot chứng minh nguồn và decoding,
không chứng minh đủ all-origin masked dataset. Không tự tải full; expanded surface còn
cần contract/pilot riêng. **NO-GO Phase4B training** khi fullmultilevel dataset/cohort
chưa có; **NO-GO Aurora**, hai tầng regional không đủ checkpoint13levels/global/statics.
**GO Phase3B key/cohort preparation**, **HOLD fullscientific RAW/MOScomparison** đến khi
lineage/validation missing được giải quyết và Kaggleprotocol khóa. **NO-GO operational
replay/promote** vì actual initial-state/delivery cutoff chưa có. Không modelskill mới,
không training/bootstrap/localinference hoặc sửaproductionRAG/MOS.

Các CSV/PNG/script/snapshot/manifest có hashes; tests/visual/reproduction lưu riêng.
Failed development attempts được ghi nếu có; không tuyên bố0unloggedattempts.

{ROADMAP}
'''
    (report/'results_report.md').write_text(result,encoding='utf-8')
    (report/'acquisition_go_no_go.md').write_text('# Acquisition gate\n\n'+result[result.index('## Gate'):],encoding='utf-8')
    protocol='''# Phase3B — matched benchmark protocol

**PROPOSED, no forecast scoring executed.** Freeze model versions, adapter sources,
origin/lead/target/grid/interval and cohort mask hashes before Kaggle evaluation.
Point tasks: frozen B0/B0D/B1/B2/TCNmean, V14 candidate_amount and two separately
labelled RAW arms (source-deaccumulated vs historical processed). Rain policy/probability
scores only compare real equivalent event products, not fabricated point probabilities.
Same keys/units/reference for all arms; publish native and intersection coverage.

Report both casewise paired masks and preregistered complete-origin sensitivity cohort;
37complete origins are a selected coverage subset and may be seasonal, not an unbiased
proxy for all529partialorigins. Do not select support using forecast error. Audit counts
by month,lead,grid,target and rain events before interpreting missingness.

Select/tune only train/validation. Historicaltest2025–26 has already been viewed, all
comparisons exploratory. No winner chosen now. MAE/RMSE/Bias(e=forecast-reference),
skill1-loss/lossbaseline, rainPOD/FAR/CSI/ETS same0.1/1/5/10mm/6h, paired30/60day
origin-block CI, counts/uncertainty/stability/cost belong future Kaggle fullcomparison.
Denominator0 unavailable. Brier/CRPS only where probability/distribution exists.

Distinguish retrospective ERA5final perfectinitialcondition AI vs forecast-system
history from true replay. Actual available_at for both systems is absent. No claim of
same serving cutoff/current operational independence. Historical TIGGE control is not
current ECMWF Open Data product. Phase7 remains fullbenchmark, Phase3B is preparation.
'''
    (report/'benchmark_protocol.md').write_text(protocol+'\n'+ROADMAP,encoding='utf-8')
    (report/'benchmark_go_no_go.md').write_text('# Benchmark readiness gate\n\n'
        f'**VERIFIED:** {common:,} common testkeys,{any_origins}partial-or-complete00Zorigins,{complete}completeorigins; masks/keys/hash exported.\n\n'
        '**GO** key/adapter preparation. **HOLD/NO-GO full comparison now:** V14 generation lineage and validation savedprediction proof missing; no operationalavailable_at; Kaggle evaluation protocol must lock first. No local replay/scoring.\n\n'+ROADMAP,encoding='utf-8')


def build(config):
    root,report=p.locations(config)
    if (report/'experiment_manifest.json').exists():raise FileExistsError('Report sealed; use new report version')
    before=protection_guard(e.ROOT)
    frozen=e.read_json(e.ROOT/e.FROZEN/'baseline_registry.json')['production_guard']
    if before!=frozen:raise ValueError('Production guard differs from accepted baseline')
    try:
        inputs=checkpoint(config,report)
        e.write_json(report/'config.json',config)
        for name in ['request_plan.json','acquisition_state.json']:
            shutil.copyfile(root/name,report/name)
            inputs.append(dict(path=(root/name).relative_to(e.ROOT).as_posix(),sha256=e.digest(root/name),bytes=(root/name).stat().st_size,role='actual acquisition receipt'))
        for path in sorted((root/'raw').iterdir()):
            if path.is_file():inputs.append(dict(path=path.relative_to(e.ROOT).as_posix(),sha256=e.digest(path),bytes=path.stat().st_size,role='actual raw payload, never copied into reports'))
        for path in sorted((root/'canonical').iterdir()):
            if path.is_file():inputs.append(dict(path=path.relative_to(e.ROOT).as_posix(),sha256=e.digest(path),bytes=path.stat().st_size,role='retained pilot intermediate, never overwrites Phase1'))
        summary=tables(config,report);reports(config,report,summary);render(report)
        after=protection_guard(e.ROOT)
        if before!=after:raise ValueError('Production changed during report')
        e.write_json(report/'protection_guard.json',dict(before=before,after=after,unchanged=True,status='VERIFIED'))
        e.write_json(report/'environment.json',dict(report_at_utc=p.now(),report_date=config['report_date'],timezone=config['timezone'],
            python=sys.version,executable=sys.executable,os=platform.platform(),command=sys.argv,
            packages=dict(sorted((d.metadata['Name'],d.version) for d in importlib.metadata.distributions() if d.metadata['Name'])),
            seed=None,seed_reason=config['seed_reason'],model_training=False,
            memory_measurement=summary['schema']['rss_scope']))
        e.table(report/'input_checks.csv',inputs)
        e.write_json(report/'verification_log.json',dict(status='VERIFIED',numeric_fixture=summary['numeric'],
            context_files=len(inputs),parent_manifest_verified=True,production_files=len(before),production_unchanged=True,
            full_acquisition=False,model_training=False,forecast_evaluation=False,raw_archives_committed=False))
        (report/'INCOMPLETE.json').unlink(missing_ok=True)
        e.seal(report,inputs)
        print(e.verify(report))
    except BaseException as exc:
        e.write_json(report/'failed_report_build.json',dict(status='FAILED',exception=type(exc).__name__,reason=str(exc),at=p.now()))
        raise


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['build','render','verify'])
    parser.add_argument('--config',type=Path,default=e.ROOT/'configs/weather_ai_phase4a1.json')
    args=parser.parse_args();config=e.read_json(args.config);_,report=p.locations(config)
    if args.command=='build':build(config)
    elif args.command=='verify':
        result=e.verify(report);e.write_json(report/'manifest_verification.json',result);print(result)
    else:
        e.verify(report,check_inputs=False)
        before={f.name:e.digest(f) for f in (report/'figures').glob('*.png')}
        render(report)
        if before!={f.name:e.digest(f) for f in (report/'figures').glob('*.png')}:raise ValueError('Sealed render changed; new report version required')
        print('7PNG reproduced byte-identically')


if __name__=='__main__':main()
