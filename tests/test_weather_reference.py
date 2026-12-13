"""Synthetic arithmetic/scope fixtures, not agronomic gold or field thresholds."""
from copy import deepcopy
import json
from pathlib import Path
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.services.agronomy.growth_reference import build_reference_profiles
from app.services.agronomy.weather_reference import (compare_reference, verify_comparison,
    render_comparison, select_reference_profiles, native_observations, digest,
    interpret_weather_window, verify_weather_interpretation, work_weather_facts)


def profile(**updates):
    row=dict(view_row_id='synthetic',crop_id='cai_xanh',condition_group='temperature',
        variable='air_temperature',interpretation='SOURCE_REFERENCE_NOT_LOCAL_THRESHOLD',
        reported_value_json=json.dumps(dict(min=22,max=26,unit='degC',statistic='INSTANT',temporal_basis='INSTANT')),
        production_system='upland',growth_stage='GENERAL',source_statement='Synthetic range, not real crop guidance.',
        source_id='source',source_version_id='version',evidence_id='evidence',age_basis='DAS',age_min_days=0,age_max_days=15)
    row.update(updates)
    p=build_reference_profiles([row],[])[0]
    p['reference_semantics']='SOURCE_SUITABLE_RANGE'
    p['measurement']['measurement_height_m']=2  # Synthetic matching-height fixture only.
    return p


def observation(**updates):
    result=dict(metric='AIR_TEMPERATURE',value=36,unit='°C',statistic='INSTANT',temporal_basis='INSTANT',qc=0,measurement_height_m=2,
        valid_time='2026-12-07T06:00:00Z',interval_start='2026-12-07T06:00:00Z',interval_end='2026-12-07T06:00:00Z',
        forecast_run_id='synthetic_forecast_not_field_observation')
    result.update(updates);return result


def context(**updates):
    result=dict(crop='cai_xanh',crop_age_days=12,age_at_requested_start=13,age_at_requested_end=13,
        age_basis='DAS',production_system='upland',variety=None,growth_stage=None)
    result.update(updates);return result


@pytest.mark.parametrize('value,position,delta',[(36,'ABOVE_UPPER_BOUND','10'),
    (20,'BELOW_LOWER_BOUND','-2'),(22,'WITHIN_CLOSED_RANGE',None),
    (24,'WITHIN_CLOSED_RANGE',None),(26,'WITHIN_CLOSED_RANGE',None)])
def test_range_uses_correct_boundary_without_midpoint_or_exposure_inference(value,position,delta):
    p,o,c=profile(),observation(value=value),context();saved=deepcopy((p,o,c))
    packet=compare_reference(p,o,c,{'WATER'})
    assert packet['status']=='QUANTITATIVE_COMPATIBLE'
    assert packet['result']['position']==position and packet['result']['delta']==delta
    assert not packet['action_authorized'] and packet['continuous_exposure_hours'] is None
    assert not packet['soil_input_required'] and (p,o,c)==saved
    assert verify_comparison(packet,p,o,c,{'WATER'})


def test_point_difference_matches_user_arithmetic_fixture_without_new_tolerance_threshold():
    p=profile(reported_value_json=json.dumps(dict(value=24,unit='degC',statistic='INSTANT',temporal_basis='INSTANT')))
    packet=compare_reference(p,observation(),context())
    assert packet['result']['delta']=='12' and packet['result']['position']=='ABOVE_POINT'
    text=render_comparison(packet,p,observation(),context())
    assert '12°C' in text and '13:00 ngày 07/12/2026' in text


def test_kelvin_and_fahrenheit_are_converted_before_subtraction():
    p=profile(reported_value_json=json.dumps(dict(min=68,max=77,unit='°F',statistic='INSTANT',temporal_basis='INSTANT')))
    packet=compare_reference(p,observation(value=309.15,unit='K'),context())
    assert packet['operands']['upper']=='25' and packet['result']['delta']=='11.00'


def test_rh_difference_is_percentage_points_not_percentage_water_deficit():
    p=profile(condition_group='air_humidity',variable='air_relative_humidity',
        reported_value_json=json.dumps(dict(min=70,max=80,unit='%',statistic='INSTANT',temporal_basis='INSTANT')))
    o=observation(metric='AIR_RH',value=55,unit='%');packet=compare_reference(p,o,context())
    assert packet['result']['delta']=='-15' and packet['result']['delta_unit']=='PERCENTAGE_POINTS'
    assert '15 điểm phần trăm' in render_comparison(packet,p,o,context())
    assert compare_reference(p,observation(metric='AIR_RH',value=101,unit='%'),context())['status']=='NOT_COMPARABLE'


def test_general_reference_and_missing_periods_remain_descriptive():
    p=profile(age_min_days=None,age_max_days=None,age_basis=None,
        reported_value_json=json.dumps(dict(min=22,max=26,unit='degC')))
    packet=compare_reference(p,observation(),context())
    assert packet['status']=='DESCRIPTIVE_REFERENCE_ONLY' and packet['result']['delta']=='10'
    assert packet['age_binding']['relation']=='CROP_GENERAL_NOT_AGE_SPECIFIC'
    assert 'chung' in render_comparison(packet,p,observation(),context())


@pytest.mark.parametrize('updates,reason',[
    ({'condition_group':'air_humidity','variable':'soil_moisture'},'DIFFERENT_OR_UNRESOLVED_QUANTITY'),
    ({'variable':'soil_temperature'},'DIFFERENT_OR_UNRESOLVED_QUANTITY'),
    ({'variable':'germination_temperature'},'DIFFERENT_OR_UNRESOLVED_QUANTITY'),
    ({'interpretation':'EXPERIMENTAL_CONDITION_NOT_OPTIMUM'},'NOT_REVIEWED_GROWTH_GUIDANCE'),
    ({'production_system':'hydroponic'},'DIFFERENT_PRODUCTION_SYSTEM'),
    ({'cultivar':'different-variety'},'DIFFERENT_CULTIVAR')])
