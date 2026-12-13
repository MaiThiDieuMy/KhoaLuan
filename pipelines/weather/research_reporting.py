"""Reproducible, data-only scientific reporting for existing Weather AI phases.

No downloader, model fitting, inference, production mutation or raw-data writes.
Build archives input tables and code; render uses only locked CSV intermediates.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import textwrap
from zoneinfo import ZoneInfo

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from pipelines.weather.era5_state_dataset import (
    CHANNELS, UNITS, L_VALUES, H_VALUES, sha256, split_for_origin, verify_dataset,
)

VERSION = 'weather_ai_reporting_v2'
DATASET_VERSION = 'era5_surface_6h_v1_20261121'
AUDIT_FILES = ('data_readiness_audit.md', 'data_inventory.csv',
               'variable_coverage.csv', 'model_feasibility.md', 'research_plan.md')
STATUS = {'VERIFIED', 'EXPERIMENTAL', 'PROPOSED', 'NOT_AVAILABLE'}
COLORS = {'train':'#2166ac', 'validation':'#c77700', 'test':'#27846b'}


def dump(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2,
                                    allow_nan=False) + '\n', encoding='utf-8')


def table(path, rows):
    frame = rows if isinstance(rows, pd.DataFrame) else pd.DataFrame(rows)
    frame.to_csv(path, index=False, encoding='utf-8', float_format='%.15g')
    return frame


def fingerprint_origins(values):
    return hashlib.sha256(np.asarray(sorted(set(values)), dtype='<i8').tobytes()).hexdigest()


def common_cohort(windows):
    """Intersection of origins across all configurations within each split."""
    config_count = windows[['L','H']].drop_duplicates().shape[0]
    if windows.duplicated(['L','H','split','origin_hour']).any():
        raise ValueError('Duplicate origin/configuration identity')
    n = windows.groupby(['split','origin_hour']).size()
    keys = n[n.eq(config_count)].reset_index()[['split','origin_hour']]
    keys['origin_utc'] = pd.to_datetime(keys.origin_hour * 3600, unit='s', utc=True)
    return keys.sort_values(['split','origin_hour']).reset_index(drop=True)


def configuration_comparison(windows, rejected, total_ticks):
    common = common_cohort(windows)
    common_sets = {s:set(g.origin_hour) for s,g in common.groupby('split')}
    rows = []
    for (l,h), group in windows.groupby(['L','H']):
        lost = int(rejected[(rejected.L == l) & (rejected.H == h)]['count'].sum())
        if len(group) + lost != total_ticks:
            raise ValueError('Accepted/rejected count reconciliation failed')
        for split, data in group.groupby('split'):
            rows.append(dict(L=int(l), H=int(h), horizon_hours=int(h*6), split=split,
                native_cohort_samples=len(data), native_cohort_sha256=fingerprint_origins(data.origin_hour),
                common_cohort_samples=len(common_sets[split]),
                common_cohort_sha256=fingerprint_origins(common_sets[split]),
                native_extra_origins=len(data)-len(common_sets[split]),
                status='VERIFIED', interpretation='data coverage only; no model performance comparison'))
    return pd.DataFrame(rows), common


def metric_definitions():
    data = [
        ('raw_messages','count(decoded messages)','messages','descriptive'),
        ('unique_messages','count(distinct canonical source identities)','messages','descriptive'),
        ('duplicate_messages','raw_messages - unique_messages','messages','descriptive'),
        ('duplicate_rate_pct','100 * duplicate_messages / raw_messages','%','descriptive'),
        ('physical_files','count(inventory rows excluding ZIP members)','files','descriptive'),
        ('archive_payloads','count(inventory ZIP-member rows)','payloads','descriptive'),
        ('canonical_ticks','count(canonical UTC timestamps, including missing ticks)','states','descriptive'),
        ('complete_states','sum(all 7 channels * 18 cells have QC=0)','states','higher coverage'),
        ('invalid_states','canonical_ticks - complete_states','states','lower missingness'),
        ('state_completeness_pct','100 * complete_states / canonical_ticks','%','higher coverage'),
        ('accepted_windows','count(complete X/Y accepted by origin split)','origin/configuration pairs','descriptive'),
        ('rejected_windows','sum(mutually exclusive rejection counts)','origin/configuration pairs','descriptive'),
        ('window_retention_pct','100 * accepted_windows / (canonical_ticks * configurations)','%','coverage only'),
        ('label_boundary_gap_hours','next_first_label_interval_start - previous_last_label_end','h','>=0 means disjoint interval interiors'),
        ('grib_max_abs_difference','max(abs(canonical_value - independently_reaggregated_GRIB_value))','target native unit','smaller'),
        ('monthly_coverage_pct','100 * complete_states / (calendar_days * 4)','%','higher coverage'),
        ('source_files','count(audited source files used)','files','descriptive'),
    ]
    forecast = [
        ('MAE','mean(abs(forecast-reference))','target native unit','smaller'),
        ('RMSE','sqrt(mean((forecast-reference)^2))','target native unit','smaller'),
        ('Bias','mean(forecast-reference)','target native unit','positive = overforecast; ideal 0'),
        ('Skill','1 - loss_model/loss_baseline; same loss and cohort','1','larger; baseline loss 0 -> unavailable'),
        ('POD','hits/(hits+misses)','1','larger'),
        ('FAR','false_alarms/(hits+false_alarms)','1','smaller; not probability of false detection'),
        ('CSI','hits/(hits+misses+false_alarms)','1','larger'),
        ('ETS','(hits-random_hits)/(hits+misses+false_alarms-random_hits); random_hits=(hits+misses)*(hits+false_alarms)/N','1','larger'),
        ('Brier_Score','mean((p-I(reference>=threshold))^2)','1','smaller'),
        ('CRPS','mean_m(abs(x_m-y)) - sum_mn(abs(x_m-x_n))/(2*M^2)','target native unit','smaller'),
    ]
    rows = [dict(metric=n,formula=f,unit=u,direction=d,aggregation='explicit population in processing_metrics.csv',
                 sign_convention='counts/rates nonnegative; no forecasting error') for n,f,u,d in data]
    rows += [dict(metric=n,formula=f,unit='target native unit',direction='descriptive',
                  aggregation='finite values only; per variable/time/grid partition; empty -> NOT_AVAILABLE',
                  sign_convention='physical value, no forecasting error') for n,f in [
                      ('minimum','min(x)'),('maximum','max(x)'),('mean','sum(x)/N'),
                      ('std','sqrt(mean((x-mean(x))^2)); ddof=0'),
                      ('q01_q25_q50_q75_q99','numpy.quantile(x, [0.01,0.25,0.50,0.75,0.99], method=linear)')]]
    rows += [dict(metric=n,formula=f,unit=u,direction=d,
                  aggregation='same valid cohort; by target/lead/split/season/grid; zero denominator -> NOT_AVAILABLE',
                  sign_convention='error = forecast - reference; rain event reference >= threshold') for n,f,u,d in forecast]
    return pd.DataFrame(rows)


def unavailable_models():
    rows = []
    for model in ('Persistence','Climatology','LightGBM'):
        for metric in ('MAE','RMSE','Bias','Skill','POD','FAR','CSI','ETS','Brier_Score','CRPS'):
            rows.append(dict(model=model, model_version='NOT_AVAILABLE', metric=metric,
                value=None, split='NOT_AVAILABLE', cohort_sha256='NOT_AVAILABLE',
                target='NOT_AVAILABLE', horizon_hours=None, unit='see metric_dictionary.csv; target not evaluated',
                status='NOT_AVAILABLE', reason='No forecasting experiment in Phase 0/1; no predictions exist in this experiment'))
    return pd.DataFrame(rows)


def phase0_tables(root, out, inputs):
    inv = pd.read_csv(root / 'reports/weather_ai/data_inventory.csv')
    cov = pd.read_csv(root / 'reports/weather_ai/variable_coverage.csv')
    physical = ~inv.kind.str.contains('ZIP member', regex=False)
    summary = inv.groupby(['source','kind','status'], dropna=False).agg(
        files=('path','size'), bytes=('bytes','sum'), messages_or_rows=('messages_or_rows','sum')).reset_index()
    # Missing counts must stay unavailable rather than groupby.sum() returning 0.
    missing_counts = inv.groupby(['source','kind','status'],dropna=False).messages_or_rows.count().to_numpy()==0
    summary.loc[missing_counts,'messages_or_rows'] = np.nan
    table(out/'source_inventory_summary.csv',summary)
    era = cov[cov.source.eq('ERA5_historical')].copy()
    cols = ['shortName','units','records','unique_message_identities','duplicate_messages',
            'conflicting_duplicate_messages','missing_values','nonfinite_values']
    comparison = era[cols].rename(columns={'shortName':'variable','records':'before_messages',
        'unique_message_identities':'after_unique_messages'})
    comparison['duplicate_rate_pct'] = comparison.duplicate_messages/comparison.before_messages*100
    comparison['status'] = 'VERIFIED'
    table(out/'configuration_comparison.csv',comparison)
    keep = ['status','source','shortName','typeOfLevel','level','units','records','valid_count',
            'missing_values','nonfinite_values','conflicting_duplicate_messages','evidence']
    table(out/'variable_metrics.csv',cov[keep].assign(status=cov.status.map(
        lambda s:'VERIFIED' if s=='VERIFIED' else 'NOT_AVAILABLE')))
    measured = [
        ('physical_files',int(physical.sum()),'files','inventory physical file rows'),
        ('archive_payloads',int((~physical).sum()),'payloads','inventory ZIP member rows; copies excluded from physical totals'),
        ('raw_messages',int(inv.loc[inv.kind.eq('GRIB'),'messages_or_rows'].sum()),'messages','physical GRIB files only'),
        ('raw_messages',int(era.records.sum()),'messages','ERA5_historical all variables'),
        ('unique_messages',int(era.unique_message_identities.sum()),'messages','ERA5_historical all variables'),
        ('duplicate_messages',int(era.duplicate_messages.sum()),'messages','ERA5_historical all variables'),
        ('duplicate_rate_pct',float(era.duplicate_messages.sum()/era.records.sum()*100),'%','ERA5_historical all variables'),
    ]
    original_text=(root/'reports/weather_ai/data_readiness_audit.md').read_text(encoding='utf-8')
    declared_packages={name:re.search(re.escape(label)+r' \*\*([\d.]+)\*\*',original_text).group(1)
                       for name,label in [('eccodes','ecCodes'),('pyarrow','PyArrow'),
                                          ('pandas','Pandas'),('xarray','Xarray')]}
    return measured, dict(physical_files=int(physical.sum()),archive_payloads=int((~physical).sum()),
        era_raw=int(era.records.sum()), era_unique=int(era.unique_message_identities.sum()),
        era_duplicates=int(era.duplicate_messages.sum()),original_environment_status='NOT_AVAILABLE',
        original_package_versions_declared_in_locked_report=declared_packages,
        original_source_snapshot_status='NOT_AVAILABLE',
        snapshot_note='Current audit source archived; original executed source hash/environment not recorded in Phase 0 artifacts')


def describe(values):
    v = np.asarray(values).ravel()
    good = v[np.isfinite(v)]
    return dict(total_count=len(v),valid_count=len(good),missing_count=len(v)-len(good),
                minimum=float(good.min()) if len(good) else None,
                maximum=float(good.max()) if len(good) else None,
                mean=float(good.mean()) if len(good) else None,
                std=float(good.std()) if len(good) else None,
                status='VERIFIED' if len(good) else 'NOT_AVAILABLE')


def phase1_tables(root, out, dataset_version, inputs):
    dataset = root/'data/weather/research/era5_state'/dataset_version
    old_report = root/'reports/weather_ai/phase1'/dataset_version
    result = verify_dataset(dataset)
    schema = json.loads((dataset/'schema.json').read_text(encoding='utf-8'))
    manifest = json.loads((dataset/'manifest.json').read_text(encoding='utf-8'))
    for source in json.loads((dataset/'sources.json').read_text(encoding='utf-8')):
        if sha256(root/source['path']) != source['sha256']:
            raise ValueError(f"Original ERA5 source hash mismatch: {source['path']}")
        inputs[source['path']] = source['sha256']
    if sha256(root/'pipelines/weather/era5_state_dataset.py') != manifest['builder_sha256']:
        raise ValueError('Current builder no longer matches original Phase 1 source; recover exact snapshot first')
    for path in [dataset/'manifest.json',*[dataset/n for n in manifest['files']]]:
        inputs[path.relative_to(root).as_posix()] = sha256(path)
    state = np.load(dataset/'states.npy',mmap_mode='r',allow_pickle=False)
    qc = np.load(dataset/'qc.npy',allow_pickle=False)
    times = np.load(dataset/'valid_hour.npy',allow_pickle=False)
    w = pd.read_parquet(dataset/'windows.parquet')
    raw = pd.read_parquet(dataset/'raw_lineage.parquet')
    reject = pd.read_csv(old_report/'rejected_samples.csv')
    for name in ('rejected_samples.csv','split_label_boundaries.csv','grib_sample_checks.json',
                 'validation.json','verification.json','final_acceptance.json'):
        path=old_report/name
        inputs[path.relative_to(root).as_posix()] = sha256(path)
    comparison, common = configuration_comparison(w,reject,len(times))
    table(out/'configuration_comparison.csv',comparison)
    table(out/'common_cohort_origins.csv',common)
    table(out/'rejected_samples.csv',reject)
    table(out/'split_label_boundaries.csv',pd.read_csv(old_report/'split_label_boundaries.csv'))
    good = (qc==0).all(axis=(1,2,3))
    stamps = pd.to_datetime(times*3600,unit='s',utc=True)
    month = stamps.strftime('%Y-%m')
    monthly = pd.DataFrame({'month':month,'good':good}).groupby('month').agg(
        timeline_ticks=('good','size'),complete_states=('good','sum')).reset_index()
    periods=pd.PeriodIndex(monthly.month,freq='M')
    monthly['year']=periods.year
    monthly['calendar_month']=periods.month
    monthly['expected_calendar_ticks']=periods.days_in_month*4
    monthly['boundary_ticks_outside_timeline']=monthly.expected_calendar_ticks-monthly.timeline_ticks
    monthly['coverage_pct']=monthly.complete_states/monthly.expected_calendar_ticks*100
    table(out/'monthly_coverage.csv',monthly)
    split=np.array([split_for_origin(int(t)) or 'excluded_or_embargo' for t in times])
    stats, monthly_stats, quantiles = [], [], []
    grid=[]
    for i,lat in enumerate(schema['latitude']):
        for j,lon in enumerate(schema['longitude']):
            grid.append(dict(latitude=lat,longitude=lon,
                             complete_states=int((qc[:,:,i,j]==0).all(axis=1).sum()),
                             total_timeline_ticks=len(times),status='VERIFIED'))
    table(out/'grid_coverage.csv',grid)
    for c,var in enumerate(CHANNELS):
        for s in ('train','validation','test','excluded_or_embargo'):
            a=state[split==s,c]
            for i,lat in enumerate(schema['latitude']):
                for j,lon in enumerate(schema['longitude']):
                    stats.append(dict(variable=var,unit=UNITS[c],split=s,latitude=lat,longitude=lon,
                                      **describe(a[:,i,j])))
            good_values=np.asarray(a)[np.isfinite(a)]
            if len(good_values):
                p=np.quantile(good_values,[.01,.25,.5,.75,.99])
                quantiles.append(dict(variable=var,unit=UNITS[c],split=s,count=len(good_values),
                    q01=p[0],q25=p[1],q50=p[2],q75=p[3],q99=p[4]))
        for m in sorted(set(month)):
            monthly_stats.append(dict(variable=var,unit=UNITS[c],month=m,**describe(state[month==m,c])))
    table(out/'variable_split_grid_statistics.csv',stats)
    table(out/'variable_month_statistics.csv',monthly_stats)
    table(out/'distribution_quantiles.csv',quantiles)
    window_time=pd.to_datetime(w.origin_hour*3600,unit='s',utc=True)
    details=w[['L','H','split']].copy()
    details['month']=window_time.dt.strftime('%Y-%m')
    season_map={12:'DJF',1:'DJF',2:'DJF',3:'MAM',4:'MAM',5:'MAM',6:'JJA',7:'JJA',8:'JJA',9:'SON',10:'SON',11:'SON'}
    details['season']=window_time.dt.month.map(season_map)
    table(out/'window_month_coverage.csv',details.groupby(['L','H','split','month']).size().rename('samples').reset_index())
    table(out/'window_season_coverage.csv',details.groupby(['L','H','split','season']).size().rename('samples').reset_index())
    raw_check=json.loads((old_report/'grib_sample_checks.json').read_text(encoding='utf-8'))
    table(out/'grib_validation_comparisons.csv',pd.DataFrame(raw_check['comparisons']).drop(columns='source_messages'))
    raw_by_var=raw.groupby('channel_index').agg(before_messages=('record_id','size'),
                    after_unique_messages=('primary_record_id','nunique')).reset_index()
    raw_by_var['variable']=raw_by_var.channel_index.map(dict(enumerate(CHANNELS)))
    raw_by_var['duplicate_messages']=raw_by_var.before_messages-raw_by_var.after_unique_messages
    table(out/'source_deduplication.csv',raw_by_var)
    n_complete=int(good.sum())
    measured=[
        ('source_files',manifest['source_count'],'files','audited ERA5 historical source files'),
        ('raw_messages',len(raw),'messages','ERA5 historical surface'),
        ('unique_messages',int(raw.primary_record_id.nunique()),'messages','ERA5 historical surface'),
        ('duplicate_messages',int(len(raw)-raw.primary_record_id.nunique()),'messages','ERA5 historical surface'),
        ('canonical_ticks',len(times),'states','entire canonical timeline including gaps'),
        ('complete_states',n_complete,'states','all 7 channels * 18 cells valid'),
        ('invalid_states',len(times)-n_complete,'states','at least one required value/interval missing'),
        ('state_completeness_pct',n_complete/len(times)*100,'%','entire canonical timeline including gaps'),
        ('accepted_windows',len(w),'origin/configuration pairs','15 L/H configurations after split/QC'),
        ('rejected_windows',int(reject['count'].sum()),'origin/configuration pairs','15 L/H configurations, mutually exclusive reasons'),
        ('window_retention_pct',len(w)/(len(times)*15)*100,'%','all timeline origins * 15 L/H configurations'),
    ]
    context=dict(dataset_version=dataset_version,canonical_ticks=len(times),complete_states=n_complete,
        accepted_windows=len(w),rejected_windows=int(reject['count'].sum()),
        common_cohort_counts=common.groupby('split').size().to_dict(),
        original_packages=manifest['packages'],original_dataset_manifest_sha256=sha256(dataset/'manifest.json'),
        original_created_at=manifest['created_at'],
        original_builder_sha256=manifest['builder_sha256'],original_builder_source_status='VERIFIED',
        original_python_os_hardware_runtime_seed_status='NOT_AVAILABLE',
        source_count=manifest['source_count'],grib_comparisons=len(raw_check['comparisons']),
        grib_compared_values=int(sum(x['grid_values_verified'] for x in raw_check['comparisons'])),
        grib_max_absolute_error=raw_check['max_absolute_error'],verification=result,
        zero_complete_calendar_months=int((monthly.complete_states==0).sum()))
    return measured,context


def figure_export(experiment):
    """Only CSV intermediates/config feed PNGs; no dataset or model reads."""
    experiment=Path(experiment)
    cfg=json.loads((experiment/'config.json').read_text(encoding='utf-8'))
    phase=cfg['phase']
    figures=experiment/'figures'
    figures.mkdir(exist_ok=True)
    entries=[]
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,
        'axes.spines.right':False,'axes.titleweight':'semibold','savefig.facecolor':'white'})

    def save(fig,name,title,sources,caption,split,unit,left=.09,top=.86):
        fig.suptitle(title,fontsize=14,y=.985)
        fig.text(.5,.935,f"Dataset: {cfg['dataset_version']}    Splits: {split}    Model: NOT_AVAILABLE (data only)",
                 ha='center',fontsize=8)
        fig.text(.5,.015,textwrap.fill(caption,width=145),ha='center',va='bottom',fontsize=8)
        fig.subplots_adjust(top=top,bottom=.21,left=left,right=.94,wspace=.35)
        fig.canvas.draw()
        renderer=fig.canvas.get_renderer()
        for ax in fig.axes:
            bounds=ax.get_tightbbox(renderer)
            if bounds.x0 < 0 or bounds.y0 < 0 or bounds.x1 > fig.bbox.width or bounds.y1 > fig.bbox.height:
                raise ValueError(f'Figure labels exceed canvas: {name}')
        fig.savefig(figures/name,dpi=cfg['figure_dpi'],metadata={'Software':VERSION})
        plt.close(fig)
        entries.append(dict(figure=name,title=title,caption=caption,source_tables=';'.join(sources),
            split=split,dataset_version=cfg['dataset_version'],model_version='NOT_AVAILABLE',
            units=unit,dpi=cfg['figure_dpi'],layout_bounds_verified=True,status='VERIFIED'))

    if phase=='phase0':
        a=pd.read_csv(experiment/'source_inventory_summary.csv')
        a=a[~a.kind.str.contains('ZIP member',regex=False)].groupby('source').files.sum().sort_values()
        fig,ax=plt.subplots(figsize=(12,6))
        bars=ax.barh(a.index,a.values,color='#2166ac',label='Physical files')
        ax.bar_label(bars,padding=4,fmt='%d')
        ax.set_xlim(0,max(a.values)*1.18)
        ax.set_xlabel('Physical files [count]'); ax.set_ylabel('Audited source family'); ax.legend(loc='lower right')
        save(fig,'01_source_inventory.png','Phase 0: physical weather-data inventory',
            ['source_inventory_summary.csv'],'Each bar counts physical files. ZIP members are excluded to avoid counting archive copies as independent data.',
            'all audited data; not a training split','files',left=.30)
        a=pd.read_csv(experiment/'configuration_comparison.csv').sort_values('variable')
        fig,ax=plt.subplots(figsize=(12,5.5))
        ax.bar(a.variable,a.after_unique_messages,label='Unique messages',color='#2166ac')
        ax.bar(a.variable,a.duplicate_messages,bottom=a.after_unique_messages,label='Exact duplicates',color='#c77700')
        ax.set_xlabel('ERA5 surface variable'); ax.set_ylabel('Decoded GRIB messages [count]'); ax.legend()
        save(fig,'02_era5_duplicate_messages.png','Phase 0: ERA5 message counts before and after deduplication',
            ['configuration_comparison.csv'],'Duplicates reproduce existing decoded values. Removing copies changes storage/sample accounting, not forecast skill or atmospheric coverage.',
            'all historical ERA5; not a training split','messages')
    else:
        a=pd.read_csv(experiment/'monthly_coverage.csv')
        heat=a.pivot(index='year',columns='calendar_month',values='coverage_pct').reindex(columns=range(1,13))
        fig,ax=plt.subplots(figsize=(12,6.5))
        cmap=plt.get_cmap('viridis').copy(); cmap.set_bad('#e0e0e0')
        im=ax.imshow(heat,aspect='auto',vmin=0,vmax=100,cmap=cmap)
        ax.set_xticks(range(12),[str(x) for x in range(1,13)]); ax.set_yticks(range(len(heat)),heat.index)
        ax.set_xlabel('Calendar month [UTC]'); ax.set_ylabel('Calendar year [UTC]')
        fig.colorbar(im,ax=ax,label='Complete states / calendar 6-hour slots [%]',pad=.02)
        save(fig,'01_monthly_state_coverage.png','Phase 1: monthly coverage of complete ERA5 states',
            ['monthly_coverage.csv'],'Denominator is calendar days x 4, including the first boundary slot absent from the canonical timeline. Grey months are outside the audited archive; zero coverage is a measured gap.',
            'entire archive, including excluded periods','%')
        a=pd.read_csv(experiment/'configuration_comparison.csv')
        fig,axes=plt.subplots(1,3,figsize=(13,5.5),sharey=True)
        for ax,l in zip(axes,L_VALUES):
            for split in ('train','validation','test'):
                v=a[(a.L==l)&a.split.eq(split)].sort_values('H')
                ax.plot(v.H,v.native_cohort_samples,'o-',label=split,color=COLORS[split])
            ax.set_title(f'History L={l}'); ax.set_xlabel('Forecast horizon H [6-hour steps]')
            ax.set_xticks(H_VALUES); ax.grid(axis='y',alpha=.2)
        axes[0].set_ylabel('Accepted forecast origins [count]'); axes[-1].legend()
        save(fig,'02_window_counts.png','Phase 1: window coverage by history, horizon and split',
            ['configuration_comparison.csv'],'Native eligibility differs across configurations; these are coverage counts, not a model ranking. Common-cohort counts and hashes are exported for future paired experiments.',
            'train / validation / test','forecast origins')
        a=pd.read_csv(experiment/'rejected_samples.csv')
        a=a.groupby(['L','H','reason'])['count'].sum().unstack(fill_value=0)
        fig,ax=plt.subplots(figsize=(13,6))
        bottom=np.zeros(len(a))
        colors=['#c77700','#8c6bb1','#d95f5f','#2166ac','#27846b']
        for color,reason in zip(colors,a.columns):
            ax.bar(np.arange(len(a)),a[reason],bottom=bottom,label=reason.replace('_',' '),color=color)
            bottom+=a[reason].to_numpy()
        ax.set_xticks(range(len(a)),[f'{l}/{h}' for l,h in a.index],rotation=45)
        ax.set_xlabel('History / horizon L/H [6-hour steps]'); ax.set_ylabel('Rejected origin/configuration pairs [count]')
        ax.legend(fontsize=8,ncol=2,loc='lower center',bbox_to_anchor=(.5,1.01))
        save(fig,'03_window_rejections.png','Phase 1: reasons for excluding supervised windows',
            ['rejected_samples.csv'],'Reasons are mutually exclusive in the builder precedence. An origin is counted separately for each L/H configuration. No gap is filled or bridged.',
            'all timeline origins, including embargo / outside splits','origin/configuration pairs',top=.80)
        a=pd.read_csv(experiment/'distribution_quantiles.csv')
        fig,axes=plt.subplots(2,4,figsize=(14,8.5))
        for c,(ax,var) in enumerate(zip(axes.flat,CHANNELS)):
            group=a[a.variable.eq(var)]
            boxes=[]
            for split in ('train','validation','test'):
                row=group[group.split.eq(split)].iloc[0]
                scale=1e-6 if c>=5 else 1.
                offset=273.15 if c<2 else 0.
                boxes.append(dict(label=split,whislo=(row.q01-offset)*scale,
                    q1=(row.q25-offset)*scale,med=(row.q50-offset)*scale,
                    q3=(row.q75-offset)*scale,whishi=(row.q99-offset)*scale,fliers=[]))
            artists=ax.bxp(boxes,showfliers=False,patch_artist=True)
            for box,split in zip(artists['boxes'],('train','validation','test')):
                box.set_facecolor(COLORS[split]); box.set_alpha(.65)
            unit='deg C' if c<2 else ('MJ m-2 / 6h' if c>=5 else UNITS[c])
            ax.set_title(var); ax.set_ylabel(f'Value [{unit}]'); ax.tick_params(axis='x',labelsize=8)
        axes.flat[-1].axis('off')
        save(fig,'04_variable_distributions.png','Phase 1: observed ERA5 distributions across temporal partitions',
            ['distribution_quantiles.csv','variable_split_grid_statistics.csv'],
            'Boxes: 25/50/75 percentiles; whiskers: 1/99 percentiles; extremes omitted from this display, retained in min/max tables. Partitions use state valid time, not model errors. Temperatures in deg C; radiation in MJ m-2 per 6h.',
            'train / validation / test state-time partitions','per-variable axis units')
        a=pd.read_csv(experiment/'grid_coverage.csv')
        heat=a.pivot(index='latitude',columns='longitude',values='complete_states').sort_index(ascending=False)
        fig,ax=plt.subplots(figsize=(9,7))
        im=ax.imshow(heat,aspect='auto',vmin=0,vmax=max(1,heat.to_numpy().max()),cmap='Blues')
        ax.set_xticks(range(len(heat.columns)),heat.columns); ax.set_yticks(range(len(heat.index)),heat.index)
        for (i,j),value in np.ndenumerate(heat.to_numpy()):
            ax.text(j,i,f'{int(value):,}',ha='center',va='center',color='white')
        ax.set_xlabel('Longitude [degrees east]'); ax.set_ylabel('Latitude [degrees north]')
        fig.colorbar(im,ax=ax,label='Complete seven-variable states [count]',pad=.03)
        save(fig,'05_grid_coverage.png','Phase 1: state coverage at all 18 audited grid points',
            ['grid_coverage.csv'],'Each cell requires all seven surface variables. This is the audited rectangular grid; the figure does not assert that every grid centre lies inside the former provincial boundary.',
            'entire canonical archive','states')
    table(experiment/'figure_index.csv',entries)
    return entries


def reports(out,phase,context):
    cfg=json.loads((out/'config.json').read_text(encoding='utf-8'))
    phase1=phase=='phase1'
    processing=pd.read_csv(out/'processing_metrics.csv')
    rows='\n'.join(f"| {r.metric} | {r.value:,.8g} | {r.unit} | {r.population} |" for r in processing.itertuples())
    captions=pd.read_csv(out/'figure_index.csv')
    prior=pd.read_csv(out/'prior_reporting_attempts.csv')
    prior_note=('**VERIFIED**: prior_reporting_attempts.csv giữ reporting runs trước đã được visual QA và lý do chưa nghiệm thu. '
                'Bản v1 lộ nhãn nguồn bị cắt ở Phase 0 và legend gần subtitle ở Phase 1. Bản hiện tại dành margin riêng và kiểm text bounds; số liệu nguồn giữ nguyên. Đây là lỗi trình bày báo cáo, không phải model trial.'
                if len(prior) else '**NOT_AVAILABLE**: không có reporting attempt trước kèm visual QA trong phạm vi input; không suy ra lịch sử có 0 failed attempts.')
    figures='\n\n'.join(f"![{r.title}](figures/{r.figure})\n\n*{r.caption}*" for r in captions.itertuples())
    methods=f"""# {phase.upper()} — Báo cáo phương pháp nghiên cứu

