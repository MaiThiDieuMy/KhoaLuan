"""Software scenarios for wording/source arithmetic; not agronomic gold."""
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
from copy import deepcopy
import pytest

from app.services.agronomy.farmer_answer import farmer_sections,period,weather_comparison,intent
from app.services.weather.explanation import direct_weather_question


def test_farmer_publication_removes_empty_availability_diagnostics_but_keeps_bounded_rain_and_sources():
    from app.services.agronomy.farmer_answer import farmer_weather_publication,WEATHER_DISPLAY_DIAGNOSTICS
    fact='Trong khoảng 00:00–06:00 ngày 07/12, lượng mưa dự báo 6 mm.'
    source='Không phun khi trời sắp mưa [1].'
    original=dict(main_answer='\n\n'.join([fact,*sorted(WEATHER_DISPLAY_DIAGNOSTICS)]),
        reasons=[source],steps=[],conditional_references=[],notes=[],sources=[{'source_id':'s'}],
        forecast_coverage={'rain':'partial'},decision={'action_authorized':False})
    result=farmer_weather_publication(original)
    assert result['main_answer']==fact and result['reasons']==[source]
    assert result['sources']==original['sources'] and result['forecast_coverage']==original['forecast_coverage']
    assert result['decision']==original['decision']
    assert len(result['weather_display_audit']['removed'])==len(WEATHER_DISPLAY_DIAGNOSTICS)
    assert farmer_weather_publication(result)==result
    assert original['main_answer']!=fact


def test_farmer_publication_never_strips_source_conditions_partial_totals_or_direct_weather_missing_answer():
    from app.services.agronomy.farmer_answer import farmer_weather_publication
    warning='Chưa có mẫu gió phù hợp để đối chiếu việc che chắn.'
    original=dict(main_answer='Tổng 01:00–19:00: 5,23 mm.',reasons=[
        'Chỉ phun khi đáp ứng hướng dẫn trên nhãn [1].',warning+' [2].',
        'Dự báo không xác nhận ruộng đã bị ngập.'],steps=[],notes=[],conditional_references=[])
    assert farmer_weather_publication(original)==original
    direct=deepcopy(original);direct.update(main_answer=warning,weather_explanation={'direct':True})
    assert farmer_weather_publication(direct)==direct


def test_future_preparation_keeps_every_preparation_and_safety_block_without_flood_recovery():
    from app.services.agronomy.farmer_answer import task_focused_sections
    from pipelines.development_evaluation import verify_preparation_selection
    prep='Chuẩn bị che và thoát nước theo nguồn:\n\nKiểm tra che và thông gió trước mưa [1].\n\nKhông suy sức chịu gió.'
    recovery='Chỉ xử lý sau khi đã quan sát ruộng úng hoặc ngập:\n\nKhi đã ngập và an toàn, kiểm tra thoát nước [2].\n\nKhông coi 48 giờ là ngưỡng chịu ngập.'
    background='Thông tin về cây và phạm vi của cách che:\n\nCây không chịu sương giá [3].'
    limits='Giới hạn và điều kiện cần đối chiếu:\n\nKhông ra đồng khi bão đang xảy ra.'
    original=dict(main_answer='Có 6 mm mưa, nhưng thiếu giờ; chưa chốt lịch.',reasons=[prep,recovery,limits,background],
        steps=[],notes=['Nguồn chưa kiểm chứng địa phương.'],conditional_references=[],sources=[{'source_id':'s'}],
        work_reference_layout={'task':'rain_protection'})
    request=SimpleNamespace(question='Ngày mai cần che mưa thế nào?')
    result=task_focused_sections(original,request)
    assert result['reasons']==[prep,limits] and result['main_answer']==original['main_answer']
    assert result['notes']==original['notes'] and result['steps']==[]
    assert verify_preparation_selection(original,result,request.question)[0]
    assert task_focused_sections(result,request)==result
    bad=deepcopy(result);bad['reasons'][0]=bad['reasons'][0].replace('Không suy sức chịu gió.','')
    assert not verify_preparation_selection(original,bad,request.question)[0]


def test_future_rain_filter_never_hides_recovery_when_flood_damage_or_phase_is_unclear():
    from app.services.agronomy.farmer_answer import task_focused_sections
    original=dict(main_answer='Tham khảo.',reasons=[
        'Chuẩn bị che và thoát nước theo nguồn:\n\nKiểm tra che [1].',
        'Chỉ xử lý sau khi đã quan sát ruộng úng hoặc ngập:\n\nGiữ điều kiện an toàn [2].'],
        steps=[],notes=[],conditional_references=[],sources=[{'source_id':'s'}],work_reference_layout={'task':'rain_protection'})
    for question in ['Ruộng đã ngập, ngày mai cần che mưa và phục hồi thế nào?',
                     'Ngày mai có thể úng không, cần che mưa ra sao?',
                     'Sau mưa cần che chắn thế nào?', 'Cần che mưa thế nào?',
                     'Ngày mai cây bệnh, cần che mưa không?']:
        assert task_focused_sections(original,SimpleNamespace(question=question))==original
    no_info=deepcopy(original);no_info['reasons']=original['reasons'][1:]
    assert task_focused_sections(no_info,SimpleNamespace(question='Ngày mai cần che mưa thế nào?'))==no_info
    authorized=deepcopy(original);authorized['steps']=['Bước đã chọn.']
    assert task_focused_sections(authorized,SimpleNamespace(question='Ngày mai cần che mưa thế nào?'))==authorized
    for observations in [{'flood_observed':True},{'symptoms_observed':True},{'event':'flood'},
                         SimpleNamespace(flood_observed=True)]:
        assert task_focused_sections(original,SimpleNamespace(question='Ngày mai cần che mưa thế nào?',field_observations=observations))==original


def test_preparation_preview_preserves_cover_limits_and_defers_observed_recovery():
    from app.services.agronomy.farmer_answer import task_focused_sections
    prep='Chuẩn bị che và thoát nước theo nguồn:\n\nKiểm tra che [1].'
    recovery='Chỉ xử lý sau khi đã quan sát ruộng úng hoặc ngập:\n\nChỉ khơi thông khi đã ngập và an toàn [2].'
    context='Thông tin về cây và phạm vi của cách che:\n\nChe mưa không ngăn côn trùng [3].'
    original=dict(main_answer='Dự báo mưa.',reasons=[prep,recovery,context],
        steps=[],notes=['[3] (Điều kiện chung cho cây.)'],conditional_references=[],
        work_reference_layout={'task':'rain_protection'})
    snapshot=deepcopy(original);request=SimpleNamespace(question='Ngày mai cần che mưa thế nào?')
    result=task_focused_sections(original,request,retain_source_context=True)
    assert result['reasons']==[prep,context]
    assert result['conditional_references']==[recovery] and result['steps']==[]
    assert result['notes']==original['notes'] and result['main_answer']==original['main_answer']
    assert result['task_synthesis']['excluded_blocks']==[]
    assert result['task_synthesis']['deferred_blocks'][0]['text']==recovery
    assert original==snapshot
    assert task_focused_sections(result,request,retain_source_context=True)==result
    # The helper default remains V1 for historical replays, while the final
    # farmer_sections renderer explicitly selects source-preserving V2.
    assert task_focused_sections(original,request)['reasons']==[prep]


def test_preparation_preview_does_not_reclassify_observed_or_ambiguous_work():
    from app.services.agronomy.farmer_answer import task_focused_sections
    original=dict(main_answer='Nguồn.',reasons=[
        'Chuẩn bị che và thoát nước theo nguồn:\n\nChe [1].',
        'Chỉ xử lý sau khi đã quan sát ruộng úng hoặc ngập:\n\nTiêu [2].'],
        steps=[],notes=[],conditional_references=[],work_reference_layout={'task':'rain_protection'})
    for question in ['Sau mưa cần che thế nào?','Ngày mai đã ngập, cần che mưa thế nào?','Cần che mưa thế nào?']:
        assert task_focused_sections(original,SimpleNamespace(question=question),retain_source_context=True)==original


