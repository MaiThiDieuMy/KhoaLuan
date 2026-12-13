"""IFS delivery candidates remain distinct from accepted operational sources."""
from datetime import datetime, timedelta, timezone
import json

import numpy as np
import pytest

from pipelines.weather import surface_initial_state as d


ORIGIN = datetime(2026, 11, 27, 6, tzinfo=timezone.utc)


def test_exact_history_and_distinct_instant_flux_cycles():
    plan = d.request_plan(ORIGIN)
    assert len(plan) == 56
    assert len({(r['valid'], r['target']) for r in plan}) == 56
    assert min(r['valid'] for r in plan) == ORIGIN-timedelta(hours=42)
    assert min(r['issue'] for r in plan) == ORIGIN-timedelta(hours=48)
    for r in plan:
        assert r['valid'] <= ORIGIN
        assert r['valid']-r['issue'] == timedelta(hours=0 if r['target'] in d.f.TARGETS[:4] else 6)


@pytest.mark.parametrize('text', ['2026-11-27T07:00:00+00:00', '2026-11-27T06:00:01+00:00', '2026-11-27T06:00:00'])
def test_no_silent_origin_rounding_or_timezone_assumption(text):
    with pytest.raises(ValueError):
        d.origin_time(text)


def header():
    return dict(gridType='regular_ll', Ni=1440, Nj=721, iDirectionIncrementInDegrees=.25,
                jDirectionIncrementInDegrees=.25, iScansNegatively=0, jScansPositively=0,
                jPointsAreConsecutive=0, alternativeRowScanning=0,
                latitudeOfFirstGridPointInDegrees=90., longitudeOfFirstGridPointInDegrees=180.)


def test_exact_native_grid_supports_cyclic_longitude_without_regridding():
    indices = d.grid_indices(header())
    assert len(set(indices)) == 18
    assert indices[0] == 301*1440+1155  #14.75N,108.75E in an180E-first grid
    assert indices[-1] == 306*1440+1157  #13.5N,109.25E
    assert np.array_equal(d.grid_indices(header() | {'longitudeOfFirstGridPointInDegrees':0.})%1440,
                          np.tile([435,436,437],6))


@pytest.mark.parametrize('change', [{'Ni':3600}, {'iDirectionIncrementInDegrees':.1},
                                  {'jPointsAreConsecutive':1}, {'latitudeOfFirstGridPointInDegrees':89.9}])
def test_no_nearest_cell_or_scan_order_substitution(change):
    with pytest.raises(ValueError):
        d.grid_indices(header() | change)


def flux_header():
    issue = ORIGIN-timedelta(hours=6)
    return dict(shortName='ssr', paramId=176, units='J m**-2', **{'class':'od'}, stream='oper', dataType='fc',
                stepUnits=1, stepType='accum', startStep=0, endStep=6,
                dataDate=int(issue.strftime('%Y%m%d')), dataTime=int(issue.strftime('%H%M')),
                validityDate=20261127, validityTime=600, typeOfLevel='surface', level=0)


@pytest.mark.parametrize('change', [{'shortName':'ssrd','paramId':169}, {'units':'W m**-2'},
                                  {'startStep':3}, {'dataType':'an'}, {'validityTime':1200}])
def test_downward_radiation_or_incomplete_interval_cannot_replace_net_6h_flux(change):
    issue = ORIGIN-timedelta(hours=6)
    d.validate_field(flux_header(), 'ssr', ORIGIN, issue)
    with pytest.raises(ValueError):
        d.validate_field(flux_header() | change, 'ssr', ORIGIN, issue)