Ngày bổ sung: **{cfg['report_date']}**, Asia/Saigon. Experiment `{cfg['run_id']}`. Dataset `{cfg['dataset_version']}`. Reporting code `{VERSION}`. Đây là gói bổ sung từ bằng chứng cũ và kiểm lại file hiện có; không chạy lại acquisition/training, không sửa raw/dataset/release.

## Nguồn và tái lập

**VERIFIED**: experiment_manifest.json khóa input/source/output SHA256. `sources/code/` giữ byte mã nguồn hiện có, `sources/inputs/` giữ bảng/config/bằng chứng đã đọc. `config.json` lưu tham số reporting và contract, `environment.json` lưu Python/OS/package của **report run hiện tại**. `sources/test_results.txt` lưu test log nếu được cung cấp; thiếu log được ghi NOT_AVAILABLE, không tái sử dụng một số pass tưởng tượng.

{'**VERIFIED**: builder Phase 1 được snapshot sau khi hash khớp original dataset manifest. Bốn package version gốc được giữ trong original_run_evidence.json. Python/OS/hardware/runtime/seed gốc chưa được log đầy đủ: **NOT_AVAILABLE**. Không gọi môi trường reporting là môi trường build gốc.' if phase1 else '**NOT_AVAILABLE**: chưa có hash mã audit đã chạy gốc hoặc full execution environment của Phase 0. Current source snapshot đã lưu nhưng chưa chứng minh trùng byte bản audit gốc. Không thể phục dựng bằng cách đo máy hôm nay.'}