def test_incompatible_sources_do_not_produce_a_usable_delta(updates,reason):
    p=profile(**updates);c=context(variety='actual-variety');packet=compare_reference(p,observation(),c)
    assert packet['status']=='NOT_COMPARABLE' and packet['result'] is None and reason in packet['blockers']
    assert render_comparison(packet,p,observation(),c) is None


@pytest.mark.parametrize('updates,reason',[
    ({'age_at_requested_start':16,'age_at_requested_end':16},'AFTER_SOURCE_AGE_WINDOW'),
    ({'age_basis':'DAT'},'AGE_ORIGIN_NOT_COMPARABLE'),
    ({'crop':'ngo'},'DIFFERENT_CROP')])
def test_recheck_age_origin_and_crop_at_each_observation(updates,reason):
    packet=compare_reference(profile(),observation(),context(**updates))
    assert reason in packet['blockers'] and packet['result'] is None


def test_tmax_and_daily_mean_are_not_interchangeable():
    p=profile(reported_value_json=json.dumps(dict(min=22,max=26,unit='degC',statistic='DAILY_MEAN',temporal_basis='DAILY')))
    packet=compare_reference(p,observation(statistic='DAILY_MAX',temporal_basis='DAILY'),context())
    assert 'DIFFERENT_STATISTIC' in packet['blockers'] and packet['result'] is None


def test_missing_or_different_measurement_height_never_looks_fully_comparable():
    p=profile();p['measurement'].pop('measurement_height_m')
    assert compare_reference(p,observation(),context())['status']=='DESCRIPTIVE_REFERENCE_ONLY'
    p['measurement']['measurement_height_m']=10
    packet=compare_reference(p,observation(),context())
    assert 'DIFFERENT_MEASUREMENT_HEIGHT' in packet['blockers'] and packet['result'] is None


def test_equal_daily_labels_do_not_authorize_an_unimplemented_daily_aggregation():
    p=profile();p['measurement'].update(statistic='DAILY_MEAN',temporal_basis='DAILY')
    packet=compare_reference(p,observation(statistic='DAILY_MEAN',temporal_basis='DAILY'),context())
    assert 'VERSION_ONE_ACCEPTS_NATIVE_INSTANTS_ONLY' in packet['blockers'] and packet['result'] is None


@pytest.mark.parametrize('updates',[{'qc':1},{'qc':None},{'value':float('inf')},{'value':True},
    {'unit':'mm'},{'interval_start':'2026-12-07T00:00:00Z'}, {'valid_time':'2026-12-07T06:00:00'}])
def test_bad_values_quality_and_interval_semantics_are_excluded(updates):
    assert compare_reference(profile(),observation(**updates),context())['status']=='NOT_COMPARABLE'


def test_rounding_does_not_change_range_side_or_hide_small_nonzero_delta():
    p=profile();o=observation(value=26.001);packet=compare_reference(p,o,context())
    assert packet['result']['position']=='ABOVE_UPPER_BOUND' and packet['result']['delta']=='0.001'
    assert '<0,01°C' in render_comparison(packet,p,o,context())


def test_cannot_change_derived_delta_and_reseal_hash_instead_of_recomputing():
    p,o,c=profile(),observation(),context();packet=compare_reference(p,o,c)
    packet['result']['delta']='100'
    from app.services.agronomy.weather_reference import digest
    packet['packet_sha256']=digest({k:v for k,v in packet.items() if k!='packet_sha256'})
    with pytest.raises(ValueError,match='differs'):verify_comparison(packet,p,o,c)


def test_selection_retains_general_references_and_reports_unreviewed_or_wrong_quantities():
    a=profile();b=profile(view_row_id='experimental',interpretation='EXPERIMENTAL_CONDITION_NOT_OPTIMUM')
    c=profile(view_row_id='soil',variable='soil_temperature');d=profile(view_row_id='other-crop',crop_id='ngo')
    selected,excluded=select_reference_profiles([a,b,c,d],context())
    assert selected==[a] and {r['profile_id'] for r in excluded}=={'experimental','soil'}


def native_pair():
    rows=[dict(target=t,corrected_value=v,unit='K',valid_time='2026-12-07T06:00:00Z',
        interval_start='2026-12-07T06:00:00Z',interval_end='2026-12-07T06:00:00Z',
        quality_flags={'qc':0,'forecast_sha256':'frozen-forecast'}) for t,v in [('2t',309.12345678),('2d',299.5)]]
    return dict(forecast_run_id='run',values=rows),dict(forecast_metadata={'forecast_sha256':'frozen-forecast'},
        derived={'values':[dict(valid_time='2026-12-07T06:00:00Z',relative_humidity_percent=70.12345678,
            status='EXPERIMENTAL_POINT_DERIVED')]},agronomic_use_allowed=False)


def adapt(weather,research,**updates):
    args=dict(requested_start='2026-12-07T00:00:00Z',requested_end='2026-12-08T00:00:00Z');args.update(updates)
    return native_observations(weather,research,**args)


def test_adapter_uses_unrounded_values_and_keeps_experimental_forecast_binding():
    w,r=native_pair();saved=deepcopy((w,r));obs,excluded=adapt(w,r)
    assert excluded==[] and [o['value'] for o in obs]==[309.12345678,70.12345678]
    assert all(o['forecast_sha256']=='frozen-forecast' and not o['agricultural_action_allowed'] for o in obs)
    assert (w,r)==saved


@pytest.mark.parametrize('change',['qc','unit','forecast','interval','duplicate'])
def test_adapter_does_not_use_bad_native_values_as_rh_inputs(change):
    w,r=native_pair()
    if change=='qc':w['values'][0]['quality_flags']['qc']=1
    if change=='unit':w['values'][0]['unit']='mm'
    if change=='forecast':w['values'][0]['quality_flags']['forecast_sha256']='different'
    if change=='interval':w['values'][0]['interval_start']='2026-12-07T00:00:00Z'
    if change=='duplicate':w['values'].append(deepcopy(w['values'][0]))
    obs,excluded=adapt(w,r)
    assert obs==[] and excluded


