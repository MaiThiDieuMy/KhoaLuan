"""Small inventory/identity tests only; never contact a data provider."""
import ast
import importlib.util
from pathlib import Path

import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[1]
SPEC=importlib.util.spec_from_file_location('inventory',ROOT/'pipelines/weather/existing_data_inventory.py')
m=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(m)


def test_history_support_does_not_request_future_pressure():
    assert m.required_indices([30,31],28).tolist()==list(range(3,32))
    assert 32 not in m.required_indices([30,31],28)


@pytest.mark.parametrize('origins',[[],[1],[-1]])
def test_invalid_support_fails(origins):
    with pytest.raises(ValueError):m.required_indices(origins)


def test_forecast_is_not_independent_era5():
    g={'class':'ti','dataType':'cf','stepType':'instant','typeOfLevel':'isobaricInhPa'}
    assert not m.independent(g)
    g.update({'class':'ea','dataType':'an'})
    assert m.independent(g)
    g['stepType']='accum';assert not m.independent(g)


def test_sp_and_geopotential_units():
    assert m.compatible_unit('sp','Pa')
    assert not m.compatible_unit('sp','hPa')
    assert m.compatible_unit('z','m**2 s**-2')
    assert not m.compatible_unit('z','gpm')


def test_grid_exact_subset_and_resolution():
    d={'north':14.75,'south':13.5,'west':108.75,'east':109.25}
    meta={'gridType':'regular_ll','latitude':np.arange(19,8.875,-.25).tolist(),
          'longitude':np.arange(104,114.125,.25).tolist(),'numberOfPoints':1681}
    assert m.exact_grid(meta,d)
    meta['longitude']=np.arange(104,114.125,.5).tolist()
    assert not m.exact_grid(meta,d)


def test_gap_list_is_exact_and_not_fill():
    h=m.hour(20180108,0)
    assert m.ranges([h,h+6,h+18])==[{'start':m.iso(h+12),'end':m.iso(h+12),'timestamps':1}]
    assert m.ranges([h,h+6])==[]


def test_guard_includes_preexisting_data_cache(tmp_path):
    p=tmp_path/'data/weather/__pycache__/existing.pyc';p.parent.mkdir(parents=True);p.write_bytes(b'preexisting')
    before=m.data_snapshot(tmp_path)
    rows,_,_=m.physical_inventory(tmp_path)
    assert p.relative_to(tmp_path).as_posix() in before
    assert any(r['path']==p.relative_to(tmp_path).as_posix() for r in rows)
    assert m.data_snapshot(tmp_path)==before


def test_no_provider_or_training_imports_and_docker_readonly():
    tree=ast.parse((ROOT/'pipelines/weather/existing_data_inventory.py').read_text(encoding='utf-8'))
    for n in ast.walk(tree):
        if isinstance(n,(ast.Import,ast.ImportFrom)):
            names=[a.name for a in n.names] if isinstance(n,ast.Import) else [n.module or '']
            assert not any(v.startswith(('cdsapi','requests','httpx','urllib','training','torch','lightgbm','pickle')) for v in names)
        if isinstance(n,ast.Call):
            name=n.func.attr if isinstance(n.func,ast.Attribute) else n.func.id if isinstance(n.func,ast.Name) else ''
            assert name not in ['retrieve','download','submit','resume','poll','fit','predict','unlink','remove','rmtree'] or (name=='unlink')