Reporting và data preparation không dùng phép lấy mẫu ngẫu nhiên: seed=null, lý do deterministic. Không đặt seed giả cho run gốc. Raw predictions, learning curves, hyperparameter trials, model ablation và model significance đều **NOT_AVAILABLE** vì phase data-only chưa chạy forecasting experiment. Tham số training và forecast model version cũng NOT_AVAILABLE.

## Population, biến và temporal contract

{'ERA5-only: 2t/2d [K], 10u/10v [m s-1], tp [mm trên interval 6h], ssr/str [J m-2 trên interval 6h]. Instant tại t; accum cộng đúng sáu hourly intervals (t-6h,t], tp nhân 1000 từ m; giữ dấu str, không zero-fill/regrid/clip. Canonical float64 [time,7,6,3]; QC/missing và full raw lineage được giữ trong dataset đã khóa. X gồm L=4/8/28 state kết thúc origin; Y gồm H=1/4/12/28/60 state từ origin+6h. Chỉ windows đủ mọi biến/grid được nhận.' if phase1 else 'Inventory đã có tách physical files khỏi ZIP-member copies. Tóm tắt không cộng các archive copies vào physical count. ERA5_historical per-variable before/after là decoded message counts, không phải số mẫu forecast độc lập. Nguồn khác và những biến/tầng thiếu được giữ trong variable_metrics.csv, không suy từ tên thư mục.'}

