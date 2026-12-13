"""Software regressions: synthetic source fixtures are not agronomic gold."""
from copy import deepcopy
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace

import pytest

from app.schemas.chat import ChatRequest
from app.services.agronomy.reference_rag import digest
from app.services.agronomy.work_answer import compile_work_answer,render_work_answer,requested_work


@pytest.mark.parametrize('question,works',[
 ('Cải xanh đang 15 ngày sau gieo, ngày mai tôi có cần tưới thêm nước không?',['IRRIGATION']),
 ('Xà lách 7 ngày sau cấy, mai có tưới nước không?',['IRRIGATION']),
 ('Ngò hôm nay 15 ngày sau gieo, mai có thể tưới phân chưa?',['FERTILIZATION']),
 ('Ngò 15 ngày sau gieo; ngày mai tôi định gieo thêm lứa mới được không?',['SOWING']),
 ('Xà lách 22 ngày sau gieo, mai có thể cấy ra ruộng không?',['TRANSPLANTING'])])
def test_reported_crop_age_does_not_add_a_requested_work(question,works):
    assert requested_work(ChatRequest(question=question,crop='ngo'))[0]==works


def test_bge_order_selects_work_source_after_compatibility_constraints(setup):
    response,catalog=setup
    first=source(catalog,'WATERING_CHECK',quote='First reviewed watering source')
    second=source(catalog,'WATERING_CHECK',quote='Second reviewed watering source')
    request=ChatRequest(question='Ngày mai tưới nước được không?',crop='ngo')
    def ranked(rows):
        response.agronomic_advisory={'canonical_retrieval':{'operational_work_retrieval':dict(status='OPERATIONAL_WORK_HYBRID',
            lanes=[dict(work='IRRIGATION',ranked_ids=[r['view_row_id'] for r in rows])],
            claims=[dict(work='IRRIGATION',rank=i,row=r) for i,r in enumerate(rows)])}}
        return compile_work_answer(request,response,catalog)
    a=ranked([second,first]);b=ranked([first,second])
    assert a['selections'][0]['selected_row_id']==second['view_row_id']
    assert b['selections'][0]['selected_row_id']==first['view_row_id']
    assert a['retrieved_work_use'][0]['bge_rank']==0 and a['retrieved_work_use'][0]['source_citations']
    assert a['sources'][0]['quote']=='Second reviewed watering source'


def test_work_generation_receives_the_exact_retrieved_source(setup,tmp_path):
    import asyncio,json
    from app.services.agronomy.work_answer import arrange_work_answer
    response,catalog=setup;row=source(catalog,'WATERING_CHECK',quote='Exact software source excerpt')
    response.agronomic_advisory={'canonical_retrieval':{'operational_work_retrieval':dict(status='OPERATIONAL_WORK_HYBRID',
        lanes=[dict(work='IRRIGATION',ranked_ids=[row['view_row_id']])],claims=[dict(work='IRRIGATION',rank=0,row=row)])}}
    packet=compile_work_answer(ChatRequest(question='Ngày mai tưới nước?',crop='ngo'),response,catalog)
    received=[]
    async def arrange(context):
        received.append(json.loads(context))
        return SimpleNamespace(reason_ids=[a['id'] for a in packet['atoms']])
    client=SimpleNamespace(arrange_advisory=arrange,model_used='SOFTWARE_FIXTURE',attempt_log=[])
    _,trace=asyncio.run(arrange_work_answer(packet,client=client,cache=tmp_path))
    assert trace['status']=='PROVIDER_ARRANGEMENT_VALIDATED'
    assert received[0]['retrieved_sources']==[dict(work='IRRIGATION',row_id=row['view_row_id'],
        source_excerpt=row['source_statement'],source_url=row['source_url'])]


def test_reviewed_work_action_translation_is_bound_to_quote_url_and_action(setup):
    from app.services.agronomy.work_answer import _reviewed_work_action,_source_reading_config
    import hashlib
    quote=('If leafy harvest is the goal, grow cilantro in a cool or semi-shaded location during the warm season. '
        'The herb grows best from direct seeding or from starts, though its long taproot makes transplanting difficult.')
    row=dict(source_statement=quote,source_url='https://extension.oregonstate.edu/news/how-grow-cilantro-leaves-or-coriander-seeds',
        action='cool or semi-shaded position when leafy harvest is the goal')
    original=deepcopy(row)
    translated=_reviewed_work_action(row)
    assert translated=='Nếu trồng ngò để lấy lá, nguồn gợi ý nơi mát hoặc có bóng râm một phần vào mùa nóng.'
    assert row==original
    for key in ('source_statement','source_url','action'):
        assert _reviewed_work_action(row|{key:row[key]+' changed'}) is None
    response,catalog=setup;source(catalog,'SHADING',quote=quote,source_url=row['source_url'],action=row['action'])
    packet=compile_work_answer(ChatRequest(question='Ngày mai có cần che nắng cho ngò lấy lá?',crop='ngo',production_goal='leaf'),response,catalog)
    assert row['action'] not in render_work_answer(packet)
    assert any(s['quote']==quote for s in packet['sources'])


@pytest.mark.parametrize('disabled',[
    'rag_v2_enabled','rag_canonical_reference_enabled','rag_reference_hourly_primary_enabled','hourly_weather_enabled'])
def test_work_rollout_rejects_disabled_dependencies_before_catalog_io(disabled,tmp_path):
    from app.services.agronomy.work_answer import validate_work_runtime
    flags=dict(rag_v2_enabled=True,rag_canonical_reference_enabled=True,rag_reference_hourly_primary_enabled=True,
               hourly_weather_enabled=True,rag_work_answer_catalog_path=tmp_path,
               rag_canonical_corpus_path=tmp_path)
    flags[disabled]=False
    with pytest.raises(ValueError,match='WORK_RUNTIME_DISABLED_DEPENDENCIES:'+disabled):
        validate_work_runtime(SimpleNamespace(**flags))


def test_work_rollout_checks_actual_catalog_parent_and_content(tmp_path):
    import hashlib,json
    from app.services.agronomy.work_answer import validate_work_runtime
    corpus=tmp_path/'corpus';corpus.mkdir()
    parent=corpus/'corpus_manifest.json';parent.write_text('{}',encoding='utf8')
    catalog=tmp_path/'runtime';catalog.mkdir()
    body=dict(rows=[],canonical_manifest_sha256=hashlib.sha256(parent.read_bytes()).hexdigest())
    raw=catalog/'catalog.json';raw.write_text(json.dumps(body),encoding='utf8')
    manifest=catalog/'manifest.json'
    manifest.write_text(json.dumps(dict(files={'catalog.json':hashlib.sha256(raw.read_bytes()).hexdigest()})),encoding='utf8')
    settings=SimpleNamespace(rag_v2_enabled=True,rag_canonical_reference_enabled=True,rag_reference_hourly_primary_enabled=True,
        hourly_weather_enabled=True,rag_work_answer_catalog_path=catalog,rag_canonical_corpus_path=corpus)
    assert validate_work_runtime(settings)==body
    parent.write_text('{"changed":true}',encoding='utf8')
    with pytest.raises(ValueError,match='WORK_RUNTIME_CANONICAL_PARENT_CHANGED'):
        validate_work_runtime(settings)
    raw.write_text('{}',encoding='utf8')
    # Force a distinct cache key even on a filesystem whose touch shares the
    # original timestamp tick. This test deliberately mutates an immutable file.
    import os
    stamp=manifest.stat().st_mtime_ns
    os.utime(manifest,ns=(stamp+1_000_000_000,stamp+1_000_000_000))
    with pytest.raises(ValueError,match='WORK_RUNTIME_CATALOG_CHANGED'):
        validate_work_runtime(settings)


def test_operational_probe_keeps_original_cohort_and_accepts_explicit_stage_context():
    from pipelines.development_evaluation import operational_probe_requests
    receipt=dict(requested_latitude=14,requested_longitude=109)
    original=operational_probe_requests(receipt)
    assert len(original)==9 and len({r.crop for _,r in original})==5
    assert [cid for cid,_ in original]==['irrigation','fertigation','pesticide','foliar','sowing','transplant','drainage','harvest','shading']
    extra=dict(case_id='after_transplant',request=dict(question='Ngày mai tưới nước không?',crop='cai_xanh',crop_age_days=8,age_basis='DAT'))
    result=operational_probe_requests(receipt,[extra])
    assert result[0][1].age_basis=='DAT' and result[0][1].latitude==14
    assert extra['request'].get('latitude') is None


def test_operational_probe_rejects_unbound_location_mode_or_duplicate_cases():
    from pipelines.development_evaluation import operational_probe_requests
    receipt=dict(requested_latitude=14,requested_longitude=109)
    base=dict(case_id='same',request=dict(question='Ngày mai tưới không?',crop='ngo'))
    for cases in [[],[base,base],[dict(base,case_id='../outside')],
            *[[dict(base,request={**base['request'],**change})] for change in
              [dict(latitude=15),dict(longitude=108),dict(weather_mode='ai'),dict(advisory_usage_mode='published')]]]:
        with pytest.raises(ValueError):operational_probe_requests(receipt,cases)


def test_section_title_requires_document_crop_and_complete_page_scope():
    from pipelines.development_evaluation import reviewed_section_titles
    review=dict(id='section-fixture',crop='xa_lach',source_version_id='version-fixture',
        source_url='https://example.test/document.pdf',page_first=30,next_section_page=35,
        expected_original_title='Wrong document title',display_title='Reviewed section title')
    row=dict(crop_id='xa_lach',source_version_id='version-fixture',source_url=review['source_url'],
        source_title='Wrong document title',source_locator_json={'page_physical':[31,32]},
        source_statement='Unchanged source quote',evidence_id='evidence-fixture')
    result=reviewed_section_titles([row],[review])[0]
    assert result['source_title']=='Reviewed section title'
    assert result['source_title_original']==row['source_title']
    assert result['source_section_review_id']=='section-fixture'
    assert result['source_statement']==row['source_statement'] and result['evidence_id']==row['evidence_id']
    assert row['source_title']=='Wrong document title'
    for changes in [dict(crop_id='ngo'),dict(source_version_id='version-other'),
            dict(source_url='https://example.test/other.pdf'),
            *[dict(source_locator_json={'page_physical':p}) for p in [None,29,35,[32,35],[],True,'32']]]:
        outside=dict(row,**changes)
        assert reviewed_section_titles([outside],[review])==[outside]


def test_section_title_fails_on_stale_or_overlapping_reviews():
    from pipelines.development_evaluation import reviewed_section_titles
    review=dict(id='section-fixture',crop='xa_lach',source_version_id='version-fixture',
        source_url='https://example.test/document.pdf',page_first=30,next_section_page=35,
        expected_original_title='Old',display_title='New')
    row=dict(crop_id='xa_lach',source_version_id='version-fixture',source_url=review['source_url'],
        source_title='Old',source_locator_json='{"page_physical":32}')
    with pytest.raises(ValueError,match='original title changed'):
        reviewed_section_titles([dict(row,source_title='Unexpected')],[review])
    with pytest.raises(ValueError,match='Overlapping'):
        reviewed_section_titles([row],[review,dict(review,id='overlap')])


@pytest.mark.parametrize('page,quote,corrected',[
    (30,'Previous crop guidance.',False),(30,'Current crop first guidance.',True),
    (35,'Current crop last guidance.',True),(35,'Next crop guidance.',False),
    (35,'Quote not on this page.',False),(35,'Repeated wording.',False)])
def test_section_boundary_binds_quote_on_correct_side_of_heading(tmp_path,page,quote,corrected):
    from pipelines.development_evaluation import reviewed_section_titles
    first=tmp_path/'first.txt';last=tmp_path/'last.txt'
    first.write_text('Previous crop guidance.\nCURRENT CROP\nCurrent crop first guidance.',encoding='utf8')
    last.write_text('Current crop last guidance. Repeated wording.\nNEXT CROP\nNext crop guidance. Repeated wording.',encoding='utf8')
    review=dict(id='section-fixture',crop='xa_lach',source_version_id='version-fixture',
        source_url='https://example.test/document.pdf',page_first=30,next_section_page=35,
        expected_original_title='Wrong',display_title='CURRENT CROP',boundary_text_check=True,
        heading_source=dict(excerpt_path=str(first),quote='CURRENT CROP'),
        next_heading_source=dict(excerpt_path=str(last),quote='NEXT CROP'))
    row=dict(crop_id='xa_lach',source_version_id='version-fixture',source_url=review['source_url'],
        source_title='Wrong',source_locator_json={'page_physical':page},source_statement=quote)
    result=reviewed_section_titles([row],[review])[0]
    assert (result['source_title']=='CURRENT CROP') is corrected
    assert result['source_statement']==quote and row['source_title']=='Wrong'


def test_unknown_planting_method_prefers_general_water_information(setup):
    response,catalog=setup
    transplant=source(catalog,'WATERING_CHECK',crop='cai_xanh',quote='Transplant recovery only',trigger={'planting_method':'transplant'})
    general=source(catalog,'WATERING_CHECK',crop='cai_xanh',quote='General water observation')
    request=ChatRequest(question='Ngày mai tưới nước không?',crop='cai_xanh',crop_age_days=15,age_basis='DAS')
    packet=compile_work_answer(request,response,catalog)
    assert packet['selections'][0]['selected_row_id']==general['view_row_id']
    catalog['rows']=[x for x in catalog['rows'] if x['row']['view_row_id']!=general['view_row_id']]
    fallback=compile_work_answer(request,response,catalog)
    assert fallback['selections'][0]['selected_row_id']==transplant['view_row_id']
    assert 'Nếu cây được trồng theo cách cấy cây con' in render_work_answer(fallback)
    confirmed=compile_work_answer(request.model_copy(update={'age_basis':'DAT'}),response,catalog)
    assert 'Nếu cây được trồng theo cách cấy cây con' not in render_work_answer(confirmed)


def test_after_cut_fertilizer_does_not_displace_applicable_information_without_cut_history(setup):
    response,catalog=setup
    post=source(catalog,'FERTILIZATION',crop='rau_muong',
        trigger={'event':'after_cut_with_stump_retained','repeat_harvest_intended':True},
        quote='After harvest source',action='Check retained stumps and previous feeding.')
    general=source(catalog,'FERTILIZATION',crop='rau_muong',quote='General feeding information')
    request=ChatRequest(question='Ngày mai bón phân được không?',crop='rau_muong',crop_age_days=14,age_basis='DAS')
    packet=compile_work_answer(request,response,catalog)
    assert packet['selections'][0]['selected_row_id']==general['view_row_id']
    assert not packet['action_authorized']
    catalog['rows']=[x for x in catalog['rows'] if x['row']['view_row_id']!=general['view_row_id']]
    conditional=compile_work_answer(request,response,catalog)
    guidance=[a for a in conditional['atoms'] if a['kind']=='SOURCE_GUIDANCE']
    assert guidance[0]['text'].startswith('Nếu đã thu/cắt và giữ gốc để lấy lứa tiếp theo:')
    assert len([a for a in conditional['atoms'] if 'retained stumps' in a['text']])==1


def test_confirmed_cut_origin_can_select_after_cut_source_without_asserting_stump_condition(setup):
    response,catalog=setup
    post=source(catalog,'FERTILIZATION',crop='rau_muong',trigger={'event':'after_cut_with_stump_retained'},quote='After harvest source')
    source(catalog,'FERTILIZATION',crop='rau_muong',quote='General feeding information')
    request=ChatRequest(question='Ngày mai bón phân được không?',crop='rau_muong',crop_age_days=3,age_basis='DAC')
    packet=compile_work_answer(request,response,catalog)
    assert packet['selections'][0]['selected_row_id']==post['view_row_id']
    assert next(a for a in packet['atoms'] if a['kind']=='SOURCE_GUIDANCE')['text'].startswith('Nếu đã thu/cắt')
    assert not packet['action_authorized']


def test_planned_transplant_keeps_its_age_protocol_without_asserting_past_transplant(setup):
    response,catalog=setup
    age=source(catalog,'TRANSPLANTING',crop='xa_lach',quote='Transplant age protocol',
        trigger={'planting_method':'transplant','age_basis':'DAS','age_min_days':20,'age_max_days':25})
    source(catalog,'TRANSPLANT_LEAF_CRITERION',crop='xa_lach',quote='Other leaf criterion')
    request=ChatRequest(question='Ngày mai có nên cấy xà lách không?',crop='xa_lach',crop_age_days=22,age_basis='DAS')
    packet=compile_work_answer(request,response,catalog)
    assert packet['selections'][0]['selected_row_id']==age['view_row_id']
    assert request.planting_method is None and packet['works']==['TRANSPLANTING']


def test_fertilizer_calendar_is_used_without_inventing_a_first_feeding_date(setup):
    response,catalog=setup
    calendar=source(catalog,'FERTILIZATION',trigger={'age_basis':'DAS','age_min_days':17,'age_max_days':20},quote='Calendar source 17–20 DAS')
    event=source(catalog,'FERTILIZATION',trigger={'event':'after_first_topdress','days_after_first_topdress_min':10,'days_after_first_topdress_max':15},quote='After previous feeding')
    request=ChatRequest(question='Ngày mai tưới phân được không?',crop='ngo',crop_age_days=15,age_basis='DAS')
    packet=compile_work_answer(request,response,catalog)
    assert packet['age_start']==16 and packet['selections'][0]['selected_row_id']==calendar['view_row_id']
    assert 'chỉ một phần khớp mốc bón 17–20' in render_work_answer(packet)
    before=compile_work_answer(request.model_copy(update={'crop_age_days':14}),response,catalog)
    assert 'chưa tới mốc bón 17–20' in render_work_answer(before)
    observed=request.model_copy(update={'field_observations':__import__('app.schemas.chat',fromlist=['FieldObservations']).FieldObservations(
        observed_at='2026-12-08T00:00:00Z',work_history=[dict(event_id='first',work_type='FERTILIZATION',occurred_on='2026-11-28',fertilizer_phase='topdress_1')])})
    anchored=compile_work_answer(observed,response,catalog)
    assert anchored['selections'][0]['selected_row_id']==event['view_row_id']


