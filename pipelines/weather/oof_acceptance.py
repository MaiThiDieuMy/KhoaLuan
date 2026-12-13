"""Phase5A.2: lossless identity schema, trusted validator revision and OOF audit.

No model/correction fitting, scientific bootstrap, plotting, downloads or service
access. Archived Python is data only. Local canonical statistics are independently
recomputed solely to verify existing scaler values, never fitted/saved for use.
"""
from __future__ import annotations

import argparse
import ast
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import shutil
import sys
import traceback

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

ROOT=Path(__file__).resolve().parents[2]
for directory in [ROOT,ROOT/'kaggle']:
    if str(directory) not in sys.path:sys.path.insert(0,str(directory))
LOCK=Path('kaggle/weather_ai/phase5a1/import_compatibility_v1.json')
VALIDATORS=['kaggle/weather_ai/phase5a1/pipeline.py','training/weather_ai_oof/experiment.py',
            'pipelines/weather/oof_acceptance.py','tests/test_weather_ai_oof_acceptance.py']
RUN='phase5a1_oof_v1_20261122_run01'
DEFAULT_ID='phase5a2_acceptance_v1_20261123'


def integer_identity(series,dtype='int64',minimum=None,maximum=None,multiple=None):
    """Exact integer width/sign conversion with bounds; never pass through float."""
    target=np.dtype(dtype)
    if target.kind not in 'iu' or not pd.api.types.is_integer_dtype(series.dtype) or pd.api.types.is_bool_dtype(series.dtype):
        raise ValueError('Identity must use integer storage, never bool/float/object')
    if series.isna().any():raise ValueError('Null integer identity')
    source=np.dtype(getattr(series.dtype,'numpy_dtype',series.dtype))
    info=np.iinfo(target)
    if len(series):
        low,high=int(series.min()),int(series.max())
        if low<int(info.min) or high>int(info.max):raise ValueError('Integer overflow/sign loss')
        if minimum is not None and low<minimum or maximum is not None and high>maximum:
            raise ValueError('Integer identity outside contract domain')
        if multiple is not None and (multiple<=0 or (series%multiple!=0).any()):raise ValueError('Integer identity invalid step')
    raw=series.to_numpy(dtype=source)
    result=raw.astype(target)
    if not np.array_equal(result.astype(source),raw):raise ValueError('Lossy integer roundtrip')
    return pd.Series(result,index=series.index,name=series.name)


@contextmanager
def open_parquet(path):
    reader=pq.ParquetFile(path)
    try:yield reader
    finally:reader.close()


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(4*1024**2),b''):h.update(block)
    return h.hexdigest()


def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))


def write(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')


def validator_hashes(root=ROOT):return {n:sha(Path(root)/n) for n in VALIDATORS}


def ast_unchanged(old,new,allowed):
    """Permit only specifically reviewed function changes, no fitting/feature edits."""
    def filtered(text):
        tree=ast.parse(text)
        tree.body=[n for n in tree.body if not isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) or n.name not in allowed]
        return ast.dump(tree,include_attributes=False)
    if filtered(old)!=filtered(new):raise ValueError('Unreviewed source change outside importer/schema functions')


def verify_validator_revision(root,candidate,input_manifest):
    root=Path(root);candidate=Path(candidate)
    pins=input_manifest['files']
    from weather_ai.phase5a1 import pipeline as p
    changed=[n for n in p.CODE+[str(p.FOLDER/'config.json').replace('\\','/')] if sha(root/n)!=pins[n]['sha256']]
    if not changed:return
    lock=read(root/LOCK)
    if sha(candidate/'dataset_upload_manifest.json')!=lock['historical_input_manifest_sha256']:
        raise ValueError('Unsupported historical input revision')
    if validator_hashes(root)!=lock['current_validator_sha256']:raise ValueError('Validator revision hash differs')
    allowed=lock['allowed_function_changes']
    if set(changed)!=set(allowed):raise ValueError('Unexpected current-vs-generation source differences')
    for name,functions in allowed.items():
        if pins[name]['sha256']!=lock['historical_source_sha256'][name] or sha(candidate/name)!=pins[name]['sha256']:
            raise ValueError('Historical source pin differs')
        ast_unchanged((candidate/name).read_text(encoding='utf-8'),(root/name).read_text(encoding='utf-8'),functions)


def hours_iso(h):return pd.Timestamp(int(h)*3600,unit='s',tz='UTC').isoformat()