{'Train origins <2024-01-01; validation [2024-01-16,2025-01-01); test [2025-01-16,2026-07-01), UTC. Fixed embargo 360h; labels được phép vào embargo hoặc tháng 07/2026 nhưng intervals không chồng giữa splits. History đã quan trắc từ split trước được phép dùng. Normalization chỉ unique train X states, không Y/validation/test; rolling-origin với cutoff sớm hơn cần refit theo train prefix. available_at=NULL: retrospective ERA5 final perfect-initial-condition, không operational replay.' if phase1 else 'Phase 0 không có train/validation/test model experiment. Các gap/missing/metadata có trong coverage/inventory nguồn; không diễn giải metadata completeness thành forecasting accuracy.'}

## Metric, cohort và figures

`metric_dictionary.csv` là từ điển công thức/unit/direction/sign. Counts và tỷ lệ giữ đúng population; denominator zero không đổi thành zero. `model_comparison.csv` ghi metric **NOT_AVAILABLE**, ô value numeric trống. Quy ước forecasting để dùng phase sau: error=forecast-reference; Bias dương là overforecast; skill=1-loss_model/loss_baseline. Chưa tính forecast loss trong gói này.

{'`configuration_comparison.csv` so coverage trên native cohorts và common cohort riêng theo split; common_cohort_origins.csv lưu khóa origin và hash. Đây không phải model comparison hoặc hyperparameter selection. Baseline/model Phase 2 phải dùng cùng valid cohort, target/interval/grid/cutoff và không chọn bằng test. variable_split_grid_statistics.csv phân nhóm theo state valid time; loại embargo ghi riêng. Quantile phân phối không phải uncertainty/confidence interval của forecast. monthly_coverage.csv dùng denominator calendar days×4, nên cả boundary slot vắng ngoài timeline được hiển thị; không tạo thêm canonical state. Mùa dùng calendar DJF/MAM/JJA/SON.' if phase1 else 'configuration_comparison.csv so counts ERA5 từng biến trước/sau dedupe; không có baseline cohort vì chưa tạo forecasting experiment. Không dùng bảng này để chọn model hoặc tuyên bố skill.'}

