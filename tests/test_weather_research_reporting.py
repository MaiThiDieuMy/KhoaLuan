"""Reporting tests use synthetic fixtures only; no synthetic result is published."""
import json

import numpy as np
import pandas as pd
import pytest
from PIL import Image

from pipelines.weather import research_reporting as r


def test_common_cohort_requires_all_configurations_and_preserves_splits():
    w=pd.DataFrame([(4,1,'train',1),(4,1,'train',2),(8,1,'train',2),
                    (8,1,'train',3),(4,1,'test',4),(8,1,'test',4)],
                   columns=['L','H','split','origin_hour'])
    cohort=r.common_cohort(w)
    assert set(zip(cohort.split,cohort.origin_hour))=={('train',2),('test',4)}
    assert r.fingerprint_origins([2,1,2])==r.fingerprint_origins([1,2])
    with pytest.raises(ValueError,match='Duplicate'):
        r.common_cohort(pd.concat([w,w.iloc[:1]]))


def test_comparison_reconciles_rejections_and_reports_native_vs_common():
    w=pd.DataFrame([(4,1,'train',1),(4,1,'train',2),(8,1,'train',2)],
                   columns=['L','H','split','origin_hour'])
    rejected=pd.DataFrame([dict(L=4,H=1,count=1),dict(L=8,H=1,count=2)])
    result,common=r.configuration_comparison(w,rejected,3)
    assert result.native_cohort_samples.tolist()==[2,1]
    assert result.common_cohort_samples.tolist()==[1,1]
    assert result.common_cohort_sha256.nunique()==1
    with pytest.raises(ValueError,match='reconciliation'):
        r.configuration_comparison(w,rejected,4)


def test_missing_statistics_and_unrun_models_are_not_zero():
    a=r.describe([np.nan,np.nan])
    assert a['valid_count']==0 and a['mean'] is None and a['minimum'] is None
    assert a['status']=='NOT_AVAILABLE'
    a=r.describe([0.,np.nan,2.])
    assert a['valid_count']==2 and a['mean']==1. and a['missing_count']==1
    models=r.unavailable_models()
    assert models.value.isna().all() and models.status.eq('NOT_AVAILABLE').all()
    assert set(models.model)=={'Persistence','Climatology','LightGBM'}
    dictionary=r.metric_definitions().set_index('metric')
    assert 'forecast-reference' in dictionary.loc['Bias','formula']
    assert dictionary.loc['Brier_Score','unit']=='1'
    assert 'zero denominator' in dictionary.loc['ETS','aggregation']


def test_manifest_detects_input_or_output_mutation(tmp_path):
    root=tmp_path/'workspace'; root.mkdir()
    inp=root/'input.csv'; inp.write_text('actual\n1\n')
    out=root/'experiment'; out.mkdir()
    r.dump(out/'config.json',dict(phase='phase0',run_id='fixture',workspace_root=str(root),
        dataset_version='fixture',random_seed={'value':None}))
    (out/'results.txt').write_text('actual count=1')
    r.seal(out,{'input.csv':r.sha256(inp)})
    assert r.verify(out)['status']=='VERIFIED'
    inp.write_text('actual\n2\n')
    with pytest.raises(ValueError,match='Input checksum'):
        r.verify(out)
    inp.write_text('actual\n1\n')
    (out/'results.txt').write_text('invented count=999')
    with pytest.raises(ValueError,match='Output checksum'):
        r.verify(out)


def test_incomplete_reporting_is_never_published(tmp_path):
    r.dump(tmp_path/'REPORT_INCOMPLETE.json',{'status':'INCOMPLETE'})
    with pytest.raises(ValueError,match='incomplete'):
        r.verify(tmp_path)


def test_figures_regenerate_from_csv_with_dpi_and_captions(tmp_path):
    r.dump(tmp_path/'config.json',dict(phase='phase0',figure_dpi=300,dataset_version='synthetic-test-only'))
    r.table(tmp_path/'source_inventory_summary.csv',[
        dict(source='ERA5_operational_validation',kind='GRIB',files=2),
        dict(source='archive_payload',kind='Parquet (ZIP member)',files=5)])
    r.table(tmp_path/'configuration_comparison.csv',[
        dict(variable='2t',after_unique_messages=2,duplicate_messages=1)])
    entries=r.figure_export(tmp_path)
    assert len(entries)==2 and all(e['caption'] and e['source_tables'] for e in entries)
    files=list((tmp_path/'figures').glob('*.png'))
    old={p.name:r.sha256(p) for p in files}
    r.figure_export(tmp_path)
    assert old=={p.name:r.sha256(p) for p in files}
    for p in files:
        with Image.open(p) as im:
            assert im.width>=2700 and im.height>=1500 and im.info['dpi'][0]>299
