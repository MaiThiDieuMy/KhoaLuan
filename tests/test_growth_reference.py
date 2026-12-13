"""Source/profile contracts. Numeric fixtures are synthetic, not crop thresholds."""
from copy import deepcopy
import json

import pytest

from app.services.agronomy.growth_reference import (build_reference_profiles, evidence_use, numeric_layout,
    reviewed_value_components, bind_reference_profile)


def row(**updates):
    result=dict(view_row_id='view', crop_id='ngo', condition_group='temperature',
                variable='air_temperature', interpretation='SOURCE_REFERENCE_NOT_LOCAL_THRESHOLD',
                reported_value_json=json.dumps(dict(min=20, max=24, unit='degC')),
                growth_stage='GENERAL', source_statement='Synthetic source, not a crop recommendation.',
                evidence_id='e', fact_ids=['f'], source_id='s', source_version_id='v',
                source_url='https://example.test/source', source_locator_json='{"page":1}',
                preconditions_json='["retained source condition"]')
    result.update(updates)
    return result


def test_profiles_keep_full_source_and_do_not_infer_age_stage_or_runtime_readiness():
    source=row();before=deepcopy(source)
    p=build_reference_profiles([source],[])[0]
    assert source==before and p['source_record']==before
    p['source_record']['fact_ids'].append('not-in-input')
    assert source==before
    assert p['descriptive_numeric_candidate'] and p['scope']=='CROP_GENERAL_REFERENCE'
    assert p['missing_measurement_fields']==['statistic','temporal_basis']
    assert not p['matched_weather_comparison_performed'] and not p['biological_stage_inferred']
    assert not p['runtime_eligible'] and not p['soil_input_required']


@pytest.mark.parametrize('interpretation,kind',[
    ('EXPERIMENTAL_CONDITION_NOT_OPTIMUM','EXPERIMENT_SETTING'),
    ('OBSERVED_ENVIRONMENT_NOT_OPTIMUM','OBSERVED_ENVIRONMENT'),
    ('SOURCE_OBSERVATION_NOT_OPTIMUM','SOURCE_OBSERVATION_NOT_OPTIMUM')])
def test_trial_setpoints_and_observed_means_are_not_growth_reference(interpretation,kind):
    p=build_reference_profiles([row(interpretation=interpretation)],[])[0]
    assert p['reference_kind']==kind and not p['descriptive_numeric_candidate']


def test_treatment_list_is_not_a_range_and_zero_bound_is_a_real_number():
    assert numeric_layout({'value':[10,15,20,25]})['kind']=='LIST_NOT_ASSUMED_RANGE'
    assert numeric_layout({'min':0,'max':15})['lower']==0
    assert numeric_layout({'value':0})['point']==0
    assert numeric_layout({'value':True})['kind']=='NO_DECLARED_NUMERIC_VALUE'
    assert numeric_layout({'min':20,'max':10})['kind']=='INVALID_RANGE'
    assert numeric_layout({'min':1,'value_min':2,'max':3})['kind']=='CONFLICTING_DECLARED_BOUNDS'


@pytest.mark.parametrize('variable,quantity',[
    ('soil_temperature','SOIL_OR_MEDIUM_OUTSIDE_PRODUCT_INPUTS'),
    ('germination_temperature','OTHER_OR_UNRESOLVED_TEMPERATURE'),
    ('temperature_compartment_unspecified','TEMPERATURE_COMPARTMENT_UNSPECIFIED')])
def test_other_compartments_do_not_become_air_comparison_or_new_soil_inputs(variable,quantity):
    p=build_reference_profiles([row(variable=variable)],[])[0]
    assert p['quantity']==quantity and not p['descriptive_numeric_candidate']
    assert not p['soil_input_required']


def test_air_rh_is_distinct_from_unspecified_soil_percentage():
    a=row(condition_group='air_humidity',variable='air_relative_humidity',
          reported_value_json=json.dumps({'value_min':65,'value_max':75,
              'unit':'percent air RH; averaging window/height unspecified'}))
    b=row(view_row_id='other',condition_group='air_humidity',variable='air_relative_humidity',
          reported_value_json=json.dumps({'value_min':70,'value_max':85,
              'unit':'percent; denominator and measurement method unspecified'}))
    profiles=build_reference_profiles([a,b],[])
    assert profiles[0]['quantity']=='AIR_RH' and profiles[0]['descriptive_numeric_candidate']
    assert profiles[1]['quantity']=='PERCENTAGE_BASIS_UNSPECIFIED'
    assert not profiles[1]['descriptive_numeric_candidate']