PNG 300 DPI, tiêu đề/trục/unit/legend hoặc colorbar, split, dataset/model version, caption trong figure_index.csv. Tất cả figures chỉ đọc CSV intermediates đã lưu; regenerate bằng subcommand render và kiểm checksum. Không chỉnh PNG bằng tay. Giữ nguyên dữ liệu trung gian được tham chiếu để tái tạo số liệu.

## Lệnh tái tạo

Chạy tại repo root: `{cfg['rebuild_command']}`. Với run đã lưu: `python -m pipelines.weather.research_reporting verify --experiment {out.as_posix()}` và `python -m pipelines.weather.research_reporting render --experiment {out.as_posix()}`. Code snapshot cần được khôi phục đúng relative paths trong workspace riêng để tái lập code version; manifest giữ cả hash input gốc. Run mới từ chối output đã tồn tại.
"""
    if phase1:
        interpretation=f"""**VERIFIED**: {context['complete_states']:,}/{context['canonical_ticks']:,} states đầy đủ; {context['accepted_windows']:,} cặp origin/configuration được nhận và {context['rejected_windows']:,} bị loại. Gaps dài giai đoạn 2014–2017 làm giảm coverage; {context['zero_complete_calendar_months']} tháng trong timeline không có complete state. Dedup không tạo thêm atmospheric observations.

