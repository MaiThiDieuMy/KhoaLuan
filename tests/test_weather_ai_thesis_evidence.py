"""Provenance and cohort-boundary regression tests; not fake forecasting scores."""
import ast
import csv
import importlib.util
import json
from pathlib import Path

import pytest

ROOT=Path(__file__).resolve().parents[1]
SPEC=importlib.util.spec_from_file_location('thesis_evidence',ROOT/'pipelines/weather/thesis_evidence.py')
t=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(t)


@pytest.mark.parametrize('raw',['','NA','nan','NOT_AVAILABLE','None',None,float('inf')])
def test_missing_is_not_zero(raw):
    assert t.numeric(raw) is None
    value,status,reason=t.value_status(raw,{},'FAR')
    assert value=='' and status=='NOT_AVAILABLE' and reason


def test_true_zero_is_preserved():
    assert t.numeric('0')==0
    assert t.value_status('0',{},'POD')==('0','EXPERIMENTAL','')


def test_unavailable_preserves_source_reason():
    assert t.value_status('',{'FAR_reason':'No alerts'},'FAR')[2]=='No alerts'


@pytest.mark.parametrize('name',['../x','/x','C:/secret','a/../../x','a\\..\\..\\x'])
def test_manifest_paths_cannot_escape(tmp_path,name):
    with pytest.raises(ValueError):t.safe_payload(tmp_path,name)


def test_scope_separates_roles_folds_and_experiments():
    scopes={t.scope_id(p,{'split':s,'fold':f}) for p in ['phase2','phase6b'] for s in ['test','validation'] for f in ['2020','2021']}
    assert len(scopes)==8
    assert t.scope_id('x',{'split':'test','MAE':'1'})==t.scope_id('x',{'split':'test','MAE':'9'})


def test_hash_verification_fails_closed(tmp_path):
    a=object.__new__(t.Consolidation);a.root=tmp_path;a.inputs={}
    p=tmp_path/'table.csv';p.write_text('x\n1\n')
    expected=t.sha(p);a.track(p,expected)
    p.write_text('x\n2\n')
    with pytest.raises(ValueError,match='SHA mismatch'):a.track(p,expected)


def test_export_csv_roundtrip_preserves_blank_and_identity(tmp_path):
    p=tmp_path/'table.csv'
    t.dump_table(p,[{'source_data_row':1,'value':'','source_values_json':json.dumps({'label':'a,b','value':''})},
        {'source_data_row':2,'value':0,'source_values_json':json.dumps({'label':'zero','value':'0'})}])
    with p.open(newline='',encoding='utf-8') as stream:rows=list(csv.DictReader(stream))
    assert rows[0]['value']=='' and rows[1]['value']=='0'
    assert json.loads(rows[0]['source_values_json'])['label']=='a,b'


@pytest.mark.parametrize('value',['../new','C:/x','x/y','', 'a b'])
def test_run_ids_cannot_overwrite_other_tree(value):
    with pytest.raises(ValueError):t.validate_run_id(value)


def test_no_scientific_executor_imports_or_execution_calls():
    tree=ast.parse((ROOT/'pipelines/weather/thesis_evidence.py').read_text(encoding='utf-8'))
    for node in ast.walk(tree):
        if isinstance(node,(ast.Import,ast.ImportFrom)):
            names=[a.name for a in node.names] if isinstance(node,ast.Import) else [node.module or '']
            assert not any(n.startswith(('training','torch','lightgbm','matplotlib','subprocess','requests','cdsapi')) for n in names)
        if isinstance(node,ast.Call):
            name=node.func.attr if isinstance(node.func,ast.Attribute) else node.func.id if isinstance(node.func,ast.Name) else ''
            assert name not in ['fit','predict','bootstrap','render','savefig','eval','exec','system']


def test_review_config_preserves_no_execution_and_null_seed():
    cfg=t.read(ROOT/t.CONFIG)
    assert cfg['seed'] is None and 'bootstrap' in cfg['forbidden'] and 'CDS resume' in cfg['forbidden']
    assert len(cfg['sources'])==17


def test_ci_count_uses_two_sensitivities_without_doubling_cells():
    rows=[{'target':'tp','block_days':str(b),'ci_low':'-2','ci_high':'-1'} for b in [30,60]]
    assert t.both_block_signs(rows,['target'])=={'cells':1,'complete':1,'both_lower':1,'both_higher':0}
    assert t.both_block_signs(rows[:1],['target'])['both_lower']==0
    rows[1]['ci_high']=''
    assert t.both_block_signs(rows,['target'])['complete']==0


def test_duplicate_ci_cannot_inflate_support():
    r={'target':'tp','block_days':'30','ci_low':'-2','ci_high':'-1'}
    with pytest.raises(ValueError,match='Duplicate'):t.both_block_signs([r,r],['target'])


def test_export_scope_never_uses_error_value():
    r={'dimension':'lead_group','model':'TCN_ensemble','MAE':'0.1'}
    assert t.summary_stratum(r) and t.primary_stream('phase3',r)
    r['MAE']='900'
    assert t.summary_stratum(r) and t.primary_stream('phase3',r)
    assert not t.summary_stratum({'dimension':'origin_month','cell':'2023-01'})


def test_templates_have_no_unavailable_metric_imputation():
    template=(ROOT/'docs/weather/thesis_evidence_templates/methods_report.md').read_text(encoding='utf-8')
    assert 'NOT_AVAILABLE' in template and 'không phải hash case mới' in template