def test_adapter_does_not_synthesize_hours_or_include_the_exclusive_end():
    w,r=native_pair();obs,_=adapt(w,r)
    assert len(obs)==2 and len({o['valid_time'] for o in obs})==1
    assert adapt(w,r,requested_end='2026-12-07T06:00:00Z')==( [], [] )


def test_duplicate_derived_values_are_not_silently_averaged_or_first_selected():
    w,r=native_pair();r['derived']['values'].append(deepcopy(r['derived']['values'][0]))
    obs,excluded=adapt(w,r)
    assert [o['metric'] for o in obs]==['AIR_TEMPERATURE'] and len(excluded)==2


def interpretation_catalog():
    return json.loads((Path(__file__).resolve().parents[1]/
        'configs/rag_sources/weather_reference_v1.json').read_text(encoding='utf8'))


@pytest.mark.parametrize('value,label',[(34.99,None),(35,'Nắng nóng'),(36.99,'Nắng nóng'),
                                      (37,'Nắng nóng gay gắt'),(39,'Nắng nóng đặc biệt gay gắt')])
def test_hourly_magnitude_temperature_is_point_comparison_not_daily_heat_class(value,label):
    from app.services.agronomy.weather_reference import hourly_magnitude_descriptions
    start=datetime(2026,12,9,tzinfo=timezone.utc)
    w=dict(requested_start=start.isoformat(),requested_end=(start+timedelta(hours=1)).isoformat(),
        checked_hourly={'point_samples':[dict(valid_time=start.isoformat(),temperature_c=value,wind_m_s=1)]})
    w['packet_sha256']=digest(w)
    result=hourly_magnitude_descriptions(w,interpretation_catalog())
    t=result['temperature']
    assert (t['numerical_band']['label'] if t['numerical_band'] else None)==label
    assert result['formal_daily_heat_class'] is None and not result['action_authorized']
    assert 'nắng gắt' not in t['text'] and 'cây bị hại' not in t['text']
    assert ('chưa phải phân loại' in t['text'])==bool(label)


@pytest.mark.parametrize('speed,code',[(0,0),(.25,1),(3.35,3),(7.86,4),(10.8,6),(32.6,11),(40,None)])
def test_hourly_wind_magnitude_handles_rounding_and_strong_wind_without_mean_claim(speed,code):
    from app.services.agronomy.weather_reference import hourly_magnitude_descriptions
    start=datetime(2026,12,9,tzinfo=timezone.utc)
    w=dict(requested_start=start.isoformat(),requested_end=(start+timedelta(hours=1)).isoformat(),
        checked_hourly={'point_samples':[dict(valid_time=start.isoformat(),temperature_c=None,wind_m_s=speed)]})
    w['packet_sha256']=digest(w)
    result=hourly_magnitude_descriptions(w,interpretation_catalog())
    assert result['wind']['numerical_codes']==([] if code is None else [code])
    assert result['wind']['unclassified_sample_count']==(1 if code is None else 0)
    assert result['formal_mean_wind_class'] is None and result['temperature'] is None


def test_hourly_magnitude_keeps_missing_values_and_excludes_outside_window():
    from app.services.agronomy.weather_reference import hourly_magnitude_descriptions
    start=datetime(2026,12,9,tzinfo=timezone.utc);end=start+timedelta(hours=1)
    w=dict(requested_start=start.isoformat(),requested_end=end.isoformat(),checked_hourly={'point_samples':[
        dict(valid_time=start.isoformat(),temperature_c=None,wind_m_s=None),
        dict(valid_time=end.isoformat(),temperature_c=40,wind_m_s=40)]})
    w['packet_sha256']=digest(w)
    result=hourly_magnitude_descriptions(w,interpretation_catalog())
    assert result['temperature'] is None and result['wind'] is None
    w['checked_hourly']['point_samples'][0]['temperature_c']=35
    with pytest.raises(ValueError,match='MAGNITUDE_WEATHER_CHANGED'):
        hourly_magnitude_descriptions(w,interpretation_catalog())


def interpretation_fact(metric='RAINFALL',value=1,start=0,end=6,**changes):
    origin=datetime(2026,12,7,tzinfo=timezone(timedelta(hours=7)))
    a,b=(origin+timedelta(hours=h) for h in (start,end))
    f=dict(metric=metric,value=value,unit='mm',statistic='SUM',qc=0,
        interval_start=a.isoformat(),interval_end=b.isoformat(),valid_time=b.isoformat(),
        forecast_run_id='SYNTHETIC_DEVELOPMENT_NOT_FORECAST',forecast_sha256='a'*64)
    f.update(changes);f['fact_id']=digest(f);return f


def interpret_fixture(facts,hours=24,start=0):
    w=interpretation_fact(start=start,end=start+hours)
    return interpret_weather_window(facts,interpretation_catalog(),w['interval_start'],w['interval_end'])


@pytest.mark.parametrize('hours,scale',[(12,.5),(24,1),(48,2)])
@pytest.mark.parametrize('value,label',[
    (0,'Không mưa'),(.6,'Lượng không đáng kể'),(.600001,'Mưa nhỏ'),
    (6,'Mưa nhỏ'),(6.000001,'Mưa'),(16,'Mưa'),(16.000001,'Mưa vừa'),
    (50,'Mưa vừa'),(50.000001,'Mưa to'),(100,'Mưa to'),(100.000001,'Mưa rất to')])