@pytest.mark.parametrize('phase,label',[('topdress_1','bón thúc lần một'),('topdress_2','bón thúc lần hai')])
def test_calendar_mismatch_is_scoped_to_the_selected_feeding_phase(setup,phase,label):
    response,catalog=setup
    row=source(catalog,'FERTILIZATION',trigger={'age_basis':'DAS','age_min_days':17,'age_max_days':20,
        'fertilizer_phase':phase},quote='Source schedule, not proof of prior work.')
    request=ChatRequest(question='Ngày mai tưới phân được không?',crop='ngo',crop_age_days=14,age_basis='DAS')
    packet=compile_work_answer(request,response,catalog)
    lead=next(a['text'] for a in packet['atoms'] if a['kind']=='RECOMMENDATION')
    assert lead.startswith('Riêng '+label+' trong nguồn: ')
    assert 'chưa tới mốc bón 17–20' in lead
    assert packet['selections'][0]['selected_row_id']==row['view_row_id'] and request.field_observations is None


def test_two_work_relation_is_conditional_and_does_not_block_unrelated_work(setup):
    response,catalog=setup
    source(catalog,'WATERING_CHECK',quote='Water source')
    source(catalog,'SPRAY_WEATHER_GUIDANCE',trigger={'material':'pesticide'},quote='Spray source')
    quote='Wetting a sprayed surface may wash off pesticide.'
    import hashlib
    catalog['work_relations']=[dict(id='joint-test',crops=['ngo'],requires_works=['SPRAY','IRRIGATION'],material='pesticide',
        condition='IRRIGATION_WETS_SPRAYED_SURFACE',display='Nếu tưới làm ướt lá vừa phun, cần đối chiếu nhãn trước khi ghép hai việc.',
        conditions=['Only when irrigation wets the sprayed surface'],restrictions=['No invented waiting interval'],
        source=dict(quote=quote,url='https://example.test/joint',title='Joint source',document_sha256='v',quote_sha256=hashlib.sha256(quote.encode()).hexdigest()))]
    request=ChatRequest(question='Ngày mai phun thuốc rồi tưới nước được không?',crop='ngo')
    packet=compile_work_answer(request,response,catalog);text=render_work_answer(packet)
    assert packet['work_relation_ids']==['joint-test'] and not packet['action_authorized']
    assert text.index('Nếu tưới làm ướt lá vừa phun')<text.index('Có thể cân nhắc tưới')
    assert any(s['quote']==quote for s in packet['sources'])
    for question in ['Ngày mai tưới nước được không?','Ngày mai phun thuốc được không?','Ngày mai phun phân bón lá rồi tưới được không?']:
        other=compile_work_answer(request.model_copy(update={'question':question}),response,catalog)
        assert other['work_relation_ids']==[]


def test_multiday_hourly_rain_uses_complete_24h_amount_and_retains_gap():
    from pathlib import Path
    import json
    from app.services.agronomy.weather_reference import hourly_rain_outlook,explain_rain_amount
    catalog=json.loads((Path(__file__).parents[1]/'configs/rag_sources/weather_reference_v1.json').read_text(encoding='utf-8'))
    start=datetime(2026,12,9,tzinfo=timezone.utc)
    intervals=[dict(start=(start+timedelta(hours=i)).isoformat(),end=(start+timedelta(hours=i+1)).isoformat(),rain_mm=60 if i==30 else 0) for i in range(72)]
    weather=dict(requested_start=start.isoformat(),requested_end=(start+timedelta(hours=72)).isoformat(),
        packet_sha256='synthetic-source-binding',checked_hourly={'intervals':intervals})
    outlook=hourly_rain_outlook(weather,catalog)
    assert outlook['exact_requested_rain_coverage'] and outlook['peak_window']['total_mm']=='60'
    assert float(outlook['peak_window']['duration_hours'])==24
    assert outlook['peak_window']['classification']['label']=='Mưa to'
    assert 'mưa to' in explain_rain_amount(outlook['peak_window'],catalog)
    assert not outlook['flood_inferred'] and not outlook['sowing_permission']
    missing=deepcopy(weather);missing['checked_hourly']['intervals'].pop()
    partial=hourly_rain_outlook(missing,catalog)
    assert not partial['exact_requested_rain_coverage']


@pytest.mark.parametrize('rain,heavy',[(3,False),(60,True)])
def test_partial_sowing_outlook_answers_known_heavy_rain_without_filling_missing_time(setup,rain,heavy):
    import json
    from pathlib import Path
    response,catalog=setup;w=response.advisory_sections['hourly_primary_weather']
    start=datetime.fromisoformat(w['requested_start']);base=deepcopy(w['checked_hourly']['intervals'][0])
    w['requested_end']=(start+timedelta(hours=72)).isoformat();w['exact_requested_rain_coverage']=False
    w['checked_hourly']['intervals']=[dict(base,start=(start+timedelta(hours=i)).isoformat(),
        end=(start+timedelta(hours=i+1)).isoformat(),rain_mm=rain if i==30 else 0) for i in range(71)]
    w['packet_sha256']=digest({k:v for k,v in w.items() if k!='packet_sha256'})
    catalog['weather_reference']=json.loads((Path(__file__).parents[1]/'configs/rag_sources/weather_reference_v1.json').read_text(encoding='utf8'))
    row=source(catalog,'SOWING',quote='SOFTWARE drainage premise, not real agronomic gold.')
    catalog['predicates']=[dict(predicate='WATERLOGGING_SUSCEPTIBILITY',crops=['ngo'],source_statement=row['source_statement'])]
    packet=compile_work_answer(ChatRequest(question='Trong ba ngày tới có mưa lớn không để gieo ngò?',crop='ngo'),response,catalog)
    lead=next(a['text'] for a in packet['atoms'] if a['kind']=='RECOMMENDATION')
    assert ('Có khung 24 giờ đạt mức mưa to' in lead) is heavy
    assert ('Các khung 24 giờ đủ dữ liệu chưa đạt mức mưa to' in lead) is not heavy
    assert 'phần thời gian thiếu chưa được đánh giá' in lead
    assert not packet['rain_outlook']['exact_requested_rain_coverage'] and not packet['action_authorized']


@pytest.fixture
def setup():
    start=datetime(2026,12,9,tzinfo=timezone.utc)
    intervals=[dict(start=(start+timedelta(hours=i)).isoformat(),end=(start+timedelta(hours=i+1)).isoformat(),
        rain_mm=0 if i!=10 else .1,temperature_c=25,rh_percent=80,wind_m_s=1,gust_m_s=2,
        incoming_shortwave_mean_w_m2=100 if 6<=i<=17 else 0) for i in range(24)]
    weather=dict(request_reference=(start-timedelta(days=1)).isoformat(),requested_start=start.isoformat(),
        requested_end=(start+timedelta(days=1)).isoformat(),narrative='Dự báo SOFTWARE FIXTURE.',
        checked_hourly=dict(intervals=intervals,point_samples=[dict(valid_time=p['start'],temperature_c=25,rh_percent=80,wind_m_s=1) for p in intervals],
            zero_rain_windows=[dict(start=intervals[0]['start'],end=intervals[9]['end'])]),
        exact_requested_rain_coverage=True,facts=[])
    weather['packet_sha256']=digest(weather)
    response=SimpleNamespace(advisory_sections={'hourly_primary_weather':weather},agronomic_advisory={})
    catalog=dict(rows=[],references=[],aftercare=[],predicates=[])
    return response,catalog


def source(catalog,practice,*,crop='ngo',trigger=None,quote='SOFTWARE SOURCE',**extra):
    row=dict(view_row_id='row:'+str(len(catalog['rows'])),crop_id=crop,practice_type=practice,
        source_statement=quote,action=extra.pop('action','SOFTWARE INSTRUCTION'),source_url=extra.pop('source_url','https://example.org/source'),
        source_id='s',source_version_id='v',evidence_id='e'+str(len(catalog['rows'])),
        trigger_conditions_json=trigger,supplemental_reviewed=True,**extra)
    catalog['rows'].append(dict(row=row,row_sha256=digest(row)))
    return row


@pytest.mark.parametrize('variant,expected_stop,remaining',[
    ('rain','RAIN','0'),('gap','MISSING_OR_NON_HOURLY','0'),
    ('non_hourly','MISSING_OR_NON_HOURLY','0'),('boundary','REQUEST_BOUNDARY','0'),
    ('later_rain','RAIN','1')])
def test_spray_candidate_checks_contiguous_hours_after_work(setup,variant,expected_stop,remaining):
    from app.services.agronomy.work_feasibility import hourly_rain_availability
    response,catalog=setup
    weather=response.advisory_sections['hourly_primary_weather']
    periods=deepcopy(weather['checked_hourly']['intervals'][:3])
    for p in periods:p.update(rain_mm=0,incoming_shortwave_mean_w_m2=0)
    periods[0]['incoming_shortwave_mean_w_m2']=100
    periods[1]['rain_mm']=1
    if variant=='gap':periods.pop(1)
    if variant=='non_hourly':
        periods[1]['end']=periods[2]['end'];periods.pop()
    if variant=='boundary':
        weather['requested_end']=periods[0]['end'];periods=periods[:1]
    if variant=='later_rain':periods[1]['rain_mm']=0;periods[2]['rain_mm']=1
    weather['checked_hourly']['intervals']=periods
    weather['packet_sha256']=digest({k:v for k,v in weather.items() if k!='packet_sha256'})
    source(catalog,'SPRAY_WEATHER_GUIDANCE',trigger={'material':'pesticide'})
    packet=compile_work_answer(ChatRequest(question='Ngày mai phun thuốc sâu?',crop='ngo'),response,catalog)
    checked=packet['spray_rain_availability'];candidate=checked['candidates'][0]
    for key,value in hourly_rain_availability(weather).items():assert checked[key]==value
    assert candidate['coverage_ends_because']==expected_stop and candidate['forecast_dry_hours_after_end']==remaining
    assert candidate['verdict']=='PRODUCT_INTERVAL_NOT_CHECKED' and not candidate['action_authorized']
    assert checked['product_rainfast_hours'] is None and not checked['product_label_checked']
    assert bool(candidate['next_rain_start'])==(expected_stop=='RAIN')
    if variant=='rain':
        assert candidate['next_rain_start']==candidate['end']
        assert 'đều có mưa dự báo' in render_work_answer(packet)
    else:
        assert 'đều có giờ được dự báo mưa' not in render_work_answer(packet)


def test_hourly_rain_availability_does_not_bridge_missing_or_unknown_hours(setup):
    from app.services.agronomy.work_feasibility import hourly_rain_availability
    response,_=setup;weather=response.advisory_sections['hourly_primary_weather']
    periods=deepcopy(weather['checked_hourly']['intervals'][:3]);periods[1]['rain_mm']=None
    weather['checked_hourly']['intervals']=periods
    weather['packet_sha256']=digest({k:v for k,v in weather.items() if k!='packet_sha256'})
    result=hourly_rain_availability(weather)
    assert len(result['windows'])==2
    assert result['windows'][0]['coverage_ends_because']=='MISSING_OR_NON_HOURLY'
    assert result['windows'][0]['next_rain_start'] is None
    weather['checked_hourly']['intervals'][0]['rain_mm']=3
    with pytest.raises(ValueError,match='WEATHER_CHANGED'):hourly_rain_availability(weather)


def test_multicriteria_keeps_longer_dry_option_even_when_warmer_and_windier(setup):
    from app.services.agronomy.work_feasibility import compare_hourly_spray_options
    response,_=setup;w=response.advisory_sections['hourly_primary_weather']
    ps=deepcopy(w['checked_hourly']['intervals'][:3])
    ps[0].update(temperature_c=29,rh_percent=80,wind_m_s=3,gust_m_s=6,incoming_shortwave_mean_w_m2=300)
    ps[1].update(temperature_c=25,rh_percent=80,wind_m_s=1,gust_m_s=2,incoming_shortwave_mean_w_m2=50)
    ps[2]['rain_mm']=1
    w['checked_hourly']['intervals']=ps;w['packet_sha256']=digest({k:v for k,v in w.items() if k!='packet_sha256'})
    result=compare_hourly_spray_options(w)
    assert len(result['candidates'])==2 and all(c['pareto_front'] for c in result['candidates'])
    assert [c['forecast_dry_hours_after_end'] for c in result['candidates']]==['1','0']
    assert set(result['display_starts'])=={p['start'] for p in ps[:2]}
    assert not result['action_authorized'] and result['product_rainfast_hours'] is None


def test_multicriteria_does_not_assign_higher_humidity_a_better_score(setup):
    from app.services.agronomy.work_feasibility import compare_hourly_spray_options
    response,_=setup;w=response.advisory_sections['hourly_primary_weather']
    ps=deepcopy(w['checked_hourly']['intervals'][:3])
    for p in ps[:2]:p.update(temperature_c=25,wind_m_s=1,gust_m_s=2,incoming_shortwave_mean_w_m2=100)
    ps[0]['rh_percent']=80;ps[1]['rh_percent']=100;ps[2]['rain_mm']=1
    w['checked_hourly']['intervals']=ps;w['packet_sha256']=digest({k:v for k,v in w.items() if k!='packet_sha256'})
    result=compare_hourly_spray_options(w)
    assert all(c['pareto_front'] and not c['dominated_by'] for c in result['candidates'])
    assert result['humidity_use'].endswith('NO_MONOTONIC_PREFERENCE')


def test_multicriteria_records_domination_and_keeps_all_candidates(setup):
    from app.services.agronomy.work_feasibility import compare_hourly_spray_options
    response,_=setup;w=response.advisory_sections['hourly_primary_weather']
    ps=deepcopy(w['checked_hourly']['intervals'][:3])
    for i,p in enumerate(ps[:2]):p.update(temperature_c=25+i,rh_percent=80,wind_m_s=1+i,gust_m_s=2+i,incoming_shortwave_mean_w_m2=100+i)
    ps[2]['rain_mm']=1;w['checked_hourly']['intervals']=ps;w['packet_sha256']=digest({k:v for k,v in w.items() if k!='packet_sha256'})
    result=compare_hourly_spray_options(w)
    assert len(result['candidates'])==2 and result['front_count']==1
    assert result['candidates'][1]['dominated_by']==[ps[0]['start']]
    assert result['display_starts']==[ps[0]['start']]
    w['checked_hourly']['intervals'].reverse();w['packet_sha256']=digest({k:v for k,v in w.items() if k!='packet_sha256'})
    reordered=compare_hourly_spray_options(w)
    for key in ['candidates','excluded','display_starts']:assert result[key]==reordered[key]


@pytest.mark.parametrize('field',['temperature_c','rh_percent','wind_m_s','gust_m_s','incoming_shortwave_mean_w_m2'])
def test_multicriteria_does_not_replace_missing_variables_with_zero(setup,field):
    from app.services.agronomy.work_feasibility import compare_hourly_spray_options
    response,_=setup;w=response.advisory_sections['hourly_primary_weather']
    ps=deepcopy(w['checked_hourly']['intervals'][6:7]);ps[0][field]=None
    w['checked_hourly']['intervals']=ps;w['packet_sha256']=digest({k:v for k,v in w.items() if k!='packet_sha256'})
    result=compare_hourly_spray_options(w)
    assert not result['candidates'] and result['excluded'][0]['reason']=='MISSING_OR_INVALID_WEATHER'


def test_multicriteria_obeys_source_exclusion_before_comparison(setup):
    from app.services.agronomy.work_feasibility import compare_hourly_spray_options
    response,_=setup;w=response.advisory_sections['hourly_primary_weather'];p=w['checked_hourly']['intervals'][6]
    result=compare_hourly_spray_options(w,excluded_instants=[p['end']])
    assert all(c['start']!=p['start'] for c in result['candidates'])
    assert any(c['start']==p['start'] and c['reason']=='SOURCE_JOINT_CONDITION' for c in result['excluded'])


def test_multicriteria_display_budget_does_not_erase_other_options(setup):
    from app.services.agronomy.work_feasibility import compare_hourly_spray_options
    response,_=setup;w=response.advisory_sections['hourly_primary_weather'];ps=deepcopy(w['checked_hourly']['intervals'][:10])
    for i,p in enumerate(ps):p.update(temperature_c=30-i,rh_percent=80,wind_m_s=1,gust_m_s=2,incoming_shortwave_mean_w_m2=100,rain_mm=0)
    w['checked_hourly']['intervals']=ps;w['packet_sha256']=digest({k:v for k,v in w.items() if k!='packet_sha256'})
    result=compare_hourly_spray_options(w)
    assert len(result['candidates'])==10 and result['front_count']==10
    assert len(result['display_starts'])==4 and result['omitted_front_count']==6
    assert result['display_starts'][0]==ps[0]['start'] and ps[-1]['start'] in result['display_starts']