def test_final_farmer_renderer_keeps_crop_susceptibility_and_conditional_recovery_public():
    from app.schemas.chat import ChatRequest
    from app.schemas.weather import WeatherContextResponse
    from pipelines.knowledge.agronomy_evaluation import canonical_publication_audit
    context='Thông tin về cây và phạm vi của cách che:\n\nCây không chịu úng kéo dài [1].'
    recovery='Chỉ xử lý sau khi đã quan sát ruộng úng hoặc ngập:\n\nKhi quan sát thấy ngập và đã an toàn, kiểm tra thoát nước [2].'
    original=dict(main_answer='Dự báo mưa trong khoảng đang hỏi.',reasons=[
        'Chuẩn bị che và thoát nước theo nguồn:\n\nKiểm tra đường thoát nước trước mưa [1].',
        context,recovery],steps=[],notes=[],conditional_references=[],
        sources=[{'source_id':'s1','source_version_id':'v1'},{'source_id':'s2','source_version_id':'v2'}],
        work_reference_layout={'task':'rain_protection'})
    request=ChatRequest(question='Ngày mai cần che mưa thế nào?',crop='ngo')
    result=farmer_sections(original,request,WeatherContextResponse(status='missing',limitations=[]),None)
    public='\n\n'.join([result['main_answer'],*result['reasons'],*result['conditional_references']])
    assert 'Cây không chịu úng kéo dài [1]' in public
    assert recovery in result['conditional_references'] and result['steps']==[]
    assert not result['task_synthesis']['excluded_blocks']
    expected=dict(main_answer=context,reasons=[recovery],sources=original['sources'])
    assert canonical_publication_audit(expected,dict(answer='',advisory_sections=result),request)['passed']
    assert original['conditional_references']==[], 'The input packet must remain immutable'


def test_preparation_evaluator_same50_and_immutable_output(tmp_path):
    from pathlib import Path
    import tempfile
    from pipelines.development_evaluation import preparation_evidence_replay
    root=Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(dir=root/'reports') as folder:
        output=Path(folder)/'preview'
        run=root/'reports/development/20261208_weather_resume01/system_repeat03'
        s=preparation_evidence_replay(output,run)
        assert (s['cases'],s['changed'],s['unchanged'])==(50,5,45)
        assert (s['source_audit_eligible'],s['before_source_pass'],s['after_source_pass'])==(48,43,48)
        assert s['regressions']==[] and s['protected_preserved']==50
        assert not s['serving_changed'] and s['independent_semantic_labels']==0
        with pytest.raises(ValueError,match='new preparation'):preparation_evidence_replay(output,run)


def test_repeated_annotations_stay_public_once_with_every_citation_owner():
    from app.services.agronomy.farmer_answer import compact_reference_annotations
    from pipelines.development_evaluation import verify_public_annotation_factoring
    annotation='(Điều kiện chung cho cây; hệ/phạm vi: trồng cạn, chưa kiểm chứng tại địa phương.)'
    original=dict(main_answer='Kiểm tra đất [1] '+annotation+'.',
        reasons=['Chỉ khi đã ngập, thoát nước khi an toàn [2] '+annotation+'.',
                 'Không coi 48 giờ là ngưỡng chịu ngập.'],steps=[],notes=[],conditional_references=[],
        sources=[{'source_id':'a'},{'source_id':'b'}])
    snapshot=deepcopy(original);result=compact_reference_annotations(original)
    assert result['notes']==['Phạm vi nguồn dùng chung:\n\n[1] [2] '+annotation]
    assert 'Chỉ khi đã ngập, thoát nước khi an toàn [2]' in result['reasons'][0]
    assert result['reasons'][1]==original['reasons'][1]
    assert verify_public_annotation_factoring(original,result)[0]
    assert compact_reference_annotations(result)==result and original==snapshot


def test_annotation_retention_rejects_trace_only_missing_owner_and_changed_conditions():
    from app.services.agronomy.farmer_answer import compact_reference_annotations
    from pipelines.development_evaluation import verify_public_annotation_factoring
    annotation='(Điều kiện chung cho cây; hệ/phạm vi: trồng cạn, chưa kiểm chứng tại địa phương.)'
    original=dict(main_answer='Thu rau ăn lá [1] '+annotation+'.',
        reasons=['Không thu cây lấy hạt [2] '+annotation+'.'],steps=[],notes=[],conditional_references=[],
        sources=[{'source_id':'a'},{'source_id':'b'}])
    result=compact_reference_annotations(original)
    for change in ['missing_note','missing_owner','lost_negation']:
        bad=deepcopy(result)
        if change=='missing_note':bad['notes']=[]
        elif change=='missing_owner':bad['notes'][0]=bad['notes'][0].replace('[2] ','')
        else:bad['reasons'][0]=bad['reasons'][0].replace('Không thu','Thu')
        assert verify_public_annotation_factoring(original,bad)[0] is False


def test_annotation_compaction_does_not_merge_different_scopes_unknown_ages_or_selected_actions():
    from app.services.agronomy.farmer_answer import compact_reference_annotations
    original=dict(main_answer='Nguồn 20–30 ngày sau gieo [1] (Giai đoạn/phạm vi: thu hoạch.).',
        reasons=['Nguồn 20–30 ngày sau cấy [2] (Giai đoạn/phạm vi: cây con.).'],
        steps=[],notes=[],conditional_references=[],sources=[{'source_id':'a'},{'source_id':'b'}])
    assert compact_reference_annotations(original)==original
    original['reasons']=['Kiểm tra [2] (Không dùng nếu cây chưa đủ tuổi.).']
    assert compact_reference_annotations(original)==original
    original['reasons']=['Kiểm tra [2] (Giai đoạn/phạm vi: thu hoạch.).'];original['steps']=['Bước được chọn.']
    assert compact_reference_annotations(original)==original


def test_short_reference_prose_is_invertible_and_keeps_stage_numbers_sources_and_missing_fields():
    from app.services.agronomy.farmer_answer import compact_reference_annotations
    from pipelines.development_evaluation import verify_public_reference_compaction
    stage='Theo nguồn, cần đối chiếu phạm vi và điều kiện áp dụng của tài liệu [1].'
    original=dict(main_answer=stage,stage_context_note=stage,reasons=[
        'Tham khảo từ nguồn; chưa được kiểm chứng riêng cho Bình Định cũ. '+
        'Không coi 8–10 ngày sau bón là 8–10 ngày sau gieo. [1] '+('Nội dung nguồn giữ nguyên. '*65)],
        notes=['Điều kiện nguồn: Xác nhận đất tại ruộng.'],steps=[],conditional_references=[],sources=[{'source_id':'s','source_statement':'Dữ liệu gốc.'}],
        missing_information=['Diện tích.'])
    result=compact_reference_annotations(original)
    assert result['main_answer']==stage and result['sources']==original['sources']
    assert result['missing_information']==original['missing_information']
    assert 'Không coi 8–10 ngày sau bón là 8–10 ngày sau gieo.' in result['reasons'][0]
    assert verify_public_reference_compaction(original,result)[0]
    assert compact_reference_annotations(result)==result
    bad=deepcopy(result);bad['reasons'][0]=bad['reasons'][0].replace('Không coi','Coi')
    assert not verify_public_reference_compaction(original,bad)[0]


def test_unreviewed_equivalence_cannot_certify_source_prose_retention():
    from app.services.agronomy.farmer_answer import compact_reference_annotations
    from pipelines.development_evaluation import verify_public_reference_compaction
    original=dict(main_answer='Điều kiện nguồn: Kiểm tra đất. '+('Nội dung gốc. '*130),reasons=[],steps=[],notes=[],conditional_references=[],sources=[{'source_id':'s'}])
    result=compact_reference_annotations(original)
    bad=deepcopy(result);bad['public_wording_compaction']['edits'][0]['before']='Một điều kiện tự tạo.'
    assert not verify_public_reference_compaction(original,bad)[0]


def test_information_first_keeps_unknown_watering_conditions_and_still_answers():
    from app.services.agronomy.farmer_answer import information_first_sections
    disease='Chỉ khi đã quan sát dấu bệnh:\n\nKhi cây bệnh, kiểm tra cách tưới [1].\n\nKhông suy bệnh từ mưa.'
    new='Riêng cây mới gieo hoặc mới cấy:\n\nQuan sát 5–7 ngày đầu [2].\n\nPhạm vi và điều kiện của [2]:\n– Xác nhận ngày cấy; không suy lượng nước.'
    original=dict(main_answer='Chưa đủ thông tin để chốt lịch tưới hoặc lượng nước.\n\nBạn cho biết diện tích và cách tưới.',
        reasons=[disease,new],steps=[],conditional_references=[],notes=[],sources=[{'source_id':'s'}],farmer_clarity={'version':'v1'})
    snapshot=deepcopy(original);request=SimpleNamespace(question='Có nên tưới, bao nhiêu lít?')
    result=information_first_sections(original,request)
    assert result['main_answer'].startswith(new) and result['main_answer'].endswith(original['main_answer'])
    assert result['reasons']==[disease] and result['steps']==[]
    assert result['information_first']['filtered_blocks']==[] and result['sources']==original['sources']
    assert original==snapshot and information_first_sections(result,request)==result