def test_source_rain_bands_match_exact_period_and_unrounded_boundaries(hours,scale,value,label):
    f=interpretation_fact(value=value*scale,end=hours)
    packet=interpret_fixture([f],hours)
    rain=packet['requested_rain']
    assert rain['classification']['label']==label and not rain['action_authorized']
    assert rain['classification']['source']['url'].endswith('46-btnmt.pdf#page=21')
    assert not rain['intensity_inferred'] and not rain['soil_state_inferred']


def test_adjacent_native_rain_sums_classify_12h_but_not_partial_day_or_each_6h():
    facts=[interpretation_fact(value=1.57,start=0,end=6),interpretation_fact(value=2.12,start=6,end=12),
           interpretation_fact(value=1.54,start=12,end=18)]
    p=interpret_fixture(facts)
    assert not p['requested_rain']['complete'] and p['requested_rain']['classification'] is None
    assert [(w['total_mm'],w['classification']['label']) for w in p['reference_rain_windows']]==[
        ('3.69','Mưa'),('3.66','Mưa')]
    assert p['covered_rain_segments'][0]['total_mm']=='5.23'
    assert p['covered_rain_segments'][0]['duration_hours']=='18.0'
    assert p['covered_rain_segments'][0]['classification'] is None
    six=interpret_fixture(facts[:1],hours=6)['requested_rain']
    assert six['complete'] and six['total_mm']=='1.57' and six['classification'] is None
    assert six['classification_gap']=='NO_SOURCE_BANDS_FOR_THIS_DURATION'


def test_partial_rain_retains_usable_totals_without_filling_gap_or_combining_overlap():
    a=interpretation_fact(value=2,end=6);b=interpretation_fact(value=3,start=12,end=18)
    p=interpret_fixture([a,b])
    assert [s['total_mm'] for s in p['covered_rain_segments']]==['2','3']
    assert p['requested_rain']['total_mm'] is None
    overlap=interpretation_fact(start=5,end=12)
    assert interpret_fixture([a,overlap])['covered_rain_segments']==[]


@pytest.mark.parametrize('case',['gap','overlap','cut_edge','bad_qc','negative','wrong_unit','wrong_statistic','boolean_qc'])
def test_invalid_rain_cannot_be_labeled_complete_or_dry(case):
    a=interpretation_fact();b=interpretation_fact(start=6,end=12)
    if case=='gap':b=interpretation_fact(start=7,end=12)
    if case=='overlap':b=interpretation_fact(start=5,end=12)
    if case=='cut_edge':a=interpretation_fact(start=-1,end=6)
    if case=='bad_qc':b=interpretation_fact(start=6,end=12,qc=1)
    if case=='boolean_qc':b=interpretation_fact(start=6,end=12,quality_flags={'qc':False})
    if case=='negative':b=interpretation_fact(value=-1,start=6,end=12)
    if case=='wrong_unit':b=interpretation_fact(start=6,end=12,unit='m')
    if case=='wrong_statistic':b=interpretation_fact(start=6,end=12,statistic='MEAN')
    rain=interpret_fixture([a,b],hours=12)['requested_rain']
    assert not rain['complete'] and rain['classification'] is None and rain['total_mm'] is None


@pytest.mark.parametrize('value,label',[(34.99,None),(35,'Nắng nóng'),(36.999,'Nắng nóng'),
    (37,'Nắng nóng gay gắt'),(38.999,'Nắng nóng gay gắt'),(39,'Nắng nóng đặc biệt gay gắt')])
def test_heat_uses_declared_local_daily_maximum_not_crop_stress(value,label):
    f=interpretation_fact('AIR_TEMPERATURE',value,end=24,unit='degC',statistic='DAILY_MAX',
        temporal_basis='LOCAL_CALENDAR_DAY',measurement_height_m=2)
    row=interpret_fixture([f])['descriptions'][0]
    assert (row['classification']['label'] if row['classification'] else None)==label
    assert not row['action_authorized']


@pytest.mark.parametrize('change',[{'statistic':'INSTANT','end':0},{'statistic':'MEAN'},
    {'start':1,'end':25},{'temporal_basis':'UNSPECIFIED'},{'measurement_height_m':10}])
def test_temperature_samples_or_incompatible_metadata_do_not_gain_a_daily_heat_label(change):
    kw=dict(end=24,unit='degC',statistic='DAILY_MAX',temporal_basis='LOCAL_CALENDAR_DAY',measurement_height_m=2)
    kw.update(change)
    f=interpretation_fact('AIR_TEMPERATURE',36,**kw)
    p=interpret_fixture([f],hours=48)
    assert not any(r['classification'] for r in p['descriptions'])


def test_rh_and_dewpoint_described_without_inventing_dry_air_or_soil_state():
    fs=[interpretation_fact('AIR_RH',30,end=0,unit='%',statistic='INSTANT'),
        interpretation_fact('DEWPOINT_TEMPERATURE',280,end=0,unit='K',statistic='INSTANT',measurement_height_m=2)]
    p=interpret_fixture(fs)
    assert len(p['descriptions'])==2 and all(r['classification'] is None for r in p['descriptions'])
    assert p['descriptions'][1]['value']=='6.85'


@pytest.mark.parametrize('value,expected',[(3,'Gió nhẹ'),(.25,None),(40,None)])
def test_wind_requires_explicit_mean_and_respects_published_rounding_gaps(value,expected):
    f=interpretation_fact('WIND_SPEED',value,end=1/6,unit='m/s',statistic='MEAN',
        temporal_basis='MEAN_10_MIN',measurement_height_m=10)
    row=interpret_fixture([f])['descriptions'][0]
    assert (row['classification']['label'] if row['classification'] else None)==expected
    point=interpretation_fact('WIND_SPEED',value,end=0,unit='m/s',statistic='INSTANT',measurement_height_m=10)
    assert interpret_fixture([point])['descriptions'][0]['classification'] is None


@pytest.mark.parametrize('metric,value,sign',[
    ('NET_SHORTWAVE_RADIATION',6000000,1),('NET_LONGWAVE_RADIATION',-6000000,-1)])
