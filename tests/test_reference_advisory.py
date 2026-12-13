"""The reference policy verifies technical integrity without publishing rows."""
from hashlib import sha256
from types import SimpleNamespace

import fitz
import pytest

from app.schemas.chat import ChatRequest
from app.services.agronomy.knowledge import _verified_snapshot, reference_evidence_verified, REFERENCE_LABEL
from app.services.agronomy.presentation import advisory_sections, render_sections
from app.services.object_store import ObjectStore


@pytest.fixture(autouse=True)
def clear_snapshot_cache():
    _verified_snapshot.cache_clear()
    yield
    _verified_snapshot.cache_clear()


def verify(monkeypatch, raw, *, statement="Seedlings need care.", locator=None, digest=None):
    monkeypatch.setattr(ObjectStore, "__init__", lambda self: None)
    monkeypatch.setattr(ObjectStore, "get_bytes", lambda self, path: raw)
    return reference_evidence_verified(SimpleNamespace(statement=statement, locator=locator or {"section": "Seedlings"}),
        SimpleNamespace(object_path="TEST/raw", content_hash=digest or sha256(raw).hexdigest()))


def test_default_usage_mode_is_explicit_reference():
    assert ChatRequest(question="Test").advisory_usage_mode == "reference"
    assert ChatRequest(question="Test", advisory_usage_mode="published").advisory_usage_mode == "published"


def test_html_requires_exact_original_excerpt_and_real_locator(monkeypatch):
    raw=b"<html><h2>Seedlings</h2><p>Seedlings need care.</p></html>"
    assert verify(monkeypatch, raw)
    assert not verify(monkeypatch, raw, statement="Invented instructions.")
    assert not verify(monkeypatch, raw, locator={"section": "Invented heading"})
    assert not verify(monkeypatch, raw, digest="0"*64)


def test_pdf_requires_exact_excerpt_on_named_page(monkeypatch):
    document=fitz.open()
    document.new_page().insert_text((30, 50), "First page")
    document.new_page().insert_text((30, 50), "Seedlings need care.")
    raw=document.tobytes(); document.close()
    assert verify(monkeypatch, raw, locator={"pdf_page_zero_based": 1, "section": "Seedlings"})
    assert not verify(monkeypatch, raw, locator={"pdf_page_zero_based": 0, "section": "Seedlings"})
    assert not verify(monkeypatch, raw, locator={"pdf_page_zero_based": 99})


def test_source_read_failure_closes_reference_gate(monkeypatch):
    monkeypatch.setattr(ObjectStore, "__init__", lambda self: None)
    def fail(self, path): raise OSError("Unavailable")
    monkeypatch.setattr(ObjectStore, "get_bytes", fail)
    assert not reference_evidence_verified(SimpleNamespace(statement="Test", locator={"section": "Test"}),
        SimpleNamespace(object_path="TEST/raw", content_hash="a"*64))


def test_natural_presentation_has_one_label_few_steps_and_no_internal_json():
    advisory={"mode":"reference", "selected_care_actions":[{"title_vi":"Kiểm tra tấm che."}]*5,
        "irrigation_planning":{"decision":"IRRIGATION_FAVORED"}, "weather_summary":{}, "evidence":[],
        "growth_stage":{"resolution_status":"STAGE_UNCONFIRMED"}}
    sections=advisory_sections(advisory, "Tưới sáng mai?")
    text=render_sections(sections, "reference")
    assert len(sections["steps"])<=3 and text.count(REFERENCE_LABEL)==1
    assert not any(value in text for value in ('STAGE_UNCONFIRMED','IRRIGATION_FAVORED','"condition"','"expected"'))


def test_render_repeats_no_exact_action_but_keeps_distinct_conditions_and_citations():
    from copy import deepcopy
    sections={'main_answer':'Kiểm tra tấm che. [1]',
        'steps':['Kiểm tra tấm che. [1]','Kiểm tra tấm che. [2]'],
        'conditional_references':['Kiểm tra tấm che. [1] Điều kiện: phải an toàn.'],
        'notes':['Không coi dự báo là quan sát.']*2}
    original=deepcopy(sections)
    text=render_sections(sections)
    assert text.count('Kiểm tra tấm che. [1]')==2  # direct answer + conditional statement
    assert 'Kiểm tra tấm che. [2]' in text and 'phải an toàn' in text
    assert text.count('Không coi dự báo là quan sát.')==1
    assert sections==original  # source-bound section validation/export unchanged