def test_information_first_harvest_moves_whole_source_scope_without_approving_readiness():
    from app.services.agronomy.farmer_answer import information_first_sections
    fact='Nguồn A ghi 30–40 ngày sau gieo [1].'
    scope='Phạm vi và điều kiện của [1]:\n– Chỉ giống A; không dùng cho giống B.'
    other='Nguồn B ghi 20–30 ngày sau cấy [2].'
    original=dict(main_answer='Chưa thể kết luận cây đã sẵn sàng thu hoạch chỉ từ tuổi 25 ngày sau gieo.',
        reasons=['Mốc thu tham khảo; giữ riêng từng nguồn:\n\n'+fact+'\n\n'+scope+'\n\n'+other],
        steps=[],conditional_references=[],notes=['Cần xác nhận giống.'],sources=[{'source_id':'s'}],work_reference_layout={'task':'harvest'})
    result=information_first_sections(original,SimpleNamespace(question='25 ngày thu hoạch được chưa?'))
    assert result['main_answer']==fact+'\n\n'+scope+'\n\n'+original['main_answer']
    assert result['reasons']==['Mốc thu tham khảo; giữ riêng từng nguồn:\n\n'+other]
    assert result['notes']==original['notes'] and result['steps']==[]


def test_information_first_rain_keeps_coverage_warning_adjacent_and_does_not_drop_unknown_hours():
    from app.services.agronomy.farmer_answer import information_first_sections
    lack='Dự báo mưa trong khoảng hỏi còn thiếu giờ; các giờ thiếu không chứng minh trời khô.'
    wind='Chưa có mẫu gió phù hợp.';rain='Trong khoảng 00:00–06:00, lượng mưa dự báo 6 mm.'
    original=dict(main_answer='\n\n'.join([lack,wind,rain]),reasons=['Kiểm tra che [1].'],steps=[],conditional_references=[],notes=[],sources=[{'source_id':'s'}],work_reference_layout={'task':'rain_protection'})
    result=information_first_sections(original,SimpleNamespace(question='Che mưa thế nào?'))
    assert result['main_answer']=='\n\n'.join([rain,lack,wind])
    assert result['reasons']==original['reasons'] and result['steps']==[]
    no_warning=deepcopy(original);no_warning['main_answer']='\n\n'.join([wind,rain])
    assert information_first_sections(no_warning,SimpleNamespace(question='Che mưa thế nào?'))==no_warning


def test_information_first_fertilizer_keeps_relative_clock_and_material_restrictions_as_reference():
    from app.services.agronomy.farmer_answer import information_first_sections
    group='Đối chiếu lần bón tiếp theo:\n\nĐối chiếu nhật ký bón [1].\n\nPhạm vi và điều kiện của [1]:\n– 8–10 ngày sau lần thúc đầu, không phải sau gieo; không suy liều.'
    original=dict(main_answer='Chưa chốt lượng hoặc lịch bón phân cho ruộng này vì còn thiếu thông tin canh tác.',
        reasons=[group],steps=[],conditional_references=[],notes=['Cần ngày thu dự kiến.'],sources=[{'source_id':'s'}],work_reference_layout={'task':'fertilization'})
    result=information_first_sections(original,SimpleNamespace(question='Bón lúc nào?'))
    assert result['main_answer']==group+'\n\n'+original['main_answer']
    assert result['steps']==[] and result['notes']==original['notes'] and result['reasons']==[]


def test_information_first_never_rewrites_selected_steps_or_promotes_disease_as_general_irrigation():
    from app.services.agronomy.farmer_answer import information_first_sections
    original=dict(main_answer='Chưa đủ thông tin để chốt lịch tưới.',reasons=['Chỉ khi đã quan sát dấu bệnh:\n\nKiểm tra giờ tưới [1].'],
        steps=[],conditional_references=[],notes=[],sources=[{'source_id':'s'}],farmer_clarity={'version':'v1'})
    request=SimpleNamespace(question='Tưới bao nhiêu lít?')
    assert information_first_sections(original,request)==original
    for patch in [{'steps':['Bước đã được chọn [1].']},{'sources':[]},{'weather_explanation':{'direct':True}}]:
        sections=deepcopy(original);sections.update(patch)
        assert information_first_sections(sections,request)==sections


def test_farmer_terms_explain_age_origins_without_converting_numbers_or_urls():
    from app.services.agronomy.farmer_answer import farmer_terms
    text='Không coi 12 DAT là 12 DAS; 8–10 ngày sau lần bón, không phải DAS/DAT. RH chưa rõ. [3] https://example.test/DAS/12'
    result=farmer_terms(text)
    assert '12 ngày sau cấy' in result and '12 ngày sau gieo' in result
    assert '8–10 ngày sau lần bón' in result and 'không phải ngày sau gieo/ngày sau cấy' in result
    assert 'độ ẩm không khí chưa rõ' in result and '[3]' in result
    assert result.endswith('https://example.test/DAS/12')
    assert farmer_terms(result)==result
    assert farmer_terms('DAS_status và RETcA')=='DAS_status và RETcA'


def test_clarity_keeps_raw_sources_and_conditions_while_explaining_display_jargon():
    from app.services.agronomy.farmer_answer import clarify_farmer_sections,farmer_terms
    original=dict(main_answer='Chưa chốt lịch.',reasons=['Tham khảo [1].\n\nPhạm vi và điều kiện của [1]:\n– Không coi 8–10 ngày sau bón là DAS/DAT.'],
        notes=['Không có ngưỡng RH; không suy từ mưa.'],steps=[],conditional_references=[],
        sources=[dict(source_id='s',source_statement='RH, DAS/DAT gốc.',source_url='https://example.test/DAS')])
    snapshot=deepcopy(original);result=clarify_farmer_sections(original,SimpleNamespace(question='Bón lúc nào?'))
    assert result['sources']==snapshot['sources']
    assert '– Không coi 8–10 ngày sau bón là ngày sau gieo/ngày sau cấy.' in result['reasons'][0]
    assert result['farmer_clarity']['original_sections']['reasons']==original['reasons']
    assert result['notes']==[farmer_terms(original['notes'][0])]
    assert original==snapshot and clarify_farmer_sections(result,SimpleNamespace(question='Bón lúc nào?'))==result


def test_irrigation_clarity_keeps_disease_and_new_transplant_contexts_conditional():
    from app.services.agronomy.farmer_answer import clarify_farmer_sections
    disease='Khi cây có dấu bệnh tại ruộng, kiểm tra giờ tưới [1].\n\nChỉ áp dụng sau quan sát; không ngừng mọi tưới khi thiếu nước.'
    transplant='Quan sát xà lách mới cấy trong 5–7 ngày đầu [2].\n\nPhải xác nhận ngày cấy.'
    hot='Nhiệt độ cao (70 đến 80 °F) cùng với đất khô có thể khiến cây ra hoa [3].'
    original=dict(main_answer='Chưa đủ để chốt lượng nước.',reasons=[disease,transplant,hot],notes=[],steps=[],
        conditional_references=['Nguồn ET, chưa phải lượng tưới [4].'],sources=[{'source_id':'s'}],
        irrigation_reading_original_sections={},section_labels={'conditional_references':'Số liệu nguồn; chưa dùng để tính lượng tưới'})
    original['irrigation_reading_original_sections']={'main_answer':'Bản trước'}
    result=clarify_farmer_sections(original,SimpleNamespace(question='Tưới bao nhiêu lít?'))
    assert result['main_answer']==original['main_answer'] and result['steps']==[]
    assert any(b.startswith('Chỉ khi đã quan sát dấu bệnh:') and disease in b for b in result['reasons'])
    assert any(b.startswith('Riêng cây mới gieo hoặc mới cấy:') and transplant in b for b in result['reasons'])
    assert any(b.startswith('Tham khảo khi có nóng và đất khô:') and hot in b for b in result['reasons'])