def test_hourly_rain_availability_rejects_ambiguous_or_invalid_forecast(setup):
    from app.services.agronomy.work_feasibility import hourly_rain_availability
    response,_=setup;original=response.advisory_sections['hourly_primary_weather']
    for value in [-1,float('nan'),float('inf')]:
        weather=deepcopy(original);weather['checked_hourly']['intervals'][0]['rain_mm']=value
        weather['packet_sha256']=digest({k:v for k,v in weather.items() if k!='packet_sha256'})
        with pytest.raises(ValueError,match='INVALID_RAIN'):hourly_rain_availability(weather)
    weather=deepcopy(original);weather['checked_hourly']['intervals'].append(deepcopy(weather['checked_hourly']['intervals'][0]))
    weather['packet_sha256']=digest({k:v for k,v in weather.items() if k!='packet_sha256'})
    with pytest.raises(ValueError,match='OVERLAPPING'):hourly_rain_availability(weather)


@pytest.mark.parametrize('question',['Ngày mai tưới nước không?','Ngày mai tưới phân không?','Ngày mai gieo ngò không?'])
def test_spray_rainfast_dependency_does_not_spread_to_other_work(setup,question):
    response,catalog=setup
    for kind in ['WATERING','FERTILIZATION','SOWING']:source(catalog,kind)
    packet=compile_work_answer(ChatRequest(question=question,crop='ngo'),response,catalog)
    assert packet['spray_rain_availability'] is None
    assert 'giờ phun' not in render_work_answer(packet)


@pytest.mark.parametrize('combined',[False,True])
def test_spray_overview_is_replaced_only_for_single_work_and_keeps_later_care(setup,combined):
    response,catalog=setup
    source(catalog,'WATERING_CHECK')
    source(catalog,'SPRAY_WEATHER_GUIDANCE',trigger={'material':'pesticide'})
    source(catalog,'WORK_CARE',quote='Later care source.',action='Later care must remain visible.',
        production_system='upland',production_goal='leaf',
        source_scope_json={'operation_tasks':['SPRAY']},trigger={'phase':'WORK_CARE','material':'pesticide'})
    request=ChatRequest(question='Ngày mai phun thuốc rồi tưới nước được không?' if combined else
        'Ngày mai phun thuốc được không?',crop='ngo',production_system='upland',production_goal='leaf')
    packet=compile_work_answer(request,response,catalog);answer=render_work_answer(packet)
    assert packet['spray_rain_availability']['presentation']['shown_starts']
    assert len({a['id'] for a in packet['atoms']})==len(packet['atoms'])
    assert 'Later care must remain visible.' in answer
    overviews=[a for a in packet['atoms'] if a.get('presentation_role')=='forecast_dry_overview']
    edits=[e for e in packet['presentation_edits'] if e['kind']=='DRY_OVERVIEW_REPLACED_BY_CHECKED_SPRAY_CHOICES']
    assert bool(overviews) is combined and bool(edits) is not combined
    if combined:assert overviews[0]['text'].startswith('Về tưới nước: ')
    if not combined:
        assert edits[0]['original_atoms'][0]['text'] not in answer
        assert 'lá có thể còn ướt' in answer


@pytest.mark.parametrize('question,expected',[
    ('Ngày mai có tưới nước không?','IRRIGATION'),('Ngày mai có tưới phân không?','FERTILIZATION'),
    ('Ngày mai phun thuốc sâu được không?','SPRAY'),('Ngày mai phun phân bón lá được không?','SPRAY'),
    ('Ngày mai có nên gieo ngò rí không?','SOWING'),('Ngày mai có nên cấy xà lách không?','TRANSPLANTING'),
    ('Ngày mai có cần tiêu nước cho rau muống không?','DRAINAGE'),('Ngày mai có nên thu hoạch không?','HARVEST'),
    ('Ngày mai có cần che nắng không?','SHADING')])
def test_work_scope(question,expected):
    works,_=requested_work(ChatRequest(question=question,crop='ngo'))
    assert works==[expected]


@pytest.mark.parametrize('question,expected',[
    ('Trong ba ngày tới có mưa lớn không để gieo ngò?',['SOWING']),
    ('Xem dự báo tuần tới để gieo cải xanh.',['SOWING']),
    ('Ngò gieo được 10 ngày rồi, ngày mai có nên tưới nước không?',['IRRIGATION']),
    ('Cây sau gieo 12 ngày, ngày mai có phun thuốc không?',['SPRAY'])])
def test_sowing_purpose_and_elapsed_age_have_different_work_roles(question,expected):
    assert requested_work(ChatRequest(question=question,crop='ngo'))[0]==expected


def test_drainage_cannot_select_thinning_or_infer_observed_flood(setup):
    response,catalog=setup
    source(catalog,'THINNING',crop='rau_muong',quote='Wrong thinning procedure')
    source(catalog,'DRAINAGE',crop='rau_muong',trigger={'flood_observed':True},quote='Flood recovery')
    good=source(catalog,'DRAINAGE',crop='rau_muong',quote='Drainage channel preparation')
    packet=compile_work_answer(ChatRequest(question='Ngày mai cần tiêu nước không?',crop='rau_muong'),response,catalog)
    assert packet['selections'][0]['selected_row_id']==good['view_row_id']
    assert all('thinning' not in s['quote'] and 'recovery' not in s['quote'] for s in packet['sources'])


def test_null_trigger_and_future_age_in_trigger_columns(setup):
    response,catalog=setup
    source(catalog,'TRANSPLANTING',crop='xa_lach',trigger=None,quote='An alternate leaf protocol')
    good=source(catalog,'TRANSPLANTING',crop='xa_lach',age_min_days=None,age_max_days=None,
        trigger={'age_basis':'DAS','age_min_days':20,'age_max_days':25},quote='20–25 DAS protocol')
    packet=compile_work_answer(ChatRequest(question='Ngày mai nên cấy không?',crop='xa_lach',crop_age_days=22,age_basis='DAS'),response,catalog)
    assert packet['age_start']==23 and packet['selections'][0]['age_relation']=='WITHIN_SOURCE_WINDOW'
    assert packet['selections'][0]['selected_row_id']==good['view_row_id']
    assert len(packet['sources'])==1
    answer=render_work_answer(packet)
    assert 'xà lách 23–24 ngày sau gieo đã nằm trong khoảng 20–25 ngày' in answer
    assert 'nếu cây đã đến tuổi' not in answer
    assert 'Vào thời gian bạn hỏi' not in answer


def test_spray_explanation_keeps_positive_coverage_without_preferring_an_immediate_rain_hour(setup):
    from app.services.agronomy.work_feasibility import compare_hourly_spray_options
    response,catalog=setup;w=response.advisory_sections['hourly_primary_weather']
    ps=deepcopy(w['checked_hourly']['intervals'][:3])
    ps[0].update(temperature_c=29,rh_percent=80,wind_m_s=3,gust_m_s=6,incoming_shortwave_mean_w_m2=300)
    ps[1].update(temperature_c=25,rh_percent=80,wind_m_s=1,gust_m_s=2,incoming_shortwave_mean_w_m2=50)
    ps[2]['rain_mm']=1
    w['checked_hourly']['intervals']=ps;w['packet_sha256']=digest({k:v for k,v in w.items() if k!='packet_sha256'})
    source(catalog,'SPRAY_WEATHER_GUIDANCE',trigger={'material':'pesticide'})
    packet=compile_work_answer(ChatRequest(question='Ngày mai phun thuốc sâu?',crop='ngo'),response,catalog)
    compared=compare_hourly_spray_options(w)
    assert packet['spray_rain_availability']['candidates']==compared['candidates']
    advice=next(a['text'] for a in packet['atoms'] if a['kind']=='RECOMMENDATION')
    assert 'dự báo ráo sau khi làm' in advice and 'trên nhãn' in advice and 'thời gian tránh mưa' in advice
    assert 'Có thể cân nhắc phun trong' not in advice
    assert packet['spray_rain_availability']['presentation']['shown_starts']==[ps[0]['start']]
    answer=render_work_answer(packet)
    assert '29°C; ẩm 80%' in answer and 'gió 3 m/s (giật 6); bức xạ 300 W/m²; còn 1 giờ ráo' in answer
    assert 'có mưa dự báo ngay khi kết thúc' in answer and 'nên tránh nếu sản phẩm cần' in answer
    assert not packet['action_authorized']


def test_representative_spray_summary_does_not_discard_or_authorize_other_hours(setup):
    response,catalog=setup;w=response.advisory_sections['hourly_primary_weather']
    ps=deepcopy(w['checked_hourly']['intervals'][:10])
    for i,p in enumerate(ps):p.update(temperature_c=30-i,rh_percent=80,wind_m_s=1,gust_m_s=2,incoming_shortwave_mean_w_m2=100,rain_mm=0)
    w['checked_hourly']['intervals']=ps;w['packet_sha256']=digest({k:v for k,v in w.items() if k!='packet_sha256'})
    source(catalog,'SPRAY_WEATHER_GUIDANCE',trigger={'material':'pesticide'})
    packet=compile_work_answer(ChatRequest(question='Ngày mai phun thuốc sâu?',crop='ngo'),response,catalog)
    checked=packet['spray_rain_availability']
    assert len(checked['candidates'])==10 and checked['presentation']['retained_candidate_count']==10
    assert len(checked['presentation']['shown_starts'])==6
    assert checked['presentation']['omitted_positive_count']==3
    assert 'không xếp các giờ còn lại là không phù hợp' in render_work_answer(packet)


def test_background_weather_meaning_cannot_bury_work_response_or_crop_reference(setup):
    response,catalog=setup
    source(catalog,'WATERING_CHECK')
    packet=compile_work_answer(ChatRequest(question='Ngày mai nên tưới nước không?',crop='ngo',crop_age_days=15),response,catalog)
    packet['atoms'].append(dict(id='background',kind='WEATHER',text='BACKGROUND EXPLANATION',citations=[],presentation_role='weather_context'))
    packet['packet_sha256']=digest({k:v for k,v in packet.items() if k!='packet_sha256'})
    # A provider's arbitrary order still cannot place background ahead of advice.
    answer=render_work_answer(packet,[a['id'] for a in reversed(packet['atoms'])])
    assert answer.index('Có thể cân nhắc tưới')<answer.index('BACKGROUND EXPLANATION')
    assert answer.index('16–17 ngày')<answer.index('BACKGROUND EXPLANATION')
    assert all(a['text'] in answer for a in packet['atoms'])


@pytest.mark.parametrize('crop_reference',[False,True])
@pytest.mark.parametrize('temperature',[25,35,37,39,None])
def test_sourced_temperature_meaning_survives_crop_reference_without_daily_class(setup,crop_reference,temperature):
    import json
    from pathlib import Path
    response,catalog=setup;source(catalog,'WATERING_CHECK')
    catalog['weather_reference']=json.loads((Path(__file__).parents[1]/'configs/rag_sources/weather_reference_v1.json').read_text(encoding='utf8'))
    if crop_reference:
        catalog['references']=[dict(crop='ngo',metric='AIR_TEMPERATURE',lower='10',upper='22',
            quote='SOFTWARE RANGE NOT AGRONOMIC GOLD',url='https://example.test/range',parent_comparison_sha256='fixture')]
    points=response.advisory_sections['hourly_primary_weather']['checked_hourly']['point_samples']
    update_points(response,[dict(p,temperature_c=temperature) for p in points])
    packet=compile_work_answer(ChatRequest(question='Ngày mai tưới nước?',crop='ngo'),response,catalog)
    meaning=packet['weather_magnitude_descriptions']['temperature'];answer=render_work_answer(packet)
    heat=[a for a in packet['atoms'] if a.get('presentation_role')=='weather_heat']
    if temperature is None:
        assert meaning is None and not heat
    else:
        assert len(heat)==1 and heat[0]['text']==meaning['text'] and heat[0]['kind']=='WEATHER'
        assert answer.count(meaning['text'])==1
        assert answer.index(meaning['text'])<answer.index('Có thể cân nhắc tưới')
        assert meaning['source']['url'] in answer
        assert bool(packet['environment_comparisons'])==crop_reference
    assert packet['weather_magnitude_descriptions']['formal_daily_heat_class'] is None
    assert not packet['action_authorized']
    assert packet['three_layer_reading']['layer1_weather']['sunlight_severity']['status']=='NOT_AVAILABLE'


@pytest.mark.parametrize('reverse',[False,True])
def test_work_mechanism_is_not_rendered_as_a_timing_instruction(setup,reverse):
    response,catalog=setup;source(catalog,'WATERING_CHECK')
    packet=compile_work_answer(ChatRequest(question='Ngày mai tưới nước?',crop='ngo'),response,catalog)
    packet['atoms'] += [
        dict(id='mechanism',kind='WEATHER_REASON',text='EXPLANATION WITHOUT SCHEDULE',citations=[1],presentation_role='weather_mechanism'),
        dict(id='timing',kind='WEATHER_REASON',text='ACTUAL SOURCE TIMING',citations=[1])]
    packet['packet_sha256']=digest({k:v for k,v in packet.items() if k!='packet_sha256'})
    order=[a['id'] for a in packet['atoms']]
    answer=render_work_answer(packet,list(reversed(order)) if reverse else order)
    assert '**Ảnh hưởng đến công việc**\n\nEXPLANATION WITHOUT SCHEDULE [1]' in answer
    assert '**Chọn giờ làm**\n\nACTUAL SOURCE TIMING [1]' in answer
    assert all(a['text'] in answer for a in packet['atoms'])


@pytest.mark.parametrize('mechanism',[False,True])
def test_fertilizer_source_metadata_distinguishes_mechanism_from_real_timing(setup,mechanism):
    response,catalog=setup
    source(catalog,'FERTILIZATION',age_basis='DAS',age_min_days=30,age_max_days=40)
    text='SOFTWARE WASH-OFF EXPLANATION' if mechanism else 'Chỉ bón sau khi mưa tạnh.'
    trigger=dict(phase='WEATHER_SELECTION',material='fertilizer')
    if mechanism:trigger['reasoning_predicate']='FERTILIZER_RAIN_LOSS_INFORMATION'
    source(catalog,'SPRAY_WEATHER_GUIDANCE',action=text,quote=text,trigger=trigger,
        source_scope_json={'operation_tasks':['FERTILIZATION']})
    packet=compile_work_answer(ChatRequest(question='Ngày mai tưới phân?',crop='ngo',crop_age_days=15,age_basis='DAS'),response,catalog)
    reason=next(a for a in packet['atoms'] if a['kind']=='WEATHER_REASON' and a['text']==text)
    assert (reason.get('presentation_role')=='weather_mechanism') is mechanism
    answer=render_work_answer(packet)
    heading='**Ảnh hưởng đến công việc**' if mechanism else '**Chọn giờ làm**'
    assert text in answer.split(heading+'\n\n')[1].split('\n\n**')[0]


@pytest.mark.parametrize('reverse',[False,True])
def test_combined_work_labels_follow_compiled_ownership_when_provider_reorders(setup,reverse):
    response,catalog=setup
    source(catalog,'WATERING_CHECK',quote='WATER SOURCE',action='WATER GUIDANCE')
    source(catalog,'SPRAY_WEATHER_GUIDANCE',quote='SPRAY SOURCE',action='SPRAY GUIDANCE',trigger={'material':'pesticide'})
    packet=compile_work_answer(ChatRequest(question='Ngày mai phun thuốc rồi tưới nước?',crop='ngo'),response,catalog)
    proposals=[a for a in packet['atoms'] if a['kind']=='RECOMMENDATION']
    assert packet['works']==['IRRIGATION','SPRAY'] and len(proposals)==2
    original=deepcopy(packet)
    order=[a['id'] for a in packet['atoms']]
    if reverse:
        indices=[order.index(a['id']) for a in proposals]
        order[indices[0]],order[indices[1]]=order[indices[1]],order[indices[0]]
    answer=render_work_answer(packet,order)
    for label,proposal in zip(['Tưới nước','Phun'],proposals):
        section=answer.split('**'+label+':** ',1)[1].split('\n\n',1)[0]
        assert section.startswith(proposal['text'])
    assert all(a['text'] in answer for a in packet['atoms']) and packet==original
    assert not packet['action_authorized']


def test_after_sowing_watering_cannot_serve_established_crop(setup):
    response,catalog=setup
    source(catalog,'WATERING_CHECK',trigger={'event':'after_sowing'},quote='Germination only')
    good=source(catalog,'WATERING_CHECK',quote='Ordinary watering')
    packet=compile_work_answer(ChatRequest(question='Ngày mai nên tưới nước không?',crop='ngo',crop_age_days=15,age_basis='DAS'),response,catalog)
    assert packet['selections'][0]['selected_row_id']==good['view_row_id']


@pytest.mark.parametrize('material,question',[('pesticide','Ngày mai phun thuốc sâu được không?'),('foliar_fertilizer','Ngày mai phun phân bón lá được không?')])
def test_material_source_and_label_cannot_cross(setup,material,question):
    response,catalog=setup
    for kind in ['pesticide','foliar_fertilizer']:
        source(catalog,'SPRAY_WEATHER_GUIDANCE',trigger={'material':kind},quote=kind+' weather')
        source(catalog,'PRODUCT_LABEL_DEPENDENCY',trigger={'material':kind},quote=kind+' label')
    packet=compile_work_answer(ChatRequest(question=question,crop='ngo'),response,catalog)
    assert packet['material']==material and all(s['quote'].startswith(material) for s in packet['sources'])