def meta_roles(folds):
    roles={}
    for name,years in [('fit',[2020,2021]),('selection',[2022]),('evaluation',[2023])]:
        a=folds[(folds.role=='outer_predict')&folds.fold.isin([f'OOF_{y}' for y in years])]
        h=a.origin_hour.to_numpy(dtype=np.int64)
        if len(np.unique(h))!=len(h):raise ValueError('Duplicate meta origins')
        roles[name]=h
    if roles['fit'].max()+360>=roles['selection'].min() or roles['selection'].max()+360>=roles['evaluation'].min():
        raise ValueError('Meta label support overlaps; exact accumulation interval boundary fails')
    return roles


def m2_support(origins):
    origins=np.asarray(origins,dtype=np.int64)
    origin=np.repeat(origins,60);lead=np.tile(np.arange(6,361,6,dtype=np.int64),len(origins))
    valid=pd.to_datetime((origin+lead)*3600,unit='s',utc=True)
    frame=pd.DataFrame(dict(origin=origin,origin_day=origin//24,lead_group=np.select(
        [lead<=24,lead<=72,lead<=168],['6-24h','day2-3','day4-7'],default='day8-15'),quarter=valid.quarter,valid_hour=valid.hour))
    result=frame.groupby(['lead_group','quarter','valid_hour']).agg(distinct_origins=('origin','nunique'),origin_days=('origin_day','nunique'),origin_lead_pairs=('origin','size')).reset_index()
    result['eligible']=(result.distinct_origins>=120)&(result.origin_days>=60)
    result['fallback']='target+lead+hour -> target+lead -> target; identity if parent insufficient'
    result['shrinkage_rule']='n_days/(n_days+60); no coefficient fitted in acceptance'
    return result