def test_clarity_does_not_discard_background_or_separate_flood_action_from_prerequisites():
    from app.services.agronomy.farmer_answer import clarify_farmer_sections
    background='Thông tin về cây và phạm vi của cách che:\n\nCây không chịu ẩm kéo dài [1].'
    flood='Chỉ xử lý sau khi đã quan sát ruộng úng hoặc ngập:\n\nNếu đã ngập và ruộng an toàn, kiểm tra thoát nước [2].\n\nKhông coi 48 giờ là ngưỡng chịu ngập.'
    prepare='Chuẩn bị che và thoát nước theo nguồn:\n\nKiểm tra che trước mưa [3].'
    original=dict(main_answer='Mưa thiếu giờ.',reasons=[prepare,background,flood],notes=[],steps=[],conditional_references=[],
        sources=[],work_reference_layout={'task':'rain_protection'})
    result=clarify_farmer_sections(original,SimpleNamespace(question='Mưa cần che thế nào?'))
    assert result['reasons']==[prepare,flood,background]
    assert result['sources']==[] and result['steps']==[]


def test_clarity_preserves_exact_stage_span_used_by_the_callers_duplicate_guard():
    from app.services.agronomy.farmer_answer import clarify_farmer_sections
    stage='Theo nguồn, cây 12 ngày sau gieo là ước tính [2]. Nguồn chung; cần kiểm tra hình thái.'
    original=dict(main_answer='Chưa chốt lịch.\n\n'+stage,stage_context_note=stage,
        reasons=['Không đổi mốc sang DAS/DAT [1].'],notes=[],steps=[],conditional_references=[],sources=[])
    result=clarify_farmer_sections(original,SimpleNamespace(question='Bón lúc nào?'))
    assert stage in result['main_answer'] and result['main_answer'].count(stage)==1
    assert result['stage_context_note']==stage


def test_work_layout_keeps_relative_fertilizer_clocks_with_their_source_blocks():
    from app.services.agronomy.farmer_answer import organize_work_references
    from app.services.agronomy.presentation import render_sections
    first='Đếm 2–3 lá thật trước khi cân nhắc bón [1].\n\nPhạm vi và điều kiện của [1]:\n– Không suy liều từ tuổi.'
    second='Đối chiếu lần thúc thứ hai [2].\n\nPhạm vi và điều kiện của [2]:\n– 8–10 ngày sau lần thúc trước, không phải sau gieo.'
    stop='Kiểm tra ngừng đạm trước thu hoạch [3].\n\nPhạm vi và điều kiện của [3]:\n– Ít nhất 7 ngày trước thu, không phải 7 ngày sau gieo.'
    sources=[dict(source_id=str(i),source_version_id='v'+str(i),title='Nguồn',page_or_section='trang 1',source_url='https://example.test') for i in range(1,4)]
    original=dict(main_answer='Chưa chốt lịch bón.\n\n'+second,reasons=[stop],conditional_references=[first],
                  notes=['Thông tin cần bổ sung: ngày bón trước và ngày thu dự kiến.'],sources=sources,steps=[],canonical_claim_ids=['a','b','c'])
    request=SimpleNamespace(question='Ngày mai bón phân lúc nào?')
    snapshot=deepcopy(original);result=organize_work_references(original,request)
    assert result['main_answer'].startswith('Chưa chốt lịch bón.')
    assert 'Thông tin cần bổ sung:' in result['main_answer']
    answer=render_sections(result,'reference')
    assert answer.index(first)<answer.index(second)<answer.index(stop)
    for block in (first,second,stop):assert block in answer
    assert result['sources']==sources and result['canonical_claim_ids']==['a','b','c']
    assert result['steps']==[] and result['presentation']=='source_bound_analysis'
    assert original==snapshot and organize_work_references(result,request)==result


def test_work_layout_cannot_turn_an_observed_flood_reference_into_pre_rain_advice():
    from app.services.agronomy.farmer_answer import organize_work_references
    source=dict(source_id='s',source_version_id='v')
    observed='Nếu đã quan sát rau bị ngập, kiểm tra thoát nước khi an toàn [1].\n\nChỉ áp dụng khi chưa đến kỳ thu, còn xanh; không coi 48 giờ là ngưỡng chịu ngập.'
    prep='Kiểm tra kết cấu che hiện có trước mưa [1].'
    notes=['Mưa dự báo không chứng minh ruộng đã ngập.','Không vào ruộng khi còn nguy hiểm.']
    original=dict(main_answer='Mưa còn thiếu giờ; chưa chốt lịch.',reasons=[prep],steps=[],
                  conditional_references=[observed],notes=notes,sources=[source])
    result=organize_work_references(original,SimpleNamespace(question='Mưa gió cần che chắn thế nào?'))
    groups=result['work_reference_layout']['groups']
    assert groups['Chỉ xử lý sau khi đã quan sát ruộng úng hoặc ngập']==[observed]
    assert observed not in groups['Chuẩn bị che và thoát nước theo nguồn']
    public='\n\n'.join([result['main_answer'],*result['reasons']])
    for block in [observed,prep,*notes]:assert block in public


def test_work_layout_keeps_conflicting_harvest_sources_and_sowing_transplant_clocks_separate():
    from app.services.agronomy.farmer_answer import organize_work_references
    a='Nguồn A ghi 30–40 ngày sau gieo [1].\n\nPhạm vi và điều kiện của [1]:\n– Chỉ cho giống A.'
    b='Nguồn B ghi 20–30 ngày sau cấy [2].\n\nPhạm vi và điều kiện của [2]:\n– Không đổi sang tuổi sau gieo.'
    result=organize_work_references(dict(main_answer='Chưa xác nhận thu được.\n\n'+a,reasons=[b],notes=[],steps=[],
        conditional_references=[],sources=[dict(source_id='a',source_version_id='va'),dict(source_id='b',source_version_id='vb')]),
        SimpleNamespace(question='25 ngày sau gieo thu hoạch chưa?'))
    groups=result['work_reference_layout']['groups']
    assert groups['Mốc thu tham khảo; giữ riêng từng nguồn']==[a,b]
    assert '30–40 ngày sau gieo' in result['reasons'][0] and '20–30 ngày sau cấy' in result['reasons'][0]
    bracketed='Có thể bắt đầu thu sau 20-30(-50) ngày tính từ gieo [1].'
    result=organize_work_references(dict(main_answer='Chưa chốt ngày thu.',reasons=[bracketed],notes=[],steps=[],
        conditional_references=[],sources=[dict(source_id='a',source_version_id='va')]),SimpleNamespace(question='Thu hoạch chưa?'))
    assert result['work_reference_layout']['groups']['Mốc thu tham khảo; giữ riêng từng nguồn']==[bracketed]
    month='Sau khi gieo trên 1 tháng thì có thể thu hoạch thân, lá [1].'
    result=organize_work_references(dict(main_answer='Chưa chốt ngày thu.',reasons=[month],notes=[],steps=[],
        conditional_references=[],sources=[dict(source_id='a',source_version_id='va')]),SimpleNamespace(question='Thu hoạch chưa?'))
    assert result['work_reference_layout']['groups']['Mốc thu tham khảo; giữ riêng từng nguồn']==[month]


def test_work_layout_preserves_unknown_material_as_a_reference_without_guessing_a_bon_stage():
    from app.services.agronomy.farmer_answer import organize_work_references
    unknown='Quy trình lạ có điều kiện X [1].\n\nKhông áp dụng nếu chưa xác nhận cách trồng.'
    result=organize_work_references(dict(main_answer='Chưa chốt lịch.',reasons=[unknown],notes=[],steps=[],
        conditional_references=[],sources=[dict(source_id='a',source_version_id='va')]),SimpleNamespace(question='Bón phân lúc nào?'))
    assert result['work_reference_layout']['groups']['Tham khảo khác; giữ điều kiện nguồn']==[unknown]


def test_work_layout_does_not_rewrite_authorized_steps_direct_weather_or_unversioned_sources():
    from app.services.agronomy.farmer_answer import organize_work_references
    base=dict(main_answer='Kết luận [1].',reasons=['Một tham khảo.'],notes=[],steps=[],
        sources=[dict(source_id='s',source_version_id='v')],conditional_references=[])
    request=SimpleNamespace(question='Bón phân lúc nào?')
    for patch in ({'steps':['Thao tác đã chọn [1].']},{'weather_explanation':{'direct':True}},
                  {'sources':[{'source_id':'s'}]}, {'main_answer':'Kết luận [1].'}):
        sections=deepcopy(base);sections.update(patch)
        assert organize_work_references(sections,request)==sections
    sections=deepcopy(base);sections['main_answer']='Chưa chốt lịch.'
    assert organize_work_references(sections,SimpleNamespace(question='Tưới bao nhiêu lít?'))==sections


