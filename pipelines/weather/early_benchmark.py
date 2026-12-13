"""Phase3B readiness adapters: exact identities/reference alignment, no scoring.

No MAE, forecast ranking, training, inference, bootstrap or operational replay.
RAW deaccumulated and existing processed TIGGE values remain distinct products.
"""
from __future__ import annotations

from pathlib import Path
import argparse
import json
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from pipelines.weather import multilevel_readiness as e

ROOT=e.ROOT
GOLD=Path('data/training/tigge_era5_correction')
V14=Path('data/weather/candidate_artifacts/full_20261111_v14')
CHANNELS=['2t','2d','10u','10v','tp','ssr','str']
UNITS=['K','K','m s-1','m s-1','mm/6h','J m-2/6h','J m-2/6h']


def key_adapter(frame,origins,schema):
    """Exact coordinates/time arithmetic. Never use rounded joins."""
    issue=pd.to_datetime(frame.run_time_utc,utc=True).astype('int64').to_numpy()
    valid=pd.to_datetime(frame.valid_time_utc,utc=True).astype('int64').to_numpy()
    if np.any(issue%3_600_000_000_000) or np.any(valid%3_600_000_000_000):raise ValueError('Non-hour timestamp')
    ih=issue//3_600_000_000_000;vh=valid//3_600_000_000_000
    lead=frame.lead_time_hours.to_numpy(dtype=int)
    if np.any(lead%6) or np.any((lead<6)|(lead>360)) or np.any(vh!=ih+lead):raise ValueError('Invalid lead/issue/valid identity')
    lat=frame.latitude.to_numpy();lon=frame.longitude.to_numpy()
    lat_ids=pd.Index(schema['latitude']).get_indexer(lat);lon_ids=pd.Index(schema['longitude']).get_indexer(lon)
    target_ids=pd.Index(CHANNELS).get_indexer(frame.target.astype(str))
    if np.any(lat_ids<0) or np.any(lon_ids<0) or np.any(target_ids<0):raise ValueError('Unknown exact grid/target; no rounding/regrid')
    origin_ids=pd.Index(origins).get_indexer(ih)
    match=origin_ids>=0
    grid_ids=lat_ids*len(schema['longitude'])+lon_ids
    keys=(((origin_ids[match]*60+lead[match]//6-1)*7+target_ids[match])*18+grid_ids[match]).astype(np.int64)
    return keys,match,target_ids,ih,vh


def reference_check(reference,source,keys,targets,ulps=4):
    targets=np.asarray(targets)
    expected=np.asarray(reference).reshape(-1)[keys]
    actual=np.asarray(source,dtype=np.float64)
    tolerance=ulps*np.finfo(np.float32).eps*np.maximum(1,np.abs(expected))
    finite=np.isfinite(expected)&np.isfinite(actual)
    delta=np.abs(actual-expected)
    valid=finite&(delta<=tolerance)
    rows=[]
    for i,var in enumerate(CHANNELS):
        m=targets==i
        if not m.any():continue
        rows.append(dict(target=var,unit=UNITS[i],checked=int(m.sum()),reference_mismatches=int((~valid[m]).sum()),
            max_absolute_difference=float(np.max(delta[m])) if np.isfinite(delta[m]).all() else None,
            tolerance='4*float32_eps*max(1,abs(canonical_reference))',status='VERIFIED'))
    return valid,rows


def run(config,report,review_id='readiness_v2'):
    if not review_id or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-' for c in review_id):
        raise ValueError('Unsafe review ID')
    out=report/'benchmark'/review_id
    if out.exists():raise FileExistsError('Benchmark readiness run immutable; use a new review version')
    out.mkdir(parents=True)
    inputs=[];inventory=[];temporal=[];availability=[];matchability=[];refchecks=[];rawqc=[]
    def track(path,expected=None,role='benchmark input'):
        path=Path(path);actual=e.digest(ROOT/path)
        if expected and actual!=expected:raise ValueError('Locked source mismatch: '+str(path))
        row=dict(path=path.as_posix(),bytes=(ROOT/path).stat().st_size,sha256=actual,role=role,status='VERIFIED')
        if row not in inputs:inputs.append(row)
        return row
    try:
        schema=e.read_json(ROOT/e.DATASET/'schema.json');track(e.DATASET/'schema.json')
        frozen=e.read_json(ROOT/e.FROZEN/'baseline_registry.json');track(e.FROZEN/'baseline_registry.json')
        phase0=pd.read_csv(ROOT/'reports/weather_ai/data_inventory.csv',keep_default_na=False)
        previous={r['path']:r['sha256'] for r in phase0.to_dict('records')}
        spec=e.read_json(ROOT/V14/'candidate_spec.json');track(V14/'candidate_spec.json')
        release=e.read_json(ROOT/'configs/weather_model_release.json');track('configs/weather_model_release.json')
        release_path=Path(release['artifact_path']);release_manifest=e.read_json(ROOT/release_path/'release_manifest.json')
        track(release_path/'release_manifest.json')
        weights=[]
        for name,sha in e.read_json(ROOT/V14/'checksums.json').items():
            candidate=track(V14/name,sha,'historical V14 weight/calibration')
            current=track(release_path/name,release_manifest['files'][name],'active release byte identity only; never loaded')
            weights.append(dict(file=name,candidate_sha256=candidate['sha256'],release_sha256=current['sha256'],equal=candidate['sha256']==current['sha256']))
        e.table(out/'v14_release_identity.csv',weights)
        gold_files=sorted((ROOT/GOLD).glob('year=*/month=*/training_rows.parquet'))
        discovered=[]
        for p in gold_files:
            footer=pq.ParquetFile(p)
            discovered.append(dict(path=p.relative_to(ROOT).as_posix(),rows=footer.metadata.num_rows,
                columns=footer.schema_arrow.names,status='VERIFIED',scope='footer schema/count; payload only decoded for validation/test issue months'))
        e.table(out/'gold_footer_inventory.csv',discovered)
        # Exhaustive names/footers within candidate artifact root, including ignored files.
        pred_discovery=[]
        for p in sorted((ROOT/'data/weather/candidate_artifacts').rglob('*.parquet')):
            footer=pq.ParquetFile(p);cols=footer.schema_arrow.names
            if ('candidate_amount' in cols or 'corrected_value' in cols) and ('run_time_utc' in cols or 'run_time' in cols):
                pred_discovery.append(dict(path=p.relative_to(ROOT).as_posix(),rows=footer.metadata.num_rows,columns=cols,status='VERIFIED'))
        e.table(out/'mos_prediction_discovery.csv',pred_discovery)
        for split,start,end in [('validation','2024-01-16','2025-01-01'),('test','2025-01-16','2026-07-01')]:
            origin_path=e.P3/f'predictions/origins_{split}.parquet'
            origins=pd.read_parquet(ROOT/origin_path);oh=origins.origin_hour.to_numpy(dtype=np.int64)
            if len(np.unique(oh))!=len(oh):raise ValueError('Duplicate AI origin')
            track(origin_path,role='frozen AI origin identity')
            n=len(oh);shape=(n,60,7,18);total=int(np.prod(shape))
            origins.to_parquet(out/f'origins_{split}.parquet',index=False)
            def frozen_item(key):
                item=frozen['files'][key];path=Path(item['source']);track(path,item['sha256'])
                return np.load(ROOT/path,mmap_mode='r',allow_pickle=False),path
            ref,refpath=frozen_item(f'phase3_frozen/reference_{split}.npy')
            if ref.shape!=shape:raise ValueError('Reference shape differs')
            ai_valid=np.isfinite(ref).reshape(-1).copy()
            for name in ['B0','B0D','B1','B2']:
                a,path=frozen_item(f'phase3_frozen/point/{name}__{split}.npy')
                if a.shape!=shape:raise ValueError('Frozen point shape differs')
                finite=np.isfinite(a).reshape(-1);ai_valid &=finite
                availability.append(dict(model=name,split=split,native_origins=n,native_target_values=total,
                    finite_values=int(finite.sum()),status='VERIFIED',source=path.as_posix(),reason='saved forecast, no inference/training'))
                inventory.append(dict(source=name,path=path.as_posix(),split=split,product='independent historical-state point forecast',
                    model_version='phase2_kaggle_v2_20261122:'+name,issue_hours_utc=sorted(set((oh%24).tolist())),origins=n,
                    targets=CHANNELS,units=UNITS,grid='18 exact Phase1 cells',leads='6..360/6h',available_at=None,
                    interval='instant first4;(valid-6h,valid] last3',status='VERIFIED'))
                del a
            p=e.P3/f'predictions/TCN_ensemble__{split}.npy'
            p3manifest=e.read_json(ROOT/e.P3/'experiment_manifest.json')
            track(p,p3manifest['files'][f'predictions/TCN_ensemble__{split}.npy']['sha256'])
            a=np.load(ROOT/p,mmap_mode='r',allow_pickle=False)
            if a.shape!=shape:raise ValueError('TCN mean shape differs')
            finite=np.isfinite(a).reshape(-1);ai_valid &=finite
            availability.append(dict(model='TCN_mean',split=split,native_origins=n,native_target_values=total,finite_values=int(finite.sum()),
                status='VERIFIED',source=p.as_posix(),reason='saved arithmetic3seed point mean; not atmospheric distribution'))
            del a
            inventory.append(dict(source='TCN_mean',path=p.as_posix(),split=split,product='independent ERA5-final historical-state forecast',
                model_version='phase3_kaggle_v1_20261122:TCN_ensemble',issue_hours_utc=sorted(set((oh%24).tolist())),origins=n,
                targets=CHANNELS,units=UNITS,grid='18 exact Phase1 cells',leads='6..360/6h',available_at=None,
                interval='instant first4;(valid-6h,valid] last3',status='VERIFIED'))
            gold_seen=np.zeros(total,dtype=np.uint8);raw_valid=np.zeros(total,bool);processed_valid=np.zeros(total,bool)
            gold_ref_valid=np.zeros(total,bool);gold_processed=np.full(total,np.nan,dtype=np.float32)
            native_gold_rows=0;matched_gold_rows=0;raw_changed=0;gold_issues=set();gold_hours=set();gold_ranges=[]
            for path in gold_files:
                ym=f"{path.parent.parent.name.split('=')[1]}-{path.parent.name.split('=')[1]}"
                if ym<start[:7] or ym>end[:7]:continue
                rel=path.relative_to(ROOT);track(rel,previous.get(rel.as_posix()),'Gold historical RAW adapter payload')
                cols=['run_time_utc','valid_time_utc','lead_time_hours','latitude','longitude','target','field_kind',
                      'tigge_value','era5_value','source_deaccumulated_raw_value','source_physical_constraint_applied','source_accumulation_qc']
                df=pq.ParquetFile(path).read(columns=cols).to_pandas()
                df=df[(df.run_time_utc>=pd.Timestamp(start,tz='UTC'))&(df.run_time_utc<pd.Timestamp(end,tz='UTC'))].reset_index(drop=True)
                if df.empty:continue
                native_gold_rows+=len(df);gold_issues.update(pd.to_datetime(df.run_time_utc,utc=True).astype('int64').unique().tolist())
                gold_hours.update(pd.to_datetime(df.run_time_utc,utc=True).dt.hour.unique().tolist())
                keys,mask,targets,ih,vh=key_adapter(df,oh,schema)
                expected_kind=np.where(np.isin(df.target,['tp','ssr','str']),'accumulated_6h','instantaneous')
                if not np.array_equal(df.field_kind.to_numpy(),expected_kind):raise ValueError('Gold interval contract differs')
                np.add.at(gold_seen,keys,1);matched_gold_rows+=len(keys)
                values=df.source_deaccumulated_raw_value.to_numpy()[mask]
                proc=df.tigge_value.to_numpy()[mask]
                raw_valid[keys]=np.isfinite(values);processed_valid[keys]=np.isfinite(proc);gold_processed[keys]=proc
                valid_ref,rows=reference_check(ref,df.era5_value.to_numpy()[mask],keys,targets[mask])
                gold_ref_valid[keys]=valid_ref
                refchecks.extend(dict(source='Gold RAW reference',split=split,path=rel.as_posix(),**r) for r in rows)
                for i,var in enumerate(CHANNELS):
                    sub=df[df.target==var]
                    raw_values=sub.source_deaccumulated_raw_value.to_numpy(dtype=float);proc_values=sub.tigge_value.to_numpy(dtype=float)
                    changed=np.isfinite(raw_values)&np.isfinite(proc_values)&(raw_values!=proc_values)
                    material=np.isfinite(raw_values)&np.isfinite(proc_values)&(raw_values.astype(np.float32).astype(np.float64)!=proc_values)
                    rawqc.append(dict(split=split,source_file=rel.as_posix(),target=var,unit=UNITS[i],rows=len(sub),
                        finite_raw=int(np.isfinite(raw_values).sum()),changed_by_existing_processing=int(changed.sum()),
                        difference_explained_by_float32_rounding=int((changed&~material).sum()),
                        material_difference_after_float32_rounding=int(material.sum()),
                        physical_constraint_flags=int(sub.source_physical_constraint_applied.fillna(False).astype(bool).sum()),
                        raw_negative=int((raw_values<0).sum()),status='VERIFIED',reason='source values retained; no new clamp/correction by adapter'))
                    raw_changed+=int(changed.sum())
                gold_ranges.append(dict(path=rel.as_posix(),native_rows=len(df),matched_ai_keys=len(keys),
                    issue_min=df.run_time_utc.min().isoformat(),issue_max=df.run_time_utc.max().isoformat()))
                del df
            if (gold_seen>1).any():raise ValueError('Duplicate Gold identity; resolve exact/conflicting provenance before benchmark')
            mos_valid=np.zeros(total,bool);mos_seen=np.zeros(total,np.uint8);mos_ref_valid=np.zeros(total,bool)
            raw_processed_agrees=np.zeros(total,bool);mos_rows=None;mos_origin_count=None
            if split=='test':
                rel=V14/'candidate_test_predictions.parquet';track(rel,previous.get(rel.as_posix()),'historical V14 saved predictions, no replay')
                pf=pq.ParquetFile(ROOT/rel);mos_rows=pf.metadata.num_rows;mos_origins=set();matched_keys=[];mos_actual_hours=set()
                cols=['run_time_utc','valid_time_utc','lead_time_hours','latitude','longitude','target','tigge_value','era5_value','candidate_amount']
                for batch in pf.iter_batches(batch_size=131072,columns=cols):
                    df=batch.to_pandas();keys,mask,targets,ih,vh=key_adapter(df,oh,schema)
                    mos_origins.update(ih.tolist());mos_actual_hours.update((ih%24).tolist())
                    np.add.at(mos_seen,keys,1);mos_valid[keys]=np.isfinite(df.candidate_amount.to_numpy()[mask])
                    valid_ref,rows=reference_check(ref,df.era5_value.to_numpy()[mask],keys,targets[mask]);mos_ref_valid[keys]=valid_ref
                    refchecks.extend(dict(source='V14 saved reference',split=split,path=rel.as_posix(),**r) for r in rows)
                    raw_processed_agrees[keys]=gold_processed[keys]==df.tigge_value.to_numpy()[mask]
                    matched_keys.append(keys)
                if (mos_seen>1).any():raise ValueError('Duplicate MOS identity; conflicting-key audit required')
                mos_origin_count=len(mos_origins)
                np.savez_compressed(out/'mos_test_row_adapter.npz',flat_test_case_key=np.concatenate(matched_keys))
                inventory.append(dict(source='MOS V14 historical',path=rel.as_posix(),split=split,product='TIGGE-based post-processing',
                    model_version='v14 candidate;6weight/calibration hashes match current '+release['model_version'],
                    issue_hours_utc=sorted(mos_actual_hours),origins=mos_origin_count,targets=CHANNELS,units=UNITS,
                    grid='18 exact Phase1 cells',leads='6..360/6h',available_at=None,
                    interval='from matched Gold contract; no explicit interval/unit columns in saved prediction table',status='VERIFIED',
                    limitation='saved prediction-to-weight generation receipt NOT_AVAILABLE; byte equality of weights alone does not prove generation lineage'))
            common=ai_valid&raw_valid&gold_ref_valid&mos_valid&mos_ref_valid&raw_processed_agrees
            prospective_possible=False
            np.savez_compressed(out/f'case_masks_{split}.npz',ai_valid=ai_valid.reshape(shape),raw_unconstrained_valid=raw_valid.reshape(shape),
                raw_processed_valid=processed_valid.reshape(shape),gold_reference_matches=gold_ref_valid.reshape(shape),
                mos_valid=mos_valid.reshape(shape),mos_reference_matches=mos_ref_valid.reshape(shape),
                mos_raw_processed_matches_gold=raw_processed_agrees.reshape(shape),common=common.reshape(shape))
            complete=common.reshape(n,-1).all(axis=1)
            summary=origins.copy();summary['common_target_values']=common.reshape(n,-1).sum(axis=1);summary['complete_all7_all60']=complete
            summary.to_parquet(out/f'cohort_origin_summary_{split}.parquet',index=False)
            for i,var in enumerate(CHANNELS):
                sl=(slice(None),slice(None),i,slice(None))
                matchability.append(dict(split=split,target=var,unit=UNITS[i],ai_native_cases=n*60*18,
                    raw_matched_keys=int((gold_seen.reshape(shape)[sl]>0).sum()),raw_valid_reference_cases=int((raw_valid&gold_ref_valid).reshape(shape)[sl].sum()),
                    mos_matched_keys=int((mos_seen.reshape(shape)[sl]>0).sum()) if split=='test' else None,
                    common_all_models_cases=int(common.reshape(shape)[sl].sum()) if split=='test' else None,
                    common_complete_origins=int(complete.sum()) if split=='test' else None,
                    duplicate_gold_keys=int((gold_seen.reshape(shape)[sl]>1).sum()),
                    duplicate_mos_keys=int((mos_seen.reshape(shape)[sl]>1).sum()) if split=='test' else None,
                    status='VERIFIED' if split=='test' else 'NOT_AVAILABLE',
                    reason='same-reference retrospective identity cohort; generation lineage gate remains' if split=='test' else 'no verified frozen validation MOS predictions in selected historical release; no replay fabricated',
                    operational_replay=False))
            availability.extend([dict(model='RAW_unconstrained',split=split,native_origins=len(gold_issues),native_target_values=native_gold_rows,
                    finite_values=int(raw_valid.sum()),status='VERIFIED',source=GOLD.as_posix(),reason='Gold source_deaccumulated_raw_value, retained packing negatives; matched AI finite count'),
                dict(model='MOS_V14',split=split,native_origins=mos_origin_count,native_target_values=mos_rows,finite_values=int(mos_valid.sum()) if split=='test' else None,
                    status='VERIFIED' if split=='test' else 'NOT_AVAILABLE',source=(V14/'candidate_test_predictions.parquet').as_posix() if split=='test' else None,
                    reason='historical saved predictions; no generation receipt proof' if split=='test' else 'not replayed; validation predictions not verified')])
            inventory.append(dict(source='RAW historical',path=GOLD.as_posix(),split=split,product='archived TIGGE ECMWF control forecast, not current Open Data',
                model_version='TIGGE archive product; historical IFS cycles not individually pinned',issue_hours_utc=sorted(gold_hours),origins=len(gold_issues),
                targets=CHANNELS,units=UNITS,grid='18 exact cells',leads='6..360/6h',available_at=None,
                interval='Gold instantaneous / accumulated_6h; source_deaccumulated_raw_value vs processed tigge_value explicitly separate',status='VERIFIED'))
            e.table(out/f'gold_partition_matches_{split}.csv',gold_ranges)
            missing_per_origin=(n*60*7*18)-int((gold_seen>0).sum())
            for source in ['AI final ERA5 states','TIGGE archived control','MOS V14 saved forecasts']:
                temporal.append(dict(source=source,split=split,origin_semantics='state origin for AI; forecast issue for RAW/MOS',
                    valid_rule='origin/issue+lead6..360h',available_at=None,status='NOT_AVAILABLE',
                    reason='no actual historical delivery/initial-state availability; cannot establish shared serving cutoff',
                    comparison='retrospective same-verification cohort only; ERA5 final initialization advantages disclosed',
                    issue_hours='00/06/12/18 AI;00 RAW/MOS per actual key audit',interval='first4 instantaneous;last3 past6h net/precipitation,STR signed',
                    product_warning='historical TIGGE control and current ECMWF Open Data are different products; RAW availability here is Gold predictor-complete support, not full native TIGGE archive coverage'))
            del gold_processed,ref
            print(f'Benchmark identity audit {split}: AI {n} origins; Gold keys {matched_gold_rows}; common {int(common.sum()) if split=="test" else "NOT_AVAILABLE"}',flush=True)
        e.table(out/'benchmark_source_inventory.csv',inventory)
        e.table(out/'cohort_matchability.csv',matchability)
        e.table(out/'temporal_semantics_audit.csv',temporal)
        e.table(out/'baseline_availability_matrix.csv',availability)
        e.table(out/'reference_alignment.csv',refchecks)
        e.table(out/'raw_preprocessing_audit.csv',rawqc)
        e.table(out/'input_hashes.csv',inputs)
        e.write_json(out/'adapter_contract.json',dict(status='VERIFIED',case_order='[origin,60lead,7target,18grid] C order; flat key reversible by np.unravel_index',
            channels=CHANNELS,units=UNITS,grid_latitude=schema['latitude'],grid_longitude=schema['longitude'],leads_hours=list(range(6,361,6)),
            identity=['origin','valid_time','lead','target','latitude','longitude','interval_start','interval_end'],
            interval='first4: start=end=valid; last3:start=valid-6h,end=valid',
            old_predictions_immutable=True,forecast_metrics_computed=False,operational_replay=False,
            raw_unconstrained_column='source_deaccumulated_raw_value',raw_processed_column='tigge_value',
            mos_column='candidate_amount',mos_prediction_generation_receipt='NOT_AVAILABLE; need pinned replay fixture or original generation receipt before scientific current-release equivalence claim'))
        e.write_json(out/'manifest.json',dict(status='VERIFIED',inputs=inputs,outputs={p.relative_to(out).as_posix():dict(bytes=p.stat().st_size,sha256=e.digest(p)) for p in out.rglob('*') if p.is_file()}))
        return out
    except BaseException as exc:
        e.write_json(out/'FAILED.json',dict(status='FAILED',exception=type(exc).__name__,reason=str(exc)))
        raise


if __name__=='__main__':
    from pipelines.weather import pressure_pilot
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,default=ROOT/'configs/weather_ai_phase4a1.json')
    parser.add_argument('--review-id',default='readiness_v2')
    args=parser.parse_args();config=e.read_json(args.config)
    _,report=pressure_pilot.locations(config)
    run(config,report,args.review_id)