def test_reported_age_context_is_not_promoted_to_biological_stage():
    p=build_reference_profiles([row(age_basis='DAS',age_min_days=0,age_max_days=5,
        growth_stage='GERMINATION',interpretation='OBSERVED_ENVIRONMENT_NOT_OPTIMUM')],[])[0]
    assert p['scope']=='SOURCE_REPORTED_AGE_CONTEXT' and not p['biological_stage_inferred']
    assert not p['descriptive_numeric_candidate']


@pytest.mark.parametrize('variable',['harvest_age','harvest_age_origin_unspecified_reference','regrowth_harvest_after_first_cut'])
def test_harvest_age_facts_are_useful_for_harvest_but_only_dependency_for_spray(variable):
    source=row(condition_group='age_morphology',variable=variable)
    use=evidence_use(source,{'HARVEST','SPRAY','FERTILIZATION'})
    assert use['related_tasks']==['HARVEST']
    assert use['dependency_for_tasks']==['FERTILIZATION','SPRAY']
    assert evidence_use(source,{'SPRAY'})['role']=='WORK_DEPENDENCY'


def test_storage_and_seedling_age_are_not_mislabeled_harvest_guidance():
    for variable in ['postharvest_storage_age','seedling_age','germination_days']:
        assert evidence_use(row(condition_group='age_morphology',variable=variable),{'HARVEST','SPRAY'})['role']=='BACKGROUND_REFERENCE'


@pytest.mark.parametrize('practice,group,task',[
    ('WATERING_CHECK','watering','WATER'),('DRAINAGE','rain_wind_protection','RAIN'),
    ('FERTILIZATION','fertilization','FERTILIZATION'),('IPM','pest_disease','SPRAY'),
    ('TRANSPLANTING','sowing_planting','CARE'),('HARVEST','harvest','HARVEST'),
    ('SHADING','shading','LIGHT')])
def test_all_core_work_profiles_preserve_conditions(practice,group,task):
    source=row(practice_type=practice,care_group=group,condition_group=None)
    p=build_reference_profiles([],[source])[0]
    assert task in p['work_use']['related_tasks']
    assert p['source_record']['preconditions_json']==source['preconditions_json']


def test_duplicate_source_identity_is_rejected_instead_of_overwriting():
    with pytest.raises(ValueError,match='Duplicate source view'):
        build_reference_profiles([row(),row()],[])


def test_json_null_trigger_is_absent_metadata_and_raw_source_is_preserved():
    source=row(practice_type='FERTILIZATION',care_group='fertilization',trigger_conditions_json='null')
    p=build_reference_profiles([],[source])[0]
    assert 'FERTILIZATION' in p['work_use']['related_tasks']
    assert p['source_record']['trigger_conditions_json']=='null'


def review(source, **updates):
    import hashlib
    result=dict(profile_id=source['view_row_id'],source_quote=source['source_statement'],
        source_record_sha256=hashlib.sha256(json.dumps(source,sort_keys=True,ensure_ascii=False).encode()).hexdigest(),
        reference_semantics='SOURCE_SUITABLE_RANGE')
    result.update(updates)
    return result


def test_reviewed_air_rh_range_keeps_source_units_and_numbers_and_cannot_hide_tampering():
    source=row(condition_group='air_humidity',variable='air_relative_humidity_source_reference',
        reported_value_json=json.dumps({'unit':'percent air RH; window unspecified','value':[65,75]}))
    label=review(source,declared_range=dict(lower=65,upper=75),canonical_unit='%')
    p=build_reference_profiles([source],[],[label])[0]
    assert p['numeric']['kind']=='REVIEWED_SOURCE_RANGE' and p['numeric']['lower']==65
    assert p['comparison_unit']=='%' and p['original_unit']=='percent air RH; window unspecified'
    assert p['source_record']==source and p['descriptive_numeric_candidate']
    changed=deepcopy(source);changed['source_statement']='changed'
    with pytest.raises(ValueError,match='binding'):
        build_reference_profiles([changed],[],[label])
    label=review(source,declared_range=dict(lower=60,upper=75))
    with pytest.raises(ValueError,match='numeric values'):
        build_reference_profiles([source],[],[label])