def test_polish_merges_exact_action_with_entire_condition_and_is_idempotent():
    from app.services.agronomy.farmer_answer import polish_sections
    request=SimpleNamespace(question='Ngày mai có cần che mưa?',crop='cai_xanh')
    action='Kiểm tra che mưa và thoát nước.'
    condition='chỉ khi có 4-5 lá thật; kiểm tra gió trước khi che [2]'
    original=dict(main_answer='Với cải xanh, '+action+' [1] (Điều kiện chung cho cây.)',
        reasons=[],steps=['Trước khi làm: '+condition],
        conditional_references=[action+' Điều kiện: '+condition],notes=[],
        sources=[{'source_id':'s1'}],canonical_claim_ids=['c1'])
    snapshot=deepcopy(original)
    result=polish_sections(original,request)
    assert condition in result['main_answer']
    assert not result['conditional_references'] and not result['steps']
    assert result['sources']==snapshot['sources'] and result['canonical_claim_ids']==['c1']
    assert original==snapshot and polish_sections(result,request)==result


def test_polish_does_not_merge_negation_or_different_planting_method():
    from app.services.agronomy.farmer_answer import polish_sections
    request=SimpleNamespace(question='Tưới thế nào?',crop='cai_xanh')
    for main in ['Không tưới cây đã cấy. [1]', 'Tưới cây gieo trực tiếp. [1]']:
        references=['Tưới cây đã cấy. Điều kiện: kiểm tra thực địa [2]']
        result=polish_sections(dict(main_answer=main,conditional_references=references),request)
        assert result['main_answer']==main and result['conditional_references']==references


def test_fertilizer_conditions_remain_verbatim_in_separate_paragraphs():
    from app.services.agronomy.farmer_answer import polish_sections
    request=SimpleNamespace(question='Ngày mai bón phân được không?',crop='ngo')
    condition='chỉ sau lần thúc trước 10–15 ngày; không coi là DAS; không suy liều [2]'
    original=dict(main_answer='Kiểm tra nhật ký bón [1].',
        conditional_references=['Đối chiếu lịch nguồn. Điều kiện: '+condition],notes=['Không dùng phân tươi.'])
    result=polish_sections(original,request)
    assert '\n\nĐiều kiện: '+condition in result['conditional_references'][0]
    assert result['notes']==original['notes'] and result['main_answer']==original['main_answer']
    assert polish_sections(result,request)==result


def test_fertilizer_whole_blocks_are_read_first_second_then_withholding_not_a_new_schedule():
    from app.services.agronomy.farmer_answer import polish_sections
    request=SimpleNamespace(question='Ngày mai bón phân được không?',crop='ngo')
    generic='cần đối chiếu phạm vi và điều kiện áp dụng của tài liệu'
    first='Đếm lá thật trước khi cân nhắc thúc lần một. Điều kiện: '+generic+'; không bón khi thiếu nhật ký [3]'
    second='Đối chiếu ngày thúc đầu trước khi cân nhắc lần thúc thứ hai. [1]\n\nPhạm vi và điều kiện của [1]:\n– 8–10 ngày sau lần thúc trước, không phải DAS.'
    stop='Kiểm tra ngày thu để ngừng bón đạm. Điều kiện: '+generic+' [2]'
    original=dict(main_answer='Chưa chốt lịch bón.\n\n'+second,reasons=[stop],conditional_references=[first],
                  sources=[{'source_id':'s1'},{'source_id':'s2'},{'source_id':'s3'}],notes=['Giữ nguyên hạn chế nguồn.'])
    snapshot=deepcopy(original);result=polish_sections(original,request)
    assert result['main_answer']=='Chưa chốt lịch bón.'
    assert result['reasons'][0].startswith('Đếm lá thật')
    assert result['reasons'][1]==second and result['reasons'][2].startswith('Kiểm tra ngày thu')
    assert '[2]' in result['reasons'][2], 'Factoring a condition must not detach the action citation'
    assert 'không bón khi thiếu nhật ký' in result['reasons'][0]
    assert any(generic in note and '[2]' in note and '[3]' in note for note in result['notes'])
    assert result['sources']==original['sources'] and result['notes'][-1]==original['notes'][0]
    assert result['presentation_order_original_sections']['main_answer']==snapshot['main_answer']
    assert original==snapshot and polish_sections(result,request)==result


def test_polish_groups_known_missing_fields_and_keeps_weather_when_asked():
    from app.services.agronomy.farmer_answer import polish_sections
    weather='Chưa có dự báo phù hợp/còn mới cho khoảng hỏi; chưa chốt lịch chăm sóc từ thời tiết.'
    location='Vị trí canh tác để lấy dự báo cho đúng địa điểm.'
    request=SimpleNamespace(question='Ngày mai mưa có làm cây bị bệnh không?',crop='ngo')
    result=polish_sections(dict(main_answer='Chưa đủ căn cứ chẩn đoán.',notes=[weather,location,
        'Cách tưới đang dùng.','Ghi chú nguồn phải giữ.']),request)
    assert weather in result['notes'] and 'Ghi chú nguồn phải giữ.' in result['notes']
    assert 'Thông tin cần bổ sung: vị trí canh tác; cách tưới.' in result['notes']
    request.question='Dùng thuốc nào cho sâu bệnh?'
    result=polish_sections(dict(main_answer='Chưa đủ căn cứ chẩn đoán.',notes=[weather,location]),request)
    assert not result['notes']


def test_irrigation_follow_up_precedes_sources_without_authorizing_water_or_losing_limits():
    from app.services.agronomy.farmer_answer import polish_sections
    request=SimpleNamespace(question='Ngày mai tưới bao nhiêu lít?',crop='cai_xanh')
    warning='Chưa có dự báo phù hợp/còn mới cho khoảng hỏi; chưa chốt lịch chăm sóc từ thời tiết.'
    action='Kiểm tra ẩm đất trước khi cân nhắc tưới. [1]'
    original=dict(main_answer='Chưa chốt lượng hoặc lịch tưới cho ruộng này vì còn thiếu thông tin canh tác.\n\n'+action,
        reasons=['Không suy lượng tưới từ độ ẩm không khí. [2]'],steps=[],
        sources=[{'source_id':'s1'},{'source_id':'s2'}],
        notes=['Diện tích được tưới.','Cách tưới đang dùng.','Vị trí canh tác để lấy dự báo cho đúng địa điểm.',
               'Tuổi cây và mốc tính từ gieo, cấy hay lần cắt trước.',warning,'Không dùng nước chưa được xử lý.'])
    snapshot=deepcopy(original);result=polish_sections(original,request)
    assert 'Bạn cho biết diện tích được tưới và cách tưới.' in result['main_answer']
    assert result['main_answer'].startswith('Chưa đủ thông tin để chốt lịch tưới hoặc lượng nước.')
    assert warning in result['main_answer'] and action not in result['main_answer']
    assert 'vị trí canh tác' in result['main_answer'] and 'tuổi cây và mốc tính từ gieo' in result['main_answer']
    assert result['reasons']==[action,*snapshot['reasons']]
    assert result['notes']==['Không dùng nước chưa được xử lý.']
    assert not result['steps'] and result['sources']==original['sources']
    assert result['irrigation_reading_original_sections']['reasons']==original['reasons']
    assert result['irrigation_reading_original_sections']['notes'].count(original['notes'][-1])==1
    assert original==snapshot and polish_sections(result,request)==result


def test_irrigation_follow_up_asks_only_existing_missing_fields_and_keeps_unknown_limits():
    from app.services.agronomy.farmer_answer import polish_sections
    request=SimpleNamespace(question='Tưới bao nhiêu lít?',crop='ngo')
    result=polish_sections(dict(
        main_answer='Chưa chốt lượng hoặc lịch tưới cho ruộng này vì còn thiếu thông tin canh tác.\n\nTheo nguồn [1].',
        sources=[{'source_id':'s1'}],notes=['Cách tưới đang dùng.','Điều kiện mới chưa biết: không tưới khi X.']),request)
    assert 'Bạn cho biết cách tưới.' in result['main_answer']
    assert 'diện tích' not in result['main_answer'] and 'Chưa có dự báo' not in result['main_answer']
    assert result['notes']==['Điều kiện mới chưa biết: không tưới khi X.']