def test_weather_first_no_legacy_paragraph_and_complete_quotes(setup):
    response,catalog=setup
    source(catalog,'WATERING_CHECK',quote='Original quote preserved',preconditions_json=['SOURCE CONDITION'])
    packet=compile_work_answer(ChatRequest(question='Ngày mai tưới nước không?',crop='ngo'),response,catalog)
    answer=render_work_answer(packet)
    assert answer.startswith('Dự báo') and answer.index('Có thể cân nhắc tưới')<answer.index('SOFTWARE INSTRUCTION')
    assert '> Original quote preserved' in answer and 'SOURCE CONDITION' in answer
    assert '\n\n' in answer and '\\n' not in answer
    assert not packet['soil_input_required'] and not packet['action_authorized']


def test_omit_or_tamper_rejected(setup):
    response,catalog=setup
    source(catalog,'WATERING_CHECK')
    packet=compile_work_answer(ChatRequest(question='Ngày mai tưới nước không?',crop='ngo'),response,catalog)
    with pytest.raises(ValueError,match='OMITTED_OR_INVENTED'):render_work_answer(packet,['A1'])
    altered=deepcopy(packet);altered['atoms'][0]['text']='Invented facts'
    with pytest.raises(ValueError,match='PACKET_CHANGED'):render_work_answer(altered)


def test_compact_source_scope_keeps_literal_quotes_and_all_condition_owners(setup):
    response,catalog=setup
    source(catalog,'WATERING_CHECK',quote='Water quote',preconditions_json=['Same condition'],restrictions_json=['Same limit'])
    source(catalog,'SPRAY_WEATHER_GUIDANCE',trigger={'material':'pesticide'},quote='Spray quote',
        preconditions_json=['Same condition'],restrictions_json=['Same limit','Spray-only limit'])
    packet=compile_work_answer(ChatRequest(question='Ngày mai phun thuốc rồi tưới nước được không?',crop='ngo'),response,catalog)
    text=render_work_answer(packet)
    assert text.count('Same condition')==1 and text.count('Same limit')==1
    assert '- [1][2] Same condition. Same limit.' in text
    assert '- [2] Spray-only limit.' in text
    assert '> Water quote' in text and '> Spray quote' in text
    assert text.index('Có thể cân nhắc tưới')<text.index('**Lưu ý**')
    assert not packet['action_authorized']


def test_washoff_reason_is_merged_only_when_the_proposal_carries_it(setup):
    response,catalog=setup
    source(catalog,'FERTILIZATION',quote='Feeding source',trigger={'age_basis':'DAS','age_min_days':17,'age_max_days':20})
    source(catalog,'WEATHER_EFFECT',quote='Rain may wash fertilizer away',
        action='Mưa có thể làm phân bón bị cuốn trôi; tính đến thời tiết khi bố trí bón.',
        trigger={'phase':'WEATHER_SELECTION'},source_scope_json={'operation_tasks':['FERTILIZATION']})
    request=ChatRequest(question='Ngày mai tưới phân được không?',crop='ngo',crop_age_days=17,age_basis='DAS')
    ready=compile_work_answer(request,response,catalog)
    assert any('phân bị cuốn trôi' in a['text'] for a in ready['atoms'] if a['kind']=='RECOMMENDATION')
    assert not any('cuốn trôi' in a['text'] for a in ready['atoms'] if a['kind']=='WEATHER_REASON')
    assert any(s['quote']=='Rain may wash fertilizer away' for s in ready['sources'])
    early=compile_work_answer(request.model_copy(update={'crop_age_days':14}),response,catalog)
    assert any('cuốn trôi' in a['text'] for a in early['atoms'] if a['kind']=='WEATHER_REASON')


def test_drainage_instruction_is_not_repeated_but_its_condition_remains(setup):
    response,catalog=setup
    source(catalog,'DRAINAGE',crop='rau_muong',quote='Conditional drainage source',
        action='Nếu cần, giữ thông rãnh và kiểm tra khả năng thoát nước.')
    packet=compile_work_answer(ChatRequest(question='Ngày mai có cần tiêu nước không?',crop='rau_muong'),response,catalog)
    advice=[a for a in packet['atoms'] if a['kind'] in {'RECOMMENDATION','SOURCE_GUIDANCE'}]
    assert len(advice)==1 and advice[0]['text']=='Nếu cần, giữ thông rãnh và kiểm tra khả năng thoát nước.'
    assert not packet['action_authorized'] and 'sẽ úng' not in advice[0]['text']
    assert '> Conditional drainage source' in render_work_answer(packet)


def test_shade_only_drops_reviewed_planting_aside_not_the_full_source_quote(setup):
    response,catalog=setup
    aside='Có thể gieo trực tiếp hoặc dùng cây giống; rễ cọc dài khiến việc cấy khó khăn.'
    quote='Nguồn nêu bóng râm một phần. '+aside
    source(catalog,'SHADING',quote=quote,action='Chọn nơi mát hoặc bóng râm một phần. '+aside)
    packet=compile_work_answer(ChatRequest(question='Ngày mai cần che nắng không?',crop='ngo'),response,catalog)
    answer=render_work_answer(packet);body=answer.split('**Trích nguồn để đọc thêm**')[0]
    assert aside not in body and '> '+quote in answer
    assert 'Chọn nơi mát hoặc bóng râm một phần.' in body


def test_joint_work_presentation_pairs_instructions_without_losing_warnings(setup):
    response,catalog=setup
    source(catalog,'WATERING_CHECK',quote='Water source',action='Water instruction')
    source(catalog,'SPRAY_WEATHER_GUIDANCE',trigger={'material':'pesticide'},quote='Spray source',action='Spray instruction')
    packet=compile_work_answer(ChatRequest(question='Ngày mai phun thuốc rồi tưới nước được không?',crop='ngo'),response,catalog)
    text=render_work_answer(packet)
    assert '**Tưới nước:**' in text and '**Phun:**' in text
    assert text.index('**Tưới nước:**')<text.index('Water instruction')<text.index('**Phun:**')<text.index('Spray instruction')
    assert 'chưa xác nhận thứ tự hay khoảng chờ' in text


def test_corrupt_weather_and_information_only(setup):
    response,catalog=setup
    assert compile_work_answer(ChatRequest(question='Nhiệt độ thích hợp của ngò là bao nhiêu?',crop='ngo'),response,catalog) is None
    response.advisory_sections['hourly_primary_weather']['narrative']='changed'
    with pytest.raises(ValueError,match='CHECKED_HOURLY'):compile_work_answer(ChatRequest(question='Ngày mai tưới?',crop='ngo'),response,catalog)


def test_near_harvest_dominates_weather_opportunity(setup):
    response,catalog=setup
    source(catalog,'SPRAY_WEATHER_GUIDANCE',crop='xa_lach',trigger={'material':'pesticide'})
    source(catalog,'PRODUCT_LABEL_DEPENDENCY',crop='xa_lach',trigger={'material':'pesticide'},quote='PHI source')
    packet=compile_work_answer(ChatRequest(question='Ngày mai phun thuốc cho xà lách, hai ngày nữa thu hoạch thì sao?',crop='xa_lach'),response,catalog)
    lead=next(a for a in packet['atoms'] if a['kind']=='RECOMMENDATION')
    assert lead['text'].startswith('Chưa nên chốt phun') and 'cách ngày định phun 1 ngày' in lead['text']
    assert len(lead['citations'])==2 and not packet['action_authorized']


def test_harvest_age_is_reference_not_observed_maturity(setup):
    response,catalog=setup
    source(catalog,'HARVEST',crop='cai_cuc',trigger={'event':'planned_leaf_harvest'},quote='Harvest handling',action='Gentle handling')
    source(catalog,None,crop='cai_cuc',variable='harvest_age',age_min_days=30,age_max_days=40,age_basis='DAS',quote='30–40 days from sowing')
    packet=compile_work_answer(ChatRequest(question='Ngày mai có nên thu hoạch sớm không?',crop='cai_cuc',crop_age_days=30,age_basis='DAS'),response,catalog)
    text=render_work_answer(packet)
    assert '30–40 ngày sau gieo' in text and 'Cải cúc 31 ngày sau gieo' in text
    assert 'Có thể thu nếu cây thực tế đã đến độ thu' in text and 'không thu non chỉ để tránh mưa' in text.lower()
    assert 'Gentle handling' in text and '> Harvest handling' in text


def test_prospective_sowing_does_not_age_an_unplanted_crop(setup):
    response,catalog=setup
    source(catalog,'SOWING')
    packet=compile_work_answer(ChatRequest(question='Ngày mai có nên gieo ngò không?',crop='ngo',crop_age_days=0,age_basis='DAS'),response,catalog)
    assert packet['age_start'] is None and packet['age_end'] is None and packet['stage_context'] is None


def test_provider_cannot_hide_conditions_and_cache_does_not_recall(setup,tmp_path):
    import asyncio
    from app.services.agronomy.work_answer import arrange_work_answer
    response,catalog=setup;source(catalog,'WATERING_CHECK')
    packet=compile_work_answer(ChatRequest(question='Ngày mai tưới nước không?',crop='ngo'),response,catalog)
    calls=[]
    async def arrange(context):
        calls.append(context)
        return SimpleNamespace(reason_ids=[a['id'] for a in reversed(packet['atoms'])])
    client=SimpleNamespace(arrange_advisory=arrange,model_used='SOFTWARE_FAKE_NOT_GEMINI',attempt_log=[])
    answer,trace=asyncio.run(arrange_work_answer(packet,client=client,cache=tmp_path))
    assert answer.startswith('Dự báo') and trace['status']=='PROVIDER_ARRANGEMENT_VALIDATED'
    again,cached=asyncio.run(arrange_work_answer(packet,client=client,cache=tmp_path))
    assert again==answer and not cached['provider_called'] and len(calls)==1


def test_invalid_provider_order_is_explicit_source_fallback(setup,tmp_path):
    import asyncio
    from app.services.agronomy.work_answer import arrange_work_answer
    response,catalog=setup;source(catalog,'WATERING_CHECK')
    packet=compile_work_answer(ChatRequest(question='Ngày mai tưới nước không?',crop='ngo'),response,catalog)
    async def arrange(context):return SimpleNamespace(reason_ids=['A1'])
    client=SimpleNamespace(arrange_advisory=arrange,model_used='SOFTWARE_FAKE_NOT_GEMINI',attempt_log=[])
    answer,trace=asyncio.run(arrange_work_answer(packet,client=client,cache=tmp_path))
    assert trace['status']=='SOURCE_FALLBACK_NOT_GENERATION_SUCCESS' and answer==render_work_answer(packet)


@pytest.mark.parametrize('fails',[False,True])
def test_arrangement_attempts_exclude_prior_calls_and_survive_provider_failure(setup,tmp_path,fails):
    import asyncio
    from app.services.agronomy.work_answer import arrange_work_answer
    from app.services.llm.gemini import LLMUnavailableError
    response,catalog=setup;source(catalog,'WATERING_CHECK')
    packet=compile_work_answer(ChatRequest(question='Ngày mai tưới nước không?',crop='ngo'),response,catalog)
    prior=dict(model='PRIOR_UNDERSTANDING',status='RESPONDED')
    client=SimpleNamespace(model_used='SOFTWARE_FAKE_NOT_GEMINI',attempt_log=[prior])
    expected=[dict(model='ARRANGE_PRIMARY',status='FAILED',category='timeout')]
    async def arrange(context):
        client.attempt_log.extend(deepcopy(expected))
        if fails:raise LLMUnavailableError('do not publish provider exception text',code='LLM_TIMEOUT')
        client.attempt_log.append(dict(model='ARRANGE_FALLBACK',status='RESPONDED'))
        return SimpleNamespace(reason_ids=[a['id'] for a in packet['atoms']])
    client.arrange_advisory=arrange
    answer,trace=asyncio.run(arrange_work_answer(packet,client=client,cache=tmp_path))
    assert trace['attempt_log_available'] and trace['attempt_log_scope']=='ARRANGEMENT_CALL_ONLY'
    assert prior not in trace['attempt_log']
    assert trace['attempt_log']==expected+([] if fails else [dict(model='ARRANGE_FALLBACK',status='RESPONDED')])
    assert trace['status']==('SOURCE_FALLBACK_NOT_GENERATION_SUCCESS' if fails else 'PROVIDER_ARRANGEMENT_VALIDATED')
    if fails:assert trace['error_code']=='LLM_TIMEOUT' and 'do not publish' not in str(trace)
    client.attempt_log[-1]['status']='CLIENT_MUTATED_AFTER_CALL'
    assert trace['attempt_log'][0]['status']=='FAILED'
    again,cached=asyncio.run(arrange_work_answer(packet,client=client,cache=tmp_path))
    assert again==answer and not cached['provider_called'] and cached['cache_hit']
    assert cached['attempt_log']==trace['attempt_log']


def test_provider_without_attempt_instrumentation_reports_unknown_not_zero(setup,tmp_path):
    import asyncio
    from app.services.agronomy.work_answer import arrange_work_answer
    response,catalog=setup;source(catalog,'WATERING_CHECK')
    packet=compile_work_answer(ChatRequest(question='Ngày mai tưới nước không?',crop='ngo'),response,catalog)
    async def arrange(context):raise RuntimeError('provider has no instrumentation')
    _,trace=asyncio.run(arrange_work_answer(packet,client=SimpleNamespace(arrange_advisory=arrange),cache=tmp_path))
    assert trace['attempt_log'] is None and not trace['attempt_log_available']


def test_slow_arrangement_has_total_deadline_and_keeps_checked_answer(setup,tmp_path):
    import asyncio,json
    from app.services.agronomy.work_answer import arrange_work_answer,render_work_answer
    response,catalog=setup;source(catalog,'WATERING_CHECK')
    packet=compile_work_answer(ChatRequest(question='Ngày mai tưới nước không?',crop='ngo'),response,catalog)
    client=SimpleNamespace(attempt_log=[],cancelled=False)
    async def arrange(context):
        client.attempt_log.append(dict(model='INFLIGHT',status='STARTED'))
        try:await asyncio.sleep(10)
        finally:client.cancelled=True
    client.arrange_advisory=arrange
    answer,trace=asyncio.run(arrange_work_answer(packet,client=client,cache=tmp_path,timeout_seconds=0.01))
    assert client.cancelled and answer==render_work_answer(packet)
    assert trace['status']=='SOURCE_FALLBACK_NOT_GENERATION_SUCCESS'
    assert trace['deadline_exceeded'] and trace['error_code']=='LLM_TIMEOUT'
    assert trace['attempt_log']==[dict(model='INFLIGHT',status='STARTED')]
    saved=json.loads((tmp_path/packet['packet_sha256']/'result.json').read_text(encoding='utf8'))
    assert saved['status']=='PROVIDER_DEADLINE_SOURCE_FALLBACK'
    again,cached=asyncio.run(arrange_work_answer(packet,client=client,cache=tmp_path,timeout_seconds=0.01))
    assert again==answer and not cached['provider_called'] and len(client.attempt_log)==1
    assert all(a['text'] in answer for a in packet['atoms'])


def test_cancelled_arrangement_preserves_inflight_attempt_without_hidden_retry(setup,tmp_path):
    import asyncio,json
    from app.services.agronomy.work_answer import arrange_work_answer
    response,catalog=setup;source(catalog,'WATERING_CHECK')
    packet=compile_work_answer(ChatRequest(question='Ngày mai tưới nước không?',crop='ngo'),response,catalog)
    client=SimpleNamespace(attempt_log=[])
    async def arrange(context):
        client.attempt_log.append(dict(model='INFLIGHT',status='STARTED'))
        raise asyncio.CancelledError()
    client.arrange_advisory=arrange
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(arrange_work_answer(packet,client=client,cache=tmp_path))
    saved=json.loads((tmp_path/packet['packet_sha256']/'result.json').read_text(encoding='utf8'))
    assert saved['status']=='PROVIDER_CANCELLED' and saved['attempt_log'][0]['status']=='STARTED'
    _,cached=asyncio.run(arrange_work_answer(packet,client=client,cache=tmp_path))
    assert not cached['provider_called'] and len(client.attempt_log)==1
    assert cached['status']=='SOURCE_FALLBACK_NOT_GENERATION_SUCCESS'


@pytest.fixture
def environment_catalog(setup):
    import json
    from pathlib import Path
    response,catalog=setup
    catalog['environment_relations']=json.loads((Path(__file__).resolve().parents[1]/
        'configs/rag_sources/work_advice_reference_enrichment_v2.json').read_text(encoding='utf8'))['environment_relations']
    return response,catalog


def update_points(response,points):
    weather=response.advisory_sections['hourly_primary_weather']
    weather['checked_hourly']['point_samples']=points
    weather['packet_sha256']=digest({k:v for k,v in weather.items() if k!='packet_sha256'})


@pytest.mark.parametrize('temperature,question,care_expected',[
    (31,'Ngày mai tưới nước?',True),(30,'Ngày mai tưới nước?',False),
    (20,'Ngày mai tưới nước?',False),(31,'Ngày mai bón phân?',False),
    (31,'Ngày mai phun thuốc sâu?',False)])
def test_warm_crop_water_care_is_relevant_conditional_guidance_not_dose(environment_catalog,temperature,question,care_expected):
    response,catalog=environment_catalog
    catalog['references']=[dict(crop='ngo',metric='AIR_TEMPERATURE',lower='10',upper='30',
        quote='SOFTWARE TEMPERATURE RANGE NOT AGRONOMIC GOLD',url='https://example.test/range',
        parent_comparison_sha256='fixture-temperature')]
    points=response.advisory_sections['hourly_primary_weather']['checked_hourly']['point_samples']
    update_points(response,[dict(p,temperature_c=temperature) for p in points])
    source(catalog,'WATERING_CHECK')
    packet=compile_work_answer(ChatRequest(question=question,crop='ngo'),response,catalog)
    care=packet['environment_relations'].get('conditional_water_care')
    assert bool(care)==care_expected
    answer=render_work_answer(packet)
    assert 'Các số so sánh này chưa cho biết' not in answer
    if care_expected:
        assert care['conditional_only'] and not care['drought_observed'] and care['irrigation_dose'] is None
        assert 'Khi cây thiếu nước, nên tưới bổ sung' in answer
        assert any(s['source_id']=='vegetable_water_care' and s['conditions'] for s in packet['sources'])
    assert not packet['action_authorized'] and not packet['soil_input_required']