def audit(root,out,report):
    from weather_ai.phase5a1 import pipeline as p
    from training.weather_ai_oof import experiment as e
    source=p.trusted_handoff(root,out);cfg=read(out/'config.json')
    data=e.FoldData(source);rows=[];chronology=[];scalers=[];selection=[];lineage=[];blockers=[]
    def csv(name,values):
        frame=values if isinstance(values,pd.DataFrame) else pd.DataFrame(values)
        frame.to_csv(report/(name+'.csv'),index=False,float_format='%.15g')
        return frame
    try:
        registry=p.fold_check(data.folds)
        for year in cfg['fold_years']:
            fold=f'OOF_{year}';rolehours={r:data.hours[data.role(fold,r)] for r in p.ROLES}
            for before,after in [('inner_fit','inner_tune'),('outer_refit','outer_predict')]:
                last=int(rolehours[before].max());first=int(rolehours[after].min());maxlabel=last+360
                passed=maxlabel<first
                chronology.append(dict(fold_id=fold,before_role=before,after_role=after,
                    last_origin_UTC=hours_iso(last),max_label_end_UTC=hours_iso(maxlabel),next_origin_UTC=hours_iso(first),
                    origin_embargo_hours=first-last,label_to_next_origin_hours=first-maxlabel,
                    history_overlap_allowed=True,labels_disjoint=passed,status='VERIFIED' if passed else 'FAILED'))
                if not passed:blockers.append('Chronology '+fold)
            for family in ['LightGBM','TCN']:
                e.verify_selection(data,out,cfg,fold,family)
                lock=read(out/'selections'/fold/('lightgbm.json' if family=='LightGBM' else 'tcn.json'))
                chosen=lock['selected']
                for target,r in (chosen.items() if family=='LightGBM' else [('all',chosen)]):
                    curve=pd.read_csv(out/'fits'/r['model_id']/'learning_curves.csv')
                    if family=='TCN':best=int(curve.loc[curve.inner_tune_scaled_MAE.idxmin(),'epoch']);expected=r['best_epoch']
                    else:
                        tune=curve[curve.role=='inner_tune']
                        best=int(tune.loc[tune.MAE.idxmin(),'iteration']);expected=r['best_iteration']
                    if best!=expected:raise ValueError('Selection curve checkpoint differs '+r['model_id'])
                    selection.append(dict(fold_id=fold,family=family,target=target,selected_model=r['model_id'],L=r['L'],
                        selected_step=expected,curve_minimum_step=best,selection_max_label_hour=r['selection_max_label_hour'],
                        outer_labels_used=False,status='VERIFIED',claim='Actual prefix selection; model-family prior is exploratory'))
        for file in sorted((out/'scalers').glob('*/*/scaler.json')):
            s=read(file);ids=data.role(s['fold_id'],s['role']);ix=e.unique_history_indices(ids,s['L'])
            stored=np.load(file.parent/'state_indices.npy',allow_pickle=False)
            measured=e.scaler_values(data.states,ix)
            exact=all(np.array_equal(np.asarray(s[k]),np.asarray(measured[k])) for k in ['mean','std','scale'])
            indices=np.array_equal(ix,stored) and p.fingerprint(ix)==s['state_indices_sha256']
            if not exact or not indices:raise ValueError('Exact independent scaler audit failed '+str(file))
            scalers.append(dict(fold_id=s['fold_id'],role=s['role'],L=s['L'],unique_states=len(ix),
                max_state_hour=int(data.hours[ix].max()),state_indices_sha256=p.fingerprint(ix),
                mean_std_scale_bit_exact=exact,index_payload_exact=indices,max_absolute_stat_difference=0.,
                scope='Independent existing-statistic validation; no new scaler fitted/saved',status='VERIFIED'))
        manifest=pd.read_csv(out/'oof_prediction_manifest.csv')
        for r in manifest.itertuples():
            h=data.hours[data.role(r.fold_id,'outer_predict')];n=len(h)
            if r.origins!=n or r.rows!=n*7560:raise ValueError('Partition counts differ')
            meta=read(out/'predictions'/r.fold_id/(r.model+'.json'))
            family='LightGBM' if r.model=='B2_OOF' else 'TCN'
            for c,target in enumerate(p.CHANNELS):
                for step in range(1,61):
                    for grid in range(18):
                        rows.append(dict(fold_id=r.fold_id,model=r.model,family=family,target=target,unit=p.UNITS[c],
                            lead_hours=step*6,grid=grid,latitude=float(np.repeat(e.LAT,3)[grid]),longitude=float(np.tile(e.LON,6)[grid]),
                            expected_origins=n,actual_origins=n,origin_days=len(np.unique(h//24)),missing_origins=0,
                            source_cohort_hash=meta['source_cohort_hash'],status='VERIFIED'))
            lineage.append(dict(fold_id=r.fold_id,model=r.model,family=family,origins=n,rows=r.rows,
                forecast_sha256=meta['sha256'],parquet_sha256=r.sha256,reference='Exact canonical ERA5 final float64',
                feature_access='Past states only; valid calendar is known at origin',source='Trusted pinned generation source + actual refit/selection/scaler/checkpoint receipts',
                prefix_selection='VERIFIED',historical_discovery='EXPERIMENTAL_FAMILY_PRIOR',operational_available_at='NOT_AVAILABLE',status='VERIFIED'))
        coverage=csv('oof_coverage_matrix',rows);csv('lineage_verification_matrix',lineage);csv('chronology_purge_verification',chronology)
        csv('scaler_evidence',scalers);csv('selection_evidence',selection);csv('fold_registry',registry)
        meta=meta_roles(data.folds);mr=[]
        for role,h in meta.items():mr.append(dict(role=role,origins=len(h),origin_days=len(np.unique(h//24)),
            first_origin=hours_iso(h.min()),last_origin=hours_iso(h.max()),max_label_end=hours_iso(h.max()+360),
            cohort_sha256=p.fingerprint(h),status='VERIFIED',interpretation='Retrospective; evaluation2023 base errors already seen' if role=='evaluation' else 'No correction fit/selection performed'))
        csv('meta_role_support',mr);csv('m2_conditional_support',m2_support(meta['fit']))
        comp=pd.read_csv(out/'model_comparison.csv');res=pd.read_csv(out/'oof_residual_diagnostics.csv')
        support=res.merge(comp[comp.model.isin(['B2_OOF','TCN_mean'])],on=['fold_id','model','target','lead_group'],suffixes=('_residual','_base'))
        if len(support)!=224 or not np.allclose(support.mean_residual,-support.Bias,rtol=0,atol=1e-8) or not (support.N_residual==support.N_base).all() or not (support.unit_residual==support.unit_base).all():
            raise ValueError('Residual saved-statistic sign/count reconciliation failed')
        support['residual_definition']='reference-forecast';support['statistic_source']='Saved Kaggle diagnostics; no full local forecast-metric recomputation'
        csv('residual_support_matrix',support)
        physical=pd.read_csv(out/'physical_validity.csv');csv('physical_constraint_flags',physical)
        # Counts/ranges are data-QC validation, not forecasting loss recomputation.
        physical_raw=pd.read_csv(out/'physical_validity.csv',dtype={'minimum':str,'maximum':str})
        qc=[]
        for (fold,model),g in physical_raw.groupby(['fold_id','model']):
            arr=np.load(out/'predictions'/fold/(model+'.npy'),mmap_mode='r',allow_pickle=False)
            try:
                for c,target in enumerate(p.CHANNELS):
                    v=arr[:,:,c];row=g[g.target==target].iloc[0]
                    minimum=float(v.min());maximum=float(v.max());neg=int((v<0).sum())
                    passed=(format(minimum,'.15g')==row['minimum'] and format(maximum,'.15g')==row['maximum'] and neg==row.negative_count)
                    dew=int((arr[:,:,1]>arr[:,:,0]).sum()) if c==1 else None
                    if c==1:passed=passed and dew==row.dewpoint_above_temperature
                    if not passed:raise ValueError('Physical QC summary differs '+fold+model+target)
                    qc.append(dict(fold_id=fold,model=model,target=target,minimum=minimum,maximum=maximum,
                        negative_count=neg,total_values=v.size,dewpoint_above_temperature=dew,status='VERIFIED',
                        rule='Data QC; signed STR retained, no projections applied'))
            finally:arr._mmap.close()
        csv('physical_constraints_verification',qc)
        features=[]
        for file in sorted((out/'fits').glob('*/receipt.json')):
            r=read(file)
            if r['family']=='LightGBM':
                if r['feature_order']!=e.feature_names(r['L']):raise ValueError('Feature allowlist differs')
                features.append(dict(model_id=r['model_id'],family=r['family'],feature_count=len(r['feature_order']),
                    feature_order_sha256=hashlib.sha256(json.dumps(r['feature_order'],separators=(',',':')).encode()).hexdigest(),
                    input_contract='own-grid past7channels lags/trailing stats,lat/lon,lead,known calendar',status='VERIFIED'))
            else:features.append(dict(model_id=r['model_id'],family=r['family'],feature_count=7,
                    feature_order_sha256=hashlib.sha256(','.join(p.CHANNELS).encode()).hexdigest(),
                    input_contract='pastL surface states+known past/future calendar; no future observed states',status='VERIFIED'))
        csv('feature_allowlist_evidence',features)
        baselines=[];frozen_hashes=set()
        for phase,run in [('phase2','phase2_kaggle_v2_20261122'),('phase3','phase3_kaggle_v1_20261122'),('phase3b','phase3b_kaggle_v1_20261122')]:
            base=root/'reports/weather_ai'/phase/run;bm=read(base/'experiment_manifest.json')
            receipt=read(base/'import_receipt.json')
            checked=0
            for name,entry in bm['files'].items():
                if (name.startswith('models/') and name.endswith(('.txt','.npz'))) or name in ['config.json','completion.json']:
                    if sha(base/name)!=entry['sha256']:raise ValueError('Historical baseline changed '+name)
                    checked+=1
                    if name.endswith(('.txt','.npz')):frozen_hashes.add(entry['sha256'])
            baselines.append(dict(phase=phase,run_id=run,manifest_sha256=sha(base/'experiment_manifest.json'),
                receipt_sha256=sha(base/'import_receipt.json'),receipt_status=receipt['status'],payload_files_checked=checked,
                use_as_OOF=False,reason='Frozen final selection2024 and historical test exposure; lineage not prefix-OOf',
                MOS_V14='BLOCKED prediction-generation receipt' if phase=='phase3b' else 'NOT_AVAILABLE',status='VERIFIED'))
        for path in (out/'fits').glob('*/receipt.json'):
            r=read(path)
            if r['checkpoint_hash'] in frozen_hashes:raise ValueError('OOF reuses frozen final checkpoint hash')
        csv('baseline_provenance',baselines)
        limits=[dict(severity='MAJOR',item='Transfer to frozen final B2/TCN',status='NOT_AVAILABLE',
                     reason='OOF prefix/history/selection/scalers differ; no correction fitted. Cannot prove transfer from base metrics.',
                     next_action='Predeclare replica vs final feature/range/conditional residual diagnostics on2024; exploratory only; prospective confirmation required'),
                dict(severity='MAJOR',item='Historically blind model discovery',status='EXPERIMENTAL',reason=cfg['model_discovery_status'],next_action='Accept only fixed-family prefix-safe research OOF; never claim blind discovery'),
                dict(severity='MAJOR',item='2023 blind holdout',status='NOT_AVAILABLE',reason='Base errors have been inspected; correction audit remains retrospective',next_action='Lock protocol before correction2023 evaluation; no retuning on it'),
                dict(severity='MAJOR',item='Operational availability',status='NOT_AVAILABLE',reason='FinalERA5 available_at unknown; no live initial state/prospective/independent station validation',next_action='Phase8 separate'),
                dict(severity='MAJOR',item='RAW correction comparator',status='NOT_AVAILABLE',reason='Phase5A verified only limited train source-deaccumulated support; no RAW OOF correction receipt',next_action='Separate RAW audit/arm; never substitute processed tigge_value for source-deaccumulated raw'),
                dict(severity='MAJOR',item='Climatology comparator',status='PROPOSED',reason='No prefix-fitted OOF climatology in this run',next_action='Register prefix-only climatology in Phase5B on exact common cohort'),
                dict(severity='MAJOR',item='Rain extremes',status='EXPERIMENTAL',reason='Both point models max<5mm/6h; no heavy-rain detection; M2 dense cells do not guarantee event skill',next_action='Separate amount/occurrence/quantile contracts; no warning deployment'),
                dict(severity='MINOR',item='Physical output support',status='EXPERIMENTAL',reason='Preserve B2 negativeSSR/Td>T flags; STR signed',next_action='M4 separate projection arm with declared QC; no artifact edits'),
                dict(severity='INFO',item='Full local forecasting metrics/bootstrap/render',status='NOT_AVAILABLE',reason='Out of scope; no correction metrics or new scientific PNG',next_action='Use original locked figures with caveats; Kaggle for future experiments')]
        csv('limitations',limits)
        gate=dict(phase5a2='GO_RESEARCH_OOF_ACCEPTED',phase5b='GO_KAGGLE_CORRECTION_PREPARATION_ONLY',
            training_executed=False,operational='NO_GO',scope='Fixed-family prefix-safe retrospective OOF, not historically blind discovery',
            conditions=['No automatic fitting/download/promotion','M0 frozen; M1 mean/median, M2 shrink/fallback, then M3; M4 separate',
                'Fit2020-2021, select2022, lock before retrospective2023; max label end strictly before next origin',
                'M2 minimum120 distinct origins AND60 origin-days; parent fallback, no grid/lead IID inflation',
                'Known-at-origin allowlist only; RAW comparator separate; prefix-only climatology required',
                'Transfer to frozen final models remains MAJOR unproven; diagnostics2024 exploratory only',
                'Rain amount/probability/quantile have distinct schemas; no point-to-probability conversion'])
        if blockers:gate.update(phase5a2='NO_GO',phase5b='NO_GO',blockers=blockers)
        write(report/'phase5b_training_gate.json',gate)
        csv('processing_metrics',[dict(metric='unique_origins',value=sum(cfg['expected_origins']),unit='origins',status='VERIFIED'),
            dict(metric='partitions',value=len(manifest),unit='partitions',status='VERIFIED'),
            dict(metric='prediction_rows',value=int(manifest.rows.sum()),unit='correlated origin-lead-target-grid-model rows',status='VERIFIED'),
            dict(metric='coverage_cells',value=len(coverage),unit='fold-model-target-lead-grid cells',status='VERIFIED'),
            dict(metric='scalers_bit_exact',value=len(scalers),unit='existing scalers verified',status='VERIFIED')])
        csv('model_comparison',[dict(model='M1/M2/M3/M4',metric='Correction improvement',value=None,status='NOT_AVAILABLE',reason='No correction fitted in acceptance')])
        csv('metric_dictionary',[dict(metric='count',formula='number of exact eligible identities',unit='declared population',direction='coverage, not forecast skill'),
            dict(metric='residual',formula='reference-forecast',unit='target unit',direction='positive reference above forecast'),
            dict(metric='label_to_next_origin_hours',formula='next_origin-max_previous_label_end',unit='hour',direction='must be positive for locked interval contract'),
            dict(metric='scaler_exact',formula='array_equal(saved,independently_recomputed)',unit='boolean',direction='True required, no tolerance widening')])
        return gate
    finally:data.close()


def reports(report,gate):
    receipt=read(report/'import_receipt.json');support=pd.read_csv(report/'meta_role_support.csv');m2=pd.read_csv(report/'m2_conditional_support.csv')
    report.joinpath('methods_report.md').write_text('''# Phase5A.2 — phương pháp nghiệm thu

Ngày23/11/2026, Asia/Saigon. Audit data-only, không retrain/fit correction,
full bootstrap hoặc scientific render. Source/config/environment/hash khóa trong
manifest và sources. Thực thi trusted repository code; Python trong ZIP chỉ là data.

Integer identity chuẩn hóa về int64 với kiểm integer dtype, null, bool, signed/
unsigned, overflow, domain6..360/step6, roundtrip integer chính xác; không qua float.
Giữ strict equality cho mọi identity/forecast/reference/cột khác và tolerance
fixture gốc. Parquet reader đóng trong finally kể cả exception. Chỉ commit official
receipt sau temp cleanup PASS. Compatibility registry pin đúng inputv2 và current
validator hashes; AST ngoài các hàm importer/schema phải trùng source generation.

Tái kiểm toàn bộ Parquet vs canonical và NPY, hashes, cohort, interval, masks,
seed mean; không tính lại full forecast losses. Tái đối chiếu mean/std/scale của
16 existing scalers từ unique prefix-X states, bit-exact, không tạo scaler mới.
Reconcile selection receipts và best step trong learning curves, fixed refit;
không dùng model final chọn bằng2024 làm OOF prefix. Prefix-safe là actual
fit/scaler/selection theo fixed-family protocol, không chứng minh blind discovery.

Residual r=reference−forecast; kiểm dấu bằng saved CSV với sai số xuất CSV1e−8
đã dùng trong review, không thay tolerance của forecast/inference. Coverage
đếm độc lập bằng trusted fold indices, không coi grids/leads/seeds IID. Meta fit
2020–21, select2022, retrospective evaluation2023; audit labels gồm cả tail15ngày.
M2 support theo valid-calendar quarter/hour, lead-group; minimum120origins và60days,
fallback parent và shrinkage n_days/(n_days+60) chưa fit hệ số nào.

Không render tại local. figures/ giữ PNG Kaggle gốc và nguồn CSV/hash/caption;
không gọi chúng là kết quả correction hoặc hình audit mới. Layout/gap caveat
giữ trong figure_index.csv. Full metric recomputation và operational available_at
NOT_AVAILABLE. Xem acceptance_report.md, limitations.csv và gate JSON.
''',encoding='utf-8')
    text=f'''# Phase5A.2 — nghiệm thu OOF và residual support

Ngày **23/11/2026, Asia/Saigon**. Dataset era5_surface_6h_v1_20261121.

**VERIFIED:** official import `{receipt['status']}`, cleanup `{receipt['temporary_cleanup']}`.
20partitions,211.831.200rows,5.604origins; provenance và numerical identity/reference
đạt. Các rows là tương quan, không phải211triệu independent samples.
Fixture120.960values đạt tolerance gốc; đó là16small saved-weight cases, không
full retraining/full metric recomputation hoặc operational validation.

**VERIFIED:** fold chronology/embargo/label interval, candidate selection/fixed
refit, scaler state identities và16mean/std/scale bit-exact; source/version/checkpoint
đúng từng fold. Không load final2024-selected weights để giả prefix model.
Coverage matrix151.200cells, residual diagnostics224cells, masks/finite/units/
instant vs6h intervals khớp. Physical flags được giữ, không clip originals.

Meta roles: {', '.join(str(r.role)+'='+str(r.origins)+' origins/'+str(r.origin_days)+' days' for r in support.itertuples())}.
M2 leaf groups {len(m2)}, eligible {int(m2.eligible.sum())}; fallback vẫn predeclare
và có regression tests, không fit correction chỉ để lấp báo cáo.

**EXPERIMENTAL:** accepted fixed-family prefix-safe research OOF. Model-family
prior đã chịu ảnh hưởng các nghiên cứu xem trước; không gọi blind discovery.
2023base-errors đã xem; correction evaluation2023 chỉ retrospective sau lock.
**MAJOR / NOT_AVAILABLE:** transfer correction từ expanding-prefix replicas sang
frozen final B2/TCN chưa chứng minh; diagnostics2024 phải predeclare và chỉ exploratory.
RAW comparator riêng chưa đủ accepted matching development lineage; MOSV14
generation receipt vẫn BLOCKED. Climatology OOF prefix-fit phải bổ sung trong
protocol Phase5B; không mượn final climatology làm baseline prefix.

**{gate['phase5a2']}** cho research OOF acceptance.
**{gate['phase5b']}**: chỉ chuẩn bị Kaggle correction experiments theo gate JSON,
không tự fit M1/M2/M3/M4 hoặc promote. M0 giữ frozen; M1 mean/median, M2
conditional shrinkage/fallback trước M3. Compare same cohort, train/validation
selection, giữ non-improvements; mưa amount/probability/quantile tách contract.

**NO-GO operational:** finalERA5 không có actual available_at, prospective/
independent observation confirmation; point models bỏ lỡ mưa lớn. Không thay
MOSV14/RAG, không resume CDS, không soil. Correction metrics/learning curves
**NOT_AVAILABLE** vì không training. Original files/failed attempts giữ nguyên.
'''
    (report/'acceptance_report.md').write_text(text,encoding='utf-8')
    (report/'results_report.md').write_text(text,encoding='utf-8')
    phases=[('0','Data Audit','COMPLETED'),('1','ERA5 Surface Dataset','COMPLETED'),('2','LightGBM','COMPLETED offline'),
        ('2B','Rainfall/SSR','COMPLETED offline'),('2C','Rain Policy/Calibration','COMPLETED offline'),('3','Surface TCN','COMPLETED offline'),
        ('3B','RAW/AI Benchmark','COMPLETED offline; MOSV14 lineage BLOCKED'),('4A','Multi-level Readiness','COMPLETED'),
        ('4A.1','CDS Pilot','PAUSED_WAITING_FOR_CDS'),('4B','Multi-level Kaggle','PENDING DATA'),('4C','Aurora','CONDITIONAL NO-GO'),
        ('5A','Correction Readiness','COMPLETED'),('5A.1','OOF Generation','ACCEPTED fixed-family retrospective research' if gate['phase5a2'].startswith('GO') else 'PENDING ACCEPTANCE'),
        ('5A.2','OOF Acceptance',gate['phase5a2']),('5B','AI MOS/Bias/Residual',gate['phase5b']),
        ('6','P10/P50/P90, Brier/CRPS/Reliability/Coverage','PLANNED'),('7','Full RAW/MOSV14/AI Benchmark','PLANNED'),
        ('8','Initial State/ERA5T/MLOps/Self-host','PLANNED')]
    pd.DataFrame(phases,columns=['phase','content','status']).to_csv(report/'roadmap.csv',index=False)
    (report/'roadmap.md').write_text('# Full Weather AI roadmap\n\nOffline acceptance is not operational approval.\n\n| Phase | Content | Status |\n|---|---|---|\n'+'\n'.join('| '+' | '.join(x)+' |' for x in phases)+'\n\nWeather + RAG + Farm Context → Decision Engine. MOSV14/RAG unchanged; CDS paused; no soil.\n',encoding='utf-8')


def run(args):
    from weather_ai.phase5a1 import pipeline as p
    report=ROOT/'reports/weather_ai/phase5a2'/p.validate_id(args.run_id)
    if report.exists():raise FileExistsError('New acceptance ID required; preserve failed/previous runs')
    report.mkdir(parents=True);(report/'RUN_INCOMPLETE.json').write_text('{}\n')
    try:
        (report/'sources').mkdir()
        inputs=['AGENTS.md','README.md','docs/weather/WEATHER_AI_RESEARCH_REPORTING.md']
        inputs += [f'reports/weather_ai/phase5a/phase5a_readiness_v4_20261122/{n}' for n in ['handoff.md','results_report.md','correction_experiment_protocol.md']]
        review=ROOT/'reports/weather_ai/phase5a1_reviews'/RUN
        for name in ['methods_report.md','results_interpretation.md','technical_review.json','cleanup_check.json','experiment_manifest.json','sources/import_dry_run.log','sources/structural_review.log']:
            inputs.append((review/name).relative_to(ROOT).as_posix())
        inputs+=VALIDATORS+[str(LOCK)]
        evidence=[]
        for name in inputs:
            path=ROOT/name;dest=report/'sources/snapshot'/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(path,dest)
            evidence.append(dict(path=name,sha256=sha(path),bytes=path.stat().st_size,status='VERIFIED'))
        pd.DataFrame(evidence).to_csv(report/'input_evidence.csv',index=False)
        tests=ROOT/'.runtime/weather_ai_kaggle/phase5a2_regression_v1_20261123'
        test_receipt=read(tests/'test_receipt.json')
        if test_receipt['exit_code']!=0 or test_receipt['validator_code_sha256']!=validator_hashes():
            raise ValueError('Current validator regression tests not accepted')
        shutil.copyfile(tests/'tests.log',report/'sources/windows_regression_tests.log')
        shutil.copyfile(tests/'test_receipt.json',report/'sources/regression_test_receipt.json')
        config=dict(phase='5A.2',report_date='2026-11-23',timezone='Asia/Saigon',random_seed=None,
            seed_reason='Deterministic structural/statistics audit, no model fitting',archive=read(args.sidecar),
            M2_min_origins=120,M2_min_origin_days=60,minimum_origin_embargo_hours=360,forecast_H=60,
            training_allowed=False,scientific_render_allowed=False,full_bootstrap_allowed=False,soil_allowed=False)
        write(report/'config.json',config)
        write(report/'environment.json',dict(at=datetime.now(timezone.utc).isoformat(),python=sys.version,OS=platform.platform(),
            command=sys.argv,packages={n:importlib.metadata.version(n) for n in ['numpy','pandas','pyarrow','lightgbm','torch','pytest']},
            hardware='NOT_AVAILABLE: not benchmarked',scope='Acceptance environment, not original Kaggle training environment'))
        print('Official trusted import begins; no fitting...',flush=True)
        result=p.import_result(ROOT,args.archive,args.sidecar,False)
        out=Path(result['path']);shutil.copyfile(out/'import_receipt.json',report/'import_receipt.json')
        print('Import and temporary cleanup PASS; auditing residual support...',flush=True)
        gate=audit(ROOT,out,report)
        for file in (out/'figures').glob('*.png'):
            (report/'figures').mkdir(exist_ok=True);shutil.copyfile(file,report/'figures'/file.name)
        figures=pd.read_csv(out/'figure_index.csv');figures['scope']='Original Kaggle OOF figures, no local render or correction metric'
        for name in figures.source_csv.unique():
            (report/'sources/figure_tables').mkdir(exist_ok=True);shutil.copyfile(out/name,report/'sources/figure_tables'/name)
        figures['source_csv']='sources/figure_tables/'+figures.source_csv
        figures['visual_QA']='Inherited Phase5A.1 review;06 bridges January origin gaps; no full print-size certification'
        figures.to_csv(report/'figure_index.csv',index=False)
        reports(report,gate)
        shutil.copyfile(out/'sources/kaggle_tests.log',report/'sources/kaggle_original_tests.log')
        (report/'RUN_INCOMPLETE.json').unlink()
        write(report/'integrity_manifest.json',dict(status='VERIFIED',original_archive=read(args.sidecar),
            original_manifest_sha256=sha(out/'experiment_manifest.json'),import_receipt_sha256=sha(out/'import_receipt.json'),
            original_manifest_files=len(read(out/'experiment_manifest.json')['files']),validator_code_sha256=validator_hashes()))
        write(report/'experiment_manifest.json',dict(status='COMPLETED_ACCEPTANCE' if gate['phase5a2'].startswith('GO') else 'NO_GO',
            gate=gate,files=p.b.files(report,exclude=('experiment_manifest.json',))))
        print(json.dumps(dict(report=str(report),gate=gate),ensure_ascii=False),flush=True)
    except BaseException:
        write(report/'failed_run.json',dict(status='FAILED_NOT_ACCEPTED',at=datetime.now(timezone.utc).isoformat(),traceback=traceback.format_exc()))
        raise


def main():
    cli=argparse.ArgumentParser(__doc__);cli.add_argument('command',choices=['accept','verify'])
    cli.add_argument('--archive',type=Path);cli.add_argument('--sidecar',type=Path);cli.add_argument('--run-id',default=DEFAULT_ID)
    args=cli.parse_args()
    if args.command=='accept':
        if not args.archive or not args.sidecar:cli.error('archive and sidecar required')
        run(args)
    else:
        from weather_ai.phase5a1 import pipeline as p
        report=ROOT/'reports/weather_ai/phase5a2'/p.validate_id(args.run_id)
        p.b.check_files(report,read(report/'experiment_manifest.json')['files'],'experiment_manifest.json')
        target=p.output(ROOT,RUN);original=read(target/'experiment_manifest.json')
        if p.b.files(target,exclude=('experiment_manifest.json','import_receipt.json'))!=original['files']:
            raise ValueError('Imported original payload changed')
        integrity=read(report/'integrity_manifest.json')
        if sha(target/'experiment_manifest.json')!=integrity['original_manifest_sha256'] or sha(target/'import_receipt.json')!=integrity['import_receipt_sha256']:
            raise ValueError('Original manifest/import receipt changed')
        print('Acceptance and imported-original manifests PASS; no full metric replay')


if __name__=='__main__':main()