def test_irrigation_reading_order_does_not_replace_an_authorized_or_mixed_task():
    from app.services.agronomy.farmer_answer import polish_sections
    abstention='Chưa chốt lượng hoặc lịch tưới cho ruộng này vì còn thiếu thông tin canh tác.'
    for question,main,steps in [
        ('Tưới bao nhiêu lít?','Kế hoạch đã được duyệt.\n\nNguồn [1].',['Bước đã duyệt [1].']),
        ('Tưới bao nhiêu lít?','Một câu mở đầu chưa được nhận diện.\n\nNguồn [1].',[]),
        ('Ngày mai bón và tưới bao nhiêu lít?',abstention+'\n\nNguồn [1].',[]),
    ]:
        original=dict(main_answer=main,steps=steps,sources=[{'source_id':'s1'}],notes=['Cách tưới đang dùng.'])
        result=polish_sections(original,SimpleNamespace(question=question,crop='ngo'))
        assert 'irrigation_reading_original_sections' not in result
        assert 'Bạn cho biết' not in result['main_answer']
        assert result['steps']==steps


def test_system_transfer_question_answers_scope_without_care_actions_but_keeps_trace():
    from app.services.agronomy.farmer_answer import polish_sections
    request=SimpleNamespace(crop='rau_muong',question='Thông số thủy sinh có dùng chung cho rau muống cạn không?')
    sections=dict(main_answer='Không áp dụng nguyên.\n\nKiểm tra tưới [1].',reasons=['Kiểm tra nước [2].'],
        notes=['Điều kiện nguồn phải giữ trong trace.'],steps=[],conditional_references=[],
        sources=[{'source_id':'s1'},{'source_id':'s2'}],canonical_claim_ids=['c1','c2'])
    original=deepcopy(sections);result=polish_sections(sections,request)
    assert 'Không áp dụng nguyên thông số thủy sinh' in result['main_answer']
    assert not result['reasons'] and not result['steps']
    assert result['scope_comparison_original_sections']['notes']==original['notes']
    assert result['sources']==original['sources'] and result['canonical_claim_ids']==original['canonical_claim_ids']
    assert '[1]' in result['notes'][0] and '[2]' in result['notes'][0]
    assert sections==original and polish_sections(result,request)==result
    # A real request to irrigate/fertilise must not be hidden by scope wording.
    request.question='Thông số thủy sinh có áp dụng cho rau muống cạn để tưới bao nhiêu lít ngày mai?'
    result=polish_sections(sections,request)
    assert result['main_answer']==original['main_answer'] and result['reasons']==original['reasons']

START=datetime(2026,11,29,tzinfo=timezone(timedelta(hours=7)))


def test_shared_conditions_preserve_each_source_clock_and_every_citation_membership():
    from app.services.agronomy.farmer_answer import compact_source_conditions
    shared='Không dùng mưa dự báo để suy lượng phân hoặc xác nhận tình trạng thực tế của cây và đất.'
    a='Action A [1].\n\nPhạm vi và điều kiện của [1]:\n– '+shared+'\n– Sau lần thúc đầu 10–15 ngày; không phải DAS.'
    b='Action B [2].\n\nPhạm vi và điều kiện của [2]:\n– '+shared+'\n– Trước thu hoạch 7 ngày; phải biết ngày thu.'
    original=dict(main_answer=a,reasons=[b],sources=[{'id':'a'},{'id':'b'}],canonical_claim_ids=['a','b'])
    snapshot=deepcopy(original);result=compact_source_conditions(original)
    assert result['source_condition_compaction']['characters_after']<result['source_condition_compaction']['characters_before']
    assert '10–15 ngày; không phải DAS' in result['main_answer']
    assert 'Trước thu hoạch 7 ngày' in result['reasons'][0]
    common=result['reasons'][-1]
    assert common.startswith('Điều kiện chung của [1] [2]:') and common.count(shared)==1
    assert result['source_condition_compaction']['ledger']==[dict(condition='– '+shared,citations=[1,2],original_occurrences=2)]
    assert result['sources']==original['sources'] and result['canonical_claim_ids']==['a','b']
    assert original==snapshot and compact_source_conditions(result)==result


def test_condition_compaction_never_unifies_similar_numbers_negation_or_unknown_headings():
    from app.services.agronomy.farmer_answer import compact_source_conditions
    for text_a,text_b,header in [
        ('Không tưới khi đất ướt.','Tưới khi đất ướt.','Phạm vi và điều kiện của [2]:'),
        ('Sau lần bón 10–15 ngày.','Sau gieo 10–15 ngày.','Phạm vi và điều kiện của [2]:'),
        ('Trước thu 7 ngày.','Trước thu 10 ngày.','Phạm vi và điều kiện của [2]:'),
        ('Điều kiện chưa biết phải giữ nguyên.','Điều kiện chưa biết phải giữ nguyên.','Phạm vi và điều kiện của [99]:'),
        ('Điều kiện chưa biết phải giữ nguyên.','Điều kiện chưa biết phải giữ nguyên.','Một đoạn chưa được nhận diện:'),
    ]:
        original=dict(main_answer='A [1].\n\nPhạm vi và điều kiện của [1]:\n– '+text_a,
            reasons=['B [2].\n\n'+header+'\n– '+text_b],sources=[{},{}])
        result=compact_source_conditions(original)
        assert not result.get('source_condition_compaction')
        assert result['main_answer']==original['main_answer'] and result['reasons']==original['reasons']


def test_public_wording_fixes_source_wrapping_without_losing_ranges_or_lists():
    from app.services.agronomy.farmer_answer import public_text
    text='Với ngò rí, Đối chiếu 10–15 ngày sau gieo .\n\nNguồn nêu 25-\n30 °C.\n\nĐiều kiện:\n– Không suy liều.\n– Kiểm tra ruộng.'
    value=public_text(text)
    assert 'Với ngò rí, đối chiếu 10–15 ngày sau gieo.' in value
    assert '25- 30 °C' in value and '\n– Không suy liều.\n– Kiểm tra ruộng.' in value
    assert public_text(text.replace('\n','\r\n'))==value


def test_stage_explanation_is_visible_once_after_weather_first_grouping():
    from app.services.agronomy.farmer_answer import polish_sections
    note='Theo nguồn, cây 12 ngày sau gieo được ước tính là cây con [1]; cần kiểm tra hình thái.'
    original=dict(main_answer='Dự báo còn thiếu giờ.',stage_context_note=note,
        reasons=[note+'\n\nNguồn che chắn có điều kiện [2].'],conditional_references=[],notes=[],steps=[],sources=[{},{}])
    result=polish_sections(original,SimpleNamespace(question='Ngày mai có mưa, cần che chắn không?',crop='cai_xanh'))
    text='\n\n'.join([result['main_answer'],*result['reasons'],*result['conditional_references']])
    assert text.count(note)==1 and result['main_answer'].startswith(note)
    assert 'Nguồn che chắn có điều kiện [2].' in result['reasons'][0]
    assert result['stage_context_note']==note and result['sources']==original['sources']


def test_direct_weather_answer_does_not_gain_an_unrequested_stage_explanation():
    from app.services.agronomy.farmer_answer import polish_sections
    original=dict(main_answer='Nhiệt độ dự báo 25 °C.',stage_context_note='Cây con theo nguồn [1].',
        weather_explanation={'direct':True},reasons=[],conditional_references=[],notes=[],steps=[],sources=[{}])
    result=polish_sections(original,SimpleNamespace(question='Ngày mai nhiệt độ bao nhiêu?',crop='cai_xanh'))
    assert result['main_answer']==original['main_answer'] and not result['reasons']


def test_cover_grouping_preserves_observed_flood_limits_and_does_not_hide_drainage_checks():
    from app.services.agronomy.farmer_answer import task_reference_groups
    weather='Dự báo mưa trong khoảng hỏi còn thiếu giờ; các giờ thiếu không chứng minh trời khô.'
    observed='Nếu đã quan sát ruộng bị ngập và an toàn để vào, kiểm tra rãnh. [2]'
    drainage='Kiểm tra, giữ thông mương rãnh theo quan sát ruộng. [3]'
    warning='Hạn chế nguồn: Mưa dự báo không chứng minh ruộng đã ngập; không vào ruộng khi còn nguy hiểm.'
    unknown='Giới hạn chưa biết: không thao tác khi điều kiện X chưa được xác nhận.'
    sections=dict(main_answer='Che theo giai đoạn 4-5 lá thật. [1]',reasons=[weather,observed,'Ghi chú không phải dự báo.'],
        conditional_references=[drainage],notes=[warning,unknown],sources=[{'source_id':'s1'}],steps=[])
    original=deepcopy(sections)
    result=task_reference_groups(sections,SimpleNamespace(question='Mưa gió cần che chắn thế nào?'))
    assert result['main_answer']==weather
    assert drainage in result['reasons'] and 'Ghi chú không phải dự báo.' in result['reasons']
    assert result['conditional_references'][0].startswith(observed)
    assert warning in result['conditional_references'][0] and unknown in result['notes']
    assert '4-5 lá thật' in result['reasons'][0] and sections==original