**VERIFIED**: common cohort có train={context['common_cohort_counts']['train']:,}, validation={context['common_cohort_counts']['validation']:,}, test={context['common_cohort_counts']['test']:,} origins. Native train sample count giảm khi L/H tăng vì window chạm biên các đoạn thiếu, trong khi validation/test nằm trên chuỗi dài liên tục và archive có nhãn qua tháng 07/2026. Các cấu hình có coverage khác nhau; chưa có bằng chứng cấu hình nào forecast tốt hơn. Không dùng test distribution/coverage để chọn mô hình.

**VERIFIED**: đối chiếu độc lập lưu từ Phase 1 gồm {context['grib_compared_values']:,} giá trị, max absolute difference {context['grib_max_absolute_error']}; là phép kiểm aggregation/unit, không phải forecast MAE. Per-variable error trong grib_validation_comparisons.csv giữ unit riêng; không cộng sai số nhiều biến khác đơn vị. Kiểm checksum và window validation đã chạy lại; không diễn giải revalidation thành một lần training mới.

**EXPERIMENTAL**: dataset dùng được cho baseline surface offline trên phạm vi đã xác minh. Lưới nhỏ, các windows/grid tương quan, thiếu năm không thể khắc phục bằng duplication. Distribution plots mô tả dữ liệu theo thời gian, không phải bằng chứng model robust hoặc causal explanation của weather. Upper-air và operational availability vẫn thiếu.
"""
        gate='**GO** cho Phase 2 Persistence, Climatology train-only và LightGBM lag-only surface offline, khóa cohort/protocol trước test; runtime LightGBM chưa được thử. **NO-GO** cho tuyên bố operational/15-day skill và multi-level/Aurora chuẩn. Chưa chạy baseline hoặc training.'
    else:
        interpretation=f"""**VERIFIED**: inventory có {context['physical_files']:,} physical files và {context['archive_payloads']:,} ZIP-member payloads. ERA5 historical có {context['era_raw']:,} decoded messages nhưng chỉ {context['era_unique']:,} unique identities; {context['era_duplicates']:,} bản sao không tăng số trạng thái độc lập. Đây là nguyên nhân phải dedupe trước xây dataset; retention không đo forecasting accuracy.

**NOT_AVAILABLE**: so model/baseline theo biến/lead/mùa/grid, raw predictions, learning curves và ablation training vì Phase 0 chưa thực hiện forecast experiment. Metadata cho thấy pressure-level reanalysis và available_at thực chưa có; không thể lấy TIGGE future forecast thay nhãn analysis. Các mô tả skill hoặc ổn định chưa được kiểm nghiệm.
"""
        gate='**GO có điều kiện** cho Phase 1 xây canonical surface/windows có mask và purge. Phase 1 hiện đã thực hiện ở experiment riêng, không gán ngược kết quả đó thành training của Phase 0. **NO-GO** cho độc lập multi-level/operational 15 ngày với bằng chứng Phase 0.'
    results=f"""# {phase.upper()} — Báo cáo kết quả thực nghiệm dữ liệu