def test_farmer_answer_leads_with_answer_and_keeps_sources_at_end():
    sections={'main_answer':'Có thể bố trí tưới trong khoảng đang hỏi.',
        'reasons':['Dự báo còn thiếu một số giờ.'],'notes':['Chưa xác định lượng nước.'],
        'reference_label':REFERENCE_LABEL,
        'sources':[{'title':'Hướng dẫn thử nghiệm','page_or_section':'trang 2','source_url':'https://example.test'}]}
    text=render_sections(sections,'reference')
    assert text.startswith(sections['main_answer'])
    assert text.index(REFERENCE_LABEL)>text.index('Chưa xác định lượng nước.')
    assert text.index('Nguồn:')>text.index(REFERENCE_LABEL)
    assert 'Đơn vị trong tài liệu' not in text


def test_farmer_wording_keeps_scope_numbers_uncertainty_and_citations():
    from app.services.agronomy.presentation import farmer_wording,weather_metric_meaning
    text='Với cây gieo trực tiếp, nguồn nêu thời điểm thu 35–65 ngày sau gieo. [2]'
    result=farmer_wording(text)
    assert 'nguồn nêu' not in result
    assert all(t in result for t in ('gieo trực tiếp','35–65','ngày sau gieo','[2]'))
    assert farmer_wording('Only if the original condition holds: 4 hours.')=='Only if the original condition holds: 4 hours.'
    meaning=weather_metric_meaning('ssr')
    assert 'trừ phần phản xạ' in meaning and 'không phải phần trăm' in meaning
    assert 'chưa đủ để kết luận' in meaning and not any(x in meaning for x in ('nắng gắt','nên tưới'))
    from app.services.agronomy.canonical_reference import reference_note
    conflict=reference_note('Same QTSX25 sectionIII.1 says20–30DAS butVI says20–35DAS. Preserve conflict and both locators; neither defines biological stage interval.')
    assert all(t in conflict for t in ('III.1','VI','20–30','20–35','chưa thống nhất','không dùng'))
    assert 'không xác định cây mắc bệnh gì' in reference_note('Mùa mưa không được xác lập bằng forecast ngày và không có loại bệnh cụ thể.')


def test_both_llm_prose_routes_receive_farmer_policy_without_a_provider_call():
    import asyncio
    from app.services.llm.gemini import GeminiClient
    from app.services.agronomy.presentation import FARMER_ANSWER_POLICY
    client=object.__new__(GeminiClient);prompts=[]
    async def capture(prompt,schema):
        prompts.append(prompt)
        return 'fixture'
    client._structured=capture
    assert asyncio.run(client.express_advice('FIXED_PLAN'))=='fixture'
    assert asyncio.run(client.answer('FIXED_CONTEXT'))=='fixture'
    assert all(p.startswith(FARMER_ANSWER_POLICY) for p in prompts)
    assert 'FIXED_PLAN' in prompts[0] and 'FIXED_CONTEXT' in prompts[1]


@pytest.mark.parametrize("mode", ["reference", "published"])
def test_user_projection_omits_unselected_corpus_and_preserves_citation_ids(mode):
    from app.services.agronomy.presentation import public_reference_projection
    advisory={"mode":mode, "knowledge_references":[{"soil_moisture":44,"chemical_dose":"never expose"}],
        "lifecycle_profile":{"all_pending_facts":True}, "irrigation_planning":{},
        "conditional_actions":[{"evidence_ids":["e"],"decision_status":"NEEDS_VERIFICATION","unverified_conditions":[{"soil_type":"test"}]}]}
    result=public_reference_projection(advisory,[{"evidence_id":"e","source_url":"https://example.test"}])
    assert 'knowledge_references' not in result and 'lifecycle_profile' not in result
    assert result['conditional_actions'][0]['evidence_ids']==['e']
    assert 'unverified_conditions' not in result['conditional_actions'][0]
    assert result['reasoning_trace']['mode']==mode