def test_net_radiation_converts_energy_to_period_mean_and_keeps_longwave_sign(metric,value,sign):
    f=interpretation_fact(metric,value,unit='J/m²')
    row=interpret_fixture([f])['descriptions'][0]
    assert abs(Decimal(row['mean_flux_w_m2'])-Decimal(sign)*Decimal(6000000)/21600)<Decimal('1e-20')
    assert row['classification'] is None and row['source_ids']


@pytest.mark.parametrize('case',['duplicate','changed_hash','mixed_run','missing_run'])
def test_binding_or_identity_failure_stops_interpretation_instead_of_silent_repair(case):
    a=interpretation_fact();b=interpretation_fact(start=6,end=12)
    if case=='duplicate':b=a
    if case=='changed_hash':b['value']=100
    if case=='mixed_run':b=interpretation_fact(start=6,end=12,forecast_run_id='DIFFERENT')
    if case=='missing_run':b=interpretation_fact(start=6,end=12,forecast_sha256=None)
    with pytest.raises(ValueError):interpret_fixture([a,b],hours=12)


def test_resealed_interpretation_cannot_change_a_source_label_or_authorize_an_action():
    facts=[interpretation_fact(end=24)];catalog=interpretation_catalog();f=facts[0]
    p=interpret_fixture(facts);p['action_authorized']=True
    p['packet_sha256']=digest({k:v for k,v in p.items() if k!='packet_sha256'})
    with pytest.raises(ValueError,match='INTERPRETATION_DIFFERS'):
        verify_weather_interpretation(p,facts,catalog,f['interval_start'],f['interval_end'])


@pytest.mark.parametrize('table,field,value',[('wind','unit','mph'),('rain','period_hours',6),
    ('heat','statistic','INSTANT'),('heat','upper',34)])
def test_reference_tables_reject_wrong_measurement_contracts(table,field,value):
    c=interpretation_catalog();c['reference_tables'][table][0][field]=value
    f=interpretation_fact(end=24)
    with pytest.raises(ValueError):interpret_weather_window([f],c,f['interval_start'],f['interval_end'])


def complete_reference_weather():
    weather,research=native_pair();point=weather['values'][0]
    for target,value in [('10u',3),('10v',4)]:
        weather['values'].append(dict(**{k:v for k,v in point.items() if k not in {'target','corrected_value','unit'}},
            target=target,corrected_value=value,unit='m/s'))
    for target,value in [('ssr',6000000),('str',-6000000)]:
        weather['values'].append(dict(target=target,corrected_value=value,unit='J m-2',
            interval_start='2026-12-07T00:00:00Z',interval_end=point['valid_time'],valid_time=point['valid_time'],
            quality_flags=deepcopy(point['quality_flags'])))
    research['derived']['values'][0]['wind_speed_10m_m_s']=5
    return weather,research


def test_opt_in_adapter_retains_all_available_quantities_and_legacy_default_unchanged():
    weather,research=complete_reference_weather();saved=deepcopy((weather,research))
    args=(weather,research,'2026-12-07T00:00:00Z','2026-12-08T00:00:00Z')
    legacy,_=work_weather_facts(*args);full,excluded=work_weather_facts(*args,include_reference_metadata=True)
    assert not excluded and (weather,research)==saved
    assert set(f['metric'] for f in full)=={'AIR_TEMPERATURE','DEWPOINT_TEMPERATURE','AIR_RH',
        'WIND_SPEED','NET_SHORTWAVE_RADIATION','NET_LONGWAVE_RADIATION'}
    oldwind=next(f for f in legacy if f['metric']=='WIND_SPEED')
    newwind=next(f for f in full if f['metric']=='WIND_SPEED')
    assert 'qc' not in oldwind and newwind['qc']==0 and newwind['measurement_height_m']==10
    assert oldwind['value']==newwind['value']==5 and len(newwind['input_component_ids'])==2
    assert next(f for f in full if f['metric']=='NET_LONGWAVE_RADIATION')['value']==-6000000
    p=interpret_weather_window(full,interpretation_catalog(),args[2],args[3])
    assert not p['exclusions'] and not any(d['classification'] for d in p['descriptions'])


@pytest.mark.parametrize('change',['speed','component_qc','component_duplicate','component_run'])
def test_opt_in_wind_metadata_requires_real_validated_components_not_a_missing_qc_default(change):
    weather,research=complete_reference_weather();component=next(r for r in weather['values'] if r['target']=='10u')
    if change=='speed':research['derived']['values'][0]['wind_speed_10m_m_s']=6
    if change=='component_qc':component['quality_flags']['qc']=1
    if change=='component_duplicate':weather['values'].append(deepcopy(component))
    if change=='component_run':component['quality_flags']['forecast_sha256']='OTHER'
    facts,excluded=work_weather_facts(weather,research,'2026-12-07T00:00:00Z','2026-12-08T00:00:00Z',
        include_reference_metadata=True)
    assert not any(f['metric']=='WIND_SPEED' for f in facts) and excluded


def test_interpretation_replay_preserves_frozen_questions_controls_and_all_work_families():
    from pipelines.development_evaluation import weather_interpretation_replay
    root=Path(__file__).resolve().parents[1]
    # The pipeline confines outputs to the repository workspace.
    import tempfile
    with tempfile.TemporaryDirectory(dir=root/'reports') as folder:
        out=Path(folder)/'run'
        args=(out,root/'reports/development/20261208_work_recommendations01/payloads',
            root/'reports/development/20261207_native_work_candidates01/run01',
            root/'configs/rag_sources/weather_reference_v1.json')
        s=weather_interpretation_replay(*args)
        assert (s['cases'],s['work_cases'],s['controls'],s['operations'])==(24,19,5,21)
        assert s['candidate_windows']==196 and s['heat_labels']==s['wind_labels']==0
        assert s['requested_classified_subwindows']>0 and not s['serving_changed']
        assert set(s['work_families'])=={'IRRIGATION','DRAINAGE','FERTILIZATION','SPRAY','SOWING','TRANSPLANTING','HARVEST','SHADING'}
        with pytest.raises(ValueError,match='immutable'):weather_interpretation_replay(*args)