Ngày bổ sung **{cfg['report_date']}**, Asia/Saigon. Dataset `{cfg['dataset_version']}`, experiment `{cfg['run_id']}`, model version **NOT_AVAILABLE**. Số liệu lấy từ file thực, không có dự đoán minh họa hoặc metric model giả.

## Kết quả đo

| Metric | Value | Unit | Population |
|---|---:|---|---|
{rows}

## Diễn giải và đối chứng

{interpretation}

## Thất bại, giới hạn và missing metrics

`limitations.csv` phân biệt gap đã thấy, thiếu bằng chứng và phép thử chưa chạy. **NOT_AVAILABLE**: lịch sử failed attempts không được log đầy đủ; không kết luận có 0 failed trials. Các checks hiện tại được log trong reporting_validation.json; run lỗi để lại REPORT_INCOMPLETE.json và không có manifest thành công. Không loại các case xấu để tạo ảnh đẹp. **PROPOSED**: Phase training sau lưu mọi trial, predictions, learning curves, ablation và paired uncertainty theo protocol; không triển khai các việc đó trong lần bổ sung này.

Các model chưa được so sánh nên không có kết luận tốt/kém hơn baseline hoặc non-improvement định lượng. `model_comparison.csv` nêu từng missing metric. Original run environment không được log không thể phục dựng từ môi trường reporting hiện tại; xem original_run_evidence.json và environment.json.

{prior_note}

## Figures từ dữ liệu thật

{figures}

## Gate phase tiếp theo