def arrays():
    x = np.ones((8,7,6,3)); x[:,0]=300; x[:,1]=290; x[:,6]=-5
    h = int(ORIGIN.timestamp()//3600)-np.arange(7,-1,-1)*6
    return x,h,np.full_like(x,ORIGIN.timestamp()/3600+1)


def test_packet_preserves_signed_longwave_and_never_creates_approval():
    packet = d.candidate_arrays(*arrays())
    assert np.all(packet['values'][:,6] == -5)
    assert np.array_equal(packet['interval_end_hours'][:,4,0,0]-packet['interval_start_hours'][:,4,0,0],np.full(8,6))
    assert 'source_approval' not in packet and 'approved' not in packet


def test_fractional_hours_cannot_enter_an_integral_runtime_packet():
    x,h,a=arrays()
    with pytest.raises(ValueError):d.candidate_arrays(x,h.astype(float)+.5,a)


@pytest.mark.parametrize('change', ['dewpoint','rain','missing','history','availability'])
def test_missing_and_physical_failures_do_not_become_zero_or_clipped_data(change):
    x,h,a=arrays()
    if change=='dewpoint':x[0,1,0,0]=301
    if change=='rain':x[0,4,0,0]=-1
    if change=='missing':x[0,2,0,0]=np.nan
    if change=='history':h[0]-=6
    if change=='availability':a[-1,0,0,0]=h[-1]-1
    with pytest.raises(ValueError):d.candidate_arrays(x,h,a)


def test_index_requires_unique_exact_product_and_bounded_range():
    entry=dict(param='2t',levtype='sfc',type='fc',stream='oper',step='0',date='20261127',time='0600',_offset=12,_length=200)
    assert d.index_field([entry],'2t',ORIGIN,0)==entry
    for rows in [[entry,entry], [entry|{'_length':100_000_000}], [entry|{'type':'an'}], [entry|{'_offset':-1}]]:
        with pytest.raises(ValueError):d.index_field(rows,'2t',ORIGIN,0)


def test_server_ignoring_range_is_rejected(monkeypatch,tmp_path):
    class Response:
        status=200
        headers={}
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def read(self,n):raise AssertionError('Do not consume a full global file')
    monkeypatch.setattr(d,'urlopen',lambda *args,**kwargs:Response())
    with pytest.raises(ValueError,match='exact byte range'):
        d.Delivery(tmp_path).read('https://example.test/data',byte_range=(0,200))


def test_acquisition_budget_checked_before_network(monkeypatch,tmp_path):
    def forbidden(*args,**kwargs):raise AssertionError('Budget exceeded before request')
    monkeypatch.setattr(d,'urlopen',forbidden)
    delivery=d.Delivery(tmp_path);delivery.bytes=127_999_900
    with pytest.raises(ValueError,match='byte budget'):
        delivery.read('https://example.test/data',byte_range=(0,200))


def test_reconstruction_rejects_changed_evidence_without_network(tmp_path,monkeypatch):
    source=tmp_path/'saved';source.mkdir()
    (source/'evidence.json').write_text('changed')
    (source/'experiment_manifest.json').write_text(json.dumps({'files':{'evidence.json':'a'*64}}))
    def forbidden(*args,**kwargs):raise AssertionError('Reconstruction cannot access providers')
    monkeypatch.setattr(d,'urlopen',forbidden)
    with pytest.raises(ValueError,match='evidence changed'):
        d.reconstruct(source,tmp_path/'new')
    assert not (tmp_path/'new').exists()


def test_collect_never_overwrites_existing_delivery(tmp_path):
    with pytest.raises(ValueError,match='never overwrites'):
        d.collect(tmp_path,'latest',tmp_path/'raw')


def test_transient_disconnect_retries_same_range_with_bounded_attempts(monkeypatch,tmp_path):
    from http.client import RemoteDisconnected
    delivery=d.Delivery(tmp_path);calls=[]
    monkeypatch.setattr(d.time,'sleep',lambda seconds:None)
    def attempt(url,*,byte_range):
        calls.append((url,byte_range))
        if len(calls)<3:raise RemoteDisconnected('fixture disconnect')
        return b'ok',{'status':206}
    monkeypatch.setattr(delivery,'_read',attempt)
    assert delivery.read('https://example.test/range',byte_range=(20,2))[0]==b'ok'
    assert calls==[('https://example.test/range',(20,2))]*3
    assert len(delivery.calls)==2


def test_input_projection_is_explicit_preserves_raw_and_signed_str():
    x,h,a=arrays();x[1,1,0,0]=x[1,0,0,0]+.05;before=x.copy()
    with pytest.raises(ValueError):d.candidate_arrays(x,h,a)
    processed,changes=d.normalise_dewpoint(x)
    assert np.array_equal(x,before) and np.array_equal(processed[:,6],x[:,6])
    assert len(changes)==1 and changes[0]['rule']=='Td=min(Td,T)'
    assert processed[1,1,0,0]==x[1,0,0,0]
    assert d.candidate_arrays(processed,h,a)['values'].shape==(8,7,6,3)