def coupled_inputs(t=24.5,td=15):
    at='2026-12-07T06:00:00Z'
    base=dict(qc=0,forecast_run_id='fixture',forecast_sha256='fixture-snapshot',
        valid_time=at,interval_start=at,interval_end=at,statistic='INSTANT',temporal_basis='INSTANT',measurement_height_m=2)
    facts=[base|dict(metric='AIR_TEMPERATURE',value=t,unit='°C'),
           base|dict(metric='DEWPOINT_TEMPERATURE',value=td,unit='°C')]
    for metric,value in [('NET_SHORTWAVE_RADIATION',6000000),('NET_LONGWAVE_RADIATION',-2000000)]:
        facts.append(base|dict(metric=metric,value=value,unit='J/m²',statistic='SUM',temporal_basis='INTERVAL',
            interval_start='2026-12-07T00:00:00Z'))
    for f in facts:f['fact_id']=digest(f)
    return facts


def coupled(facts):
    from app.services.agronomy.weather_reference import coupled_weather_frames
    return coupled_weather_frames(facts,interpretation_catalog(),'2026-12-07T00:00:00Z','2026-12-07T12:00:00Z')


def test_coupled_vpd_matches_fao56_table_values_and_net_radiation_retains_negative_longwave():
    facts=coupled_inputs();before=deepcopy(facts);p=coupled(facts);f=p['frames'][0]
    # Published FAO56 Chapter3 Example3: e0(24.5)=3.075 and e0(15)=1.705kPa.
    assert f['vpd']['saturation_kpa']==pytest.approx(3.075,abs=.001)
    assert f['vpd']['actual_kpa']==pytest.approx(1.705,abs=.001)
    assert f['vpd']['value_kpa']==pytest.approx(1.370,abs=.002)
    assert f['net_radiation']['energy_j_m2']==4000000
    assert f['net_radiation']['mean_flux_w_m2']==pytest.approx(185.185185)
    assert not f['action_authorized'] and not f['soil_state_inferred'] and not f['et0_available']
    assert facts==before


@pytest.mark.parametrize('change',['time','run','qc','height','statistic','unit','supersaturated'])
def test_coupled_does_not_pair_incompatible_or_bad_temperature_dewpoint(change):
    facts=coupled_inputs();td=facts[1]
    if change=='time':
        for key in ('valid_time','interval_start','interval_end'):td[key]='2026-12-07T07:00:00Z'
    elif change=='run':td['forecast_run_id']='another-run'
    elif change=='qc':td['qc']=1
    elif change=='height':td['measurement_height_m']=10
    elif change=='statistic':td['statistic']='DAILY_MIN'
    elif change=='unit':td['unit']='soil-percent'
    else:td['value']=30
    td.pop('fact_id');td['fact_id']=digest(td)
    p=coupled(facts)
    assert not any(f['vpd'] for f in p['frames'])


def test_coupled_never_forms_a_temperature_humidity_extrema_combination_or_clips_signed_energy():
    wet=coupled(coupled_inputs(24.5,24.5))['frames'][0]['vpd']['value_kpa']
    base=coupled(coupled_inputs())['frames'][0]['vpd']['value_kpa']
    warmer=coupled(coupled_inputs(30,15))['frames'][0]['vpd']['value_kpa']
    drier=coupled(coupled_inputs(24.5,10))['frames'][0]['vpd']['value_kpa']
    assert wet==0 and warmer>base and drier>base
    facts=coupled_inputs();facts[3]['value']=-8000000;facts[3].pop('fact_id');facts[3]['fact_id']=digest(facts[3])
    assert coupled(facts)['frames'][0]['net_radiation']['energy_j_m2']==-2000000


def test_coupled_requires_matching_periods_and_retains_period_ending_at_request_boundary():
    from app.services.agronomy.weather_reference import coupled_weather_frames
    facts=coupled_inputs()
    p=coupled_weather_frames(facts,interpretation_catalog(),'2026-12-07T00:00:00Z','2026-12-07T06:00:00Z')
    assert p['frames'][0]['net_radiation']['fully_within_request']
    assert p['frames'][0]['vpd'] is None  # Right-edge point is outside half-open request.
    facts[3]['interval_start']='2026-12-07T01:00:00Z';facts[3].pop('fact_id');facts[3]['fact_id']=digest(facts[3])
    assert coupled(facts)['frames'][0]['net_radiation'] is None


def test_coupled_rejects_ambiguous_operands_and_resealed_wrong_result():
    from app.services.agronomy.weather_reference import verify_coupled_weather
    facts=coupled_inputs();bad=deepcopy(facts[0]);bad['value']=30;bad.pop('fact_id');bad['fact_id']=digest(bad)
    with pytest.raises(ValueError,match='AMBIGUOUS_METRIC'):coupled(facts+[bad])
    p=coupled(facts);p['frames'][0]['vpd']['value_kpa']=0;p.pop('packet_sha256');p['packet_sha256']=digest(p)
    with pytest.raises(ValueError,match='BOUND_INPUTS'):
        verify_coupled_weather(p,facts,interpretation_catalog(),'2026-12-07T00:00:00Z','2026-12-07T12:00:00Z')


def test_coupled_evaluator_preserves_all_work_and_controls_with_separate_unique_counts():
    from pipelines.development_evaluation import coupled_weather_replay
    import tempfile
    root=Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(dir=root/'reports') as folder:
        output=Path(folder)/'coupled'
        args=(output,root/'reports/development/20261208_weather_interpretation01/replay_final04',
            root/'configs/rag_sources/weather_reference_v1.json')
        s=coupled_weather_replay(*args)
        assert (s['work_cases'],s['controls'],s['candidate_windows'])==(19,5,196)
        assert (s['unique_vpd'],s['unique_net_radiation'])==(63,65)
        assert s['rejections']==0 and s['vpd_occurrences']==335
        assert s['net_radiation_occurrences']==335
        assert not s['work_permission'] and not s['serving_changed']
        with pytest.raises(ValueError,match='new coupled'):coupled_weather_replay(*args)