{gate}
"""
    (out/'methods_report.md').write_text(methods,encoding='utf-8')
    (out/'results_report.md').write_text(results,encoding='utf-8')


def seal(out,inputs):
    config=json.loads((out/'config.json').read_text(encoding='utf-8'))
    files={p.relative_to(out).as_posix():dict(bytes=p.stat().st_size,sha256=sha256(p))
           for p in sorted(out.rglob('*')) if p.is_file() and p.name not in
           ('experiment_manifest.json','REPORT_INCOMPLETE.json')}
    manifest=dict(reporting_version=VERSION,phase=config['phase'],run_id=config['run_id'],
        status='VERIFIED',experiment_scope='data processing / validation; no forecasting model',
        dataset_version=config['dataset_version'],inputs=inputs,files=files,
        source_manifest='sources/inputs; original source paths/hashes in locked input tables',
        raw_predictions_status='NOT_AVAILABLE',random_seed=config['random_seed'],
        model_performance_claims='NOT_AVAILABLE',original_run='original_run_evidence.json',
        current_reporting_environment='environment.json')
    dump(out/'experiment_manifest.json',manifest)
    return manifest


def verify(experiment,check_inputs=True):
    experiment=Path(experiment).resolve()
    if (experiment/'REPORT_INCOMPLETE.json').exists():
        raise ValueError('Reporting experiment is incomplete')
    m=json.loads((experiment/'experiment_manifest.json').read_text(encoding='utf-8'))
    for name,record in m['files'].items():
        if sha256(experiment/name)!=record['sha256']:
            raise ValueError(f'Output checksum mismatch: {name}')
    root=Path(json.loads((experiment/'config.json').read_text(encoding='utf-8'))['workspace_root'])
    if check_inputs:
        for name,digest in m['inputs'].items():
            if sha256(root/name)!=digest:
                raise ValueError(f'Input checksum mismatch: {name}')
    return dict(status='VERIFIED',output_files=len(m['files']),input_files=len(m['inputs']),phase=m['phase'])


def build(root,phase,run_id,dataset_version=DATASET_VERSION,test_log=None,report_date=None):
    root=Path(root).resolve()
    if report_date is None:
        raise ValueError('Supply the client reporting date explicitly')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,79}',run_id):
        raise ValueError('Use a simple experiment directory name')
    parent=root/'reports/weather_ai'/phase
    if phase=='phase1': parent/=dataset_version
    out=parent/run_id
    if out.exists(): raise FileExistsError('Immutable experiment: choose a new run ID')
    out.mkdir(parents=True)
    dump(out/'REPORT_INCOMPLETE.json',{'status':'INCOMPLETE','phase':phase})
    cfg=dict(phase=phase,run_id=run_id,reporting_version=VERSION,
        dataset_version=dataset_version if phase=='phase1' else 'phase0_audit_20261121',
        report_date=pd.Timestamp(report_date).strftime('%d/%m/%Y'),
        workspace_root=str(root),figure_dpi=300,L=list(L_VALUES),H=list(H_VALUES),
        timestep_hours=6,model_version='NOT_AVAILABLE',training=False,inference=False,
        random_seed={'value':None,'status':'NOT_AVAILABLE','reason':'Deterministic reporting; no stochastic algorithm'},
        configuration_selection='none; no test-based model/hyperparameter selection',
        common_cohort_policy='intersection of origins across all L/H within split; coverage comparison only',
        original_run_environment='NOT_AVAILABLE except explicitly preserved original metadata',
        rebuild_command=f'python -m pipelines.weather.research_reporting build --phase {phase} --run-id NEW_ID --dataset-version {dataset_version} --report-date {report_date}')
    dump(out/'config.json',cfg)
    packages={d.metadata['Name']:d.version for d in importlib.metadata.distributions() if d.metadata['Name']}
    git_head=subprocess.run(['git','rev-parse','HEAD'],cwd=root,capture_output=True,text=True)
    git_changes=subprocess.run(['git','status','--porcelain','--untracked-files=no'],cwd=root,capture_output=True,text=True)
    dump(out/'environment.json',dict(scope='current reporting execution; not original data build',
        captured_at=datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')).isoformat(),python=sys.version,
        executable=sys.executable,platform=platform.platform(),machine=platform.machine(),
        processor=platform.processor(),packages=dict(sorted(packages.items())),
        accelerator_measurement={'status':'NOT_AVAILABLE','reason':'No training or hardware benchmark'},
        command_arguments=sys.argv,git_head=git_head.stdout.strip() if git_head.returncode==0 else 'NOT_AVAILABLE',
        tracked_git_status=git_changes.stdout if git_changes.returncode==0 else 'NOT_AVAILABLE',
        code_identity='Actual executed code is archived; Git HEAD alone does not represent a dirty workspace'))
    source_dir=out/'sources/code'
    source_dir.mkdir(parents=True)
    archive=['pipelines/weather/research_reporting.py','pipelines/weather/era5_state_dataset.py',
        'pipelines/weather/data_readiness_audit.py','tests/test_era5_state_dataset.py',
        'tests/test_weather_research_reporting.py','AGENTS.md',
        'docs/weather/WEATHER_AI_RESEARCH_REPORTING.md']
    for name in archive:
        src=root/name
        if not src.exists(): raise FileNotFoundError(f'Required source snapshot missing: {name}')
        dest=source_dir/name; dest.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(src,dest)
    inputs={}
    for name in AUDIT_FILES:
        p=root/'reports/weather_ai'/name
        inputs[p.relative_to(root).as_posix()]=sha256(p)
    evidence_dir=out/'sources/inputs'; evidence_dir.mkdir()
    for name in AUDIT_FILES:
        shutil.copy2(root/'reports/weather_ai'/name,evidence_dir/name)
    if phase=='phase0': measured,context=phase0_tables(root,out,inputs)
    else:
        measured,context=phase1_tables(root,out,dataset_version,inputs)
        for name in ('manifest.json','schema.json','sources.json'):
            shutil.copy2(root/'data/weather/research/era5_state'/dataset_version/name,evidence_dir/name)
        for name in ('grib_sample_checks.json','verification.json','final_acceptance.json'):
            shutil.copy2(root/'reports/weather_ai/phase1'/dataset_version/name,evidence_dir/name)
    dump(out/'original_run_evidence.json',context)
    test_status='NOT_AVAILABLE'
    if test_log:
        log_path=Path(test_log).resolve()
        text=log_path.read_text(encoding='utf-8')
        if 'passed' not in text or re.search(r'\d+ failed',text):
            raise ValueError('Test log does not record a passing run')
        shutil.copy2(log_path,out/'sources/test_results.txt')
        test_status='VERIFIED'
    table(out/'metric_dictionary.csv',metric_definitions())
    table(out/'processing_metrics.csv',[dict(metric=n,value=v,unit=u,population=p,status='VERIFIED',
        provenance='locked Phase 0 inventory/coverage' if phase=='phase0' else 'locked canonical tensor/raw lineage/window indices')
        for n,v,u,p in measured])
    table(out/'model_comparison.csv',unavailable_models())
    limits=[
        dict(item='forecast_metrics_predictions_learning_curves',status='NOT_AVAILABLE',reason='No forecasting experiment/training in this phase'),
        dict(item='historical_failed_attempt_log',status='NOT_AVAILABLE',reason='Complete original attempt registry was not recorded; cannot infer zero failed attempts'),
        dict(item='original_full_environment_hardware_runtime',status='NOT_AVAILABLE',reason='Not recorded at original run; current reporting environment is archived separately'),
        dict(item='operational_available_at',status='NOT_AVAILABLE',reason='ERA5 final archive has no actual historical delivery log'),
        dict(item='upper_air_analysis',status='NOT_AVAILABLE',reason='No verified ERA5 pressure-level reference in Phase 0 corpus'),
        dict(item='retrospective_generalization',status='EXPERIMENTAL',reason='Local 18-point grid, overlapping windows, historical test already viewed in MOS research'),
        dict(item='training_uncertainty_ablation',status='PROPOSED',reason='Must be designed and logged in a separately authorized training phase'),
        dict(item='reporting_unit_tests',status=test_status,reason='See sources/test_results.txt' if test_log else 'No test log supplied to reporting run'),
    ]
    table(out/'limitations.csv',limits)
    prior=[]
    for candidate in sorted(parent.iterdir()):
        qa_path=candidate/'visual_qa.json'
        if candidate!=out and qa_path.exists():
            qa=json.loads(qa_path.read_text(encoding='utf-8'))
            inputs[qa_path.relative_to(root).as_posix()]=sha256(qa_path)
            for issue in qa['findings']:
                prior.append(dict(experiment=candidate.name,phase=phase,
                    status='VERIFIED',outcome=qa['outcome'],finding=issue,
                    kind='reporting visual QA; not a forecasting model trial'))
    table(out/'prior_reporting_attempts.csv',pd.DataFrame(prior,columns=
        ['experiment','phase','status','outcome','finding','kind']))
    figure_export(out)
    reports(out,phase,context)
    dump(out/'reporting_validation.json',dict(status='VERIFIED',
        numeric_metrics_real=True,model_metrics_all_missing=bool(pd.read_csv(out/'model_comparison.csv').value.isna().all()),
        model_training_executed=False,unit_test_log_status=test_status,
        figure_count=len(list((out/'figures').glob('*.png'))),original_inputs_unchanged=True))
    for name,digest in inputs.items():
        if sha256(root/name)!=digest: raise ValueError(f'Input changed during reporting: {name}')
    seal(out,inputs)
    (out/'REPORT_INCOMPLETE.json').unlink()
    print(json.dumps(dict(path=str(out),verification=verify(out)),indent=2))
    return out


def render(experiment):
    experiment=Path(experiment).resolve()
    verify(experiment,check_inputs=False)
    m=json.loads((experiment/'experiment_manifest.json').read_text(encoding='utf-8'))
    current=sha256(Path(__file__))
    stored=m['files']['sources/code/pipelines/weather/research_reporting.py']['sha256']
    if current!=stored: raise ValueError('Use the archived reporting code version to render')
    before={n:r['sha256'] for n,r in m['files'].items() if n.startswith('figures/') or n=='figure_index.csv'}
    figure_export(experiment)
    after={n:sha256(experiment/n) for n in before}
    if before!=after:
        raise ValueError('Figures differ from archived output; environment/version differs, use a new experiment ID')
    return dict(status='VERIFIED',regenerated_figures=len(before)-1,byte_identical=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='command',required=True)
    b=sub.add_parser('build'); b.add_argument('--root',type=Path,default=Path('.'))
    b.add_argument('--phase',choices=['phase0','phase1','all'],required=True)
    b.add_argument('--run-id',required=True); b.add_argument('--dataset-version',default=DATASET_VERSION)
    b.add_argument('--report-date',required=True,help='Client reporting date, ISO YYYY-MM-DD')
    b.add_argument('--test-log',type=Path)
    for name in ('verify','render'):
        p=sub.add_parser(name); p.add_argument('--experiment',type=Path,required=True)
    args=parser.parse_args()
    if args.command=='build':
        for phase in (['phase0','phase1'] if args.phase=='all' else [args.phase]):
            try:
                build(args.root,phase,args.run_id,args.dataset_version,args.test_log,args.report_date)
            except Exception as exc:
                parent=args.root/'reports/weather_ai'/phase
                if phase=='phase1': parent/=args.dataset_version
                out=parent/args.run_id
                if (out/'REPORT_INCOMPLETE.json').exists():
                    dump(out/'failed_run.json',dict(execution_status='FAILED',evidence_status='VERIFIED',
                        exception_type=type(exc).__name__,message=str(exc),
                        timestamp=datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')).isoformat()))
                raise
    else: print(json.dumps((verify if args.command=='verify' else render)(args.experiment),indent=2))


if __name__=='__main__':
    main()