def test_wind_meaning_and_crop_temperature_are_in_main_reasoning(setup):
    response,catalog=setup;source(catalog,'WATERING_CHECK')
    packet=compile_work_answer(ChatRequest(question='Ngày mai tưới nước?',crop='ngo',crop_age_days=15),response,catalog)
    packet['atoms'].extend([
        dict(id='wind-meaning',kind='WEATHER',text='WIND MEANING',citations=[],presentation_role='weather_wind'),
        dict(id='crop-meaning',kind='CROP_REFERENCE',text='CROP TEMPERATURE DIFFERENCE',citations=[])])
    packet['packet_sha256']=digest({k:v for k,v in packet.items() if k!='packet_sha256'})
    answer=render_work_answer(packet)
    assert answer.index('WIND MEANING')<answer.index('Có thể cân nhắc tưới')<answer.index('CROP TEMPERATURE DIFFERENCE')


def test_fertilizer_constraint_does_not_borrow_harvest_handling_but_retains_cutoff(setup):
    response,catalog=setup
    source(catalog,'FERTILIZATION',quote='Fertilizer schedule')
    source(catalog,'HARVEST',quote='Pick gently',action='UNRELATED HARVEST HANDLING',
        trigger={'event':'planned_leaf_harvest'})
    cutoff=source(catalog,'FERTILIZATION',quote='Stop nitrogen before harvest',
        trigger={'event':'pre_harvest','days_to_harvest':7})
    packet=compile_work_answer(ChatRequest(question='Ngày mai tưới phân không?',crop='ngo'),response,catalog)
    answer=render_work_answer(packet)
    assert 'UNRELATED HARVEST HANDLING' not in answer and 'Pick gently' not in answer
    assert 'ngừng bón đạm ít nhất 7 ngày' in answer
    assert any(s['quote']==cutoff['source_statement'] for s in packet['sources'])


@pytest.mark.parametrize('material',['pesticide','foliar_fertilizer'])
def test_spray_options_keep_intermediate_hours_and_all_weather_tradeoffs(setup,material):
    from app.services.agronomy.work_feasibility import compare_hourly_spray_options
    response,catalog=setup;w=response.advisory_sections['hourly_primary_weather']
    ps=deepcopy(w['checked_hourly']['intervals'][:6])
    for i,p in enumerate(ps[:5]):
        p.update(rain_mm=0,temperature_c=30-i,rh_percent=70+i,wind_m_s=5-i/2,
            gust_m_s=9-i,incoming_shortwave_mean_w_m2=500-i*100)
    ps[-1]['rain_mm']=1;w['checked_hourly']['intervals']=ps
    w['packet_sha256']=digest({k:v for k,v in w.items() if k!='packet_sha256'})
    source(catalog,'SPRAY_WEATHER_GUIDANCE',trigger={'material':material})
    question='Ngày mai phun thuốc?' if material=='pesticide' else 'Ngày mai phun phân bón lá?'
    packet=compile_work_answer(ChatRequest(question=question,crop='ngo'),response,catalog)
    checked=packet['spray_rain_availability'];summary=checked['presentation']
    assert checked['candidates']==compare_hourly_spray_options(w)['candidates']
    assert summary['shown_starts']==[p['start'] for p in ps[:4]]
    assert summary['product_rainfast_hours'] is None and not summary['action_authorized']
    answer=render_work_answer(packet)
    intermediate='28°C; ẩm 72%; gió 4 m/s (giật 7); bức xạ 300 W/m²; còn 2 giờ ráo'
    assert intermediate not in answer
    assert any(intermediate in a['text'] for e in packet['presentation_edits']
        if e['kind']=='SAME_TWO_COMPARED_SPRAY_OPTIONS' for a in e['original_atoms'])
    assert 'mát hơn 3°C' in answer and 'gió giật nhẹ hơn' in answer
    assert 'bức xạ thấp hơn' in answer
    assert answer.count('mát hơn 3°C')==1
    assert answer.index('mát hơn 3°C') < answer.index('**Chọn giờ làm**')
    from decimal import Decimal
    tradeoff=packet['spray_rain_availability']['presentation']['tradeoff']
    assert Decimal(tradeoff['differences']['gust_m_s'])==-3
    assert Decimal(tradeoff['differences']['incoming_shortwave_mean_w_m2'])==-300
    assert 'tốt nhất' not in answer and 'nắng gắt' not in answer
    assert '| ---' not in answer  # Native chat supports text/links, not Markdown tables.


@pytest.mark.parametrize('crop',['cai_xanh','cai_cuc','xa_lach','rau_muong'])
def test_sowing_method_source_does_not_invent_a_drainage_premise(setup,crop):
    response,catalog=setup
    source(catalog,'SOWING',crop=crop,quote='Reviewed sowing method',action='Prepare and sow by the reviewed method.')
    packet=compile_work_answer(ChatRequest(question='Ngày mai có nên gieo không?',crop=crop),response,catalog)
    advice=next(a['text'] for a in packet['atoms'] if a['kind']=='RECOMMENDATION')
    assert 'chuẩn bị gieo theo hướng dẫn' in advice
    assert 'úng' not in advice and 'thoát nước' not in advice


def test_sowing_retains_the_reviewed_same_source_waterlogging_relation(setup):
    response,catalog=setup
    quote='Reviewed waterlogging susceptibility and drainage preparation.'
    source(catalog,'SOWING',quote=quote)
    catalog['predicates']=[dict(predicate='WATERLOGGING_SUSCEPTIBILITY',crops=['ngo'],source_statement=quote)]
    packet=compile_work_answer(ChatRequest(question='Ngày mai có nên gieo không?',crop='ngo'),response,catalog)
    assert 'lưu ý thoát nước' in next(a['text'] for a in packet['atoms'] if a['kind']=='RECOMMENDATION')


@pytest.mark.parametrize('system,goal,linked',[
    ('upland','leaf',True),('aquatic','leaf',False),('upland','seed',False)])
def test_separate_sowing_risk_preserves_method_and_requires_compatible_scope(setup,system,goal,linked):
    response,catalog=setup
    source(catalog,'SOWING',crop='cai_cuc',quote='Reviewed sowing method',action='Retained sowing method.')
    catalog['predicates']=[dict(rule_id='risk-crown-daisy',predicate='WATERLOGGING_SUSCEPTIBILITY',
        crops=['cai_cuc'],source_role='WORK_RISK_PREMISE',production_system='upland',production_goal='leaf',
        source_statement='Independent reviewed drainage premise.',source_url='https://example.test/drainage',
        source_title='Drainage source',source_proof=dict(document_sha256='document',quote_sha256='quote',page=42),
        conditions=['Observation required'],restrictions=['Not a forecast of flooding'])]
    packet=compile_work_answer(ChatRequest(question='Ngày mai có nên gieo không?',crop='cai_cuc',
        production_system=system,production_goal=goal),response,catalog)
    advice=next(a for a in packet['atoms'] if a['kind']=='RECOMMENDATION')
    assert ('chuẩn bị đường thoát nước' in advice['text'])==linked
    assert any(a['text']=='Retained sowing method.' for a in packet['atoms'])
    assert packet['selections'][0]['selected_row_id']==catalog['rows'][0]['row']['view_row_id']
    risk=[s for s in packet['sources'] if s['source_id']=='risk-crown-daisy']
    assert bool(risk)==linked
    if linked:
        assert risk[0]['citation'] in advice['citations']
        assert risk[0]['url']=='https://example.test/drainage#page=42'
        assert risk[0]['conditions']==['Observation required']
        assert risk[0]['restrictions']==['Not a forecast of flooding']


@pytest.mark.parametrize('reviewed',[False,True])
def test_reviewed_conditional_drainage_is_not_moved_before_rain(setup,reviewed):
    response,catalog=setup
    source(catalog,'DRAINAGE',crop='xa_lach',quote='Drain ponded rainwater promptly.',
        action='Nếu mưa làm đọng nước, khơi thông đường thoát.',trigger={'phase':'PRIMARY_WORK'})
    catalog['rows'][0]['row']['supplemental_reviewed']=reviewed
    packet=compile_work_answer(ChatRequest(question='Ngày mai có cần tiêu nước?',crop='xa_lach'),response,catalog)
    advice=next(a['text'] for a in packet['atoms'] if a['kind']=='RECOMMENDATION')
    assert advice=='Nếu mưa làm đọng nước, khơi thông đường thoát.'


def test_three_layer_reading_points_to_real_atoms_and_does_not_claim_sunlight_threshold(environment_catalog):
    response,catalog=environment_catalog;source(catalog,'WATERING_CHECK')
    catalog['references']=[dict(crop='ngo',metric='AIR_TEMPERATURE',lower='10',upper='22',
        quote='SOFTWARE 10–22 RANGE',url='https://example.test/source',parent_comparison_sha256='fixture')]
    packet=compile_work_answer(ChatRequest(question='Ngày mai tưới nước?',crop='ngo',crop_age_days=15),response,catalog)
    answer=render_work_answer(packet);layers=packet['three_layer_reading']
    assert 'Với ngò rí, có lúc trời nóng hơn khoảng nhiệt độ phù hợp trong tài liệu' in answer
    assert packet['crop_environment_meanings'][0]['position']=='ABOVE'
    assert packet['crop_environment_meanings'][0]['comparison_sha256']==digest(packet['environment_comparisons'][0])
    assert 'gay gắt' not in answer and layers['layer1_weather']['sunlight_severity']['status']=='NOT_AVAILABLE'
    assert not layers['layer1_weather']['sunlight_severity']['inferred_from_temperature']
    ids=[a['id'] for a in packet['atoms']]
    assert len(ids)==len(set(ids))
    assert all(id in ids for layer in layers.values() for id in layer['atom_ids'])
    assert layers['layer2_crop']['comparison_hashes']==[digest(c) for c in packet['environment_comparisons']]
    assert not layers['layer3_work']['action_authorized'] and not packet['soil_input_required']


def test_source_stage_qualifier_applies_to_relative_temperature_judgment(stage_catalog):
    response,catalog=stage_catalog
    packet=compile_work_answer(ChatRequest(question='Ngày mai tưới nước?',crop='xa_lach',crop_age_days=30,
        age_basis='DAS',growth_stage='VEGETATIVE_GROWTH',production_system='upland'),response,catalog)
    judgments=[a['text'] for a in packet['atoms'] if a['kind']=='CROP_REFERENCE']
    assert any(a.startswith('Nếu cây đang phát triển thân lá, có lúc trời nóng hơn') for a in judgments)
    assert not any(a.startswith('Với xà lách, có lúc trời nóng hơn') for a in judgments)


@pytest.mark.parametrize('temperature,rh,fired',[(26,39,True),(25,39,False),(26,40,False),(25,40,False)])
def test_spray_joint_source_boundaries(environment_catalog,temperature,rh,fired):
    response,catalog=environment_catalog
    points=response.advisory_sections['hourly_primary_weather']['checked_hourly']['point_samples']
    update_points(response,[dict(p,temperature_c=temperature,rh_percent=rh) for p in points])
    source(catalog,'SPRAY_WEATHER_GUIDANCE',trigger={'material':'pesticide'})
    packet=compile_work_answer(ChatRequest(question='Ngày mai phun thuốc sâu được không?',crop='ngo'),response,catalog)
    assert bool(packet['environment_relations']['applied'].count('SAME_INSTANT_T_RH_PESTICIDE_DRIFT'))==fired
    assert not packet['action_authorized']
    if fired:
        assert 'nên tránh phun' in render_work_answer(packet)
        assert any(s['source_id']=='spray_drift' and 'rapid evaporation' in s['quote'] for s in packet['sources'])


def test_spray_cannot_pair_extremes_at_different_hours(environment_catalog):
    response,catalog=environment_catalog
    points=response.advisory_sections['hourly_primary_weather']['checked_hourly']['point_samples']
    update_points(response,[dict(points[0],temperature_c=34,rh_percent=80),dict(points[1],temperature_c=20,rh_percent=30)])
    packet=compile_work_answer(ChatRequest(question='Ngày mai phun thuốc sâu?',crop='ngo'),response,catalog)
    assert packet['environment_relations']['spray_hot_dry_status']=='ABSENT_AT_SAMPLED_POINTS'
    assert not any(s['source_id']=='spray_drift' for s in packet['sources'])


def test_pesticide_joint_limit_does_not_become_foliar_or_water_limit(environment_catalog):
    response,catalog=environment_catalog
    points=response.advisory_sections['hourly_primary_weather']['checked_hourly']['point_samples']
    update_points(response,[dict(p,temperature_c=34,rh_percent=30) for p in points])
    for question in ['Ngày mai phun phân bón lá?', 'Ngày mai phun nước?']:
        packet=compile_work_answer(ChatRequest(question=question,crop='ngo'),response,catalog)
        assert not any(s['source_id']=='spray_drift' for s in packet['sources'])


def test_adverse_pesticide_instants_not_listed_as_opportunities(environment_catalog):
    response,catalog=environment_catalog
    points=response.advisory_sections['hourly_primary_weather']['checked_hourly']['point_samples']
    update_points(response,[dict(p,temperature_c=34,rh_percent=30) for p in points])
    source(catalog,'SPRAY_WEATHER_GUIDANCE',trigger={'material':'pesticide'})
    packet=compile_work_answer(ChatRequest(question='Ngày mai phun thuốc sâu?',crop='ngo'),response,catalog)
    assert not any(a['text'].startswith('Khung không mưa có ánh sáng') for a in packet['atoms'])
    assert next(a['text'] for a in packet['atoms'] if a['kind']=='RECOMMENDATION').startswith('Tránh các mốc nóng–khô')


def test_environment_limits_cannot_drift_from_source(environment_catalog):
    response,catalog=environment_catalog
    catalog['environment_relations']['spray_evaporation']['temperature_above_c']=30
    with pytest.raises(ValueError,match='LIMIT_DIFFERS_FROM_SOURCE'):
        compile_work_answer(ChatRequest(question='Ngày mai phun thuốc sâu?',crop='ngo'),response,catalog)


@pytest.mark.parametrize('question,crop,expected',[
    ('Ngày mai tưới nước?','ngo','JOINT_WEATHER_NOT_IRRIGATION_DOSE'),
    ('Ngày mai cần che nắng?','ngo',None),
    ('Ngày mai cấy xà lách?','xa_lach','CONDITIONAL_POST_TRANSPLANT_HEAT_CARE')])
def test_environment_relations_remain_work_specific(environment_catalog,question,crop,expected):
    response,catalog=environment_catalog
    packet=compile_work_answer(ChatRequest(question=question,crop=crop),response,catalog)
    if expected:assert expected in packet['environment_relations']['applied']
    else:
        assert 'JOINT_WEATHER_NOT_IRRIGATION_DOSE' not in packet['environment_relations']['applied']
        assert not any('nhiệt độ cao riêng lẻ' in a['text'] for a in packet['atoms'])
    assert packet['stage_context'] is None and not packet['soil_input_required']
    if crop=='xa_lach':assert 'Nếu sau cấy gặp nắng nóng' in render_work_answer(packet)


def test_duplicate_or_invalid_hourly_operands_rejected(environment_catalog):
    response,catalog=environment_catalog
    points=response.advisory_sections['hourly_primary_weather']['checked_hourly']['point_samples']
    update_points(response,[points[0],points[0]])
    with pytest.raises(ValueError,match='AMBIGUOUS_WORK_ENVIRONMENT_POINT'):
        compile_work_answer(ChatRequest(question='Ngày mai phun thuốc sâu?',crop='ngo'),response,catalog)
    update_points(response,[dict(points[0],rh_percent=101)])
    with pytest.raises(ValueError,match='INVALID_HOURLY_RELATION_RH'):
        compile_work_answer(ChatRequest(question='Ngày mai phun thuốc sâu?',crop='ngo'),response,catalog)


def test_joint_spray_check_uses_interval_endpoint_not_start(environment_catalog):
    response,catalog=environment_catalog
    weather=response.advisory_sections['hourly_primary_weather']
    weather['checked_hourly']['intervals']=[dict(weather['checked_hourly']['intervals'][6],
        rain_mm=0,temperature_c=34,rh_percent=30,incoming_shortwave_mean_w_m2=100)]
    update_points(response,[dict(valid_time=weather['checked_hourly']['intervals'][0]['end'],
        temperature_c=34,rh_percent=30,wind_m_s=1)])
    packet=compile_work_answer(ChatRequest(question='Ngày mai phun thuốc sâu?',crop='ngo'),response,catalog)
    assert not any(a['text'].startswith('Khung không mưa có ánh sáng') for a in packet['atoms'])


@pytest.mark.parametrize('speed,label',[(0,'lặng gió'),(.6,'gió rất nhẹ'),(2,'gió nhẹ')])
def test_low_wind_source_bands_are_numeric_analogies_not_spray_permission(environment_catalog,speed,label):
    response,catalog=environment_catalog
    points=response.advisory_sections['hourly_primary_weather']['checked_hourly']['point_samples']
    update_points(response,[dict(p,wind_m_s=speed) for p in points])
    packet=compile_work_answer(ChatRequest(question='Ngày mai phun thuốc sâu?',crop='ngo'),response,catalog)
    wind=packet['environment_relations']['wind_magnitude_analogies']
    assert wind and all(p['formal_wind_class'] is None and not p['product_limit_checked'] for p in wind)
    assert any(label in a['text'] and 'nhãn' in a['text'] for a in packet['atoms'])
    assert not packet['action_authorized']