def test_source_response_interval_is_not_a_suitable_growth_range():
    source=row()
    p=build_reference_profiles([source],[],[review(source,reference_semantics='CONDITIONAL_RESPONSE_NOT_OPTIMUM')])[0]
    assert not p['descriptive_numeric_candidate']
    assert 'CONDITIONAL_RESPONSE_NOT_A_SUITABLE_GROWTH_RANGE' in p['numeric_candidate_blockers']


def test_review_cannot_promote_experimental_setpoint_or_add_unknown_sources():
    source=row(interpretation='EXPERIMENTAL_CONDITION_NOT_OPTIMUM')
    with pytest.raises(ValueError,match='trial or observation'):
        build_reference_profiles([source],[],[review(source)])
    with pytest.raises(ValueError,match='not found'):
        build_reference_profiles([],[],[review(source)])


def component_review(source):
    label=review(source)
    label['components']=[dict(key='day',quote=source['source_statement'], lower=10,upper=20,
        lower_span=[0,2],upper_span=[3,5],unit_lexeme='°C',temporal_basis='DAY',
        semantics='SOURCE_SUITABLE_RANGE')]
    return label


def test_reviewed_components_keep_exact_source_values_and_do_not_change_quantity_or_scope():
    source=row(source_statement='10–20°C day; synthetic fixture.',variable='source_day_night_temperature_reference')
    p=build_reference_profiles([source],[])[0];original=deepcopy(p)
    values=reviewed_value_components(p,component_review(source))
    assert p==original
    assert values[0]['lower']==10 and values[0]['upper']==20
    assert values[0]['quantity']=='OTHER_OR_UNRESOLVED_TEMPERATURE'
    assert values[0]['scope']=='CROP_GENERAL_REFERENCE' and values[0]['temporal_basis']=='DAY'
    assert not values[0]['runtime_eligible'] and not values[0]['matched_weather_comparison_performed']


@pytest.mark.parametrize('change', ['number','quote','unit','binding','overlap','semantics','duplicate'])
def test_reviewed_components_reject_unbound_or_invented_values(change):
    source=row(source_statement='10–20°C day; synthetic fixture.')
    p=build_reference_profiles([source],[])[0];label=component_review(source);c=label['components'][0]
    if change=='number': c['lower']=11
    if change=='quote': c['quote']='10–20°C unsupported quote'
    if change=='unit': c['unit_lexeme']='°F'
    if change=='binding': label['source_record_sha256']='wrong'
    if change=='overlap': c.update(upper_span=[0,2],upper=10)
    if change=='semantics': c['semantics']='STRESS_THRESHOLD'
    if change=='duplicate': label['components'].append(deepcopy(c))
    with pytest.raises(ValueError): reviewed_value_components(p,label)


def test_component_review_cannot_promote_experiments_or_unreviewed_ocr_unit():
    source=row(source_statement='10–200C day; synthetic OCR fixture.',interpretation='EXPERIMENTAL_CONDITION_NOT_OPTIMUM')
    p=build_reference_profiles([source],[])[0];label=component_review(source)
    with pytest.raises(ValueError,match='experimental'): reviewed_value_components(p,label)
    source['interpretation']='SOURCE_REFERENCE_NOT_LOCAL_THRESHOLD'
    label=component_review(source);label['components'][0]['unit_lexeme']='0C'
    p=build_reference_profiles([source],[])[0]
    with pytest.raises(ValueError,match='unit|numeric token'): reviewed_value_components(p,label)
    label['visual_review_path']='saved-visual-review.png'
    assert reviewed_value_components(p,label)[0]['upper']==20


@pytest.mark.parametrize('text,span,value',[('10–20°C',[0,1],1),('-10–20°C',[1,3],10)])
def test_component_span_cannot_truncate_a_number_or_remove_its_sign(text,span,value):
    source=row(source_statement=text);p=build_reference_profiles([source],[])[0]
    label=component_review(source);c=label['components'][0]
    c.update(lower_span=span,lower=value,upper_span=[text.index('20'),text.index('20')+2])
    with pytest.raises(ValueError,match='numeric token'):reviewed_value_components(p,label)


