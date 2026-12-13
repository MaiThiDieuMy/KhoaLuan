"""Isolated engineering fixtures; these are never measured source differences."""
from datetime import datetime, timezone

import numpy as np
import pytest

from pipelines.weather import surface_source_comparison as s


def hours():
    last = int(datetime(2026, 11, 27, 6, tzinfo=timezone.utc).timestamp()//3600)
    return last-np.arange(7, -1, -1)*6


def document(end='2026-11-21T00:00:00+00:00'):
    return dict(id=s.DATASET, extent=dict(temporal=dict(interval=[['1940-01-01T00:00:00+00:00', end]])))


def test_requests_exact_cohort_no_cartesian_overfetch():
    rows = s.reference_requests(hours())
    assert s.acquisition.dry_run({'requests':rows})['requests'] == 6
    assert sum(r['expected_messages'] for r in rows) == 176
    got = {}
    for r in rows:
        assert r['allowed_expvers'] == ['0001','0005']
        assert len(s.acquisition.coordinates(r['request']['area'])) == 18
        for target in r['short_names']:
            old = got.setdefault(target, set())
            selected = s.acquisition.requested_hours(r['request'])
            assert not old & selected
            old.update(selected)
    for target in s.d.f.TARGETS:
        want = set(hours()) if target in s.d.f.TARGETS[:4] else {int(h)-i for h in hours() for i in range(6)}
        assert got[target] == want


def test_catalogue_date_coverage_is_necessary_not_delivery_proof():
    assert s.availability(document(), hours())['status'] == 'WAITING_PROVIDER_REFERENCE'
    covered = s.availability(document('2026-11-27T00:00:00+00:00'), hours())
    assert covered['within_advertised_dates'] and covered['reference_download_ready'] is None
    with pytest.raises(ValueError):
        s.availability(document() | {'id':'different-product'}, hours())
    with pytest.raises(ValueError):
        s.availability(document(None), hours())


def test_missing_dates_stop_before_client_or_credentials(tmp_path, monkeypatch):
    plan = dict(output_root=str(tmp_path), requests=s.reference_requests(hours()))
    monkeypatch.setattr(s, 'load_plan', lambda p:(plan, {}, {}))
    monkeypatch.setattr(s, 'catalogue', lambda:(document(), {'test_fixture':True}))
    def forbidden():
        pytest.fail('Client/credentials must not be read for unavailable dates')
    result = s.fetch('unused', client_factory=forbidden)
    assert result['CDS_job_submissions'] == 0 and result['credentials_read'] is False
    assert len(list(tmp_path.glob('catalogue-*.json'))) == 1
    assert not list(tmp_path.glob('*.job.json'))


def records():
    result = {}
    values = [300.,290.,1.,2.,.001,100.,-20.]
    for c,target in enumerate(s.d.f.TARGETS):
        required = hours() if c<4 else {int(h)-i for h in hours() for i in range(6)}
        for h in required:
            result[target,int(h)] = np.full(18, values[c])
    return result


def test_aggregation_all_six_hours_rain_units_and_signed_longwave():
    values, edition = s.aggregate_reference(records(), hours(), {'0005'})
    assert values.shape == (8,7,6,3) and edition == '0005'
    assert np.allclose(values[:,4], 6.)
    assert np.all(values[:,5] == 600.) and np.all(values[:,6] == -120.)


@pytest.mark.parametrize('failure', ['missing_hour','missing_cell','nan','mixed_editions','dewpoint'])
def test_partial_or_incompatible_reference_never_scores(failure):
    data = records(); editions = {'0001'}
    if failure == 'missing_hour':del data['tp',int(hours()[0])-3]
    if failure == 'missing_cell':data['10u',int(hours()[0])] = np.ones(17)
    if failure == 'nan':data['2t',int(hours()[0])][0] = np.nan
    if failure == 'mixed_editions':editions.add('0005')
    if failure == 'dewpoint':data['2d',int(hours()[0])][0] = 301.
    with pytest.raises(ValueError):s.aggregate_reference(data, hours(), editions)


def test_paired_metrics_are_per_variable_not_independent_population_claim():
    reference, _ = s.aggregate_reference(records(), hours(), {'0001'})
    candidate = reference.copy(); candidate[:,0] += 2; candidate[:,6] -= 3
    rows = s.metrics(candidate, reference)
    assert len(rows) == 7 and sum(r['pairs'] for r in rows) == 1008
    assert rows[0]['MAE'] == rows[0]['RMSE'] == rows[0]['Bias'] == 2.
    assert rows[-1]['MAE'] == 3. and rows[-1]['Bias'] == -3.
    assert rows[-1]['unit'] == 'J m-2/6h'
    with pytest.raises(ValueError):s.metrics(candidate[:-1], reference[:-1])
    candidate[0,0,0,0] = np.nan
    with pytest.raises(ValueError):s.metrics(candidate, reference)


def mock_decoder(monkeypatch, data):
    import eccodes as ec
    iterator = iter(data)
    monkeypatch.setattr(ec, 'codes_grib_new_from_file', lambda f:next(iterator, None))
    monkeypatch.setattr(ec, 'codes_get', lambda g,k:g[k])
    monkeypatch.setattr(ec, 'codes_get_array', lambda g,k:g[k])
    monkeypatch.setattr(ec, 'codes_get_values', lambda g:g['values'])
    monkeypatch.setattr(ec, 'codes_release', lambda g:None)


def messages():
    """Mock iteration only; reversed scan order tests exact native-cell ordering."""
    data = []
    for (target,h),values in records().items():
        c = s.d.f.TARGETS.index(target)
        if c < 4:issue=h;start=end=0
        else:
            issue = h-1-((h-1-6)%12); end=h-issue; start=end-1
        valid = datetime.fromtimestamp(h*3600,timezone.utc)
        issued = datetime.fromtimestamp(issue*3600,timezone.utc)
        points = [(a,b) for a in s.d.f.LATITUDE for b in s.d.f.LONGITUDE][::-1]
        data.append(dict(shortName=target, paramId=s.d.PARAM_IDS[c], units=s.d.RAW_UNITS[c],
                **{'class':'ea'}, stream='oper', expver='0005', typeOfLevel='surface', level=0,
                dataType='an' if c<4 else 'fc', stepType='instant' if c<4 else 'accum',
                stepUnits=1, startStep=start, endStep=end,
                validityDate=int(valid.strftime('%Y%m%d')), validityTime=int(valid.strftime('%H%M')),
                dataDate=int(issued.strftime('%Y%m%d')), dataTime=int(issued.strftime('%H%M')),
                latitudes=np.array([p[0] for p in points]), longitudes=np.array([p[1] for p in points]),
                values=values[::-1], missingValue=9999., numberOfMissing=0))
    return data


def test_complete_mocked_message_decode_and_exact_cell_order(tmp_path, monkeypatch):
    data = messages()
    first = next(g for g in data if g['shortName']=='10u')
    first['values'] = np.arange(18.)[::-1]
    mock_decoder(monkeypatch, data)
    path = tmp_path/'fixture';path.touch()
    values, edition = s.read_reference([path], hours())
    assert edition == '0005'
    assert np.array_equal(values[0,2].reshape(-1), np.arange(18.))
    assert np.all(values[:,6] == -120.)


@pytest.mark.parametrize('change', [dict(units='W m**-2'), dict(paramId=169),
        dict(startStep=0,endStep=3), dict(dataType='an'), dict(expver='0002'),
        dict(typeOfLevel='heightAboveGround'), dict(validityTime=2300), dict(stepUnits=0)])
def test_reference_decoder_rejects_source_and_interval_substitution(tmp_path, monkeypatch, change):
    data = messages()
    next(g for g in data if g['shortName']=='ssr').update(change)
    mock_decoder(monkeypatch, data)
    path=tmp_path/'fixture';path.touch()
    with pytest.raises(ValueError):s.read_reference([path],hours())


def test_era5t_requires_explicit_opt_in_default_receipt_unchanged(tmp_path, monkeypatch):
    data = messages()[:1]
    row = s.reference_requests(hours())[0].copy()
    row['request'] = row['request'] | {'time':['12:00']}
    row['short_names'] = ['2t']
    path=tmp_path/'fixture';path.touch()
    mock_decoder(monkeypatch, data)
    result = s.acquisition.numerical_qc(path,row)
    assert result['observed_expvers'] == ['0005'] and result['preliminary_reference']
    del row['allowed_expvers']
    mock_decoder(monkeypatch, data)
    with pytest.raises(ValueError,match='version'):s.acquisition.numerical_qc(path,row)
    data[0]['expver'] = '0001'
    mock_decoder(monkeypatch, data)
    result = s.acquisition.numerical_qc(path,row)
    assert 'observed_expvers' not in result and 'preliminary_reference' not in result


def test_actual_eccodes_roundtrip_reference(tmp_path):
    """Encode/decode real GRIB bytes with synthetic values, never research gold."""
    import eccodes as ec
    path = tmp_path/'synthetic.grib'
    with path.open('wb') as stream:
        for entry in messages():
            g = ec.codes_grib_new_from_samples('regular_ll_sfc_grib1')
            try:
                settings = dict(centre='ecmf', **{'class':'ea'}, stream='oper', expver='0005',
                        Ni=3, Nj=6, latitudeOfFirstGridPointInDegrees=14.75,
                        latitudeOfLastGridPointInDegrees=13.5, longitudeOfFirstGridPointInDegrees=108.75,
                        longitudeOfLastGridPointInDegrees=109.25, iDirectionIncrementInDegrees=.25,
                        jDirectionIncrementInDegrees=.25, jScansPositively=0,
                        dataDate=entry['dataDate'], dataTime=entry['dataTime'],
                        paramId=entry['paramId'], dataType=entry['dataType'],
                        stepType=entry['stepType'], startStep=entry['startStep'], endStep=entry['endStep'])
                for key,value in settings.items():ec.codes_set(g,key,value)
                ec.codes_set_values(g,entry['values'])
                ec.codes_write(g,stream)
            finally:ec.codes_release(g)
    actual, edition = s.read_reference([path], hours())
    expected, _ = s.aggregate_reference(records(),hours(),{'0005'})
    assert edition == '0005'
    assert np.allclose(actual,expected,rtol=1e-6)


@pytest.mark.parametrize('get_failure', [False,True])
def test_pending_job_returns_without_sleep_or_second_post(tmp_path, get_failure):
    row=s.reference_requests(hours())[0];plan={'requests':[row]}
    class Remote:
        collection_id=row['dataset'];request=row['request'];status='queued';request_id='existing-job'
    class Client:
        posts=0;gets=0
        def submit(self,*args):self.posts+=1;return Remote()
        def get_remote(self,job):
            self.gets+=1
            if get_failure and self.gets==1:raise TimeoutError('sensitive; never serialize')
            return Remote()
    client=Client()
    def forbidden(t):pytest.fail('Pending invocation must return without sleeping')
    for _ in range(2):
        result=s.acquisition.run_one(plan,row,tmp_path,client_factory=lambda:client,sleep=forbidden,return_when_pending=True)
        assert result['status'] in {'WAITING_PROVIDER_JOB','WAITING_PROVIDER_STATUS'}
    assert client.posts == 1
    assert all('sensitive' not in p.read_text() for p in tmp_path.glob('*.json'))


def test_missing_reference_compare_reports_no_metrics(tmp_path, monkeypatch):
    plan=dict(output_root=str(tmp_path/'raw'), requests=s.reference_requests(hours()))
    monkeypatch.setattr(s,'load_plan',lambda path:(plan,{},{}))
    result=s.compare('unused',tmp_path/'report')
    assert result['status']=='WAITING_REFERENCE_FILES' and len(result['missing_request_ids'])==6
    assert result['paired_metrics'] is None and result['source_approved'] is False