@pytest.fixture
def stage_catalog(setup):
    """Synthetic phenology/date fixtures; real reviewed value spans, no gold labels."""
    import json
    from pathlib import Path
    from app.services.agronomy.weather_reference import normalize_stage_environment_profile
    response,catalog=setup
    reviewed=json.loads((Path(__file__).resolve().parents[1]/'configs/rag_sources/crop_stage_environment_reviews_v1.json').read_text(encoding='utf8'))
    catalog['stage_environment_references']=[]
    for p in reviewed['environment_profiles']:
        p=deepcopy(p)
        if p.get('required_stage_fact_id'):p['required_stage_fact_id']='fixture-stage'
        catalog['stage_environment_references'].append(normalize_stage_environment_profile(p))
    catalog['stages']=[dict(fact_id='fixture-stage',crop_id='cai_xanh',record_kind='PHENOLOGY_OBSERVATION',
        production_system='upland',review_status='SYNTHETIC_SOFTWARE_FIXTURE_NOT_GOLD',
        fact_payload=dict(production_goal='leaf',stage_interval_supported=False,lifecycle_observations=[dict(
            age_basis='DAT',age_min_days=7,age_max_days=10,stage_estimate_code='VEGETATIVE_GROWTH',planting_method='transplant')]),
        evidence_id='fixture-evidence',source_id='fixture-source',source_version_id='fixture-version',
        source_title='Software fixture',source_url='https://example.org/stage',locator={},content_hash='0'*64,
        source_excerpt='SYNTHETIC STAGE OBSERVATION, NOT AGRONOMIC EVIDENCE',source_aliases=[],version_aliases=[],
        evidence_aliases=[],fact_aliases=[],reference_context_only=True,source_context='SYNTHETIC OBSERVATION CONTEXT')]
    return response,catalog


def test_reviewed_general_environment_links_bind_exact_stage_evidence():
    from pathlib import Path
    import json
    from app.services.agronomy.weather_reference import normalize_stage_environment_profile,validate_stage_environment_links
    root=Path(__file__).resolve().parents[1]
    review=json.loads((root/'configs/rag_sources/crop_stage_environment_reviews_v1.json').read_text(encoding='utf8'))
    profiles=[normalize_stage_environment_profile(p) for p in review['environment_profiles'] if p.get('stage_link')]
    records=json.loads((root/'.runtime/work_advice_v11/catalog.json').read_text(encoding='utf8'))['stages']
    assert {p['id'] for p in profiles}=={
        'hungyen-cai-cuc-seedling-protocol-temperature',
        'danang-rau-muong-general-temperature-linked-prosea-branching',
        'hungyen-lettuce-seedling-protocol-temperature','hungyen-lettuce-seedling-protocol-air-rh'}
    assert validate_stage_environment_links(profiles,records)
    bad=deepcopy(profiles);bad[1]['crop']='ngo'
    with pytest.raises(ValueError,match='SCOPE_MISMATCH'):validate_stage_environment_links(bad,records)
    bad=deepcopy(profiles);bad[0]['stage_link']['quote_sha256']='0'*64
    with pytest.raises(ValueError,match='EVIDENCE_CHANGED'):validate_stage_environment_links(bad,records)
    bad=deepcopy(profiles);bad[0]['source']['document_sha256']='0'*64
    with pytest.raises(ValueError,match='DOCUMENT_MISMATCH'):validate_stage_environment_links(bad,records)


def test_linked_lettuce_reference_keeps_general_scope_and_rejects_care_dates():
    import json
    from pathlib import Path
    from app.services.agronomy.weather_reference import normalize_stage_environment_profile,validate_stage_environment_links,select_stage_environment_references
    root=Path(__file__).resolve().parents[1]
    reviewed=json.loads((root/'configs/rag_sources/crop_stage_environment_reviews_v1.json').read_text(encoding='utf8'))
    profiles=[normalize_stage_environment_profile(p) for p in reviewed['environment_profiles'] if p['id'].startswith('hungyen-lettuce-seedling')]
    records=json.loads((root/'.runtime/work_advice_v11/catalog.json').read_text(encoding='utf8'))['stages']
    assert len(profiles)==2 and validate_stage_environment_links(profiles,records)
    fid=profiles[0]['required_stage_fact_id']
    stage=dict(status='RESOLVED',stage_code='SEEDLING',fact_ids=[fid])
    request=ChatRequest(question='Có nên cấy xà lách?',crop='xa_lach',production_system='upland',production_goal='leaf')
    selected=select_stage_environment_references(request,stage,stage,profiles)['selected']
    assert len(selected)==2 and all(p['profile']['scope']=='PROTOCOL_GENERAL_INHERITED' for p in selected)
    assert next(p for p in profiles if p['metric']=='AIR_TEMPERATURE')['upper']=='25'
    assert not select_stage_environment_references(request,stage,dict(stage,fact_ids=[]),profiles)['selected']
    assert not select_stage_environment_references(request,dict(status='MISSING_EVIDENCE'),stage,profiles)['selected']
    bad=deepcopy(records);next(r for r in bad if r['fact_id']==fid)['record_kind']='CARE_ACTION'
    with pytest.raises(ValueError,match='NOT_STAGE_OBSERVATION'):validate_stage_environment_links(profiles,bad)


def test_profile_units_at_both_bounds_and_visual_ocr_units_require_real_review():
    from app.services.agronomy.weather_reference import normalize_stage_environment_profile
    def profile(quote,lo,hi,**extra):
        import hashlib
        return dict(stage='SEEDLING',scope='STAGE_ENVIRONMENT_REFERENCE',metric='AIR_TEMPERATURE',
            source_lower=lo,source_upper=hi,source_unit='degC',value_quote=quote,
            source=dict(quote=quote,quote_sha256=hashlib.sha256(quote.encode()).hexdigest()),**extra)
    assert normalize_stage_environment_profile(profile('15°C-20°C','15','20'))['upper']=='20'
    p=profile('25 - 30oC','25','30',source_unit_lexeme='oC')
    with pytest.raises(ValueError,match='UNIT_REVIEW_REQUIRED'):normalize_stage_environment_profile(p)
    p['unit_visual_review']={'path':'fixture.png','sha256':'fixture; builder verifies actual image'}
    assert normalize_stage_environment_profile(p)['lower']=='25'
    p['source_upper']='35'
    with pytest.raises(ValueError,match='BOUND_DIFFERS_FROM_QUOTE'):normalize_stage_environment_profile(p)


def test_transplant_age_stage_environment_chain_is_reference_only(stage_catalog):
    response,catalog=stage_catalog
    request=ChatRequest(question='Ngày mai có nên tưới nước?',crop='cai_xanh',crop_age_days=8,age_basis='DAT',production_system='upland')
    packet=compile_work_answer(request,response,catalog)
    assert packet['age_start']==9 and packet['stage_context']['stage_code']=='VEGETATIVE_GROWTH'
    assert packet['stage_context']['confidence']=='SOURCE_OBSERVATION_ONLY' and packet['stage_context']['age_interval'] is None
    assert not packet['stage_context']['applied_to_retrieval']
    assert len(packet['stage_environment_selection']['selected'])==2
    rh=next(c for c in packet['environment_comparisons'] if c['reference']['metric']=='AIR_RH')
    assert rh['above_upper']=='5' and '5 điểm phần trăm' in render_work_answer(packet)
    references=' '.join(a['text'] for a in packet['atoms'] if a['kind']=='CROP_REFERENCE')
    assert 'cận' not in references and 'tham chiếu' not in references
    assert 'Nếu cây đang' in references
    assert 'Các số so sánh này chưa cho biết' not in references
    assert all('NOT_STRESS_OR_PERMISSION' in c['meaning'] for c in packet['environment_comparisons'])
    assert not packet['action_authorized'] and not packet['soil_input_required']


def test_sowing_age_cannot_be_converted_to_transplant_age(stage_catalog):
    response,catalog=stage_catalog
    packet=compile_work_answer(ChatRequest(question='Ngày mai nên tưới?',crop='cai_xanh',crop_age_days=8,age_basis='DAS',production_system='upland'),response,catalog)
    assert packet['stage_context']['status']=='MISSING_EVIDENCE'
    assert not packet['stage_environment_selection']['selected']


def test_stage_must_cover_whole_forecast_window(stage_catalog):
    response,catalog=stage_catalog;weather=response.advisory_sections['hourly_primary_weather']
    weather['requested_end']=(datetime.fromisoformat(weather['requested_end'])+timedelta(days=2)).isoformat()
    weather['packet_sha256']=digest({k:v for k,v in weather.items() if k!='packet_sha256'})
    packet=compile_work_answer(ChatRequest(question='Cần tưới trong các ngày tới?',crop='cai_xanh',crop_age_days=8,age_basis='DAT',production_system='upland'),response,catalog)
    assert packet['stage_context']['status']=='RESOLVED' and packet['stage_context_end']['status']=='MISSING_EVIDENCE'
    assert not packet['stage_environment_selection']['selected']


def test_reported_stage_conflict_does_not_select_climate_profile(stage_catalog):
    response,catalog=stage_catalog
    packet=compile_work_answer(ChatRequest(question='Ngày mai cần tưới?',crop='cai_xanh',crop_age_days=8,age_basis='DAT',growth_stage='SEEDLING',production_system='upland'),response,catalog)
    assert packet['stage_context']['status']=='OBSERVATION_CONFLICT'
    assert not packet['stage_environment_selection']['selected']


def test_stage_fahrenheit_conversion_and_general_fallback_trace(stage_catalog):
    response,catalog=stage_catalog
    catalog['references']=[dict(crop='xa_lach',metric='AIR_TEMPERATURE',lower='8',upper='25',
        quote='SOFTWARE GENERAL SOURCE',url='https://example.org/general',parent_comparison_sha256='fixture-general')]
    packet=compile_work_answer(ChatRequest(question='Ngày mai nên tưới?',crop='xa_lach',crop_age_days=30,age_basis='DAS',growth_stage='VEGETATIVE_GROWTH',production_system='upland'),response,catalog)
    selected=packet['stage_environment_selection']
    assert len(selected['selected'])==2 and selected['binding']=='REPORTED_STAGE_CONDITIONAL'
    assert len(selected['general_fallbacks_retained_in_trace'])==1
    t=next(c for c in packet['environment_comparisons'] if c['reference']['metric']=='AIR_TEMPERATURE')
    assert t['lower'].startswith('15.555') and t['upper'].startswith('18.333')
    assert len(packet['environment_comparisons'])==2 and not selected['actual_stage_confirmed']


@pytest.mark.parametrize('crop,system,goal',[('ngo','upland','leaf'),('cai_cuc','upland','leaf'),
    ('rau_muong','upland','leaf'),('cai_xanh','hydroponic','leaf'),('cai_xanh','upland','seed')])
def test_stage_environment_scope_cannot_spread_to_other_crops_or_systems(stage_catalog,crop,system,goal):
    response,catalog=stage_catalog
    packet=compile_work_answer(ChatRequest(question='Ngày mai cần tưới?',crop=crop,crop_age_days=8,age_basis='DAT',
        production_system=system,production_goal=goal,growth_stage='VEGETATIVE_GROWTH'),response,catalog)
    assert not packet['stage_environment_selection']['selected']


def test_protocol_general_temperature_requires_its_own_stage_source(stage_catalog):
    response,catalog=stage_catalog
    packet=compile_work_answer(ChatRequest(question='Ngày mai tưới nước?',crop='cai_xanh',crop_age_days=20,age_basis='DAS',growth_stage='VEGETATIVE_GROWTH',production_system='upland'),response,catalog)
    selected=packet['stage_environment_selection']['selected']
    assert len(selected)==1 and selected[0]['profile']['metric']=='AIR_RH'
    assert any(x['reason']=='DIFFERENT_SOURCE_PROTOCOL' for x in packet['stage_environment_selection']['excluded'])


def test_unplanted_crop_cannot_borrow_reported_leaf_growth_profile(stage_catalog):
    response,catalog=stage_catalog
    packet=compile_work_answer(ChatRequest(question='Ngày mai nên gieo không?',crop='cai_xanh',crop_age_days=0,age_basis='DAS',growth_stage='VEGETATIVE_GROWTH'),response,catalog)
    assert not packet['stage_environment_selection']['selected'] and packet['stage_context'] is None


def test_stage_numeric_profile_must_match_source_value_span(stage_catalog):
    from app.services.agronomy.weather_reference import normalize_stage_environment_profile
    _,catalog=stage_catalog;p=deepcopy(catalog['stage_environment_references'][0]);p['source_lower']='66'
    with pytest.raises(ValueError,match='BOUND_DIFFERS_FROM_QUOTE'):normalize_stage_environment_profile(p)
    p=deepcopy(catalog['stage_environment_references'][0]);p['metric']='SOIL_MOISTURE'
    with pytest.raises(ValueError,match='UNSUPPORTED_STAGE_ENVIRONMENT_QUANTITY'):normalize_stage_environment_profile(p)


def test_disagreeing_stage_ranges_are_not_chosen_for_convenience(stage_catalog):
    response,catalog=stage_catalog
    other=deepcopy(catalog['stage_environment_references'][0]);other.update(id='software-conflicting-range',lower='60',upper='70')
    catalog['stage_environment_references'].append(other)
    packet=compile_work_answer(ChatRequest(question='Ngày mai nên tưới?',crop='cai_xanh',crop_age_days=8,
        age_basis='DAT',production_system='upland'),response,catalog)
    assert not any(x['profile']['metric']=='AIR_RH' for x in packet['stage_environment_selection']['selected'])
    assert len([x for x in packet['stage_environment_selection']['excluded'] if x['reason']=='CONFLICTING_STAGE_REFERENCES'])==2


def test_unknown_cultivation_system_is_not_assumed_for_stage_join(stage_catalog):
    response,catalog=stage_catalog
    packet=compile_work_answer(ChatRequest(question='Ngày mai nên tưới?',crop='cai_xanh',crop_age_days=8,age_basis='DAT'),response,catalog)
    assert not packet['stage_environment_selection']['selected'] and packet['stage_context']['status']=='MISSING_EVIDENCE'


def test_leaf_growth_alias_does_not_create_a_false_stage_conflict(stage_catalog):
    response,catalog=stage_catalog
    packet=compile_work_answer(ChatRequest(question='Ngày mai nên tưới?',crop='cai_xanh',crop_age_days=8,
        age_basis='DAT',growth_stage='LEAF_DEVELOPMENT',production_system='upland'),response,catalog)
    assert packet['stage_context']['status']=='RESOLVED'
    assert len(packet['stage_environment_selection']['selected'])==2


@pytest.mark.parametrize('question,expected',[
    ('Ngày mai cần tưới nước cho cải 8 ngày sau cấy không?',['IRRIGATION']),
    ('Cây đã cấy rồi, ngày mai nên tưới không?',['IRRIGATION']),
    ('Ngày mai cấy và tưới nước cho cây có được không?',['IRRIGATION','TRANSPLANTING']),
    ('Ngày mai có nên cấy xà lách 22 ngày sau gieo không?',['TRANSPLANTING'])])
def test_transplant_history_is_context_not_another_requested_operation(question,expected):
    works,_=requested_work(ChatRequest(question=question,crop='cai_xanh'))
    assert works==expected


def test_multiple_physical_pages_have_a_valid_first_page_anchor(setup):
    response,catalog=setup
    source(catalog,'WATERING_CHECK',source_locator_json={'page_physical':[211,212]},
        source_url='https://sonnmt.hungyen.gov.vn/ckfinder/userfiles/files/vanban/document.pdf')
    packet=compile_work_answer(ChatRequest(question='Ngày mai nên tưới?',crop='ngo'),response,catalog)
    citation=packet['sources'][0]
    assert citation['url'].endswith('#page=211') and citation['title'].endswith('211, 212')
    assert '#page=[' not in render_work_answer(packet)


@pytest.mark.parametrize('method,status',[(None,'RESOLVED'),('direct_sowing','MISSING_EVIDENCE')])
def test_planned_transplant_uses_nursery_reference_without_changing_date_origin(stage_catalog,method,status):
    response,catalog=stage_catalog
    row=catalog['stages'][0];row.update(crop_id='xa_lach',source_excerpt='Software nursery stage excerpt')
    obs=row['fact_payload']['lifecycle_observations'][0]
    obs.update(age_basis='DAS',age_min_days=20,age_max_days=25,stage_estimate_code='SEEDLING')
    request=ChatRequest(question='Ngày mai có nên cấy xà lách không?',crop='xa_lach',crop_age_days=22,
        age_basis='DAS',production_system='upland',production_goal='leaf',planting_method=method)
    packet=compile_work_answer(request,response,catalog)
    assert packet['stage_context']['status']==status
    assert packet['age_basis']=='DAS' and packet['age_start']==23
    assert request.planting_method==method and request.crop_age_days==22
    if status=='RESOLVED':
        assert packet['stage_context']['confidence']=='SOURCE_OBSERVATION_ONLY'
        assert packet['stage_context']['age_interval'] is None
        assert packet['stage_context']['stage'] is None


