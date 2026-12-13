"""Temporal and evidence contracts; fixtures are not agronomic gold labels."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from app.schemas.chat import ChatRequest
from app.schemas.weather import WeatherContextResponse
from app.schemas.hourly_weather import HourlyWeatherContextResponse, HourlyWeatherPoint
from app.services.agronomy.work_dossier import build_work_dossier


def test_work_map_keeps_original_conditions_without_turning_work_age_into_stage():
    from app.services.agronomy.work_dossier import build_work_evidence_map
    source=record(); before=deepcopy(source)
    graph=build_work_evidence_map([source])
    node=next(n for n in graph['nodes'] if n['kind']=='SOURCE_ASSERTION')
    assert node['record']==before and source==before
    assert node['family']=='FERTILIZER' and 'AGE_ANCHOR' in node['roles']
    assert not any(n['kind']=='BIOLOGICAL_STAGE' for n in graph['nodes'])
    assert len(graph['edges'])==2 and all(e['runtime_eligible'] is False for e in graph['edges'])
    assert all(e['provenance']['locator']==source['locator'] for e in graph['edges'])


@pytest.mark.parametrize('practice,family',[
    ('DRAINAGE','WATER'),('FERTILIZATION','FERTILIZER'),('IPM','PEST'),
    ('HARVEST','HARVEST'),('TRANSPLANTING','ESTABLISHMENT')])
def test_work_map_all_families_are_discoverable_but_not_action_permission(practice,family):
    from app.services.agronomy.work_dossier import build_work_evidence_map,lookup_work_evidence
    source=record();source['fact_payload']['structured_practice']['practice_type']=practice
    graph=build_work_evidence_map([source]);found=lookup_work_evidence(graph,request(),family)
    assert found['indexed_fact_ids']==['f'] and len(found['references'])==1
    assert not found['runtime_eligible'] and not found['references'][0]['runtime_eligible']


def test_work_map_lookup_filters_wrong_crop_and_incompatible_method_without_hiding_pending():
    from app.services.agronomy.work_dossier import build_work_evidence_map,lookup_work_evidence
    source=record();source['fact_payload']['normalized_observation']['planting_method']='transplant'
    graph=build_work_evidence_map([source])
    assert not lookup_work_evidence(graph,request(crop='xa_lach'),'FERTILIZER')['indexed_fact_ids']
    found=lookup_work_evidence(graph,request(planting_method='direct_sowing'),'FERTILIZER')
    assert not found['references'] and found['rejected_references'][0]['reason']=='SOURCE_SCOPE_MISMATCH'
    pending=lookup_work_evidence(graph,request(planting_method=None),'FERTILIZER')
    assert 'planting_method' in pending['references'][0]['pending_scope']


def test_work_map_missing_typed_aftercare_does_not_guess_relation_from_prose():
    from app.services.agronomy.work_dossier import build_work_evidence_map
    source=record();source['source_excerpt']='TEST: water after fertilization'
    graph=build_work_evidence_map([source])
    cell=next(r for r in graph['matrix'] if r['crop_id']=='ngo' and r['family']=='FERTILIZER')
    assert cell['roles']['AFTERCARE']['count']==0
    assert cell['roles']['AFTERCARE']['availability']=='MISSING_FROM_CHECKED_STRUCTURED_INVENTORY'
    assert cell['applicability']=='NOT_ASSESSED'


def test_work_map_rejects_duplicate_ids_and_does_not_index_unbound_source():
    from app.services.agronomy.work_dossier import build_work_evidence_map
    with pytest.raises(ValueError,match='duplicate'):
        build_work_evidence_map([record(),record()])
    source=record();source['locator']=None
    graph=build_work_evidence_map([source])
    assert not graph['edges'] and graph['excluded_records'][0]['reason']=='MISSING_PROVENANCE'


def test_work_map_preserves_unmapped_shading_and_does_not_guess_cross_source_conflicts():
    from app.services.agronomy.work_dossier import build_work_evidence_map
    source=record();source['fact_payload']['structured_practice']['practice_type']='SHADING'
    graph=build_work_evidence_map([source])
    assert graph['excluded_records'][0]['reason']=='SUPPORTING_WEATHER_CONTEXT'
    assert len(graph['matrix'])==25 and not graph['edges']


def test_work_map_only_links_exact_source_spans_without_equating_claim_roles():
    from app.services.agronomy.work_dossier import build_work_evidence_map
    work=record();context=record(kind='MANAGEMENT_MILESTONE');context['fact_id']='m'
    context['fact_payload'].pop('structured_practice')
    graph=build_work_evidence_map([work,context])
    assert graph['unlinked_source_candidates'][0]['status']=='SOURCE_SPAN_ALREADY_INDEXED'
    links=[e for e in graph['edges'] if e['relation']=='SAME_SOURCE_SPAN_NOT_EQUIVALENT_CLAIM']
    assert len(links)==1 and not links[0]['runtime_eligible']
    context['source_version_id']='other-version'
    graph=build_work_evidence_map([work,context])
    assert graph['unlinked_source_candidates'][0]['status']=='PRESENT_NOT_LINKED'
    assert not any(e['relation']=='SAME_SOURCE_SPAN_NOT_EQUIVALENT_CLAIM' for e in graph['edges'])


def work_interpretation(req,works,material=None,relation='SINGLE'):
    from app.services.agronomy.canonical_reference import json_digest
    return dict(input_sha256=json_digest(req.model_dump(mode='json')),evidence_quotes=[req.question],
        intent=dict(requested_work=works,contextual_work=[],decision_goal='ASSESS_FEASIBILITY',
            work_relation=relation,material=material,time_target='TOMORROW',outlook_days=None))


def test_work_needs_keeps_irrigation_and_fertilizer_without_cross_source_addition():
    from app.services.agronomy.work_dossier import build_work_evidence_map,retrieve_work_needs
    fertilizer=record();water=record();water['fact_id']='water'
    water['fact_payload']['structured_practice']['practice_type']='WATERING_CHECK'
    outside=deepcopy(water);outside.update(fact_id='outside',source_id='different-source',source_version_id='different-version')
    req=request(question='Mai vừa tưới nước vừa bón phân được không?')
    d=run(req,refs=[fertilizer,water]);original=deepcopy(d)
    packet=retrieve_work_needs(req,d,{},build_work_evidence_map([fertilizer,water,outside]),
        work_interpretation(req,['IRRIGATION','FERTILIZATION'],relation='JOINT'))
    assert {r['fact_id'] for r in packet['references']}=={'f','water'} and d==original
    assert packet['tasks']==['FERTILIZATION','WATER'] and not packet['action_authorized']
    assert any(r['reason']=='OUTSIDE_RETRIEVED_SOURCE_VERSIONS' for n in packet['requests'] for r in n['source_boundary_rejections'])


def test_work_needs_transplant_excludes_nursery_instructions_but_retains_lifting_step():
    from app.services.agronomy.work_dossier import build_work_evidence_map,retrieve_work_needs
    nursery=record();nursery['fact_payload']['structured_practice'].update(practice_type='TRANSPLANTING',trigger_conditions={'event':'nursery_sowing'})
    lifting=deepcopy(nursery);lifting['fact_id']='lift'
    lifting['fact_payload']['structured_practice']['trigger_conditions']={'event':'lifting_seedlings_for_transplant'}
    req=request(question='Mai cấy được không?');d=run(req,refs=[nursery,lifting])
    packet=retrieve_work_needs(req,d,{'claims':[dict(source_id='s',source_version_id='v')]},
        build_work_evidence_map([nursery,lifting]),work_interpretation(req,['TRANSPLANTING']))
    assert [r['fact_id'] for r in packet['references']]==['lift']
    assert packet['omitted_references']['f']=='NURSERY_SOWING_IS_NOT_TRANSPLANT_WORK'


@pytest.mark.parametrize('material',['water','foliar_fertilizer','unspecified'])
def test_work_needs_non_pesticide_spraying_does_not_turn_ipm_into_product_evidence(material):
    from app.services.agronomy.work_dossier import build_work_evidence_map,retrieve_work_needs
    source=record();source['fact_payload']['structured_practice']['practice_type']='IPM'
    req=request(question='Mai phun được không?');d=run(req,refs=[source])
    packet=retrieve_work_needs(req,d,{'claims':[dict(fact_ids=['f'],source_id='s',source_version_id='v')]},
        build_work_evidence_map([source]),work_interpretation(req,['SPRAY'],material))
    assert not packet['references'] and packet['requests'][0]['availability']=='NO_MATCH_IN_CHECKED_RETRIEVED_SOURCE_POOL'
    assert packet['omitted_references']['f']=='IPM_SUPPORT_IS_NOT_THIS_SPRAY_APPLICATION'


def test_work_needs_validates_quote_binding_and_keeps_alternatives_distinct_from_joint():
    from app.services.agronomy.work_dossier import build_work_evidence_map,retrieve_work_needs
    req=request(question='Mai tưới hay che?');d=run(req)
    interpretation=work_interpretation(req,['IRRIGATION','SHADING'],relation='ALTERNATIVES')
    packet=retrieve_work_needs(req,d,{},build_work_evidence_map([record()]),interpretation)
    assert packet['intent']['work_relation']=='ALTERNATIVES' and packet['tasks']==['HEAT','WATER']
    interpretation['input_sha256']='wrong'
    with pytest.raises(ValueError,match='different request'):
        retrieve_work_needs(req,d,{},build_work_evidence_map([]),interpretation)
    interpretation=work_interpretation(req,['IRRIGATION']);interpretation['evidence_quotes']=['invented']
    with pytest.raises(ValueError,match='original question quotes'):
        retrieve_work_needs(req,d,{},build_work_evidence_map([]),interpretation)


def test_work_needs_rejects_single_relation_for_two_tasks_and_untyped_horizon():
    from app.services.agronomy.work_dossier import build_work_evidence_map,retrieve_work_needs
    req=request();d=run(req);interpretation=work_interpretation(req,['IRRIGATION','FERTILIZATION'])
    with pytest.raises(ValueError,match='relation'):
        retrieve_work_needs(req,d,{},build_work_evidence_map([]),interpretation)
    interpretation=work_interpretation(req,['FERTILIZATION']);interpretation['intent'].update(time_target='OUTLOOK',outlook_days=True)
    with pytest.raises(ValueError,match='horizon'):
        retrieve_work_needs(req,d,{},build_work_evidence_map([]),interpretation)


def test_work_needs_does_not_reintroduce_already_covered_history_check():
    from app.services.agronomy.work_dossier import build_work_evidence_map,retrieve_work_needs
    covered=record();duplicate=record();duplicate['fact_id']='dup'
    duplicate['fact_payload']['structured_practice']['trigger_conditions']={'safety_check':'fertilizer_records'}
    req=request();d=run(req,refs=[covered])
    d['supplement_selection_notes']=[dict(fact_id='dup',reason='HISTORY_DEPENDENCY_ALREADY_PRESENT')]
    packet=retrieve_work_needs(req,d,{},build_work_evidence_map([covered,duplicate]),work_interpretation(req,['FERTILIZATION']))
    assert [r['fact_id'] for r in packet['references']]==['f']
    assert packet['omitted_references']['dup']=='HISTORY_DEPENDENCY_ALREADY_PRESENT'


@pytest.mark.parametrize('observed,status',[(4,'INPUT_OBSERVATION_WITHIN_RANGE'),
    (3,'INPUT_OBSERVATION_OUTSIDE_RANGE'),(None,'UNOBSERVED')])
def test_discrete_leaf_source_counts_are_not_silently_turned_into_a_continuous_range(observed,status):
    from app.services.agronomy.farmer_answer import _work_schedule_choices
    req=request(observed_true_leaves=observed)
    d=run(req);ref=d['references'][0];ref['triggers']['true_leaf_count']=[2,4,6]
    choice=_work_schedule_choices(req,d,[ref],{},None,allow_discrete_leaf_counts=True)[0]
    assert choice['leaf_comparison']['required']==[2,4,6]
    assert choice['leaf_comparison']['status']==status and not choice['action_authorized']


def test_discrete_leaf_observation_is_not_carried_into_tomorrows_transplant_plan():
    from app.services.agronomy.farmer_answer import _work_schedule_choices
    req=request(observed_true_leaves=4);d=run(req);ref=d['references'][0]
    ref['triggers']['true_leaf_count']=[4,5,6]
    choice=_work_schedule_choices(req,d,[ref],{},d['candidates'][0],allow_discrete_leaf_counts=True)[0]
    assert choice['leaf_comparison']['status']=='WORK_DATE_OBSERVATION_NOT_ESTABLISHED'
    assert 'TRUE_LEAF_OBSERVATION_AT_WORK_TIME' in choice['missing_inputs']


CLOCK = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)
START = datetime(2026, 12, 5, 17, tzinfo=timezone.utc)  # Dec 6 in Vietnam


def request(**values):
    return ChatRequest(**{**dict(question="Ngày mai có bón phân được không?", crop="ngo",
        crop_age_days=15, age_basis="DAS", production_system="upland",
        advisory_usage_mode="reference"), **values})


def record(kind="CARE_ACTION", **values):
    payload = dict(normalized_observation=dict(age_basis="DAS", age_min_days=17, age_max_days=20),
        structured_practice=dict(practice_type="FERTILIZATION",
            preconditions=["TEST: verify field history"],
            trigger_conditions={"previous_fertilization_required": True}))
    return dict(fact_id="f", crop_id="ngo", evidence_id="e", source_id="s", source_version_id="v",
        source_url="https://example.test/fixture", source_title="TEST ONLY",
        locator={"section": "fixture"}, content_hash="a" * 64,
        source_excerpt="TEST ONLY: source window 17–20 DAS, not a universal rule",
        review_status="REVIEW_REQUIRED", production_system="upland", record_kind=kind,
        fact_payload=payload, **values)


def run(req=None, refs=None, **options):
    return build_work_dossier(req or request(),
        WeatherContextResponse(status="missing", limitations=[], requested_start=START, requested_end=START + timedelta(days=1)),
        None, reference_time=CLOCK, records=refs if refs is not None else [record()],
        topics=["FERTILIZATION"], **options)


def test_candidates_recompute_age_on_vietnamese_days_and_find_source_window():
    dossier = run()
    assert [c["age_start_days"] for c in dossier["candidates"]] == [16, 17, 18]
    assert [c["timing_checks"][0]["status"] for c in dossier["candidates"]] == [
        "BEFORE_SOURCE_WINDOW", "WITHIN_SOURCE_WINDOW", "WITHIN_SOURCE_WINDOW"]
    assert dossier["age_window_alternatives"][0]["candidate_ids"] == ["window-2", "window-3"]
    assert all(not c["timing_checks"][0]["field_conditions_verified"] for c in dossier["candidates"])
    assert dossier["runtime_eligible"] is False


def test_harvest_is_loaded_as_dependency_without_harvest_question():
    ref = record("HARVEST_WINDOW")
    ref["fact_payload"]["normalized_observation"].update(age_min_days=35, age_max_days=65)
    d = run(refs=[ref])
    check = d["candidates"][0]["timing_checks"][0]
    assert d["references"][0]["kind"] == "HARVEST_REFERENCE"
    assert check["days_to_source_start"] == 19
    assert check["days_to_source_end"] == 49
    assert "near_harvest" not in check  # No arbitrary cutoff or maturity claim.


@pytest.mark.parametrize("basis", [None, "DAT", "DAC"])
def test_age_origins_are_never_converted(basis):
    d = run(request(age_basis=basis))
    assert {c["timing_checks"][0]["status"] for c in d["candidates"]} == {"AGE_ORIGIN_NOT_COMPARABLE"}
    assert not d["age_window_alternatives"]


def test_source_upper_bound_does_not_invent_zero_lower_bound():
    ref = record(); ref["fact_payload"]["normalized_observation"].update(age_min_days=None, age_max_days=10)
    d = run(refs=[ref])
    assert d["references"][0]["age_min_days"] is None
    assert d["candidates"][0]["timing_checks"][0]["status"] == "AFTER_SOURCE_WINDOW"


def test_missing_age_does_not_hide_source_information():
    d = run(request(crop_age_days=None))
    assert len(d["references"]) == 1
    assert d["candidates"][0]["timing_checks"][0]["status"] == "AGE_UNKNOWN"


def test_midnight_crossing_is_not_treated_as_one_constant_age():
    ref = record(); ref["fact_payload"]["normalized_observation"].update(age_min_days=16, age_max_days=16)
    d = run(refs=[ref], candidate_windows=[(START, START + timedelta(days=2))])
    assert d["candidates"][0]["timing_checks"][0]["status"] == "CROSSES_SOURCE_WINDOW"


@pytest.mark.parametrize("bad", ["REJECTED", "SUPERSEDED"])
def test_rejected_sources_are_not_reintroduced(bad):
    ref = record(); ref["review_status"] = bad
    assert not run(refs=[ref])["references"]


def test_wrong_crop_system_and_seed_goal_do_not_supply_leaf_work_windows():
    ref = record(); ref["crop_id"] = "xa_lach"
    assert not run(refs=[ref])["references"]
    ref = record(); ref["production_system"] = "hydroponic"
    assert run(refs=[ref])["excluded_references"][0]["reason"] == "SOURCE_SCOPE_MISMATCH"
    assert not run(request(production_goal="seed"))["references"]


def test_unconfirmed_method_stays_conditional_and_future_morphology_is_not_confirmed():
    ref = record(); ref["fact_payload"]["normalized_observation"]["planting_method"] = "direct_sowing"
    d = run(request(observed_true_leaves=4), refs=[ref])
    assert "planting_method" in d["references"][0]["pending_scope"]
    assert all(c["stage"]["resolution_status"] != "STAGE_CONFIRMED" for c in d["candidates"])


def test_missing_forecast_stays_missing_and_inputs_are_immutable():
    refs = [record()]; before = deepcopy(refs)
    d = run(refs=refs)
    assert refs == before
    assert all(c["weather"]["rain"]["total"] is None for c in d["candidates"])
    assert all(c["weather"]["temperature"]["sample_count"] == 0 for c in d["candidates"])
    assert d["capabilities"]["best_window_selection"] is False


def test_incompatible_source_windows_are_preserved_separately():
    a, b = record(), record()
    b["fact_id"] = "other"; b["fact_payload"]["normalized_observation"].update(age_min_days=5, age_max_days=10)
    d = run(refs=[a, b])
    assert len(d["references"]) == 2
    assert {c["status"] for c in d["candidates"][0]["timing_checks"]} == {"BEFORE_SOURCE_WINDOW", "AFTER_SOURCE_WINDOW"}


@pytest.mark.parametrize("budget", [-1, 15, True, 2.5])
def test_exploration_is_bounded(budget):
    with pytest.raises(ValueError, match="Following-days budget"): run(following_days=budget)


def test_naive_and_reversed_windows_fail_explicitly():
    with pytest.raises(ValueError): run(candidate_windows=[(START.replace(tzinfo=None), START)])
    with pytest.raises(ValueError): run(candidate_windows=[(START + timedelta(hours=1), START)])


def test_missing_provenance_is_not_accepted():
    ref = record(); ref["locator"] = None
    d = run(refs=[ref])
    assert not d["references"] and d["excluded_references"][0]["reason"] == "MISSING_PROVENANCE"


def forecast():
    points = []
    for i in range(2):
        left, right = START + timedelta(hours=i), START + timedelta(hours=i+1)
        points.append(HourlyWeatherPoint(valid_time=right,
            precipitation_interval_start=left, precipitation_interval_end=right,
            radiation_interval_start=left, radiation_interval_end=right,
            et0_interval_start=left, et0_interval_end=right,
            precipitation_mm=0, temperature_c=30+i, relative_humidity_percent=70,
            wind_speed_m_s=3, wind_gust_m_s=5, shortwave_radiation_w_m2=100, et0_mm=0.1))
    return HourlyWeatherContextResponse(status="available", hours_requested=2,
        requested_latitude=14, requested_longitude=109, cache_status="fresh",
        fetched_at=CLOCK-timedelta(seconds=1), expires_at=CLOCK+timedelta(hours=1), points=points)


def weather_dossier(hourly):
    return build_work_dossier(request(latitude=14,longitude=109),
        WeatherContextResponse(status="missing",limitations=[]),hourly,
        reference_time=CLOCK,records=[record()],topics=["FERTILIZATION"],
        candidate_windows=[(START,START+timedelta(hours=2))])


def test_weather_variables_and_interval_energy_are_preserved_without_decision_thresholds():
    d=weather_dossier(forecast()); w=d["candidates"][0]["weather"]
    assert w["rain"]["total"]==0
    assert w["temperature"]["max"]==30  # Instantaneous samples in [start,end).
    assert w["relative_humidity"]["mean"]==70
    assert w["wind"]["max"]==3 and w["gust"]["max"]==5
    assert w["radiation"]["energy_j_m2"]==720000
    assert w["radiation"]["total"] is None
    assert w["et0"]["total"]==0.2
    assert d["capabilities"]["agronomic_weather_threshold_comparison"] is False


@pytest.mark.parametrize("change,reason",[
    ({"status":"stale"},"HOURLY_NOT_USABLE"),
    ({"requested_longitude":108},"HOURLY_LOCATION_MISMATCH"),
    ({"expires_at":CLOCK},"HOURLY_EXPIRED_AT_REFERENCE_CLOCK"),
    ({"fetched_at":CLOCK+timedelta(seconds=1)},"HOURLY_FETCHED_AFTER_REFERENCE_CLOCK"),
])
def test_stale_future_and_wrong_location_weather_cannot_supply_candidate_facts(change,reason):
    h=forecast().model_copy(update=change)
    w=weather_dossier(h)["candidates"][0]["weather"]
    assert reason in w["provenance"]["source_errors"]
    assert w["rain"]["total"] is None and w["temperature"]["sample_count"]==0


def test_partial_and_duplicate_intervals_do_not_create_complete_rain_totals():
    h=forecast(); h.points=h.points[:1]
    assert weather_dossier(h)["candidates"][0]["weather"]["rain"]["total"] is None
    h=forecast(); h.points.append(deepcopy(h.points[0]))
    assert weather_dossier(h)["candidates"][0]["weather"]["rain"]["total"] is None


def test_inconsistent_structured_age_fields_are_reported_not_silently_selected():
    ref=record();ref["fact_payload"]["structured_practice"]["trigger_conditions"]["age_basis"]="DAT"
    d=run(refs=[ref])
    assert not d["references"]
    assert d["excluded_references"][0]["reason"]=="CONFLICTING_SOURCE_AGE_METADATA"


def test_days_before_crop_start_are_not_an_open_source_window_match():
    ref=record();ref["fact_payload"]["normalized_observation"].update(age_min_days=None,age_max_days=20)
    d=run(request(crop_age_days=0),refs=[ref],candidate_windows=[(CLOCK-timedelta(days=2),CLOCK-timedelta(days=1))])
    assert d["candidates"][0]["timing_checks"][0]["status"]=="BEFORE_CROP_START"


def test_declared_missing_variable_cannot_be_resurrected_from_leftover_values():
    h=forecast(); h.missing_variables=["precipitation"]
    before=deepcopy(h)
    w=weather_dossier(h)["candidates"][0]["weather"]
    assert w["rain"]["total"] is None
    assert w["temperature"]["sample_count"]==1
    assert h==before


def test_guidance_without_age_window_keeps_instruction_conditions_and_no_permission():
    ref = record(); ref['fact_payload'].pop('normalized_observation')
    practice = ref['fact_payload']['structured_practice']
    practice.update(recommended_action='TEST: inspect the recorded application history',
        contraindications=['TEST: not a universal dose'], aftercare=['TEST: recorded follow-up'])
    before = deepcopy(ref)
    d = run(refs=[ref])
    r = d['references'][0]
    assert r['source_instruction'] == practice['recommended_action']
    assert r['source_conditions'] == practice['preconditions']
    assert r['contraindications'] == practice['contraindications']
    assert r['aftercare'] == practice['aftercare']
    assert d['candidates'][0]['condition_checks'][0]['status'] == 'REFERENCE_INFORMATION_NOT_ACTION_APPROVAL'
    assert not d['runtime_eligible'] and ref == before


def test_age_match_does_not_validate_field_history_or_invent_aftercare():
    d = run(request(crop_age_days=17))
    check = d['candidates'][0]['condition_checks'][0]
    assert check['timing_status'] == 'WITHIN_SOURCE_WINDOW'
    assert check['checks'][0]['status'] == 'NOT_VERIFIED'
    assert d['references'][0]['aftercare'] == []
    assert check['aftercare_status'] == 'NOT_STRUCTURED_IN_SOURCE_RECORD'


def test_context_already_supplied_is_not_asked_again_and_false_obligation_is_not_required():
    ref = record()
    ref['fact_payload']['structured_practice']['trigger_conditions'].update(
        production_goal='leaf', previous_fertilization_required=False)
    checks = run(refs=[ref])['candidates'][0]['condition_checks'][0]['checks']
    statuses = {r.get('field'): r['status'] for r in checks}
    assert statuses['production_goal'] == 'MATCHES_REQUEST'
    assert statuses['previous_fertilization_required'] == 'NOT_REQUIRED_BY_SOURCE'


def test_relative_event_links_aftercare_only_to_its_actual_parent_task():
    ref = record(); ref['fact_payload'].pop('normalized_observation')
    ref['fact_payload']['structured_practice'].update(practice_type='WATERING_CHECK',
        recommended_action='TEST: care after sowing', trigger_conditions={'event': 'after_sowing'})
    d = build_work_dossier(request(), WeatherContextResponse(status='missing', limitations=[]), None,
        reference_time=CLOCK, records=[ref], topics=['CARE'])
    assert d['references'][0]['kind'] == 'AFTERCARE_REFERENCE'
    assert d['references'][0]['source_event'] == 'after_sowing'
    assert not run(refs=[ref])['references']  # Not after-fertilization guidance.
    assert d['candidates'] == []  # No invented date from a source relative event.


def test_free_prose_does_not_create_an_aftercare_link():
    ref = record(); ref['fact_payload']['structured_practice'].update(practice_type='WATERING_CHECK',
        recommended_action='TEST: after fertilization do something')
    assert not run(refs=[ref])['references']


def test_source_purpose_guard_keeps_lab_instructions_out_of_field_guidance():
    ref = record()
    ref['care_views'] = [dict(crop_id='ngo', source_statement='oven dry weights', variable='lab', action='')]
    d = run(refs=[ref])
    assert not d['references']
    assert d['excluded_references'][0]['fields'] == ['METHOD_OR_STORAGE']


def test_numeric_environment_range_is_not_promoted_without_measurement_contract_or_review():
    requirement = dict(record(), requirement_id='r', review_status_projection='REVIEW_REQUIRED',
        definition=dict(metric='AIR_TEMPERATURE', value_min=18, value_max=22, unit='degC',
            statistic='UNSPECIFIED', temporal_basis='UNSPECIFIED',
            applicability_conditions={'forecast_comparison_eligible': False}))
    before = deepcopy(requirement)
    audit = run(requirements=[requirement])['environment_references'][0]
    assert set(audit['blockers']) == {'SOURCE_NOT_ELIGIBLE_FOR_FORECAST_COMPARISON',
        'SOURCE_REVIEW_PENDING', 'INCOMPLETE_MEASUREMENT_CONTRACT'}
    assert not audit['numeric_comparison_performed']
    assert requirement == before


def test_other_crop_environment_is_not_used_for_this_crop():
    requirement = dict(crop_id='xa_lach')
    assert not run(requirements=[requirement])['environment_references']


def test_full_inventory_retains_original_stage_records_and_source_bindings():
    from pathlib import Path
    from app.services.agronomy.canonical_reference import _load_stage_records, _fingerprint
    from app.services.agronomy.work_dossier import load_work_inventory
    corpus = Path('data/agri_rag/canonical')
    views = Path('reports/agricultural_canonical/crop_knowledge')
    records, requirements = load_work_inventory(corpus, views)
    stages = _load_stage_records(str(corpus), _fingerprint(corpus, views))
    by_id = {r['fact_id']: r for r in records}
    assert stages
    for original in stages:
        loaded = by_id[original['fact_id']]
        assert {k:loaded[k] for k in original} == original
    assert any(r['fact_payload'].get('structured_practice') and r['fact_id'] not in {s['fact_id'] for s in stages}
               for r in records)
    assert requirements and all(r['source_excerpt'] and r['locator'] and r['content_hash'] for r in requirements)


def draft_fixture(*, applicable=False, **options):
    from app.services.agronomy.farmer_answer import draft_work_answer
    ref=record();ref['fact_payload']['structured_practice'].update(
        recommended_action='TEST: inspect field history.',contraindications=['TEST: no dose inferred.'])
    if applicable:ref['fact_payload']['normalized_observation']['age_min_days']=12
    dossier=run(refs=[ref]); dossier.update(options)
    return draft_work_answer(request(),dossier,{'claims':[{'fact_ids':['f']}]},'BASELINE'),dossier


def test_draft_states_before_source_age_and_does_not_choose_missing_weather_day():
    result,dossier=draft_fixture()
    assert 'chưa tới mốc 17–20 ngày sau gieo' in result['answer']
    assert 'chưa đủ tổng mưa' in result['answer']
    assert 'chưa phải đề nghị dời lịch' in result['answer']
    assert not result['trace']['best_window_selected']
    assert not result['trace']['final_action_authorized']


def test_draft_keeps_instruction_conditions_and_citation_without_mutation():
    from app.services.agronomy.farmer_answer import draft_work_answer
    result,dossier=draft_fixture(applicable=True); before=deepcopy(dossier)
    assert 'TEST: inspect field history.' in result['answer']
    assert 'TEST: verify field history' in result['answer']
    assert 'TEST: no dose inferred.' in result['answer']
    assert '[1]' in result['answer'] and 'https://example.test/fixture' in result['answer']
    draft_work_answer(request(),dossier,{'claims':[]},'BASELINE')
    assert dossier==before


def test_scope_clarification_is_not_overwritten_by_a_work_draft():
    result,_=draft_fixture(scope_gate={'reason':'wrong species'})
    assert result['answer']=='BASELINE'
    assert not result['trace']['changed']


def test_non_work_factual_answer_is_preserved():
    from app.services.agronomy.farmer_answer import draft_work_answer
    dossier=run();dossier['tasks']=['WATER']
    result=draft_work_answer(request(question='Thông số thủy sinh có áp dụng cho cây trồng cạn không?'),
        dossier,{},'KEEP FACTUAL ANSWER')
    assert result['answer']=='KEEP FACTUAL ANSWER'


def test_no_instruction_does_not_erase_available_baseline_information():
    from app.services.agronomy.farmer_answer import draft_work_answer
    result=draft_work_answer(request(),run(),{},'AVAILABLE BASELINE')
    assert result['answer']=='AVAILABLE BASELINE'


def test_draft_weather_uses_checked_native_intervals_and_keeps_humidity_separate():
    from app.services.agronomy.farmer_answer import draft_work_answer
    dossier=weather_dossier(forecast());dossier['references'][0]['source_instruction']='TEST: check before work'
    result=draft_work_answer(request(),dossier,{},'BASELINE')
    assert 'Tổng mưa dự báo 0 mm' in result['answer']
    assert 'Độ ẩm không khí' in result['answer']
    assert 'độ ẩm đất' in result['answer']
    assert not result['trace']['final_action_authorized']


def test_draft_keeps_harvest_baseline_until_its_coverage_can_be_preserved():
    from app.services.agronomy.farmer_answer import draft_work_answer
    dossier=run();dossier['tasks']=['HARVEST']
    assert draft_work_answer(request(),dossier,{},'HARVEST WINDOWS')['answer']=='HARVEST WINDOWS'


def test_draft_preserves_primary_retrieval_order_instead_of_sorting_fact_ids():
    from app.services.agronomy.farmer_answer import draft_work_answer
    dossier=run(request(crop_age_days=18)); a=dossier['references'][0]
    a['source_instruction']='TEST: original second'
    b=deepcopy(a);b.update(fact_id='z',source_instruction='TEST: primary first')
    dossier['references'].append(b)
    answer=draft_work_answer(request(),dossier,{'claims':[{'fact_ids':['z']},{'fact_ids':['f']}]},'BASELINE')['answer']
    assert answer.index('TEST: primary first')<answer.index('TEST: original second')


def test_draft_answers_quantity_gap_and_does_not_invent_six_hour_wait():
    from app.services.agronomy.farmer_answer import draft_work_answer
    _,dossier=draft_fixture();dossier['tasks']=['WATER']
    dossier['references'][0]['practice_type']='WATERING_CHECK'
    answer=draft_work_answer(request(question='Ngày mai tưới bao nhiêu lít?'),dossier,{},'BASELINE')['answer']
    assert 'cần diện tích, cách tưới và tình trạng ẩm đất' in answer
    dossier['tasks']=['FERTILIZATION'];dossier['references'][0]['practice_type']='FERTILIZATION'
    answer=draft_work_answer(request(question='Ngày mai bón phải chờ 6 giờ không?'),dossier,{},'BASELINE')['answer']
    assert 'chưa xác lập thời gian hoãn chung 6 giờ' in answer


def test_display_translates_known_conditions_but_keeps_original_in_trace():
    from app.services.agronomy.farmer_answer import draft_work_answer
    _,dossier=draft_fixture(applicable=True)
    source='Do not infer field condition, disease or fertilizer/water amount from forecast.'
    dossier['references'][0]['contraindications']=[source]
    result=draft_work_answer(request(),dossier,{},'BASELINE')
    assert source not in result['answer']
    assert result['trace']['selected_references'][0]['contraindications']==[source]
    assert 'Không suy tình trạng ruộng' in result['answer']


def test_draft_preserves_branch_specific_leaf_and_age_clocks():
    from app.services.agronomy.farmer_answer import draft_work_answer
    _,dossier=draft_fixture()
    dossier['references'][0]['triggers']={'source_alternatives':[
        {'planting_method':'direct_sowing','true_leaf_count':[4,5]},
        {'planting_method':'transplant','age_basis':'DAT','age_min':10,'age_max':15}]}
    # No numeric DAS window should mask the two source branches.
    for c in dossier['candidates']: c['timing_checks'][0]['status']='NO_NUMERIC_AGE_WINDOW'
    answer=draft_work_answer(request(),dossier,{},'BASELINE')['answer']
    assert '4–5 lá thật' in answer and '10–15 ngày sau cấy' in answer


def test_current_age_question_does_not_move_to_future_dashboard_age():
    from app.services.agronomy.farmer_answer import draft_work_answer
    _,dossier=draft_fixture()
    result=draft_work_answer(request(question='Cây 15 ngày tuổi có bón phân được không?'),dossier,{},'BASELINE')
    assert 'Tuổi cây đang nhập: 15 ngày sau gieo' in result['answer']
    assert 'cây 16 ngày' not in result['answer']
    assert not result['trace']['weather_facts']


def test_disease_probability_question_does_not_get_unrequested_empty_weather_table():
    from app.services.agronomy.farmer_answer import draft_work_answer
    _,dossier=draft_fixture();dossier['tasks']=['PEST']
    dossier['references'][0]['practice_type']='PEST_DISEASE_MONITORING'
    result=draft_work_answer(request(question='Cây vàng lá, có dự báo xác suất bệnh được không?'),
        dossier,{'claims':[{'fact_ids':['f']}]},'BASELINE')
    assert 'Thời tiết trong khoảng hỏi' not in result['answer']
    assert 'chưa xác định thuốc, liều hoặc xác suất bệnh' in result['answer']
    assert not result['trace']['weather_requested_for_scheduling']


def test_explicit_tomorrow_in_symptom_question_keeps_requested_weather_context():
    from app.services.agronomy.farmer_answer import draft_work_answer
    _,dossier=draft_fixture();dossier['tasks']=['PEST']
    dossier['references'][0]['practice_type']='PEST_DISEASE_MONITORING'
    result=draft_work_answer(request(question='Ngày mai thời tiết ra sao khi cây bị vàng lá?'),dossier,{},'BASELINE')
    assert 'Thời tiết trong khoảng hỏi' in result['answer']


def test_unobserved_flood_or_establishment_is_not_inserted_as_main_plan():
    from app.services.agronomy.farmer_answer import draft_work_answer
    _,dossier=draft_fixture();base=dossier['references'][0]
    base.update(practice_type='DRAINAGE')
    flood=deepcopy(base);flood.update(fact_id='flood',source_instruction='TEST: recover after flood',triggers={'flood_observed':True})
    dossier['references'].append(flood);dossier['tasks']=['RAIN']
    result=draft_work_answer(request(question='Ngày mai mưa, chuẩn bị thế nào?'),dossier,{},'BASELINE')
    assert 'TEST: recover after flood' not in result['answer']
    assert any(r['reason']=='OBSERVED_FLOOD_NOT_ESTABLISHED' for r in result['trace']['omitted_references'])


def test_display_budget_preserves_distinct_phase_and_true_leaf_prerequisite():
    from app.services.agronomy.farmer_answer import draft_work_answer
    _,dossier=draft_fixture(applicable=True);base=dossier['references'][0]
    base['triggers']={'fertilizer_phase':'topdress_2'}
    for fid,phase in [('second','topdress_2'),('first','topdress_1')]:
        other=deepcopy(base);other.update(fact_id=fid,source_instruction='TEST: '+fid,
            triggers={'fertilizer_phase':phase,'true_leaf_count':[2,3]})
        dossier['references'].append(other)
    result=draft_work_answer(request(),dossier,{'claims':[{'fact_ids':['f','second','first']}]},'BASELINE')
    assert 'TEST: first' in result['answer']
    assert '2–3 lá thật' in result['answer']


def test_secondary_symptom_branch_does_not_displace_query_relevant_observation():
    from app.services.agronomy.farmer_answer import draft_work_answer
    _,dossier=draft_fixture();dossier['tasks']=['PEST']
    base=dossier['references'][0];base['practice_type']='IPM'
    secondary=deepcopy(base);secondary.update(fact_id='other',source_instruction='TEST: different symptom')
    dossier['references'].append(secondary)
    result=draft_work_answer(request(question='Cây vàng lá, cần kiểm tra gì?'),dossier,
        {'claims':[{'fact_ids':['f']}]},'BASELINE')
    assert 'TEST: different symptom' not in result['answer']


def test_repeated_conditions_are_grouped_once_with_all_source_memberships():
    from app.services.agronomy.farmer_answer import draft_work_answer
    _,dossier=draft_fixture(applicable=True);a=dossier['references'][0]
    b=deepcopy(a);b.update(fact_id='other',source_instruction='TEST: second instruction')
    dossier['references'].append(b)
    result=draft_work_answer(request(),dossier,{},'BASELINE')
    assert result['answer'].count('TEST: verify field history')==1
    assert '[1] [2]: TEST: verify field history' in result['answer']
    assert len(result['trace']['selected_references'])==2


def test_checked_rain_timing_and_source_age_conclusion_precede_reference_details():
    from app.services.agronomy.farmer_answer import draft_work_answer
    dossier=weather_dossier(forecast());dossier['references'][0]['source_instruction']='TEST: detail'
    answer=draft_work_answer(request(),dossier,{},'BASELINE')['answer']
    assert answer.index('Riêng hướng dẫn')<answer.index('Tổng mưa dự báo')
    assert 'TEST: detail' not in answer
    assert 'nếu đang theo đúng lịch này' in answer


@pytest.mark.parametrize('age,expected',[(10,'BEFORE_SOURCE_WINDOW'),(25,'AFTER_SOURCE_WINDOW')])
@pytest.mark.parametrize('task,practice',[
    ('FERTILIZATION','FERTILIZATION'),('WATER','WATERING'),('RAIN','DRAINAGE'),
    ('SPRAY','IPM'),('PLANTING','PLANTING'),('HEAT','SHADING')])
def test_explicit_age_mismatch_routes_instruction_to_cited_comparison(task,practice,age,expected):
    from app.services.agronomy.farmer_answer import draft_work_answer
    req=request(crop_age_days=age,**({'question':'Ngày mai phun thuốc sâu được không?'} if task=='SPRAY' else {}))
    dossier=run(req);dossier['tasks']=[task]
    dossier['references'][0].update(practice_type=practice,source_instruction='TEST: perform this work')
    before=deepcopy(dossier)
    result=draft_work_answer(req,dossier,{'claims':[{'fact_ids':['f']}]},'BASELINE')
    route=result['trace']['evidence_selection'][0]
    assert route['rendering']=='COMPARISON_ONLY' and route['reasons']==[expected]
    assert 'TEST: perform this work' not in result['answer']
    assert '17–20 ngày sau gieo' in result['answer'] and '[1]' in result['answer']
    assert result['trace']['selected_references']==before['references']
    assert dossier==before and not result['trace']['final_action_authorized']


@pytest.mark.parametrize('age,basis,status',[(None,'DAS','AGE_UNKNOWN'),(15,'DAT','AGE_ORIGIN_NOT_COMPARABLE'),
    (18,'DAS','WITHIN_SOURCE_WINDOW'),(16,'DAS','CROSSES_SOURCE_WINDOW')])
def test_unknown_crossing_or_matching_age_retains_information_and_conditions(age,basis,status):
    from app.services.agronomy.farmer_answer import draft_work_answer
    req=request(crop_age_days=age,age_basis=basis)
    dossier=run(req);dossier['references'][0]['source_instruction']='TEST: useful source information'
    # Crossing is a contract probe; ordinary day-long candidates do not cross.
    if status=='CROSSES_SOURCE_WINDOW':dossier['candidates'][0]['timing_checks'][0]['status']=status
    result=draft_work_answer(req,dossier,{},'BASELINE')
    assert result['trace']['evidence_selection'][0]['rendering']=='INSTRUCTION_WITH_CONDITIONS'
    assert 'TEST: useful source information' in result['answer']
    assert 'TEST: verify field history' in result['answer']
    assert not result['trace']['final_action_authorized']


def test_mismatched_fertilizer_does_not_suppress_parallel_water_or_cutoff():
    from app.services.agronomy.farmer_answer import draft_work_answer
    _,dossier=draft_fixture();base=dossier['references'][0]
    water=deepcopy(base);water.update(fact_id='water',practice_type='WATERING',
        age_basis=None,age_min_days=None,age_max_days=None,source_instruction='TEST: water advice',triggers={})
    cutoff=deepcopy(base);cutoff.update(fact_id='cutoff',source_instruction='TEST: keep preharvest restriction',
        triggers={'event':'pre_harvest','days_to_harvest':7})
    dossier['references'] += [water,cutoff];dossier['tasks']=['WATER','FERTILIZATION']
    # A restriction is not discarded by a conflicting work-age check.
    dossier['candidates'][0]['timing_checks'].append(dict(fact_id='cutoff',status='BEFORE_SOURCE_WINDOW'))
    result=draft_work_answer(request(),dossier,{},'BASELINE')
    routes={r['fact_id']:r for r in result['trace']['evidence_selection']}
    assert routes['f']['rendering']=='COMPARISON_ONLY'
    assert routes['water']['rendering']==routes['cutoff']['rendering']=='INSTRUCTION_WITH_CONDITIONS'
    assert 'TEST: water advice' in result['answer'] and 'TEST: keep preharvest restriction' in result['answer']
    assert 'Giới hạn trước thu hoạch' in result['answer']
    assert not result['trace']['separate_fertilizer_schedules']  # A cutoff is not another application.


def test_one_work_schedule_and_cutoff_are_not_reported_as_multiple_schedules():
    from app.services.agronomy.farmer_answer import draft_work_answer
    _,dossier=draft_fixture(applicable=True);ref=dossier['references'][0]
    cutoff=deepcopy(ref);cutoff.update(fact_id='cutoff',source_instruction='TEST: cutoff',
        triggers={'event':'pre_harvest','days_to_harvest':7})
    dossier['references'].append(cutoff)
    result=draft_work_answer(request(),dossier,{},'BASELINE')
    assert not result['trace']['separate_fertilizer_schedules']
    assert 'TEST: inspect field history.' in result['answer'] and 'TEST: cutoff' in result['answer']


def test_material_check_is_not_lost_to_schedule_budget_or_counted_as_an_application():
    from app.services.agronomy.farmer_answer import draft_work_answer
    _,dossier=draft_fixture(applicable=True);base=dossier['references'][0]
    for fid in ['schedule2','material']:
        other=deepcopy(base);other.update(fact_id=fid,source_instruction='TEST: '+fid,
            triggers={'safety_check':'processed_organic_and_records'} if fid=='material' else {})
        dossier['references'].append(other)
    result=draft_work_answer(request(),dossier,{'claims':[{'fact_ids':['f','schedule2']}]},'BASELINE')
    assert 'TEST: material' in result['answer']
    assert 'TEST: verify field history' in result['answer']
    assert next(c for c in result['trace']['schedule_choices'] if c['fact_id']=='material')['role']=='MATERIAL_PREREQUISITE'


def test_generic_training_check_retains_unresolved_scope_without_bypassing_typed_mismatch():
    from app.services.agronomy.work_dossier import _reference
    ref=record();payload=ref['fact_payload'];practice=payload['structured_practice']
    ref['production_system']='Generic vegetable training; crop system not established'
    payload.update(source_document_kind='TRAINING_REFERENCE_NOT_FIELD_EXPERIMENT',source_crop_scope='Generic vegetables')
    practice.update(cultivation_system=None,recommended_action='TEST: check material')
    practice['trigger_conditions']={'safety_check':'processed_organic_and_records'}
    result,error=_reference(ref,request(),{'FERTILIZATION'})
    assert error is None and result['pending_scope']==['generic_source_context']
    assert result['source_context']['production_system']==ref['production_system']
    assert not result['runtime_eligible']
    ref['production_system']='hydroponic'
    result,error=_reference(ref,request(),{'FERTILIZATION'})
    assert result is None and error['fields']==['production_system']
    ref['production_system']='Generic vegetable training; crop system not established'
    practice['trigger_conditions']['planting_method']='transplant'
    result,error=_reference(ref,request(planting_method='direct_sowing'),{'FERTILIZATION'})
    assert result is None and error['fields']==['planting_method']


def test_generic_training_scope_is_not_relaxed_without_material_check_role():
    from app.services.agronomy.work_dossier import _reference
    ref=record();ref['production_system']='Generic vegetable training'
    ref['fact_payload']['source_document_kind']='TRAINING_REFERENCE_NOT_FIELD_EXPERIMENT'
    result,error=_reference(ref,request(),{'FERTILIZATION'})
    assert result is None and error['reason']=='SOURCE_SCOPE_MISMATCH'


def test_typed_channel_prevention_answers_rain_question_without_literal_rain_keyword():
    from app.services.agronomy.canonical_reference import topic_rejection
    from app.services.agronomy.work_dossier import _reference
    import json
    row=dict(crop_id='ngo',growth_stage='GENERAL',production_system='upland',source_statement='TEST: keep channels clear',
        action='TEST: keep channels clear',practice_type='DRAINAGE',care_group='rain_wind_protection',
        canonical_fact_context_json=json.dumps(dict(structured_practice=dict(trigger_conditions=dict(field_check='drainage_channels')))))
    assert topic_rejection(row,request(),{'RAIN'})=='OTHER_WEATHER_HAZARD'  # Serving remains unchanged.
    ref=record();ref['care_views']=[row]
    ref['fact_payload']['structured_practice'].update(practice_type='DRAINAGE',trigger_conditions={'field_check':'drainage_channels'})
    accepted,error=_reference(ref,request(),{'RAIN'})
    assert accepted is not None and error is None
    row['practice_type']='IPM'
    accepted,error=_reference(ref,request(),{'RAIN'})
    assert accepted is None and error['reason']=='REFERENCE_SCOPE_REJECTED'


def test_reference_supplement_requires_retrieved_source_and_keeps_original_dossier():
    from app.services.agronomy.work_dossier import supplement_work_references
    _,dossier=draft_fixture();original=deepcopy(dossier)
    extra=record();extra['fact_id']='extra';practice=extra['fact_payload']['structured_practice']
    practice.update(recommended_action='TEST: material check',trigger_conditions={'safety_check':'processed_organic_and_records'})
    assert supplement_work_references(request(),dossier,{'claims':[]},[extra])==original
    result=supplement_work_references(request(),dossier,{'claims':[{'source_id':'s'}]},[extra])
    assert result['references'][-1]['fact_id']=='extra' and dossier==original
    extra['crop_id']='xa_lach'
    assert supplement_work_references(request(),dossier,{'claims':[{'source_id':'s'}]},[extra])==original


def test_supplement_does_not_add_redundant_history_reminder():
    from app.services.agronomy.work_dossier import supplement_work_references
    _,dossier=draft_fixture();extra=record();extra['fact_id']='history'
    extra['fact_payload']['structured_practice']['trigger_conditions']={'safety_check':'fertilizer_records'}
    result=supplement_work_references(request(),dossier,{'claims':[{'source_id':'s'}]},[extra])
    assert result['references']==dossier['references']
    assert result['supplement_selection_notes'][0]['reason']=='HISTORY_DEPENDENCY_ALREADY_PRESENT'


@pytest.mark.parametrize('question,kind',[
    ('Ngày mai phun thuốc sâu được không?','pesticide'),
    ('Ngày mai phun phân bón lá được không?','foliar_fertilizer'),
    ('Ngày mai phun nước lên lá được không?','water'),
    ('Ngày mai phun được không?','unspecified')])
def test_spray_material_does_not_silently_become_another_work_type(question,kind):
    from app.services.agronomy.farmer_answer import draft_work_answer
    _,dossier=draft_fixture(applicable=True);dossier['tasks']=['SPRAY']
    ref=dossier['references'][0];ref.update(practice_type='IPM',source_instruction='TEST: symptom branch',
        triggers={'suspected_disease':'rot','symptoms_required':True})
    result=draft_work_answer(request(question=question),dossier,{'claims':[{'fact_ids':['f']}]},'BASELINE')
    context=result['trace']['spray_evidence_context']
    assert context['spray_kind']==kind
    assert 'TEST: symptom branch' not in result['answer']
    assert context['required_information'] and not context['action_authorized']
    assert not result['trace']['final_action_authorized']
    if kind=='water':assert 'thời gian cách ly' not in result['answer']


def test_missing_spray_source_still_displays_actual_weather_without_empty_sources_heading():
    from app.services.agronomy.farmer_answer import draft_work_answer
    dossier=weather_dossier(forecast());dossier['tasks']=['SPRAY']
    result=draft_work_answer(request(question='Ngày mai phun được không?'),dossier,{},'BASELINE')
    assert 'Tổng mưa dự báo 0 mm' in result['answer']
    assert 'Bạn định phun thuốc' in result['answer']
    assert 'Nguồn tham khảo:' not in result['answer']
    assert 'ET0' not in result['answer']


def test_spray_plus_irrigation_preserves_independent_water_information():
    from app.services.agronomy.farmer_answer import draft_work_answer
    _,dossier=draft_fixture(applicable=True);dossier['tasks']=['SPRAY','WATER']
    ref=dossier['references'][0];ref.update(practice_type='WATERING_CHECK',source_instruction='TEST: useful irrigation')
    result=draft_work_answer(request(question='Ngày mai tưới nước và phun thuốc được không?'),dossier,{},'BASELINE')
    assert 'TEST: useful irrigation' in result['answer']
    assert 'nhãn của đúng sản phẩm' in result['answer']


def test_pesticide_near_reported_harvest_recomputes_days_not_fertilizer_cutoff():
    from app.services.agronomy.farmer_answer import draft_work_answer
    _,dossier=draft_fixture(applicable=True);dossier['tasks']=['SPRAY']
    req=context_request(days_to_harvest=2).model_copy(update={'question':'Ngày mai phun thuốc được không?'})
    result=draft_work_answer(req,dossier,{},'BASELINE')
    assert result['trace']['spray_evidence_context']['days_to_reported_harvest']==1
    assert 'còn 1 ngày tới thu' in result['answer']
    assert 'không lấy mốc ngừng bón phân làm thời gian cách ly thuốc' in result['answer']


def test_roles_unknown_spray_material_does_not_erase_confirmed_harvest_date():
    from app.services.agronomy.farmer_answer import draft_work_answer
    from app.services.agronomy.work_interpretation import validate_output
    from app.services.agronomy.work_dossier import build_work_evidence_map
    _,dossier=draft_fixture(applicable=True);dossier['tasks']=['SPRAY']
    req=context_request(days_to_harvest=2).model_copy(update={'question':'Ngày mai phun được không?'})
    value=dict(status='WORK_REQUEST',relation='SINGLE',dependencies=[],evidence_quotes=[req.question],
        works=[dict(work='SPRAY',quote='phun',hazards=[],needs=['FEASIBILITY'],material='unspecified',
            time=dict(target='TOMORROW',days=None,quote='Ngày mai'))])
    interpretation=validate_output(req.model_dump(mode='json'),value,'roles_v2')
    result=draft_work_answer(req,dossier,{},'BASELINE',work_interpretation=interpretation,
        evidence_map=build_work_evidence_map([]))
    assert 'còn 1 ngày tới thu' in result['answer']
    assert 'Nếu định phun thuốc bảo vệ thực vật' in result['answer']
    assert result['trace']['final_action_authorized'] is False
    req=req.model_copy(update={'field_observations':req.field_observations.model_copy(
        update={'observed_at':CLOCK+timedelta(days=1)})})
    interpretation=validate_output(req.model_dump(mode='json'),value,'roles_v2')
    result=draft_work_answer(req,dossier,{},'BASELINE',work_interpretation=interpretation,
        evidence_map=build_work_evidence_map([]))
    assert 'còn 1 ngày tới thu' not in result['answer']


def test_invalid_future_harvest_report_is_not_used_for_spray_planning():
    from app.services.agronomy.work_dossier import spray_evidence_context
    req=context_request(days_to_harvest=2)
    req=req.model_copy(update={'field_observations':req.field_observations.model_copy(update={'observed_at':CLOCK+timedelta(days=1)})})
    context=spray_evidence_context(req.model_copy(update={'question':'Ngày mai phun thuốc được không?'}),[],{},reference_time=CLOCK,start=START)
    assert context['reported_harvest_date'] is None and context['days_to_reported_harvest'] is None


def test_drainage_request_does_not_pick_irrigation_but_explicit_both_survives():
    from app.services.agronomy.work_dossier import work_focus_context
    _,dossier=draft_fixture();ref=dossier['references'][0];ref['practice_type']='WATERING_CHECK'
    focus=work_focus_context(request(question='Ngày mai chuẩn bị rãnh thoát nước thế nào?'),{'WATER','RAIN'},[ref])
    assert focus['selected_tasks']==['RAIN'] and 'f' in focus['excluded_references']
    focus=work_focus_context(request(question='Ngày mai tưới và thoát nước thế nào?'),{'WATER','RAIN'},[ref])
    assert 'WATER' in focus['selected_tasks'] and not focus['excluded_references']


def test_pre_sowing_request_does_not_insert_thinning():
    from app.services.agronomy.work_dossier import work_focus_context
    _,dossier=draft_fixture();ref=dossier['references'][0];ref['practice_type']='THINNING'
    focus=work_focus_context(request(question='Tôi định gieo, cần chuẩn bị gì?'),{'CARE'},[ref])
    assert focus['excluded_references']['f']=='THINNING_IS_NOT_PRE_SOWING_WORK'


def test_outlook_horizon_is_not_confused_with_crop_age_or_claimed_from_one_day():
    from app.services.agronomy.work_dossier import work_focus_context
    from app.services.agronomy.farmer_answer import draft_work_answer
    _,dossier=draft_fixture(applicable=True);dossier['tasks']=['CARE','RAIN']
    dossier['references'][0]['practice_type']='DRAINAGE'
    req=request(question='Tôi định gieo, 15 ngày tới có mưa không?')
    result=draft_work_answer(req,dossier,{},'BASELINE')
    assert 'Chưa bao quát đủ toàn bộ hạn hỏi' in result['answer']
    assert work_focus_context(request(question='Cây 15 ngày tuổi cần làm gì?'),{'CARE'},[])['requested_outlook_days'] is None


def test_foliar_question_is_not_root_fertilization_but_explicit_both_is_kept():
    from app.services.agronomy.work_dossier import spray_evidence_context
    _,dossier=draft_fixture();ref=dossier['references'][0]
    context=spray_evidence_context(request(question='Ngày mai phun phân bón lá được không?'),[ref],{},reference_time=CLOCK)
    assert not context['independent_root_fertilization']
    assert context['excluded_references']['f']=='SOIL_SCHEDULE_IS_NOT_FOLIAR_APPLICATION_EVIDENCE'
    context=spray_evidence_context(request(question='Ngày mai bón gốc và phun phân bón lá được không?'),[ref],{},reference_time=CLOCK)
    assert context['independent_root_fertilization'] and 'f' not in context['excluded_references']


@pytest.mark.parametrize('day,status',[('2026-12-03','BEFORE_SOURCE_EVENT_WINDOW'),('2026-11-01','AFTER_SOURCE_EVENT_WINDOW')])
def test_event_mismatch_retains_numeric_clock_without_instruction(day,status):
    from app.services.agronomy.farmer_answer import draft_work_answer
    dossier=relative_dossier();req=context_request(history=[work_event('first',day,phase='topdress_1')])
    result=draft_work_answer(req,dossier,{},'BASELINE')
    assert result['trace']['evidence_selection'][0]['reasons']==[status]
    assert 'TEST: inspect field history.' not in result['answer']
    assert '10–15 ngày của [1]' in result['answer'] and 'Không đưa lịch [1]' in result['answer']
    assert result['trace']['selected_references'][0]['source_conditions']==['TEST: verify field history']


def test_source_schedules_keep_different_clocks_and_first_phase_as_dependency():
    from app.services.agronomy.farmer_answer import draft_work_answer
    _,dossier=draft_fixture();age=dossier['references'][0]
    age['triggers']['fertilizer_phase']='topdress_2'
    relative=deepcopy(age);relative.update(fact_id='relative',source_version_id='other-version',
        age_basis=None,age_min_days=None,age_max_days=None,source_event='after_first_topdress',
        source_instruction='TEST: wait after first application',
        triggers={'event':'after_first_topdress','days_after_first_topdress_min':10,
            'days_after_first_topdress_max':15,'previous_fertilization_required':True})
    first=deepcopy(relative);first.update(fact_id='first',source_event=None,
        source_instruction='TEST: first phase',triggers={'fertilizer_phase':'topdress_1','true_leaf_count':[1,2]})
    dossier['references'] += [relative,first]
    result=draft_work_answer(request(),dossier,{'claims':[{'fact_ids':['f','relative']}]},'BASELINE')
    choices={c['fact_id']:c for c in result['trace']['schedule_choices']}
    assert choices['f']['role']=='AGE_SCHEDULE'
    assert choices['relative']['role']=='AFTER_EVENT_SCHEDULE'
    assert choices['relative']['missing_inputs']==['FIRST_TOPDRESS_DATE']
    assert choices['first']['role']=='FIRST_PHASE_REFERENCE'
    assert 'không ghép các mốc thành nhiều lần bón cùng lúc' in result['answer']
    assert 'không tự thêm một lần bón' in result['answer']
    assert all(not c['action_authorized'] for c in choices.values())


@pytest.mark.parametrize('leaves,status',[ (1,'INPUT_OBSERVATION_WITHIN_RANGE'), (4,'INPUT_OBSERVATION_OUTSIDE_RANGE')])
def test_current_leaf_observation_is_checked_without_confirming_other_conditions(leaves,status):
    from app.services.agronomy.farmer_answer import draft_work_answer
    _,dossier=draft_fixture();dossier['references'][0]['triggers']['true_leaf_count']=[1,2]
    result=draft_work_answer(request(question='Cây hiện có bón được không?',observed_true_leaves=leaves),dossier,{},'BASELINE')
    choice=result['trace']['schedule_choices'][0]
    assert choice['leaf_comparison']['status']==status
    assert not choice['conditions_verified'] and not choice['action_authorized']
    assert 'Quan sát đã nhập là '+str(leaves)+' lá thật' in result['answer']


def test_current_leaf_observation_is_not_carried_forward_to_tomorrow():
    from app.services.agronomy.farmer_answer import draft_work_answer
    _,dossier=draft_fixture();dossier['references'][0]['triggers']['true_leaf_count']=[1,2]
    result=draft_work_answer(request(observed_true_leaves=1),dossier,{},'BASELINE')
    choice=result['trace']['schedule_choices'][0]
    assert choice['leaf_comparison']['status']=='WORK_DATE_OBSERVATION_NOT_ESTABLISHED'
    assert 'TRUE_LEAF_OBSERVATION_AT_WORK_TIME' in choice['missing_inputs']
    assert 'cần kiểm lại ở ngày định làm' in result['answer']


def test_shared_pdf_is_not_treated_as_a_confirmed_protocol_join():
    from app.services.agronomy.farmer_answer import draft_work_answer
    _,dossier=draft_fixture();a=dossier['references'][0]
    b=deepcopy(a);b.update(fact_id='other-page',locator={'page_physical':999},
        source_instruction='TEST: another section',triggers={'event':'pre_harvest','days_to_harvest':7})
    dossier['references'].append(b)
    result=draft_work_answer(request(),dossier,{},'BASELINE')
    choices=result['trace']['schedule_choices']
    assert len(choices)==2
    assert choices[0]['source_version_id']==choices[1]['source_version_id']
    assert all(c['protocol_join']=='NOT_INFERRED_FROM_SHARED_DOCUMENT' for c in choices)
    assert choices[1]['role']=='PRE_HARVEST_RESTRICTION'
    assert choices[1]['missing_inputs']==['PLANNED_HARVEST_DATE']


def test_previous_application_date_is_not_relabelled_as_first_application_date():
    from app.services.agronomy.farmer_answer import draft_work_answer
    _,dossier=draft_fixture();ref=dossier['references'][0]
    ref.update(age_basis=None,age_min_days=None,age_max_days=None,
        triggers={'days_after_previous_fertilization':[10,15],'previous_fertilization_required':True})
    for candidate in dossier['candidates']:
        candidate['timing_checks'][0]['status']='NO_NUMERIC_AGE_WINDOW'
    result=draft_work_answer(request(),dossier,{},'BASELINE')
    choice=result['trace']['schedule_choices'][0]
    assert choice['role']=='AFTER_EVENT_SCHEDULE'
    assert choice['missing_inputs']==['PREVIOUS_FERTILIZATION_DATE']
    assert 'Bạn đã bón thúc lần đầu chưa' not in result['answer']


def context_request(*, history=(), **observations):
    from app.schemas.chat import FieldObservations
    return request(field_observations=FieldObservations(observed_at=CLOCK,
        work_history=list(history),**observations))


def work_event(eid, day, *, phase=None, kind='FERTILIZATION'):
    return dict(event_id=eid,work_type=kind,occurred_on=day,fertilizer_phase=phase)


def relative_dossier():
    _,dossier=draft_fixture();ref=dossier['references'][0]
    ref.update(age_basis=None,age_min_days=None,age_max_days=None,source_event='after_first_topdress',
        triggers={'event':'after_first_topdress','days_after_first_topdress_min':10,
                  'days_after_first_topdress_max':15,'previous_fertilization_required':True})
    for c in dossier['candidates']: c['timing_checks'][0]['status']='NO_NUMERIC_AGE_WINDOW'
    return dossier


def test_reported_first_topdress_resolves_elapsed_days_and_does_not_ask_again():
    from app.services.agronomy.farmer_answer import draft_work_answer
    dossier=relative_dossier()
    req=context_request(history=[work_event('first','2026-11-25',phase='topdress_1')])
    result=draft_work_answer(req,dossier,{},'BASELINE');choice=result['trace']['schedule_choices'][0]
    assert choice['event_comparison']['elapsed_days_start']==11
    assert choice['event_comparison']['status']=='WITHIN_SOURCE_EVENT_WINDOW'
    assert choice['event_comparison']['event_ids']==['first']
    assert not set(choice['missing_inputs']) & {'FIRST_TOPDRESS_DATE','FERTILIZATION_HISTORY'}
    assert 'đã 11 ngày sau lần bón đó' in result['answer']
    assert 'Bạn đã bón thúc lần đầu chưa' not in result['answer']
    assert 'Ngày bón gần nhất và loại phân' not in result['answer']
    assert not choice['conditions_verified'] and not choice['action_authorized']


def test_first_date_is_not_inferred_from_earliest_unlabelled_fertilization():
    from app.services.agronomy.farmer_answer import draft_work_answer
    result=draft_work_answer(context_request(history=[work_event('some','2026-11-25')]),relative_dossier(),{},'BASELINE')
    choice=result['trace']['schedule_choices'][0]
    assert choice['event_comparison']['status']=='MISSING_EVENT_DATE'
    assert 'FIRST_TOPDRESS_DATE' in choice['missing_inputs']


def test_second_phase_previous_clock_uses_first_topdress_like_canonical_source_timing():
    from app.services.agronomy.farmer_answer import draft_work_answer
    dossier=relative_dossier();ref=dossier['references'][0]
    ref.update(source_event=None,triggers={'fertilizer_phase':'topdress_2',
        'days_after_previous_fertilization':[10,15],'previous_fertilization_required':True})
    req=context_request(history=[work_event('first','2026-11-25',phase='topdress_1'),work_event('other','2026-12-02')])
    result=draft_work_answer(req,dossier,{},'BASELINE');choice=result['trace']['schedule_choices'][0]
    assert choice['event_comparison']['anchor']=='FIRST_TOPDRESS_DATE'
    assert choice['event_comparison']['elapsed_days_start']==11
    assert 'PREVIOUS_FERTILIZATION_DATE' not in choice['missing_inputs']


def test_generic_previous_clock_uses_latest_fertilization_and_ignores_other_work():
    from app.services.agronomy.farmer_answer import draft_work_answer
    dossier=relative_dossier();dossier['references'][0].update(source_event=None,
        triggers={'days_after_previous_fertilization':[10,15]})
    req=context_request(history=[work_event('old','2026-11-20'),work_event('latest','2026-11-26'),
                                 work_event('water','2026-12-05',kind='WATERING')])
    choice=draft_work_answer(req,dossier,{},'BASELINE')['trace']['schedule_choices'][0]
    assert choice['event_comparison']['anchor']=='PREVIOUS_FERTILIZATION_DATE'
    assert choice['event_comparison']['elapsed_days_start']==10
    assert choice['event_comparison']['event_ids']==['latest']


def test_conflicting_first_dates_are_kept_unknown_and_not_silently_ordered():
    from app.services.agronomy.farmer_answer import draft_work_answer
    req=context_request(history=[work_event('a','2026-11-25',phase='topdress_1'),
                                 work_event('b','2026-11-26',phase='topdress_1')])
    result=draft_work_answer(req,relative_dossier(),{},'BASELINE');choice=result['trace']['schedule_choices'][0]
    assert choice['event_comparison']['status']=='CONFLICTING_EVENT_DATES'
    assert choice['event_comparison']['reported_date'] is None
    assert 'FIRST_TOPDRESS_DATE' in choice['missing_inputs']
    assert 'Thông tin ngày công việc/thu hoạch đang mâu thuẫn' in result['answer']


def test_reported_harvest_days_are_anchored_to_observation_date_then_shifted():
    from app.services.agronomy.work_dossier import resolve_work_context
    dossier=relative_dossier();ref=dossier['references'][0]
    ref.update(source_event='pre_harvest',triggers={'event':'pre_harvest','days_to_harvest':7})
    req=context_request(days_to_harvest=3)
    rows=[resolve_work_context(req,[ref],reference_time=CLOCK,start=START+timedelta(days=i),
        end=START+timedelta(days=i+1))['comparisons'][0] for i in range(3)]
    assert [r['harvest_comparison']['days_remaining_start'] for r in rows]==[2,1,0]
    assert all('PLANNED_HARVEST_DATE' in r['known_inputs'] for r in rows)
    assert all(r['harvest_comparison']['origin']=='REPORTED_PLAN_NOT_OBSERVED_MATURITY' for r in rows)


def test_absolute_and_relative_harvest_dates_disagree_without_choosing_one():
    from app.services.agronomy.work_dossier import resolve_work_context
    ref=relative_dossier()['references'][0]
    ref.update(source_event='pre_harvest',triggers={'event':'pre_harvest','days_to_harvest':7})
    req=context_request(days_to_harvest=3,planned_harvest_date='2026-12-20')
    choice=resolve_work_context(req,[ref],reference_time=CLOCK,start=START,end=START+timedelta(days=1))['comparisons'][0]
    assert choice['harvest_comparison']['status']=='CONFLICTING_REPORTED_HARVEST_DATES'
    assert 'PLANNED_HARVEST_DATE' not in choice['known_inputs']


@pytest.mark.parametrize('day,offset,issue',[('2026-12-06',0,'EVENT_AFTER_REPORT:future'),
                                          ('2026-11-25',1,'OBSERVATION_REPORTED_AFTER_REFERENCE_CLOCK')])
def test_future_report_or_work_record_does_not_supply_a_date(day,offset,issue):
    from app.schemas.chat import FieldObservations
    from app.services.agronomy.farmer_answer import draft_work_answer
    field=FieldObservations(observed_at=CLOCK+timedelta(days=offset),work_history=[work_event('future',day,phase='topdress_1')])
    req=request(field_observations=field)
    choice=draft_work_answer(req,relative_dossier(),{},'BASELINE')['trace']['schedule_choices'][0]
    assert issue in choice['context_issues']
    assert choice['event_comparison']['reported_date'] is None


def test_candidate_context_recomputes_event_clock_without_reusing_observed_field_state():
    ref=record();ref['fact_payload']['structured_practice']['trigger_conditions']={
        'event':'after_first_topdress','days_after_first_topdress_min':10,'days_after_first_topdress_max':12}
    req=context_request(history=[work_event('first','2026-11-25',phase='topdress_1')])
    dossier=run(req,refs=[ref])
    comparisons=[c['reported_work_context']['comparisons'][0]['event_comparison'] for c in dossier['candidates']]
    assert [r['elapsed_days_start'] for r in comparisons]==[11,12,13]
    assert [r['status'] for r in comparisons]==['WITHIN_SOURCE_EVENT_WINDOW','WITHIN_SOURCE_EVENT_WINDOW','AFTER_SOURCE_EVENT_WINDOW']


def test_known_history_flag_does_not_invent_a_first_date():
    from app.services.agronomy.farmer_answer import draft_work_answer
    choice=draft_work_answer(context_request(fertilization_history_known=True),relative_dossier(),{},'BASELINE')['trace']['schedule_choices'][0]
    assert 'FERTILIZATION_HISTORY' in choice['known_inputs']
    assert 'FIRST_TOPDRESS_DATE' in choice['missing_inputs']
    assert choice['event_comparison']['reported_date'] is None


def test_work_event_schema_rejects_duplicate_identity_and_wrong_phase_kind():
    from app.schemas.chat import FieldObservations, FarmWorkEvent
    from pydantic import ValidationError
    event=work_event('duplicate','2026-11-25')
    with pytest.raises(ValidationError):FieldObservations(observed_at=CLOCK,work_history=[event,event])
    with pytest.raises(ValidationError):FarmWorkEvent(**work_event('wrong','2026-11-25',phase='topdress_1',kind='WATERING'))

def test_roles_protection_lookup_keeps_requested_rain_and_rejects_sun_shade():
    from app.services.agronomy.work_dossier import retrieve_work_needs,build_work_evidence_map
    from app.services.agronomy import work_interpretation as parser
    from copy import deepcopy
    req=request(question='Ngày mai mưa, cần che mưa ra sao?')
    rain=record();rain['fact_id']='rain';rain['fact_payload']['structured_practice']['practice_type']='RAIN_PROTECTION'
    shade=deepcopy(rain);shade['fact_id']='shade';shade['fact_payload']['structured_practice']['practice_type']='SHADING'
    d=run(req,refs=[rain,shade]);d['tasks']=['RAIN']
    value=dict(status='WORK_REQUEST',relation='SINGLE',dependencies=[],evidence_quotes=[req.question],
        works=[dict(work='WEATHER_PROTECTION',quote=req.question,hazards=['RAIN'],needs=['METHOD'],material=None,
            time=dict(target='TOMORROW',days=None,quote='Ngày mai'))])
    got=parser.validate_output(req.model_dump(mode='json'),value,'roles_v2')
    result=retrieve_work_needs(req,d,{'claims':[dict(source_id='s',source_version_id='v')]},
        build_work_evidence_map([]),got,source_records=[rain,shade])
    assert result['tasks']==['RAIN'] and [r['fact_id'] for r in result['references']]==['rain']
    altered=deepcopy(got);altered['intent']['time_target']='UNSPECIFIED'
    with pytest.raises(ValueError,match='projection differs'):retrieve_work_needs(req,d,{},None,altered)


def candidate_pair_fixture():
    hourly=forecast()
    for i in (2,3):
        hourly.points.append(hourly.points[-1].model_copy(update=dict(
            valid_time=START+timedelta(hours=i+1),precipitation_interval_start=START+timedelta(hours=i),
            precipitation_interval_end=START+timedelta(hours=i+1),precipitation_mm=1)))
    req=request(latitude=14,longitude=109)
    dossier=build_work_dossier(req,WeatherContextResponse(status='missing',limitations=[]),hourly,
        reference_time=CLOCK,records=[record()],topics=['FERTILIZATION'],
        candidate_windows=[(START,START+timedelta(hours=2)),(START+timedelta(hours=2),START+timedelta(hours=4))])
    return req,dossier


def test_candidate_plan_rechecks_every_age_window_without_losing_conditions():
    from app.services.agronomy.work_dossier import compare_work_candidates
    req=request();_,dossier=draft_fixture();before=deepcopy(dossier)
    result=compare_work_candidates(req,dossier,dossier['references'],work_interpretation(req,['FERTILIZATION']))
    assert [x['age_start_days'] for x in result['options']]==[16,17,18]
    assert result['options'][0]['source_mismatch_ids']==['f']
    assert result['options'][1]['source_mismatch_ids']==[]
    assert result['options'][0]['condition_checks'][0]['checks'][0]['condition']=='TEST: verify field history'
    assert all(not x['action_authorized'] for x in result['options'])
    assert result['chosen_candidate'] is None and not result['automatic_optimization'] and dossier==before


def test_candidate_plan_detects_stale_age_instead_of_reusing_first_day_age():
    from app.services.agronomy.work_dossier import compare_work_candidates
    req=request();dossier=run();dossier['candidates'][1]['age_start_days']=16
    with pytest.raises(ValueError,match='age differs'):
        compare_work_candidates(req,dossier,dossier['references'],work_interpretation(req,['FERTILIZATION']))


def test_candidate_rain_comparison_does_not_become_feasibility_or_erase_mismatch():
    from app.services.agronomy.work_dossier import compare_work_candidates
    req,dossier=candidate_pair_fixture()
    result=compare_work_candidates(req,dossier,dossier['references'],work_interpretation(req,['FERTILIZATION']))
    assert [x['rain_mm'] for x in result['options']]==[0,2]
    pair=result['rainfall_comparisons'][0]
    assert pair['lower_rain_candidate']=='window-1' and pair['source_timing_recheck_required']
    assert not pair['action_authorized'] and result['chosen_candidate'] is None
    assert result['options'][0]['weather_profile']['relative_humidity']['mean']==70


@pytest.mark.parametrize('fault',['unit','missing','gap','total','provenance'])
def test_candidate_rain_missing_units_gaps_or_source_errors_cannot_win_as_dry(fault):
    from app.services.agronomy.work_dossier import compare_work_candidates
    req,dossier=candidate_pair_fixture();weather=dossier['candidates'][0]['weather'];rain=weather['rain']
    if fault=='unit':rain['unit']='cm'
    elif fault=='missing':rain.update(coverage='partial',coverage_fraction=.5,total=None)
    elif fault=='gap':rain['intervals']=rain['intervals'][1:]
    elif fault=='total':rain['total']=99
    elif fault=='provenance':weather['provenance']['source_errors']=['HOURLY_LOCATION_MISMATCH']
    result=compare_work_candidates(req,dossier,dossier['references'],work_interpretation(req,['FERTILIZATION']))
    assert result['options'][0]['rain_mm'] is None
    assert not result['rainfall_comparisons']
    assert result['options'][0]['comparison_blockers']


def test_candidate_product_gap_and_harvest_plan_are_not_solved_by_low_rain():
    from app.services.agronomy.work_dossier import compare_work_candidates
    req=request(question='Ngày mai phun thuốc?',field_observations=dict(observed_at=CLOCK,days_to_harvest=2))
    dossier=run(req)
    result=compare_work_candidates(req,dossier,[],work_interpretation(req,['SPRAY'],material='pesticide'))
    assert result['options'][0]['context']['days_to_reported_harvest_start']==1
    assert result['options'][1]['context']['days_to_reported_harvest_start']==0
    assert 'ON_OR_AFTER_REPORTED_HARVEST_PLAN_RECHECK_PLAN' in result['options'][1]['comparison_blockers']
    assert 'PRODUCT_PREHARVEST_INTERVAL_REQUIRED' in result['options'][0]['unverified_application_conditions']
    assert all(not x['action_authorized'] for x in result['options'])


def test_native_dry_windows_merge_only_contiguous_zero_intervals_without_work_duration():
    from app.services.agronomy.work_dossier import compare_work_candidates
    req,dossier=candidate_pair_fixture()
    result=compare_work_candidates(req,dossier,dossier['references'],work_interpretation(req,['FERTILIZATION']))
    first,second=result['options']
    assert len(first['native_zero_rain_windows'])==1 and second['native_zero_rain_windows']==[]
    window=first['native_zero_rain_windows'][0]
    assert window['start']==START.isoformat() and window['end']==(START+timedelta(hours=2)).isoformat()
    assert window['age_start_days']==first['age_start_days']
    assert window['source_selection'][0]['rendering']=='COMPARISON_ONLY'
    assert window['work_duration_or_rainfast_interval']=='NOT_INFERRED' and not window['action_authorized']


def test_native_zero_intervals_never_fill_an_incomplete_day_or_merge_across_rain():
    from app.services.agronomy.work_dossier import compare_work_candidates
    req,dossier=candidate_pair_fixture();first=dossier['candidates'][0]['weather']['rain']
    first.update(coverage='partial',coverage_fraction=.5,total=None)
    result=compare_work_candidates(req,dossier,dossier['references'],work_interpretation(req,['FERTILIZATION']))
    assert not result['options'][0]['native_zero_rain_windows']
    # A wet native interval separates zero intervals; no uniform disaggregation.
    req,dossier=candidate_pair_fixture();dossier['candidates'][0]['weather']['rain']['intervals'][0]['value']=1
    dossier['candidates'][0]['weather']['rain']['total']=1
    result=compare_work_candidates(req,dossier,dossier['references'],work_interpretation(req,['FERTILIZATION']))
    windows=result['options'][0]['native_zero_rain_windows']
    assert len(windows)==1 and windows[0]['start']==(START+timedelta(hours=1)).isoformat()


def test_candidate_answer_exposes_forecast_windows_without_replacing_source_or_approving_work():
    from app.services.agronomy.work_dossier import compare_work_candidates
    from app.services.agronomy.farmer_answer import render_candidate_information
    req,dossier=candidate_pair_fixture()
    plan=compare_work_candidates(req,dossier,dossier['references'],work_interpretation(req,['FERTILIZATION']))
    original='Thông tin gốc.\nDự báo không thay thế quan sát ngoài ruộng.\nĐiều kiện nguồn [1].'
    result=render_candidate_information(original,plan)
    assert '00:00 06/12/2026 – 02:00 06/12/2026' in result['answer']
    assert 'Thông tin gốc.' in result['answer'] and 'Điều kiện nguồn [1].' in result['answer']
    assert not result['added_information']['action_authorized']
    assert result['added_information']['meaning']=='FORECAST_INFORMATION_NOT_WORK_APPROVAL'
    assert render_candidate_information(result['answer'],plan)['answer']==result['answer']


@pytest.mark.parametrize('block',['missing','outside_request','no_weather_section'])
def test_candidate_answer_does_not_promote_missing_or_alternative_time_windows(block):
    from app.services.agronomy.work_dossier import compare_work_candidates
    from app.services.agronomy.farmer_answer import render_candidate_information
    req,dossier=candidate_pair_fixture()
    plan=compare_work_candidates(req,dossier,dossier['references'],work_interpretation(req,['FERTILIZATION']))
    text='Dự báo không thay thế quan sát ngoài ruộng.'
    if block=='missing':plan['options'][0]['rain_status']='RAIN_COVERAGE_INCOMPLETE'
    elif block=='outside_request':plan['options'][0]['comparison_blockers'].append('FUTURE_OPTION_NOT_A_CURRENT_AGE_REQUEST')
    else:text='Câu hỏi thông tin cây không hỏi thời tiết.'
    result=render_candidate_information(text,plan)
    assert result['answer']==text and result['added_information'] is None


def test_planned_sowing_zero_age_does_not_become_an_already_growing_crop():
    from app.services.agronomy.work_dossier import compare_work_candidates
    from app.services.agronomy.farmer_answer import render_candidate_information
    base,dossier=candidate_pair_fixture()
    req=base.model_copy(update=dict(question='Tôi định gieo, ngày mai có mưa không?',crop_age_days=0))
    for c in dossier['candidates']:c.update(age_start_days=1,age_end_days=1)
    plan=compare_work_candidates(req,dossier,dossier['references'],work_interpretation(req,['SOWING']))
    assert plan['prospective_sowing_anchor']
    assert plan['options'][0]['age_start_days'] is None
    assert plan['options'][0]['stored_input_age_arithmetic']['start_days']==1
    assert plan['options'][0]['schedule_choices'][0]['age_comparison']=='AGE_UNKNOWN'
    text='Tuổi cây đang nhập: 0 ngày sau gieo.\n\nỞ đầu khoảng đã chọn (00:00 06/12/2026), cây 1 ngày sau gieo.\n\nDự báo không thay thế quan sát ngoài ruộng.'
    result=render_candidate_information(text,plan)
    assert 'chưa có ngày gieo đã xác nhận' in result['answer']
    assert 'cây 1 ngày sau gieo' not in result['answer']
    assert not result['added_information']['action_authorized']
    # Explicitly reported crop-start date remains a completed crop anchor.
    req=req.model_copy(update=dict(crop_start_date=CLOCK.date()))
    known=compare_work_candidates(req,dossier,dossier['references'],work_interpretation(req,['SOWING']))
    assert not known['prospective_sowing_anchor'] and known['options'][0]['age_start_days']==1