def test_task_grouping_keeps_unknown_restriction_suffix_and_measurements_out_of_actions():
    from app.services.agronomy.farmer_answer import task_reference_groups
    known='Điều kiện nguồn: Xác nhận ngày cấy; quan sát cây tại ruộng.'
    unknown=known+' Cần xác nhận thêm điều kiện mới Y.'
    measurement='Lượng bốc thoát hơi nước 2–3 mm/ngày; mức 6–8 mm chưa có khoảng tính. [2]'
    sections=dict(main_answer='Chưa xác định lượng tưới.',reasons=['Kiểm tra cây. [1]',measurement],
        conditional_references=[],notes=[unknown],sources=[{'source_id':'s1'}],steps=[],
        irrigation_reading_original_sections={})
    # A populated trace identifies the guarded missing-context branch only.
    sections['irrigation_reading_original_sections']={'main_answer':'Trước khi đổi thứ tự.'}
    result=task_reference_groups(sections,SimpleNamespace(question='Tưới bao nhiêu lít?'))
    assert result['notes']==[unknown] and result['reasons']==['Kiểm tra cây. [1]']
    assert result['conditional_references']==[measurement] and not result['steps']


def test_harvest_groups_factor_only_complete_age_lines_without_combining_conflicting_ranges():
    from app.services.agronomy.farmer_answer import task_reference_groups
    age='– Mốc tuổi nguồn: ngày sau gieo ; không đổi sang mốc tuổi khác hoặc tự gán khoảng giai đoạn.'
    canh='Tham khảo cải canh: 20–30 ngày. [1]\n\nĐiều kiện:\n'+age
    be='Tham khảo cải bẹ: 30–40 ngày, mục khác ghi 30–50; không hợp nhất. [2]\n\nĐiều kiện:\n'+age
    unknown='Theo nguồn khác. [3]\n\nĐiều kiện:\n'+age+' Điều kiện thêm phải giữ.'
    sections=dict(main_answer='Chưa xác nhận thu từ tuổi đã nhập.\n\n'+canh,reasons=[unknown,be],notes=[],sources=[{'source_id':'s'}])
    result=task_reference_groups(sections,SimpleNamespace(question='Thu hoạch được chưa?'))
    assert result['main_answer']=='Chưa xác nhận thu từ tuổi đã nhập.'
    assert '20–30' in result['reasons'][0] and '30–40' in result['reasons'][1] and '30–50' in result['reasons'][1]
    assert unknown in result['reasons'][2]
    assert result['notes']==['Mốc tuổi của [1] [2]: ngày sau gieo; không đổi mốc tuổi hoặc tự gán khoảng giai đoạn.']


def test_task_groups_do_not_reclassify_approved_steps_or_mixed_fertilizer_question():
    from app.services.agronomy.farmer_answer import task_reference_groups
    original=dict(main_answer='Kế hoạch đã được duyệt [1].',reasons=['Dự báo mưa còn thiếu giờ.'],
        steps=['Bước đã duyệt [1].'],sources=[{'source_id':'s'}],notes=[])
    result=task_reference_groups(original,SimpleNamespace(question='Mưa gió cần che chắn thế nào?'))
    assert result==original
    assert task_reference_groups(original,SimpleNamespace(question='Bón phân và che mưa thế nào?'))==original


def fixture(question='Trồng ngày mai hay ngày kia tốt hơn?'):
    points=[]
    for hour in range(48):
        end=START+timedelta(hours=hour+1)
        points.append(SimpleNamespace(valid_time=end,precipitation_interval_start=end-timedelta(hours=1),
            precipitation_interval_end=end,precipitation_mm=2 if hour<24 else 0,
            temperature_c=24,wind_speed_m_s=3))
    weather=SimpleNamespace(requested_start=START,requested_end=START+timedelta(days=2))
    hourly=SimpleNamespace(status='available',points=points)
    request=SimpleNamespace(question=question,planting_method=None)
    sections=dict(main_answer='Hướng dẫn có điều kiện [1].',sources=[dict(source_id='source-1')],
        canonical_claim_ids=['claim-1'],notes=['Chỉ áp dụng cho cây con.'],reasons=[],steps=['Bước được duyệt [1].'],conditional_references=[])
    return request,weather,hourly,sections

def test_compare_rain_does_not_authorize_planting_or_drop_source_conditions():
    request,weather,hourly,sections=fixture();original=deepcopy(sections)
    result=farmer_sections(sections,request,weather,hourly)
    assert '48 mm' in result['main_answer'] and '0 mm' in result['main_answer']
    assert '30/11 ít mưa hơn' in result['main_answer']
    assert 'Nếu xét riêng lượng mưa' in result['main_answer'] and 'điều kiện gieo trồng thực tế' in result['main_answer']
    assert result['steps']==[]
    assert result['sources']==original['sources'] and result['canonical_claim_ids']==original['canonical_claim_ids']
    details='\n\n'.join(result['conditional_references'])
    for part in [original['main_answer'],*original['steps']]:assert part in details
    assert result['notes']==original['notes']
    assert sections==original

def test_missing_day_cannot_win_comparison_by_having_less_rain():
    request,weather,hourly,sections=fixture();hourly.points=hourly.points[:-1]
    result=farmer_sections(sections,request,weather,hourly)
    assert 'chưa phủ đủ' in result['main_answer'] and 'ít mưa hơn' not in result['main_answer']

def test_rain_and_wind_both_required_before_describing_spray_window():
    request,weather,hourly,sections=fixture('Hôm nay khoảng nào phun ít gió và không mưa?')
    for point in hourly.points:point.wind_speed_m_s=None
    result=farmer_sections(sections,request,weather,hourly)
    assert 'Chưa chọn được' in result['main_answer']
    assert 'nhãn' in ' '.join(result['reasons']) and 'sản phẩm nào' in result['follow_up_question']
    assert not result['steps']

def test_least_wind_dry_hour_is_a_comparison_not_a_safe_pesticide_threshold():
    request,weather,hourly,sections=fixture('Chọn giờ phun ít gió và không mưa?')
    hourly.points[-2].wind_speed_m_s=.5
    result=farmer_sections(sections,request,weather,hourly)
    assert '0,5 m/s' in result['main_answer']
    assert 'chưa xác nhận đủ điều kiện phun' in result['main_answer']

def test_post_rain_is_not_treated_as_just_a_weather_value_question():
    question='Sau đợt mưa này cần lưu ý gì cho rau?'
    assert not direct_weather_question(question) and intent(question)=='post_rain'
    request,weather,hourly,sections=fixture(question)
    result=farmer_sections(sections,request,weather,hourly)
    assert result['main_answer'].startswith('Từ ') and 'kiểm tra ruộng' in result['main_answer']
    assert 'đọng nước' in result['follow_up_question'] and not result['steps']
    assert intent('Trong ngày mai có mưa không?') is None

def test_duplicate_or_partial_intervals_are_never_summed_as_a_complete_day():
    request,weather,hourly,_=fixture()
    evidence=weather_comparison(request.question,weather,hourly)
    duplicate=[*evidence['points'],evidence['points'][0]]
    assert not period(duplicate,START,START+timedelta(days=1))['complete']
    assert period(duplicate,START,START+timedelta(days=1))['rain_mm'] is None
    p=evidence['points'][0];p['start']=START-timedelta(hours=5)
    assert period([p],START,START+timedelta(hours=1))['rain_mm'] is None

def test_ai_does_not_fall_back_to_available_hourly_points():
    request,weather,hourly,sections=fixture()
    assert weather_comparison(request.question,weather,hourly,{'mode':'shadow','error':'MISSING'}) is None

def test_wind_question_does_not_introduce_pesticide_advice():
    request,weather,hourly,sections=fixture('Khoảng nào hôm nay gió thấp và không mưa?')
    result=farmer_sections(sections,request,weather,hourly)
    assert 'phun' not in result['main_answer'] and result.get('follow_up_question') is None