def test_stage_and_work_citation_dedup_preserves_later_source_conditions(stage_catalog):
    response,catalog=stage_catalog;row=catalog['stages'][0]
    row.update(crop_id='xa_lach',source_excerpt='Software nursery stage excerpt')
    row['fact_payload']['lifecycle_observations'][0].update(age_basis='DAS',age_min_days=20,age_max_days=25,stage_estimate_code='SEEDLING')
    work=source(catalog,'TRANSPLANTING',crop='xa_lach',quote=row['source_excerpt'],
        preconditions_json=['Check nursery health'],restrictions_json=['Not the full stage duration'],
        trigger={'planting_method':'transplant','age_basis':'DAS','age_min_days':20,'age_max_days':25})
    work.update(evidence_id=row['evidence_id'],source_version_id=row['source_version_id'])
    request=ChatRequest(question='Ngày mai cấy xà lách được không?',crop='xa_lach',crop_age_days=22,
        age_basis='DAS',production_system='upland',production_goal='leaf')
    packet=compile_work_answer(request,response,catalog)
    cards=[s for s in packet['sources'] if s['quote']==row['source_excerpt']]
    assert len(cards)==1 and cards[0]['conditions']==['Check nursery health']
    assert cards[0]['restrictions']==['Not the full stage duration'] and cards[0]['source_id']=='s'
    answer=render_work_answer(packet)
    assert 'Check nursery health' in answer and 'Not the full stage duration' in answer


@pytest.mark.parametrize('question,work,practice,material',[
 ('Ngày mai tưới nước được không?','IRRIGATION','WATERING_CHECK',None),
 ('Ngày mai tưới phân được không?','FERTILIZATION','FERTILIZATION',None),
 ('Ngày mai phun thuốc được không?','SPRAY','SPRAY_WEATHER_GUIDANCE','pesticide'),
 ('Ngày mai phun phân bón lá được không?','SPRAY','SPRAY_WEATHER_GUIDANCE','foliar_fertilizer'),
 ('Ngày mai nên gieo không?','SOWING','SOWING',None)])
def test_work_care_is_tied_to_requested_work_material_and_existing_primary(setup,question,work,practice,material):
    response,catalog=setup
    primary=source(catalog,practice,quote='PRIMARY SOFTWARE REFERENCE')
    source(catalog,'WORK_CARE',quote='RIGHT CARE SOURCE',action='Relevant method only.',
        production_system='upland',production_goal='leaf',source_scope_json={'operation_tasks':[work]},
        preconditions_json=['Real source condition'],restrictions_json=['Not a calendar or dose'],
        trigger={'phase':'WORK_CARE','material':material})
    source(catalog,'WORK_CARE',quote='OTHER WORK CARE',action='Must not appear.',
        production_system='upland',production_goal='leaf',source_scope_json={'operation_tasks':['HARVEST']},
        trigger={'phase':'WORK_CARE'})
    request=ChatRequest(question=question,crop='ngo',production_system='upland',production_goal='leaf')
    packet=compile_work_answer(request,response,catalog);answer=render_work_answer(packet)
    assert packet['selections'][0]['selected_row_id']==primary['view_row_id']
    assert len(packet['work_supplementations'])==1 and 'Relevant method only.' in answer
    assert 'Must not appear.' not in answer and 'OTHER WORK CARE' not in answer
    assert 'Real source condition' in answer and 'Not a calendar or dose' in answer
    assert not packet['action_authorized'] and not packet['soil_input_required']


@pytest.mark.parametrize('system,goal',[('aquatic','leaf'),('upland','seed'),(None,'leaf')])
def test_leaf_upland_care_does_not_leak_to_aquatic_seed_or_unknown_scope(setup,system,goal):
    response,catalog=setup;source(catalog,'WATERING_CHECK')
    source(catalog,'WORK_CARE',action='Upland leaf method.',production_system='upland',production_goal='leaf',
        source_scope_json={'operation_tasks':['IRRIGATION']},trigger={'phase':'WORK_CARE'})
    packet=compile_work_answer(ChatRequest(question='Ngày mai tưới được không?',crop='ngo',
        production_system=system,production_goal=goal),response,catalog)
    assert not packet['work_supplementations'] and 'Upland leaf method.' not in render_work_answer(packet)


def test_leaf_sowing_source_cannot_be_used_as_a_seed_production_protocol(setup):
    response,catalog=setup
    source(catalog,'SOWING',production_system='upland',production_goal='leaf')
    packet=compile_work_answer(ChatRequest(question='Ngày mai có nên gieo không?',crop='ngo',
        production_system='upland',production_goal='seed'),response,catalog)
    assert packet['selections'][0]['selected_row_id'] is None
    assert any(r['reason']=='DIFFERENT_PRODUCTION_GOAL' for r in packet['excluded'])


def test_foliar_care_cannot_be_used_for_pesticide_or_irrigation(setup):
    response,catalog=setup
    source(catalog,'SPRAY_WEATHER_GUIDANCE');source(catalog,'WATERING_CHECK')
    source(catalog,'WORK_CARE',action='Foliar nutrient role only.',production_system='upland',production_goal='leaf',
        source_scope_json={'operation_tasks':['SPRAY']},trigger={'phase':'WORK_CARE','material':'foliar_fertilizer'})
    for q in ['Ngày mai phun thuốc được không?','Ngày mai tưới nước được không?']:
        packet=compile_work_answer(ChatRequest(question=q,crop='ngo',production_system='upland',production_goal='leaf'),response,catalog)
        assert not packet['work_supplementations']


@pytest.mark.parametrize('question,works,material',[
 ('Ngày mai có nên tưới phân cho xà lách không?',['FERTILIZATION'],'unspecified'),
 ('Ngày mai bón phân cho xà lách được không?',['FERTILIZATION'],'unspecified'),
 ('Ngày mai phun thuốc cho xà lách được không?',['SPRAY'],'pesticide'),
 ('Ngày mai phun phân bón lá cho xà lách được không?',['SPRAY'],'foliar_fertilizer')])
def test_crop_name_xa_lach_does_not_turn_root_fertilization_into_foliar(question,works,material):
    assert requested_work(ChatRequest(question=question,crop='xa_lach'))==(works,material)


@pytest.mark.parametrize('question',[
    'Ngày mai tưới nước được không?','Ngày mai tưới phân được không?',
    'Ngày mai phun thuốc được không?','Ngày mai phun phân bón lá được không?',
    'Ngày mai gieo được không?'])
def test_solar_physical_meaning_is_cited_across_core_work_without_changing_work_choices(setup,question):
    from pathlib import Path
    import json
    response,catalog=setup
    request=ChatRequest(question=question,crop='ngo')
    before=compile_work_answer(request,response,catalog)
    catalog['sky_reference']=json.loads((Path(__file__).parents[1]/'configs/rag_sources/weather_sky_reference_v1.json').read_text(encoding='utf8'))
    packet=compile_work_answer(request,response,catalog);answer=render_work_answer(packet)
    effect=next(a for a in packet['atoms'] if a.get('presentation_role')=='weather_solar_effect')
    s=next(s for s in packet['sources'] if s['citation']==effect['citations'][0])
    assert effect['text'] in answer and 'FAO' in s['title']
    assert s['quote']==catalog['sky_reference']['radiation_effect']['source']['quote']
    assert packet['selections']==before['selections']
    assert packet['weather_packet_sha256']==before['weather_packet_sha256']
    assert not packet['action_authorized'] and packet['sky_descriptions']['solar_severity'] is None


@pytest.mark.parametrize('original',[
 'Confirm upland leaf/tender-shoot water spinach and actual field conditions.',
 'Do not infer field condition, disease or fertilizer/water amount from forecast.',
 'Source observation only; cultivar and local transfer require review; not a stage interval.'])
def test_scope_language_changes_metadata_only_and_keeps_original_quote(setup,original):
    from app.services.agronomy.work_answer import source_scope_display,publish_work_response
    from app.schemas.chat import ChatResponse
    response,catalog=setup
    source(catalog,'WATERING_CHECK',quote=original,preconditions_json=[original])
    packet=compile_work_answer(ChatRequest(question='Ngày mai tưới nước được không?',crop='ngo'),response,catalog)
    answer=render_work_answer(packet)
    assert '> '+original in answer  # Excerpt remains exact, even if in English.
    assert source_scope_display(original) in answer
    assert any(s['conditions']==[original] for s in packet['sources'])
    assert packet['source_scope_presentations'][0]['original']==original
    api_response=ChatResponse(conversation_id='fixture',status='answered',answer='',weather={'status':'missing','limitations':[]},
        advisory_sections=response.advisory_sections,agronomic_advisory={})
    published=publish_work_response(api_response,packet,answer)
    card=next(s for s in published.advisory_sections['sources'] if s['original_conditions']==[original])
    assert card['conditions']==[source_scope_display(original)] and card['quote']==original
    assert published.agronomic_advisory['work_answer_packet']['sources']==packet['sources']


def test_farmer_source_excerpt_requires_exact_quote_and_url_identity():
    import hashlib
    from app.services.agronomy.work_answer import _source_reading
    quote='Original first sentence. Original second sentence.'
    source=dict(citation=1,url='https://example.test/source',quote=quote,
        conditions=['Unreviewed exception: wait 17 hours'],restrictions=[])
    config=dict(sources=[dict(quote_sha256=hashlib.sha256(quote.encode()).hexdigest(),
        urls=[source['url']],excerpt='Original second sentence.',explanation_vi='Diễn giải để đọc.')])
    display=_source_reading(source,config)
    assert display['excerpt']=='Original second sentence.'
    assert display['conditions']==source['conditions']
    assert _source_reading({**source,'url':'https://other.test/source'},config)['excerpt']==quote
    assert _source_reading({**source,'quote':quote+' Changed.'},config)['excerpt']==quote+' Changed.'
    config['sources'][0]['excerpt']='Invented quote'
    with pytest.raises(ValueError,match='EXACT_EXCERPT'):_source_reading(source,config)


def test_compact_spray_reading_keeps_exact_comparison_and_full_candidate_evidence():
    from app.services.agronomy.work_answer import _compact_spray_reading
    span=lambda c:c['start'][11:16]+'–'+c['end'][11:16]
    candidates=[dict(start=f'2026-12-12T{hour:02}:00:00+07:00',end=f'2026-12-12T{hour+1:02}:00:00+07:00') for hour in range(14,18)]
    windows=dict(candidates=candidates,presentation=dict(reader_comparison=dict(
        earlier_start=candidates[0]['start'],later_start=candidates[-1]['start'])))
    before=deepcopy(windows)
    atom=dict(id='A1',kind='WEATHER_CANDIDATES',citations=[],text='Giờ dự báo; lá có thể còn ướt.\n\n'+
        '\n\n'.join('• '+span(c)+': exact measured values '+str(i) for i,c in enumerate(candidates))+'\n\nĐiều kiện nhãn giữ nguyên.')
    after,edits=_compact_spray_reading([atom],windows,span)
    assert after[0]['text'].count('• ')==2 and 'exact measured values 0' in after[0]['text'] and 'exact measured values 3' in after[0]['text']
    assert 'Điều kiện nhãn giữ nguyên.' in after[0]['text'] and 'lá có thể còn ướt' in after[0]['text']
    assert windows==before and edits[0]['original_atoms']==[atom]
    unknown={**atom,'text':atom['text']+'\n\n• Unknown exceptional option'}
    assert _compact_spray_reading([unknown],windows,span)==([unknown],[])


def test_farmer_source_publication_keeps_full_original_evidence(setup):
    from app.services.agronomy.work_answer import publish_work_response,_source_reading_config
    response,catalog=setup
    request=ChatRequest(question='Ngày mai tưới nước được không?',crop='ngo')
    item=_source_reading_config()['sources'][0]
    original='0 Clear sky\n1 Mainly clear\n2 Partly cloudy\n3 Overcast\nSolar radiation is averaged over the past hour.'
    row=source(catalog,'WATERING_CHECK',quote=original,
        preconditions_json=['Unknown operation-specific condition'],restrictions_json=['Unknown exception'])
    row['source_url']=item['urls'][0]
    # The catalog helper returns the source row; its URL identity is decisive.
    packet=compile_work_answer(request,response,catalog)
    s=next(s for s in packet['sources'] if s['quote']==original)
    # Set a reviewed URL on the actual compiled source, then re-sign the packet
    # as a synthetic renderer fixture, without assigning any agronomic gold.
    from app.services.agronomy.work_answer import _source_reading
    s['url']=item['urls'][0]
    packet['source_reading']['cards']=[_source_reading(x,_source_reading_config()) for x in packet['sources']]
    packet['packet_sha256']=digest({k:v for k,v in packet.items() if k!='packet_sha256'})
    answer=render_work_answer(packet)
    assert 'Diễn giải tiếng Việt:' in answer and '> Solar radiation is averaged over the past hour.' in answer
    assert '> 0 Clear sky' not in answer
    assert 'Unknown operation-specific condition' in answer and 'Unknown exception' in answer
    class Response:
        def model_copy(self,**kwargs):return SimpleNamespace(advisory_sections=response.advisory_sections.copy(),agronomic_advisory={})
    published=publish_work_response(Response(),packet,answer)
    card=next(c for c in published.advisory_sections['sources'] if c['original_quote']==original)
    assert card['quote']==item['excerpt'] and card['original_quote']==original
    assert card['original_conditions']==['Unknown operation-specific condition']
    assert published.agronomic_advisory['work_answer_packet']['sources']==packet['sources']


def test_farmer_scope_never_hides_an_operational_condition_as_audit_metadata():
    from app.services.agronomy.work_answer import _source_reading
    text='Known metadata string used as an explicit condition'
    source=dict(citation=1,url='https://example.test/source',quote='Exact source',conditions=[text],restrictions=[text])
    config=dict(sources=[],audit_only_scope={text:'Fixture resolver constraint'})
    result=_source_reading(source,config)
    assert result['conditions']==[text] and result['restrictions']==[]
    assert result['audit_scope']==[dict(field='restrictions',original=text,reason='Fixture resolver constraint')]


def test_scope_coverage_requires_every_reviewed_clause_and_keeps_unknown_conditions():
    from app.services.agronomy.work_answer import _source_reading
    source=dict(citation=1,url='https://example.test/source',quote='Exact source',
        conditions=['Known condition','Unknown exception'],restrictions=[])
    config=dict(sources=[],scope_coverage_phrases={'Known condition':[['first clause'],['second clause']]})
    atoms=[dict(id='A1',text='first clause')]
    assert _source_reading(source,config,atoms)['conditions']==source['conditions']
    atoms.append(dict(id='A2',text='second clause'))
    display=_source_reading(source,config,atoms)
    assert display['conditions']==['Unknown exception']
    assert display['covered_scope']==[dict(field='conditions',original='Known condition',atom_ids=['A1','A2'])]


def test_unknown_scope_condition_is_never_freely_translated():
    from app.services.agronomy.work_answer import source_scope_display
    assert source_scope_display('Unknown special condition 17 hours')=='Unknown special condition 17 hours'


@pytest.mark.parametrize('first,second,display',[
 ('Khi ruộng thực sự cần tưới, kiểm tra phương pháp tưới và lực nước để tránh làm dập lá xà lách.',
  'Tưới xà lách nhẹ bằng ô doa; tưới mạnh dễ làm dập lá mỏng.',
  'Nếu cần tưới, dùng ô doa tưới nhẹ để tránh làm dập lá xà lách.'),
 ('Kiểm tra ẩm đất, cây và thoát nước; nếu cần tưới thì đối chiếu thời điểm sáng sớm hoặc chiều mát của nguồn.',
  'Tưới rau muống vào sáng sớm hoặc chiều mát; điều chỉnh số lần theo mùa vụ, thời tiết và tuổi cây.',
  'Trước khi tưới, xem đất và cây có cần thêm nước, đồng thời kiểm tra thoát nước. Ưu tiên sáng sớm hoặc chiều mát; điều chỉnh số lần theo mùa vụ, thời tiết và tuổi cây.')])
def test_same_irrigation_instruction_combines_citations_and_audits_both_originals(first,second,display):
    from app.services.agronomy.work_answer import _clarify_irrigation_atoms
    atoms=[dict(id='A1',kind='SOURCE_GUIDANCE',text=first,citations=[3]),
           dict(id='A2',kind='AFTERCARE',text=second,citations=[5])]
    result,edits=_clarify_irrigation_atoms(atoms,['IRRIGATION'])
    assert len(result)==1 and result[0]['text']==display and result[0]['citations']==[3,5]
    assert edits[0]['original_atoms']==atoms and atoms[0]['text']==first
    assert _clarify_irrigation_atoms(atoms,['FERTILIZATION'])==(atoms,[])


def test_similar_but_different_condition_cannot_be_deduplicated():
    from app.services.agronomy.work_answer import _clarify_irrigation_atoms
    atoms=[dict(id='A1',kind='SOURCE_GUIDANCE',text='Chỉ tưới sau khi kiểm tra ruộng.',citations=[3]),
           dict(id='A2',kind='AFTERCARE',text='Chỉ tưới sau khi kiểm tra nhãn sản phẩm.',citations=[5])]
    assert _clarify_irrigation_atoms(atoms,['IRRIGATION'])==(atoms,[])