def test_range_separator_after_unit_is_not_a_dropped_negative_sign():
    source=row(source_statement='10°C-20°C');p=build_reference_profiles([source],[])[0]
    label=component_review(source);label['components'][0]['upper_span']=[5,7]
    assert reviewed_value_components(p,label)[0]['upper']==20


def binding_source(**updates):
    return build_reference_profiles([row(age_basis='DAS',age_min_days=0,age_max_days=15,**updates)],[])[0]


def query(**updates):
    result=dict(crop='ngo',crop_age_days=13,age_basis='DAS',age_at_requested_start=14,
        age_at_requested_end=15,production_system='upland',growth_stage=None)
    result.update(updates);return result


@pytest.mark.parametrize('start,relation',[(0,'SOURCE_AGE_WINDOW_CONTAINS_REQUESTED_START'),
    (15,'SOURCE_AGE_WINDOW_CONTAINS_REQUESTED_START'),(16,'AFTER_SOURCE_AGE_WINDOW')])
def test_binding_uses_age_at_requested_date_and_includes_source_endpoints(start,relation):
    p=binding_source();q=query(age_at_requested_start=start,age_at_requested_end=start+1)
    old=deepcopy((p,q));b=bind_reference_profile(p,q)
    assert b['relation']==relation and (p,q)==old
    assert not b['biological_stage_inferred'] and not b['runtime_eligible']
    assert not b['entire_window_age_applicability_checked']


def test_binding_does_not_substitute_current_age_or_convert_unspecified_origins():
    assert bind_reference_profile(binding_source(),query(age_at_requested_start=None))['relation']=='REQUESTED_START_AGE_MISSING'
    assert bind_reference_profile(binding_source(),query(age_basis='DAT'))['relation']=='AGE_ORIGIN_NOT_COMPARABLE'
    assert bind_reference_profile(binding_source(),query(prospective_sowing_not_completed=True))['relation']=='CANDIDATE_SOWING_ORIGIN_REQUIRED'
    p=binding_source();p['age']['age_basis']='DAT_TRANSFER_TO_PGC'
    assert bind_reference_profile(p,query(age_basis='DAT'))['relation']=='AGE_ORIGIN_NOT_COMPARABLE'
    p['age']['age_basis']='DAT_TRANSPLANT'
    assert bind_reference_profile(p,query(age_basis='DAT'))['relation']=='SOURCE_AGE_WINDOW_CONTAINS_REQUESTED_START'


def test_general_reference_is_not_relabelled_as_thirteen_day_stage():
    p=build_reference_profiles([row()],[])[0]
    b=bind_reference_profile(p,query())
    assert b['relation']=='CROP_GENERAL_NOT_AGE_SPECIFIC' and b['source_age']['age_min_days'] is None
    assert not b['biological_stage_inferred'] and not b['soil_input_required']
    assert bind_reference_profile(p,query(crop='cai_cuc'))['relation']=='DIFFERENT_CROP'


def test_stage_label_cannot_be_inferred_from_age_and_system_descriptions_are_not_fuzzy_matches():
    p=build_reference_profiles([row(growth_stage='SEEDLING',production_system='potted substrate in growth chamber')],[])[0]
    b=bind_reference_profile(p,query())
    assert b['relation']=='SOURCE_STAGE_NOT_CONFIRMED'
    assert b['system_scope']=='SOURCE_SYSTEM_REVIEW_REQUIRED'
    assert bind_reference_profile(p,query(growth_stage='SEEDLING'))['relation']=='EXPLICIT_STAGE_LABEL_MATCH'


def test_binding_retains_harvest_dependency_instead_of_approving_spray():
    p=build_reference_profiles([row(condition_group='age_morphology',variable='harvest_age',
        age_basis='DAS',age_min_days=30,age_max_days=40)],[])[0]
    b=bind_reference_profile(p,query(),{'SPRAY'})
    assert b['relation']=='BEFORE_SOURCE_AGE_WINDOW'
    assert b['work_use']['role']=='WORK_DEPENDENCY' and b['work_use']['related_tasks']==[]


@pytest.mark.parametrize('updates',[{'age_at_requested_start':-1},{'age_at_requested_start':True},
    {'age_at_requested_start':16,'age_at_requested_end':15}])
def test_binding_rejects_invalid_requested_age(updates):
    with pytest.raises(ValueError): bind_reference_profile(binding_source(),query(**updates))