def test_two_days_with_different_requested_hours_cannot_be_ranked():
    request,weather,hourly,sections=fixture()
    weather.requested_start+=timedelta(hours=12)
    result=farmer_sections(sections,request,weather,hourly)
    assert 'ít mưa hơn' not in result['main_answer']

def test_colloquial_horizons_and_comparison_days_are_resolved_before_weather_lookup():
    from app.services.chat.service import ChatService
    for question,days in [('Hai tuần tới cần chú ý gì?',14),('Tuần tới ngày nào lạnh hơn?',7),('Trồng ngày mai hay ba ngày nữa tốt hơn?',3)]:
        value=ChatService._local_understanding(question,START,afternoon_start_hour=12,afternoon_end_hour=18)
        assert (value.end_date-value.start_date).days+1==days

def test_public_answer_avoids_model_identity_but_preserves_raw_metadata():
    request,weather,hourly,sections=fixture('Nhiệt độ ngày mai thế nào?')
    sections.update(main_answer='RH suy từ T/Td: 90%.',weather_attribution=['Surface L8_neighbor/M0; trạng thái khởi tạo IFS; tham số xác suất đã khóa'])
    result=farmer_sections(sections,request,weather,hourly)
    assert result['main_answer']=='Độ ẩm không khí: 90%.'
    assert result['weather_attribution']==['Bản dự báo đã chọn']
    assert 'IFS' in sections['weather_attribution'][0]


def test_forecast_rain_and_bo_sung_do_not_turn_irrigation_into_post_rain():
    assert intent('Dự báo chiều có mưa thì có nên tưới bổ sung nữa không?')=='irrigation'
    assert intent('Rau trồng cạn chiều nay có cần tưới không?')=='irrigation'
    assert intent('Mưa làm rau bị úng, tôi cần lưu ý gì?')=='post_rain'
    assert intent('Vừa có mưa, sau đó cần theo dõi gì?')=='post_rain'


def test_source_actions_and_every_condition_move_together_without_truncation():
    from app.services.agronomy.presentation import render_sections
    request,weather,hourly,sections=fixture('Ngày mai tôi bón phân được không?')
    sections.update(sources=[dict(source_id='source-1',title='Nguồn thử',page_or_section='trang 1',source_url='https://example.test/source')],reasons=['Điều kiện nghiên cứu A [1].'],
        notes=['Giới hạn A.','Giới hạn B.','Giới hạn C.','Giới hạn D.'],
        conditional_references=['Tham khảo A.','Tham khảo B.','Tham khảo C.','Tham khảo D.'],weather_attribution=['Internal forecast'])
    result=farmer_sections(sections,request,weather,hourly)
    assert not result['steps'] and result['notes']==sections['notes']
    details='\n\n'.join(result['conditional_references'])
    for part in [sections['main_answer'],*sections['reasons'],*sections['steps'],*sections['conditional_references']]:assert part in details
    assert len(result['conditional_references'])==7
    assert all('\n\n' not in item for item in result['conditional_references'])
    answer=render_sections(result)
    for part in [*sections['notes'],*sections['conditional_references']]:assert part in answer
    assert 'Dữ liệu dự báo:' not in answer
    assert '48 mm' in answer and '[1]' in answer.split('Nguồn:')[0]


def test_fertilizer_question_is_not_automatically_a_washoff_question():
    request,weather,hourly,sections=fixture('Ngày mai tôi bón phân được không?')
    result=farmer_sections(sections,request,weather,hourly)
    assert 'lần bón trước' in result['main_answer']
    assert 'rửa trôi' not in result['main_answer']
    assert '48 lít nước trên mỗi m²' in ' '.join(result['reasons'])
    request.question='Mưa sau khi bón có làm phân bị rửa trôi không?'
    assert 'chưa thể tính lượng phân bị rửa trôi' in farmer_sections(sections,request,weather,hourly)['main_answer']


def test_fertilizer_in_water_is_not_plain_watering_or_automatic_rain_deferral():
    from app.services.agronomy.farmer_answer import intent
    request,weather,hourly,sections=fixture('ngày mai có tưới phân được khong')
    weather.requested_end=weather.requested_start+timedelta(days=1)
    hourly.points=hourly.points[:24]
    # Exactly4mm with a forecast dry gap. Engineering fixture, no weather truth.
    for index,point in enumerate(hourly.points):point.precipitation_mm=4/12 if index<12 else 0
    assert intent(request.question)=='fertilization'
    snapshot=deepcopy(sections)
    result=farmer_sections(sections,request,weather,hourly)
    assert 'Có thể cân nhắc tưới phân' in result['main_answer']
    assert 'nếu cây đã đến lịch bón, đất không đọng nước' in result['main_answer']
    assert result['fertigation_planning_option']['status']=='CONDITIONAL_PLANNING_OPTION'
    assert result['fertigation_planning_option']['confirms_soil_moisture'] is False
    assert result['fertigation_planning_option']['confirms_no_nutrient_loss'] is False
    assert '4 mm' in result['main_answer']
    assert '4 lít nước trên mỗi m²' in result['main_answer']
    assert 'Các khoảng có mưa trong bản dự báo:' in result['main_answer']
    assert 'mm trong khoảng này' in result['main_answer']
    assert result['main_answer'].startswith('Từ ')
    assert 'nên hoãn' not in result['main_answer'] and 'được tưới phân' not in result['main_answer']
    assert result['sources']==snapshot['sources'] and result['canonical_claim_ids']==snapshot['canonical_claim_ids']
    assert result['steps']==[] and sections==snapshot


@pytest.mark.parametrize('case,status',[
    ('missing_hour','INCOMPLETE_WEATHER'),('all_rain','NO_FORECAST_DRY_INTERVAL'),
    ('no_sources','MISSING_CROP_REFERENCE'),('reported_flood','REPORTED_FLOOD_RECHECK'),
    ('flood_question','FLOOD_CONTEXT_RECHECK'),('harvest_days','HARVEST_CUTOFF_RECHECK'),
    ('harvest_question','HARVEST_CUTOFF_RECHECK'),
])
def test_fertigation_option_keeps_missing_weather_flood_and_harvest_conditions(case,status):
    request,weather,hourly,sections=fixture('Ngày mai tưới phân được không?')
    for point in hourly.points:point.precipitation_mm=0
    if case=='missing_hour':hourly.points=hourly.points[:-1]
    if case=='all_rain':
        for point in hourly.points:point.precipitation_mm=2
    if case=='no_sources':sections['sources']=[]
    if case=='reported_flood':request.field_observations={'flood_observed':True}
    if case=='flood_question':request.question='Ruộng đang ngập, ngày mai tưới phân được không?'
    if case=='harvest_days':request.field_observations={'days_to_harvest':3}
    if case=='harvest_question':request.question='Mai thu hoạch, có tưới phân được không?'
    snapshot=deepcopy(sections)
    result=farmer_sections(sections,request,weather,hourly)
    assert result['fertigation_planning_option']['status']==status
    assert result['fertigation_planning_option']['runtime_action_authorized'] is False
    assert 'Có thể cân nhắc tưới phân' not in result['main_answer']
    if case=='harvest_days':
        assert 'còn 3 ngày' in result['main_answer'] and 'ngừng bón' in result['main_answer']
        assert 'không bón thêm' in result['main_answer']
    assert sections==snapshot and result['sources']==snapshot['sources']


def test_irrigation_wording_preserves_engine_decision_and_never_infers_a_dose():
    request,weather,hourly,sections=fixture('Chiều nay có cần tưới không?')
    sections['main_answer']='Nên hoãn bố trí tưới để tránh trùng giờ mưa dự báo.\n\nTham khảo có điều kiện [1].'
    result=farmer_sections(sections,request,weather,hourly)
    assert result['main_answer']==sections['main_answer'].split('\n\n')[0]
    assert 'chưa xác nhận cây đã nhận đủ nước' in ' '.join(result['reasons'])
    assert not result['steps'] and result['canonical_claim_ids']==sections['canonical_claim_ids']


def test_missing_location_is_explained_as_location_not_missing_rain_measurement():
    request,weather,hourly,sections=fixture('Mai ruộng tôi có mưa không?')
    request.latitude=request.longitude=None
    sections.update(weather_explanation={'direct':True,'facts':[]},main_answer='Mưa chưa có giá trị.')
    result=farmer_sections(sections,request,weather,hourly)
    assert 'chọn vị trí ruộng' in result['main_answer'] and not result['notes']