@pytest.mark.parametrize('temperature,goal,expected',[(28,'leaf',True),(26.66,'leaf',False),(28,'seed',False)])
def test_shade_reference_keeps_heat_bolting_separate_from_sunlight_severity(setup,temperature,goal,expected):
    import json
    from pathlib import Path
    response,catalog=setup;source(catalog,'SHADING',action='Existing shade instruction.')
    catalog['environment_relations']=json.loads((Path(__file__).parents[1]/'configs/rag_sources/work_advice_reference_enrichment_v2.json').read_text(encoding='utf8'))['environment_relations']
    weather=response.advisory_sections['hourly_primary_weather']
    for p in weather['checked_hourly']['point_samples']:p['temperature_c']=temperature
    weather['packet_sha256']=digest({k:v for k,v in weather.items() if k!='packet_sha256'})
    packet=compile_work_answer(ChatRequest(question='Ngày mai có cần che nắng không?',crop='ngo',production_goal=goal),response,catalog)
    answer=render_work_answer(packet)
    assert ('tài liệu OSU ghi ngò dễ lên ngồng' in answer)==expected
    if expected:
        assert 'che nắng một phần' in answer and '80°F' in answer
        assert packet['shade_context']['sun_severity'] is None and packet['shade_context']['shade_percentage'] is None
        assert not packet['shade_context']['crop_damage_observed']
    assert not packet['action_authorized']


@pytest.mark.parametrize('material',['pesticide','foliar_fertilizer'])
def test_reader_compares_separate_dry_windows_even_when_each_has_only_one_positive_option(setup,material):
    response,catalog=setup;w=response.advisory_sections['hourly_primary_weather']
    ps=deepcopy(w['checked_hourly']['intervals'][:6])
    for i,p in enumerate(ps):
        p.update(rain_mm=1 if i in [2,5] else 0,temperature_c=22 if i<3 else 25,
                 rh_percent=80,wind_m_s=1 if i<3 else 2,gust_m_s=2 if i<3 else 3,
                 incoming_shortwave_mean_w_m2=50 if i<3 else 250)
    w['checked_hourly']['intervals']=ps;w['packet_sha256']=digest({k:v for k,v in w.items() if k!='packet_sha256'})
    source(catalog,'SPRAY_WEATHER_GUIDANCE',trigger={'material':material})
    q='Ngày mai phun thuốc?' if material=='pesticide' else 'Ngày mai phun phân bón lá?'
    packet=compile_work_answer(ChatRequest(question=q,crop='ngo'),response,catalog)
    summary=packet['spray_rain_availability']['presentation']
    assert summary['tradeoff'] is None
    comparison=summary['reader_comparison']
    assert comparison['earlier_start']==ps[0]['start'] and comparison['later_start']==ps[3]['start']
    assert comparison['differences']['temperature_c']=='3'
    text=render_work_answer(packet)
    assert text.count('nóng hơn 3°C')==1 and 'cả hai còn 1 giờ ráo' in text
    assert text.index('nóng hơn 3°C')<text.index('**Chọn giờ làm**')
    assert 'Trong hai khung đang so, có thể chọn' in text
    assert 'Có thể cân nhắc phun trong' not in text
    assert summary['conditional_comparison_preference']['start']==ps[0]['start']
    assert not summary['conditional_comparison_preference']['product_compliance_checked']
    assert not packet['action_authorized']


@pytest.mark.parametrize('later_weather,dry_hours,expected',[
    ([25,2,4,50],6,'later'),
    ([31,4,8,700],16,'first'),
    ([25,4,4,50],6,None),
    ([30,3,6,500],6,None),
    ([25,2,4,50],0,None)])
def test_spray_weather_comparison_never_trades_more_wind_for_cooler_air_or_assumes_rainfast(later_weather,dry_hours,expected):
    from app.services.agronomy.work_answer import _cooler_spray_comparison
    keys=['temperature_c','wind_m_s','gust_m_s','incoming_shortwave_mean_w_m2']
    first=dict(start='first',weather=dict(zip(keys,[30,3,6,500])),forecast_dry_hours_after_end=14)
    later=dict(start='later',weather=dict(zip(keys,later_weather)),forecast_dry_hours_after_end=dry_hours)
    originals=deepcopy([first,later]);result=_cooler_spray_comparison(first,later)
    assert (result['start'] if result else None)==expected
    assert [first,later]==originals
    # Even a preferred option remains a weather comparison: no product pass,
    # threshold, chemical dose or synthetic safety score is manufactured.
    assert result is None or result in [first,later]


@pytest.mark.parametrize('age,basis,works,shared_citation,merged',[
    (31,'sau gieo',['HARVEST'],True,True),
    (29,'sau gieo',['HARVEST'],True,False),
    (31,'sau cấy',['HARVEST'],True,False),
    (31,'sau gieo',['FERTILIZATION'],True,False),
    (31,'sau gieo',['HARVEST'],False,False)])
def test_harvest_merge_preserves_age_basis_field_maturity_and_source_owner(age,basis,works,shared_citation,merged):
    from app.services.agronomy.work_answer import _clarify_harvest_atoms
    atoms=[dict(id='A1',kind='RECOMMENDATION',citations=[2,3],text='Nếu cây đã đến lúc thu hoạch theo tài liệu và tình trạng thực tế, nên chọn giờ dự báo không mưa để thu.'),
        dict(id='A2',kind='SOURCE_GUIDANCE',citations=[3 if shared_citation else 7],
            text=f'Tài liệu nêu thu hoạch ở 30–40 ngày {basis}; cây được {age} ngày vào thời gian bạn hỏi. Vẫn cần kiểm tra cây thực tế đã đến lúc thu chưa; không thu non chỉ để tránh mưa.'),
        dict(id='A3',kind='CROP_CONTEXT',citations=[],text=f'Vào thời gian bạn hỏi, cây cải cúc được {age} ngày sau gieo.'),
        dict(id='A4',kind='CONSTRAINT',citations=[4],text='Giữ điều kiện cách ly riêng.')]
    original=deepcopy(atoms);after,edits=_clarify_harvest_atoms(atoms,works,'cải cúc')
    assert bool(edits)==merged and atoms==original
    if merged:
        assert len(after)==2 and after[0]['citations']==[2,3]
        assert '31 ngày sau gieo' in after[0]['text'] and '30–40 ngày sau gieo' in after[0]['text']
        assert 'nếu cây thực tế đã đến độ thu' in after[0]['text']
        assert 'Không thu non' in after[0]['text'] and after[-1]==atoms[-1]
        assert edits[0]['original_atoms']==original[:3]
    else:assert after==original


def test_weather_dry_overview_is_not_labelled_as_a_work_recommendation(setup):
    response,catalog=setup;source(catalog,'WATERING')
    packet=compile_work_answer(ChatRequest(question='Ngày mai nên tưới nước không?',crop='ngo'),response,catalog)
    overview=next(a for a in packet['atoms'] if a.get('presentation_role')=='forecast_dry_overview')
    answer=render_work_answer(packet)
    assert overview['text'] in answer
    assert answer.index('**Khoảng dự báo không mưa**')<answer.index(overview['text'])
    assert not packet['action_authorized']


def test_spray_proposal_groups_adjacent_candidates_but_never_bridges_a_gap():
    from app.services.agronomy.work_answer import _adjacent_window_groups
    intervals=[dict(start='2026-12-10T06:00:00+07:00',end='2026-12-10T07:00:00+07:00'),
        dict(start='2026-12-10T07:00:00+07:00',end='2026-12-10T08:00:00+07:00'),
        dict(start='2026-12-10T15:00:00+07:00',end='2026-12-10T16:00:00+07:00')]
    original=deepcopy(intervals)
    assert _adjacent_window_groups(intervals)==[
        dict(start=intervals[0]['start'],end=intervals[1]['end']),intervals[2]]
    assert intervals==original
    # Missing a candidate is not permission to fill its hour from a dry window.
    assert _adjacent_window_groups([intervals[0],intervals[2]])==[intervals[0],intervals[2]]


@pytest.mark.parametrize('reviewed,system,expect_clarified',[
    (True,'upland',True),(False,'upland',False),(True,'aquatic',False)])
def test_sowing_proposal_needs_matching_reviewed_method_and_retains_risk_and_method(setup,reviewed,system,expect_clarified):
    response,catalog=setup
    source(catalog,'SOWING',quote='Source: susceptible to waterlogging; provide drainage.',action='Keep drainage open.')
    catalog['predicates']=[dict(predicate='WATERLOGGING_SUSCEPTIBILITY',crops=['ngo'],
        source_statement=catalog['rows'][0]['row']['source_statement'])]
    source(catalog,'WORK_CARE',quote='Source sowing method: cover seeds lightly.',action='Phủ hạt mỏng theo hướng dẫn.',
        trigger=dict(phase='WORK_CARE'))
    method=catalog['rows'][-1]['row'];method.update(supplemental_reviewed=reviewed,
        production_system=system,production_goal='leaf',source_scope_json=dict(operation_tasks=['SOWING']))
    packet=compile_work_answer(ChatRequest(question='Ngày mai có nên gieo ngò rí không?',crop='ngo',production_system='upland',production_goal='leaf'),response,catalog)
    proposal=next(a for a in packet['atoms'] if a['kind']=='RECOMMENDATION')
    assert proposal['text'].startswith('Có thể cân nhắc gieo vào')==expect_clarified
    assert any(a['text']=='Phủ hạt mỏng theo hướng dẫn.' for a in packet['atoms'])==(system=='upland')
    if expect_clarified:
        assert len(proposal['citations'])==2
        assert packet['work_supplementations'][-1]['proposal_clarification']['action_authorized'] is False
    assert not packet['action_authorized']


@pytest.mark.parametrize('rain,field_check,linked',[(True,'drainage_channels',True),
    (False,'drainage_channels',False),(True,'ponded_water',False),(True,None,False)])
def test_rain_explanation_only_joins_routine_drainage_channel_source(setup,rain,field_check,linked):
    response,catalog=setup;weather=response.advisory_sections['hourly_primary_weather']
    if not rain:
        for p in weather['checked_hourly']['intervals']:p['rain_mm']=0
        weather['packet_sha256']=digest({k:v for k,v in weather.items() if k!='packet_sha256'})
    row=source(catalog,'DRAINAGE',crop='rau_muong',trigger=dict(field_check=field_check),
        action='Kiểm tra và giữ thông rãnh theo nguồn.',quote='SOFTWARE drainage maintenance source.')
    request=ChatRequest(question='Ngày mai có cần tiêu nước?',crop='rau_muong')
    packet=compile_work_answer(request,response,catalog);lead=next(a['text'] for a in packet['atoms'] if a['kind']=='RECOMMENDATION')
    assert ('Trong khoảng hỏi có mưa dự báo.' in lead)==linked
    assert bool(packet['work_decision_links'])==linked
    if linked:
        assert 'có nước đọng hay ngập' in lead and 'Không tháo nước chỉ vì' in lead
        assert packet['work_decision_links'][0]['selected_row_id']==row['view_row_id']
    assert packet['soil_input_required'] is False and packet['action_authorized'] is False


@pytest.mark.parametrize('scope,condition,relation,linked',[
    ('GENERAL','NEWLY_TRANSPLANTED_AND_HOT_WEATHER','WITHIN_SOURCE_WINDOW',True),
    ('PROTOCOL_GENERAL_INHERITED','NEWLY_TRANSPLANTED_AND_HOT_WEATHER','WITHIN_SOURCE_WINDOW',True),
    ('STAGE_ENVIRONMENT_REFERENCE','NEWLY_TRANSPLANTED_AND_HOT_WEATHER','WITHIN_SOURCE_WINDOW',False),
    ('GENERAL','DIFFERENT_CONDITION','WITHIN_SOURCE_WINDOW',False),
    ('GENERAL','NEWLY_TRANSPLANTED_AND_HOT_WEATHER','BEFORE_SOURCE_WINDOW',False)])
def test_transplant_join_retains_conditional_care_and_does_not_invent_heat_threshold(scope,condition,relation,linked):
    from app.services.agronomy.work_answer import _connect_work_decisions
    atoms=[dict(id='P',kind='RECOMMENDATION',text='Cây đủ mốc tuổi; cân nhắc cấy nếu cây khỏe.',citations=[1]),
        dict(id='C',kind='AFTERCARE',text='Nếu sau cấy gặp nắng nóng, dùng lưới che cho cây mới trồng để hạn chế héo theo hướng dẫn khuyến nông.',citations=[3])]
    original=deepcopy(atoms)
    catalog=dict(rows=[dict(row=dict(view_row_id='row',trigger_conditions_json={}))],
        environment_relations=dict(new_transplant_heat_care=dict(condition=condition,crops=['xa_lach'])))
    weather=dict(packet_sha256='checked-weather',checked_hourly=dict(intervals=[dict(rain_mm=0)]))
    comparisons=[dict(reference=dict(metric='AIR_TEMPERATURE',crop='xa_lach',scope=scope,quote='SOFTWARE general range'),above_upper='5')]
    sources=[dict(citation=2,quote='SOFTWARE general range')]
    result,edits,links=_connect_work_decisions(atoms,['TRANSPLANTING'],[dict(work='TRANSPLANTING',selected_row_id='row',age_relation=relation)],weather,comparisons,catalog,sources)
    assert bool(links)==linked and atoms==original
    assert original[1]['text'] in ' '.join(a['text'] for a in result)
    if linked:
        assert result[0]['citations']==[1,2,3]
        assert 'Nếu sau cấy gặp nắng nóng' in result[0]['text']
        assert '35' not in result[0]['text'] and not links[0]['action_authorized']
        assert edits[0]['original_atoms']==original


def test_early_fertilizer_scope_weather_join_preserves_reason_source_and_prior_work_unknown(setup):
    response,catalog=setup
    source(catalog,'FERTILIZATION',quote='SOFTWARE second topdress reference',
        trigger=dict(age_basis='DAS',age_min_days=17,age_max_days=20,fertilizer_phase='topdress_2'))
    source(catalog,'WEATHER_EFFECT',quote='SOFTWARE rainfall loss effect',
        action='Mưa có thể làm phân bón bị cuốn trôi; tính đến thời tiết khi bố trí bón.',
        trigger=dict(phase='WEATHER_SELECTION',reasoning_predicate='FERTILIZER_RAIN_LOSS_INFORMATION'),
        source_scope_json=dict(operation_tasks=['FERTILIZATION']))
    request=ChatRequest(question='Ngày mai có nên tưới phân?',crop='ngo',crop_age_days=14,age_basis='DAS')
    packet=compile_work_answer(request,response,catalog)
    lead=next(a for a in packet['atoms'] if a['kind']=='RECOMMENDATION')
    assert 'chưa nên tưới phân cho đợt này' in lead['text']
    assert 'một lần bón khác' in lead['text'] and 'tránh các giờ dự báo mưa' in lead['text']
    assert len(lead['citations'])==2
    assert any(s['quote']=='SOFTWARE rainfall loss effect' for s in packet['sources'])
    edit=next(e for e in packet['presentation_edits'] if e['kind']=='FERTILIZER_PHASE_SCOPE_AND_WEATHER_NOT_EARLY_APPLICATION')
    assert any(a['kind']=='WEATHER_REASON' for a in edit['original_atoms'])
    assert request.field_observations is None and not packet['action_authorized']


def test_early_fertilizer_merges_repeated_history_without_losing_source_or_harvest(setup):
    response,catalog=setup
    source(catalog,'FERTILIZATION',quote='SOFTWARE second phase source',
        action='Kiểm tra lần bón trước và ngày thu hoạch dự kiến để xem xét lịch thúc lần hai của nguồn với cán bộ kỹ thuật.',
        trigger=dict(age_basis='DAS',age_min_days=17,age_max_days=20,fertilizer_phase='topdress_2'))
    packet=compile_work_answer(ChatRequest(question='Ngày mai tưới phân?',crop='ngo',crop_age_days=14,age_basis='DAS'),response,catalog)
    merged=next(e for e in packet['presentation_edits'] if e['kind']=='FERTILIZER_HISTORY_MERGED_WITH_PHASE_SCOPE')
    lead=next(a for a in packet['atoms'] if a['id']==merged['retained_atom_id'])
    assert 'ngày thu hoạch dự kiến' in lead['text'] and 'cán bộ kỹ thuật' in lead['text']
    assert 'một lần bón khác' in lead['text'] and lead['citations']
    assert len(merged['original_atoms'])==2 and not any(a['kind']=='SOURCE_GUIDANCE' for a in packet['atoms'])
    assert packet['sources'][0]['quote']=='SOFTWARE second phase source'


def test_joint_compaction_retains_wait_label_sources_and_does_not_change_other_tasks():
    from app.services.agronomy.work_answer import _compact_joint_work_atoms
    atoms=[dict(id='C',kind='WORK_COMPATIBILITY',citations=[1],text='Nếu tưới làm ướt bề mặt cây vừa phun, nước có thể làm loãng hoặc rửa trôi thuốc. Không nên tưới kiểu này ngay sau phun; đối chiếu khoảng chờ trên nhãn của đúng thuốc trước khi ghép hai việc.'),
        dict(id='O',kind='CONSTRAINT',citations=[2],text='Với các việc làm cùng nhau, vẫn cần kiểm tra nhãn để biết phải làm trước, sau và chờ bao lâu; không tự chọn khoảng chờ từ các hướng dẫn trên.'),
        dict(id='X',kind='CONSTRAINT',citations=[3],text='Unfamiliar condition must stay.')]
    original=deepcopy(atoms);result,edits=_compact_joint_work_atoms(atoms,['IRRIGATION','SPRAY'])
    assert atoms==original and len(result)==2 and result[-1]==atoms[-1]
    assert 'Thứ tự hai việc' in result[0]['text'] and 'không tự chọn khoảng chờ' in result[0]['text']
    assert result[0]['citations']==[1,2] and edits[0]['original_atoms']==atoms[:2]
    assert _compact_joint_work_atoms(atoms,['IRRIGATION','FERTILIZATION'])==(atoms,[])