def test_outlook_summary_compares_only_complete24h_windows_not_horizon_or_rain_intensity():
    from app.services.agronomy.weather_reference import summarize_outlook_rain
    facts=[interpretation_fact(value=2,start=n,end=n+6) for n in range(0,72,6)]
    packet=interpret_fixture(facts,hours=72)
    summary=summarize_outlook_rain(packet,facts,interpretation_catalog())
    assert summary['peak_window']['total_mm']=='8'
    assert summary['peak_window']['classification']['label']=='Mưa'
    assert summary['overlapping_windows_not_independent_days']
    assert not summary['flood_inferred'] and not summary['sowing_permission']
    assert '24 giờ' in summary['text'] and '8 mm' in summary['text']
    assert '46-btnmt.pdf#page=21' in summary['text']
    # A gap never becomes a zero or a complete24h window; a short request
    # continues to use its own bounded totals, without this outlook summary.
    sparse=facts[::4]
    assert summarize_outlook_rain(interpret_fixture(sparse,hours=72),sparse,interpretation_catalog()) is None
    assert summarize_outlook_rain(interpret_fixture(facts[:4]),facts[:4],interpretation_catalog()) is None


def test_outlook_summary_recomputes_bound_inputs_even_after_resealing_packet():
    from app.services.agronomy.weather_reference import summarize_outlook_rain
    facts=[interpretation_fact(value=2,start=n,end=n+6) for n in range(0,72,6)]
    packet=interpret_fixture(facts,hours=72)
    packet['reference_rain_windows'][0]['total_mm']='0'
    packet.pop('packet_sha256');packet['packet_sha256']=digest(packet)
    with pytest.raises(ValueError,match='INTERPRETATION_DIFFERS'):
        summarize_outlook_rain(packet,facts,interpretation_catalog())


@pytest.mark.parametrize('metric,mn,mx,position,phrase',[
    ('AIR_TEMPERATURE',24,31,'ABOVE','nóng hơn'),
    ('AIR_TEMPERATURE',9,25,'BELOW','lạnh hơn'),
    ('AIR_TEMPERATURE',9,31,'BOTH_SIDES','nóng hơn và có lúc lạnh hơn'),
    ('AIR_TEMPERATURE',10,30,'WITHIN','nằm trong khoảng'),
    ('AIR_RH',70,95,'ABOVE','ẩm hơn'),
    ('AIR_RH',60,70,'BELOW','khô hơn'),
    ('AIR_RH',60,95,'BOTH_SIDES','ẩm hơn và có lúc khô hơn'),
    ('AIR_RH',65,75,'WITHIN','nằm trong khoảng')])
def test_crop_relative_judgment_has_plain_meaning_without_new_severity(metric,mn,mx,position,phrase):
    from app.services.agronomy.weather_reference import crop_environment_meaning
    lo,hi=(10,30) if metric=='AIR_TEMPERATURE' else (65,75)
    c=dict(reference=dict(metric=metric,url='https://example.test/reviewed-source',scope='SOFTWARE_RANGE_NOT_GOLD'),
        lower=str(lo),upper=str(hi),sample_min=str(mn),sample_max=str(mx))
    result=crop_environment_meaning(c)
    assert result['position']==position and phrase in result['text']
    assert 'trong tài liệu' in result['text'] and result['comparison_sha256']==digest(c)
    assert result['reference_url']==c['reference']['url']
    assert result['meteorological_severity'] is None and result['water_dose'] is None
    assert not result['crop_damage_inferred'] and 'gay gắt' not in result['text']


@pytest.mark.parametrize('change',[
    dict(lower='31',upper='30'),dict(sample_min='50',sample_max='30'),dict(sample_max='NaN')])
def test_crop_relative_meaning_rejects_invalid_ranges(change):
    from app.services.agronomy.weather_reference import crop_environment_meaning
    c=dict(reference=dict(metric='AIR_TEMPERATURE',url='https://example.test/source'),
        lower='10',upper='30',sample_min='20',sample_max='31',**{})
    c.update(change)
    with pytest.raises(ValueError,match='INVALID_CROP_ENVIRONMENT_RANGE'):crop_environment_meaning(c)


@pytest.mark.parametrize('hours,value,moderate,heavy',[(12,3.68,'8','25'),(24,8.35,'16','50'),(48,17,'32','100')])
def test_rain_explanation_gives_plain_amount_neighbours_before_link_using_same_duration(hours,value,moderate,heavy):
    from app.services.agronomy.weather_reference import explain_rain_amount
    f=interpretation_fact(value=value,end=hours);p=interpret_fixture([f],hours)
    text=explain_rain_amount(p['requested_rain'],interpretation_catalog())
    assert 'cao hơn bậc mưa nhỏ' in text
    assert 'trên '+moderate+' mm/' in text and 'trên '+heavy+' mm/' in text
    assert text.index('chưa tới mưa vừa')<text.index('[Nguồn')
    bad=deepcopy(p['requested_rain']);bad['total_mm']='999'
    with pytest.raises(ValueError,match='OUTSIDE_SOURCE_BAND'):explain_rain_amount(bad,interpretation_catalog())


@pytest.mark.parametrize('code,label',[(0,'trời quang'),(1,'trời ít mây'),(2,'trời có mây rải rác'),(3,'trời nhiều mây')])
def test_reviewed_sky_codes_are_not_night_sun_or_solar_severity(code,label):
    from app.services.agronomy.weather_reference import hourly_sky_descriptions
    from pathlib import Path
    import json
    catalog=json.loads((Path(__file__).parents[1]/'configs/rag_sources/weather_sky_reference_v1.json').read_text(encoding='utf8'))
    w=dict(requested_start='2026-12-10T00:00:00+07:00',requested_end='2026-12-10T06:00:00+07:00',
        checked_hourly=dict(point_samples=[dict(valid_time='2026-12-10T02:00:00+07:00',weather_code=code)],intervals=[]))
    result=hourly_sky_descriptions(w,catalog)
    assert label in result['text'] and 'nắng' not in result['text']
    assert result['solar_severity'] is None and not result['inferred_from_temperature']
    assert not result['action_authorized']


def test_sky_reference_preserves_radiation_period_and_instant_cloud_code():
    from app.services.agronomy.weather_reference import hourly_sky_descriptions
    from pathlib import Path
    import json
    catalog=json.loads((Path(__file__).parents[1]/'configs/rag_sources/weather_sky_reference_v1.json').read_text(encoding='utf8'))
    w=dict(requested_start='2026-12-10T00:00:00+07:00',requested_end='2026-12-11T00:00:00+07:00',
        checked_hourly=dict(point_samples=[dict(valid_time='2026-12-10T13:00:00+07:00',weather_code=2)],
        intervals=[dict(start='2026-12-10T12:00:00+07:00',end='2026-12-10T13:00:00+07:00',incoming_shortwave_mean_w_m2=500)]))
    result=hourly_sky_descriptions(w,catalog)
    assert '12:00–13:00' in result['text'] and 'Tại 13:00' in result['text']
    assert 'mạnh nhất trong các giờ có dữ liệu' in result['text']
    assert 'nắng gắt' not in result['text'] and result['solar_severity'] is None
    changed=deepcopy(catalog);changed['sky_codebook']['source']['quote']+=' changed'
    with pytest.raises(ValueError,match='SKY_CODEBOOK_QUOTE_CHANGED'):hourly_sky_descriptions(w,changed)
    changed=deepcopy(catalog);changed['sky_codebook']['codes'][0]['source_label']='Sunny'
    with pytest.raises(ValueError,match='SKY_CODE_NOT_IN_REVIEWED_SOURCE'):hourly_sky_descriptions(w,changed)
    changed=deepcopy(catalog);changed['sky_codebook']['solar_severity_threshold']=500
    with pytest.raises(ValueError,match='SKY_CODEBOOK_MEASUREMENT_CHANGED'):hourly_sky_descriptions(w,changed)


@pytest.mark.parametrize('code',[None,True,99,61])
def test_missing_or_unreviewed_sky_codes_do_not_become_clear_sky(code):
    from app.services.agronomy.weather_reference import hourly_sky_descriptions
    from pathlib import Path
    import json
    catalog=json.loads((Path(__file__).parents[1]/'configs/rag_sources/weather_sky_reference_v1.json').read_text(encoding='utf8'))
    w=dict(requested_start='2026-12-10T00:00:00+07:00',requested_end='2026-12-11T00:00:00+07:00',
        checked_hourly=dict(point_samples=[dict(valid_time='2026-12-10T13:00:00+07:00',weather_code=code)],intervals=[]))
    result=hourly_sky_descriptions(w,catalog)
    assert result['decoded_sample_count']==0 and result['text'] is None


@pytest.mark.parametrize('hours,ghi,has_meaning',[(24,690,True),(24,120,True),(24,0,False),(72,690,False)])
def test_solar_energy_meaning_does_not_assign_a_sun_severity_or_leaf_temperature(hours,ghi,has_meaning):
    from app.services.agronomy.weather_reference import hourly_sky_descriptions
    from datetime import datetime,timedelta
    import json
    catalog=json.loads((Path(__file__).parents[1]/'configs/rag_sources/weather_sky_reference_v1.json').read_text(encoding='utf8'))
    start=datetime.fromisoformat('2026-12-10T00:00:00+07:00')
    w=dict(requested_start=start.isoformat(),requested_end=(start+timedelta(hours=hours)).isoformat(),
        checked_hourly=dict(point_samples=[],intervals=[dict(start='2026-12-10T11:00:00+07:00',
            end='2026-12-10T12:00:00+07:00',incoming_shortwave_mean_w_m2=ghi)]))
    result=hourly_sky_descriptions(w,catalog);meaning=result['physical_meaning']
    assert bool(meaning)==has_meaning
    assert result['solar_severity'] is None and not result['action_authorized']
    if meaning:
        assert 'làm nóng lá' in meaning['text'] and 'nhiệt độ không khí' in meaning['text']
        assert meaning['source']==catalog['radiation_effect']['source']
        assert not meaning['leaf_temperature_calculated'] and not meaning['action_authorized']
        assert meaning['radiation_interval']['incoming_shortwave_mean_w_m2']==ghi
        assert 'nắng gắt' not in meaning['text']


@pytest.mark.parametrize('change',['quote','measurement','threshold','permission'])
def test_solar_energy_reference_rejects_changed_quote_or_incompatible_scope(change):
    from app.services.agronomy.weather_reference import hourly_sky_descriptions
    import json
    catalog=json.loads((Path(__file__).parents[1]/'configs/rag_sources/weather_sky_reference_v1.json').read_text(encoding='utf8'))
    r=catalog['radiation_effect']
    if change=='quote':r['source']['quote']+=' changed'
    elif change=='measurement':r['measurement']='DIRECT_NORMAL_IRRADIANCE'
    elif change=='threshold':r['solar_severity_threshold']=120
    else:r['action_authorized']=True
    w=dict(requested_start='2026-12-10T00:00:00+07:00',requested_end='2026-12-11T00:00:00+07:00',
        checked_hourly=dict(point_samples=[],intervals=[]))
    with pytest.raises(ValueError,match='SOLAR_EFFECT_'):hourly_sky_descriptions(w,catalog)
