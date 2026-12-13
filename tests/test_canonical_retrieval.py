"""Regression checks for provenance boundaries and post-rerank authority."""
import json
import re

import pytest

from backend.app.services.unified_retrieval import (
    BM25, BM25Searcher, BgeCrossEncoder, PostgresAuthority, QdrantSearcher, UnifiedRagPipeline,
    build_integrated_pipeline, cultivar_rejection, farm_context_from_request, hard_filter, rrf, select_context, understand,
)
from pipelines.knowledge.canonical_retrieval import (
    ablation_configurations, build_chunks, context_for, evaluation_collection_name,
    fully_supported_fact_ranking, research_chunk_records, research_parent_context,
    recursive_token_windows, table_rows_for_span, token_windows, evaluate_worker,
    file_sha256, qdrant_points_fingerprint, run_ablations, verify_worker_artifacts,
    encode_worker, load_resource_approved_reranker, probe_reranker,
)


class OffsetTokenizer:
    """Test-only word tokenizer; never reported as the measured E5 tokenizer."""
    def __call__(self,text,**kwargs):
        return {'offset_mapping':[(m.start(),m.end()) for m in re.finditer(r'\S+',text)]}
    def encode(self,text,**kwargs): return re.findall(r'\S+',text)


def record(identifier='c1',**changes):
    return {'chunk_id':identifier,'source_id':'s1','source_version_id':'v1','section_id':'part1',
        'crop_id':'ngo','crop_ids':['ngo'],'text':'nguồn nguyên văn','fact_ids':['f1'],
        'evidence_ids':['e1'],'release_id':'r1','review_status':'PUBLISHED','runtime_eligible':True,
        'production_system':'upland','fact_scope':'CROP_GENERAL','locator':{'page':1},'score':.8,**changes}


def published_authority(**changes):
    row=record()|{'fact_id':'f1','evidence_id':'e1','statement':'nguồn nguyên văn',
                 'limitations':['SQL limitation']}
    return {'release_id':'r1','eligible_fact_ids':{'f1'},'records':[row],**changes}


def test_question_expansion_retains_original_and_never_asserts_deficit():
    plan=understand('Ngò 15 ngày sau gieo sáng mai nên tưới không?')
    assert plan.crop_id=='ngo' and plan.age_basis=='DAS' and plan.age_days==15
    assert plan.expanded.startswith(plan.original)
    assert 'Coriandrum sativum' in plan.expanded
    assert 'soil' not in plan.expanded and 'thiếu nước' not in plan.expanded
    assert 'WATER_QUESTION_IS_NOT_WATER_DEFICIT_OBSERVATION' in plan.warnings


@pytest.mark.parametrize('text,kwargs',[
    ('cải xanh',{'crop_id':'ngo'}),('rau muống và xà lách',{}),
    ('ngò 15 DAS',{'age_basis':'DAT','age_days':15}),('ngò 15 DAS và 20 DAS',{})])
def test_query_scope_contradictions_fail_closed(text,kwargs):
    with pytest.raises(ValueError): understand(text,**kwargs)


def test_unspecified_age_does_not_gain_a_basis_and_horizon_is_preserved():
    plan=understand('ngò trong 20 ngày tới',age_days=15)
    assert plan.age_basis is None and plan.time_window_days==20
    assert 'REQUEST_EXCEEDS_EXISTING_15_DAY_FORECAST' in plan.warnings


def test_scope_filters_are_shared_by_selection_and_cannot_be_overruled_by_score():
    plan=understand('ngò',crop_id='ngo',production_system='upland',age_basis='DAS',age_days=15)
    bad=record(crop_id='cai_xanh',crop_ids=['cai_xanh'],score=100000)
    age=record('age',fact_scope='AGE_SPECIFIC',age_basis='DAT',age_min_days=10,age_max_days=20)
    assert hard_filter(age,plan,release_id='r1')=='AGE_SCOPE_MISMATCH'
    selected=select_context([bad,age,record()],plan,3,release_id='r1')
    assert [row['chunk_id'] for row in selected]==['c1']
    assert selected[0]['text']==record()['text']
    assert hard_filter(record(runtime_eligible=False),plan,release_id='r1')=='SQL_ELIGIBILITY'


def test_unknown_rights_or_unconfirmed_stage_never_enter_research_context():
    plan=understand('ngò')
    row=record(eligibility='RESEARCH_RETRIEVAL_ONLY',rights_status='RIGHTS_REVIEW_REQUIRED')
    assert hard_filter(row,plan,research=True)=='RIGHTS_OR_REVIEW'
    row.update(rights_status='VERIFIED_CC_BY_4_0',fact_scope='STAGE_SPECIFIC')
    assert hard_filter(row,plan,research=True)=='STAGE_UNCONFIRMED'
    row['stage_confirmed']=True
    assert hard_filter(row,plan,research=True)=='STAGE_UNCONFIRMED'
    # A publication/index flag cannot supply a missing confirmed farm stage.
    assert hard_filter(record(fact_scope='STAGE_SPECIFIC',stage_confirmed=True),plan,release_id='r1')=='STAGE_UNCONFIRMED'


@pytest.mark.parametrize('age',[True,1.5,float('nan'),float('inf'),'15'])
def test_non_integer_age_is_rejected_before_any_scope_comparison(age):
    with pytest.raises(ValueError,match='Invalid age'):
        understand('ngò',age_basis='DAS',age_days=age)


@pytest.mark.parametrize('question',['ngò -15 DAS','ngò 15.5 DAT','ngò 15,5 DAC','ngò 5–15 DAT','ngò 5-15 ngày sau gieo'])
def test_textual_negative_fractional_or_interval_age_does_not_become_a_point(question):
    with pytest.raises(ValueError): understand(question)


def test_age_basis_cutting_and_exposure_remain_distinct_and_boolean_cannot_hide_in_text():
    assert understand('rau muống 5 ngày sau cắt').age_basis=='DAC'
    assert understand('ngò 5 days after exposure').age_basis=='DAE'
    with pytest.raises(ValueError,match='Invalid age'): understand('ngò 1 DAS',age_days=True)


@pytest.mark.parametrize('question',['ngô 15 DAS','Zea mays','maize','corn'])
def test_maize_cannot_be_normalized_to_coriander(question):
    with pytest.raises(ValueError,match='Unsupported maize scope'): understand(question,crop_id='ngo')


def test_cultivar_constraints_preserve_genotype_and_do_not_invent_aliases():
    plan=understand('ngò',cultivar=' Alpha ',production_system='upland')
    assert plan.cultivar=='Alpha' and 'cultivar: Alpha' in plan.expanded
    specific=record(fact_payload={'cultivar':'Alpha'})
    assert hard_filter(specific,plan,release_id='r1') is None
    assert hard_filter(specific,understand('ngò'),release_id='r1')=='CULTIVAR_MISMATCH_OR_UNSPECIFIED'
    assert cultivar_rejection(specific,'alpha') is None
    assert cultivar_rejection(specific,'Álpha')=='CULTIVAR_MISMATCH_OR_UNSPECIFIED'
    assert cultivar_rejection(record(fact_payload={'cultivar':'Alpha','structured_stage':{'variety':'Beta'}}),'Alpha') is not None
    assert cultivar_rejection(record(cultivar=['Alpha','Beta']),'Beta') is None
    assert cultivar_rejection(record(cultivar=[]),'Alpha')=='INVALID_CULTIVAR_SCOPE'
    assert cultivar_rejection(record(),'Alpha') is None  # Explicit SQL crop-general fact, no genotype constraint.


def test_rrf_does_not_count_duplicate_ids_twice_and_bm25_has_no_unrelated_hits():
    assert dict(rrf([['a','a'],['b']]))['a']==1/61
    scores=BM25(['coriander leaf harvest','lettuce heat']).score('coriander')
    assert scores[0]>0 and scores[1]==0


def test_sql_revocation_between_search_and_context_removes_candidate():
    calls=[]
    def authority(plan):
        calls.append(1)
        return published_authority(eligible_fact_ids={'f1'} if len(calls)==1 else set())
    pipe=UnifiedRagPipeline(authority=authority,searchers={'bm25':lambda plan,k:[record()]},
        decision=lambda context:{'actions':[]},release_id='r1',enabled=True)
    result=pipe.run('ngò',crop_context={'crop_id':'ngo'},weather={})
    assert len(calls)==2 and result['context']['evidence']==[]
    assert result['context']['forecast_horizon_days']==15


def test_reranker_cannot_inject_ids_or_change_source_metadata():
    authority=lambda plan:published_authority()
    def malicious(question,rows):
        rows[0]['locator']['page']=999
        return [dict(rows[0],crop_id='cai_xanh',crop_ids=['cai_xanh'],text='altered',score=99)]
    pipe=UnifiedRagPipeline(authority=authority,searchers={'dense':lambda plan,k:[record()]},
        decision=lambda context:{},release_id='r1',enabled=True,reranker=malicious)
    result=pipe.run('ngò',crop_context={'crop_id':'ngo'},weather={})
    assert result['context']['evidence'][0]['text']=='nguồn nguyên văn'
    assert result['context']['evidence'][0]['locator']=={'page':1}
    pipe.reranker=lambda q,rows:[dict(rows[0],chunk_id='injected',score=1)]
    with pytest.raises(ValueError,match='candidate IDs'): pipe.run('ngò',crop_context={'crop_id':'ngo'},weather={})
    pipe.reranker=lambda q,rows:[dict(rows[0],score=1),dict(rows[0],score=2)]
    with pytest.raises(ValueError,match='duplicated candidates'): pipe.run('ngò',crop_context={'crop_id':'ngo'},weather={})


@pytest.mark.parametrize('changes',[
    {'source_id':'other-source'}, {'source_version_id':'other-version'},
    {'evidence_ids':['other-evidence']}, {'locator':{'page':999}},
    {'text':'nguồn nguyên văn. Tưới 99 lít'}, {'fact_ids':['unknown']},
    {'fact_ids':'f1'}, {'fact_ids':['f1','f1']}, {'evidence_ids':'e1'},
    {'fact_scope':'AGE_SPECIFIC','age_basis':'DAS','age_min_days':0,'age_max_days':100},
])
def test_eligible_fact_id_cannot_authorize_unbound_index_text_or_provenance(changes):
    pipe=UnifiedRagPipeline(authority=lambda plan:published_authority(),
        searchers={'dense':lambda plan,k:[record(**changes)]},decision=lambda c:{},
        release_id='r1',enabled=True)
    result=pipe.run('ngò 15 DAS',crop_context={'crop_id':'ngo'},weather={})
    assert result['context']['evidence']==[]


def test_verified_child_keeps_sql_metadata_and_parent_cannot_expand_into_unpublished_text():
    pipe=UnifiedRagPipeline(authority=lambda plan:published_authority(),
        searchers={'dense':lambda plan,k:[record(text='nguyên văn',limitations=['forged'])]},
        parent_loader=lambda child:record('parent',text='nguồn nguyên văn và quy tắc chưa publish'),
        decision=lambda c:{},release_id='r1',enabled=True)
    context=pipe.run('ngò',crop_context={'crop_id':'ngo'},weather={})['context']
    assert context['evidence'][0]['text']=='nguyên văn'
    assert context['evidence'][0]['limitations']==['SQL limitation']
    assert context['parent_context']==[]
    pipe.parent_loader=lambda child:record('parent')
    context=pipe.run('ngò',crop_context={'crop_id':'ngo'},weather={})['context']
    assert context['parent_context'][0]['text']=='nguồn nguyên văn'
    def mutating_parent(child):
        child['text']='injected into child';child['locator']['page']=999
        return record('parent')
    pipe.parent_loader=mutating_parent
    context=pipe.run('ngò',crop_context={'crop_id':'ngo'},weather={})['context']
    assert context['evidence'][0]['text']=='nguyên văn'
    assert context['evidence'][0]['locator']=={'page':1}


def full_section_fixture(session):
    """Synthetic SQL publication only; no real source is approved by tests."""
    import hashlib
    from app.models import AgroEvidence,AgroSourceVersion
    version=session.get(AgroSourceVersion,'fixture-v');statement=session.get(AgroEvidence,'fixture-e').statement
    text='Synthetic source context. '+statement+'. Additional synthetic context.'
    a=text.index(statement);b=a+len(statement)
    section={'section_id':'fixture-section','release_id':'fixture-release','review_status':'PUBLISHED',
        'reviewer':'fixture-editor','reviewed_at':'2026-11-26T00:00:00Z','source_content_hash':version.content_hash,
        'crop_id':'ngo','production_system':'upland','text':text,'text_sha256':hashlib.sha256(text.encode()).hexdigest(),
        'locator':{'page':1,'heading':'Synthetic source'},'evidence_spans':{'fixture-e':{'start_char':a,'end_char':b}},
        'rights_review':{'status':'APPROVED_FOR_FULL_SECTION_RETRIEVAL','license_id':'FIXTURE_NOT_A_LICENSE',
            'proof_url':'https://example.test/fixture-rights','reviewer':'fixture-rights-editor','reviewed_at':'2026-11-26T00:00:00Z'}}
    version.locator={'published_full_sections':[section]};session.commit()
    return section


def section_chunk(authority,section,identifier='section-child',a=0,b=None,**changes):
    b=len(section['text']) if b is None else b
    row=next(r for r in authority['records'] if r['fact_id']=='fixture-general')
    return row|{'chunk_id':identifier,'section_id':section['section_id'],'fact_ids':['fixture-general'],
        'evidence_ids':['fixture-e'],'text':section['text'][a:b],'start_char':a,'end_char':b,
        'section_text_sha256':section['text_sha256'],
        'locator':section['locator']|{'chunk_start_char':a,'chunk_end_char':b},**changes}


def test_full_section_context_requires_current_sql_publication_and_complete_evidence(published_sql_fixture):
    session=published_sql_fixture;section=full_section_fixture(session)
    authority=PostgresAuthority(session,'fixture-release');snapshot=authority(understand('ngò'))
    child=section_chunk(snapshot,section,a=5,b=len(section['text'])-5,parent_chunk_id='section-parent',limitations=['forged'])
    parent=section_chunk(snapshot,section,'section-parent')
    pipe=UnifiedRagPipeline(authority=authority,searchers={'fixture':lambda p,k:[child]},parent_loader=lambda c:parent,
        decision=lambda c:{},release_id='fixture-release',enabled=True)
    context=pipe.run('ngò',crop_context={'crop_id':'ngo'},weather={})['context']
    assert context['retrieved_fact_ids']==['fixture-general']
    assert context['evidence'][0]['text']==child['text'] and context['parent_context'][0]['text']==section['text']
    assert context['evidence'][0]['context_binding']=='PUBLISHED_FULL_SECTION_EXACT_SPAN'
    assert context['evidence'][0].get('limitations')!=['forged']
    assert context['evidence'][0]['statement']==next(r['statement'] for r in snapshot['records'] if r['fact_id']=='fixture-general')


@pytest.mark.parametrize('corruption',[
    'text','version_hash','text_hash','rights','release','reviewer','crop','system','boolean_offset',
    'partial_evidence','locator','duplicate_registry','missing_registry',
])
def test_sql_full_section_rejects_index_or_approval_drift(published_sql_fixture,corruption):
    from copy import deepcopy
    from app.models import AgroSourceVersion
    from backend.app.services.unified_retrieval import sql_bound_context
    session=published_sql_fixture;section=full_section_fixture(session)
    authority=PostgresAuthority(session,'fixture-release');snapshot=authority(understand('ngò'))
    chunk=section_chunk(snapshot,section);altered=deepcopy(section)
    if corruption=='text': chunk['text']+=' invented text'
    elif corruption=='version_hash': altered['source_content_hash']='b'*64
    elif corruption=='text_hash': altered['text_sha256']='b'*64
    elif corruption=='rights': altered['rights_review']['status']='RIGHTS_REVIEW_REQUIRED'
    elif corruption=='release': altered['release_id']='another-release'
    elif corruption=='reviewer': altered['reviewer']=''
    elif corruption=='crop': altered['crop_id']='xa_lach'
    elif corruption=='system': altered['production_system']='hydroponic'
    elif corruption=='boolean_offset': chunk['start_char']=False
    elif corruption=='partial_evidence':
        # A plausible neighboring excerpt cannot carry an unsupported fact ID.
        b=altered['evidence_spans']['fixture-e']['start_char']+3
        chunk=section_chunk(snapshot,section,b=b)
    elif corruption=='locator': chunk['locator']={'page':999}
    version=session.get(AgroSourceVersion,'fixture-v')
    version.locator={'published_full_sections':([altered,deepcopy(altered)] if corruption=='duplicate_registry'
        else None if corruption=='missing_registry' else [altered])}
    session.commit()
    assert sql_bound_context(chunk,authority(understand('ngò'))) is None


def test_full_section_revocation_is_rechecked_after_search_and_parent_must_enclose_child(published_sql_fixture):
    from app.models import AgroSourceVersion
    session=published_sql_fixture;section=full_section_fixture(session);authority=PostgresAuthority(session,'fixture-release')
    snapshot=authority(understand('ngò'));child=section_chunk(snapshot,section,parent_chunk_id='section-parent')
    span=section['evidence_spans']['fixture-e']
    parent=section_chunk(snapshot,section,'section-parent',a=span['start_char'],b=span['end_char'])
    pipe=UnifiedRagPipeline(authority=authority,searchers={'fixture':lambda p,k:[child]},parent_loader=lambda c:parent,
        decision=lambda c:{},release_id='fixture-release',enabled=True)
    context=pipe.run('ngò',crop_context={'crop_id':'ngo'},weather={})['context']
    assert context['evidence'] and not context['parent_context']
    def search_then_revoke(plan,k):
        with session.bind.begin() as connection:
            connection.execute(AgroSourceVersion.__table__.update().where(
                AgroSourceVersion.source_version_id=='fixture-v').values(locator={}))
        return [child]
    pipe.searchers={'fixture':search_then_revoke}
    context=pipe.run('ngò',crop_context={'crop_id':'ngo'},weather={})['context']
    assert not context['evidence'] and not context['parent_context'] and not context['retrieved_fact_ids']


def test_published_section_bm25_reads_full_context_with_independent_current_sql_scope(published_sql_fixture):
    from app.models import AgroFact,AgroSourceVersion
    from backend.app.services.unified_retrieval import PublishedSectionSearcher
    session=published_sql_fixture;section=full_section_fixture(session)
    version=session.get(AgroSourceVersion,'fixture-v')
    assert 'Additional' not in session.get(AgroFact,'fixture-general').evidence.statement
    authority=PostgresAuthority(session,'fixture-release');search=PublishedSectionSearcher(authority,'fixture-release')
    rows=search(understand('coriander Additional 15 DAT',production_system='upland'),20)
    assert {fid for row in rows for fid in row['fact_ids']}=={'fixture-general','fixture-dat'}
    assert all(row['text']==section['text'] and row['context_binding']=='PUBLISHED_FULL_SECTION_EXACT_SPAN' for row in rows)
    das=search(understand('coriander Additional 15 DAS',production_system='upland'),20)
    assert [row['fact_ids'] for row in das]==[['fixture-general']]
    specific=session.get(AgroFact,'fixture-dat');specific.fact_payload={**specific.fact_payload,'cultivar':'Alpha'};session.commit()
    assert {fid for row in search(understand('coriander Additional 15 DAT'),20) for fid in row['fact_ids']}=={'fixture-general'}
    version.locator={};session.commit()
    assert search(understand('coriander Additional 15 DAT'),20)==[]


def test_factory_section_search_is_closed_by_default_and_current_sql_revocation_wins(published_sql_fixture):
    from app.models import AgroSourceVersion
    session=published_sql_fixture;section=full_section_fixture(session)
    default=build_integrated_pipeline(session,'fixture-release',enabled=True)
    assert 'published_sections' not in default.searchers
    pipe=build_integrated_pipeline(session,'fixture-release',enabled=True,full_section_search=True)
    args={'crop_context':{'crop_id':'ngo','production_system':'upland','age_basis':'DAT','age_days':15},
          'weather':integration_weather_fixture()}
    result=pipe.run('coriander Additional',**args)
    assert any(row['text']==section['text'] for row in result['context']['evidence'])
    assert result['validation']=='PROVIDER_NOT_CALLED'
    assert set(result['decision']['knowledge_selection']['fact_ids'])=={'fixture-general','fixture-dat'}
    session.get(AgroSourceVersion,'fixture-v').locator={};session.commit()
    result=pipe.run('coriander Additional',**args)
    assert all(row['text']!=section['text'] for row in result['context']['evidence'])


def test_one_selected_section_retains_different_evidence_ids_without_merging_assertions(published_sql_fixture):
    import hashlib
    from datetime import datetime,timezone
    from app.models import AgroEvidence,AgroFact,AgroSourceVersion
    from backend.app.services.unified_retrieval import PublishedSectionSearcher
    session=published_sql_fixture;section=full_section_fixture(session)
    second='Independent synthetic second assertion'
    session.add(AgroEvidence(evidence_id='fixture-second-e',source_version_id='fixture-v',crop_id='ngo',production_system='upland',
        statement=second,locator={'page':1},evidence_kind='fixture',review_status='PUBLISHED'))
    session.add(AgroFact(fact_id='fixture-second-f',evidence_id='fixture-second-e',source_version_id='fixture-v',crop_id='ngo',
        production_system='upland',release_id='fixture-release',fact_type='fixture',fact_payload={'fact_scope':'CROP_GENERAL'},
        review_status='PUBLISHED',published_at=datetime.now(timezone.utc)))
    start=len(section['text']);section['text']+=' '+second
    section['text_sha256']=hashlib.sha256(section['text'].encode()).hexdigest()
    section['evidence_spans']['fixture-second-e']={'start_char':start+1,'end_char':len(section['text'])}
    session.get(AgroSourceVersion,'fixture-v').locator={'published_full_sections':[section]};session.commit()
    authority=PostgresAuthority(session,'fixture-release');search=PublishedSectionSearcher(authority,'fixture-release')
    pipe=UnifiedRagPipeline(authority=authority,searchers={'sections':search},decision=lambda c:{},release_id='fixture-release',enabled=True)
    context=pipe.run('coriander Additional 15 DAS',crop_context={'crop_id':'ngo'},weather={},context_k=3)['context']
    assert len(context['evidence'])==1
    assert context['retrieved_fact_ids']==['fixture-general','fixture-second-f']
    assert {row['fact_id'] for row in context['structured_facts']}=={'fixture-general','fixture-second-f'}


def test_sql_statement_change_between_search_and_context_invalidates_the_cached_span():
    calls=[]
    def authority(plan):
        result=published_authority();calls.append(1)
        if len(calls)>1: result['records'][0]['statement']='Updated SQL evidence'
        return result
    pipe=UnifiedRagPipeline(authority=authority,searchers={'dense':lambda plan,k:[record()]},
        decision=lambda c:{},release_id='r1',enabled=True)
    assert pipe.run('ngò',crop_context={'crop_id':'ngo'},weather={})['context']['evidence']==[]


def test_gate_is_closed_by_default_and_extra_soil_input_is_refused():
    pipe=UnifiedRagPipeline(authority=lambda p:{},searchers={},decision=lambda c:{},release_id='r1')
    with pytest.raises(RuntimeError,match='GATE_CLOSED'): pipe.run('ngò',crop_context={},weather={})
    pipe.enabled=True
    with pytest.raises(ValueError,match='Unsupported crop input'):
        pipe.run('ngò',crop_context={'crop_id':'ngo','soil_moisture':10},weather={})


def test_wording_rejection_keeps_server_decision_and_never_uses_new_claim():
    pipe=UnifiedRagPipeline(authority=lambda p:{'release_id':'r1','eligible_fact_ids':set(),'records':[]},
        searchers={},decision=lambda c:{'actions':[]},release_id='r1',enabled=True,
        wording=lambda p:{'text':'tưới 99 lít'},validator=lambda p,g:(False,'UNSUPPORTED_DOSE'))
    result=pipe.run('ngò',crop_context={'crop_id':'ngo'},weather={})
    assert result['wording'] is None and result['validation']=='UNSUPPORTED_DOSE'


def test_token_windows_preserve_exact_unicode_source_and_cover_tail():
    text='Không suy ra ngưỡng.\n\n'+' lá 25 °C ± 0.4 '*30+' KẾT THÚC'
    spans=token_windows(text,OffsetTokenizer(),32,8)
    assert spans[0][0]==0 and spans[-1][1]==len(text)
    assert all(len(text[a:b].split())<=32 and '�' not in text[a:b] for a,b in spans)
    assert all(a<b for a,b in spans)


def test_recursive_splitter_preserves_complete_paragraphs_before_using_token_fallback():
    text='Không suy ra một lịch tưới.\n\nLuôn giữ đơn vị nguyên văn.'
    spans=recursive_token_windows(text,OffsetTokenizer(),8,0)
    assert [text[a:b] for a,b in spans]==['Không suy ra một lịch tưới.\n\n','Luôn giữ đơn vị nguyên văn.']
    assert spans!=token_windows(text,OffsetTokenizer(),8,0,False)


@pytest.mark.parametrize('size,overlap',[(4,0),(8,2),(12,3)])
@pytest.mark.parametrize('text',[
    '  Không gộp treatment. Giữ cultivar.\n\nĐọc đầy đủ đơn vị.\nKết thúc!  ',
    ' '.join('word'+str(i) for i in range(50)),
])
def test_recursive_windows_cover_every_source_character_with_bounded_overlap(text,size,overlap):
    spans=recursive_token_windows(text,OffsetTokenizer(),size,overlap)
    assert spans[0][0]==0 and spans[-1][1]==len(text)
    assert all(0<=a<b<=len(text) and len(text[a:b].split())<=size for a,b in spans)
    for (a,b),(left,right) in zip(spans,spans[1:]):
        assert a<left<=b<right
        assert len(text[left:b].split())<=overlap
    assert recursive_token_windows(text,OffsetTokenizer(),size,overlap)==spans


def test_recursive_overlap_can_shrink_to_keep_a_complete_paragraph():
    text='a b c d e f g h\n\ni j k l m n o p'
    spans=recursive_token_windows(text,OffsetTokenizer(),8,3)
    assert len(spans)==2 and spans[0][1]==spans[1][0]
    assert ''.join(text[a:b] for a,b in spans)==text


def test_recursive_token_fallback_preserves_unbroken_unicode_word_and_empty_input():
    class CharacterTokenizer:
        def __call__(self,text,**kwargs): return {'offset_mapping':[(i,i+1) for i in range(len(text))]}
        def encode(self,text,**kwargs): return list(text)
    text='đọ℃漢字🙂nguyênvăn'
    spans=recursive_token_windows(text,CharacterTokenizer(),4,1)
    assert spans[0][0]==0 and spans[-1][1]==len(text)
    assert all(b-a<=4 and '�' not in text[a:b] for a,b in spans)
    assert all(a<=left<=b<right for (a,b),(left,right) in zip(spans,spans[1:]))
    assert recursive_token_windows('',OffsetTokenizer(),8,2)==[]


def test_hierarchical_children_stay_within_parent_and_raw_source_is_immutable():
    text=('Không biến điều kiện thành tối ưu.\n'*200).strip()
    section={'section_id':'sec','source_id':'source','source_version_id':'version','raw_text':text,
        'crop_ids':['ngo'],'heading_path':['Methods'],'page_physical':None,'raw_text_sha256':'hash',
        'rights_status':'VERIFIED_CC_BY_4_0','candidate_ids':['P11'],'locator_json':'{"paragraph":1}',
        'applicability_json':'{"local_transfer":"UNVALIDATED"}'}
    rows=build_chunks({'sections':[section],'evidence':[],'facts':[],
                       'sources':{'source':{'title':'Test study'}}},OffsetTokenizer())
    ids={row['chunk_id']:row for row in rows}
    assert any(row['strategy']=='hierarchical_128_16' for row in rows)
    assert len(ids)==len(rows)
    for row in rows:
        assert row['raw_text']==text[row['start_char']:row['end_char']]
        if row['parent_chunk_id']:
            parent=ids[row['parent_chunk_id']]
            assert parent['start_char']<=row['start_char']<row['end_char']<=parent['end_char']


def test_table_headers_and_treatment_label_survive_a_child_starting_mid_row():
    row='High VPD ML | 53.27 ± 1.45d | 289.14 ± 2.19e'
    text='Original Table S1 caption\nPlant area cm2 |17DAT|23DAT\n'+row
    section={'raw_text':text,'locator_json':json.dumps({'table_rows':[['Plant area cm2','17DAT','23DAT'],
        ['High VPD ML','53.27 ± 1.45d','289.14 ± 2.19e']]}),'provenance_json':'{}',
        'crop_ids':['xa_lach'],'heading_path':['Supplement TableS1'],'page_physical':None}
    labels=table_rows_for_span(section,text.index('53.27'),len(text))
    assert labels==('High VPD ML',)
    prefix,shared=context_for(section,{'title':'Study'},[],OffsetTokenizer(),labels)
    assert 'Plant area cm2' in prefix and '17DAT' in prefix and 'High VPD ML' in prefix
    assert section['raw_text']==text


def test_semantic_header_budget_refuses_to_silently_drop_units_or_crop():
    section={'raw_text':'source','locator_json':json.dumps({'table_rows':[['unit ' *600]]}),
        'provenance_json':'{}','crop_ids':['ngo'],'heading_path':[],'page_physical':1}
    with pytest.raises(ValueError,match='never truncate semantics'):
        context_for(section,{'title':'Study'},[],OffsetTokenizer())


def test_evaluation_names_cannot_accept_a_production_collection_identifier():
    with pytest.raises(ValueError): evaluation_collection_name('agri_knowledge',{})
    assert evaluation_collection_name('a'*64,{'revision':'r1'}).startswith('research_canonical_')
    assert evaluation_collection_name('a'*64,{'revision':'r1'})!=evaluation_collection_name('b'*64,{'revision':'r1'})


def research_fixture():
    text='alpha beta gamma delta';cut=text.index('gamma')
    section={'section_id':'s','source_id':'source','source_version_id':'version','raw_text':text,
        'crop_ids':['ngo'],'rights_status':'VERIFIED_CC_BY_4_0','retrieval_eligible':True,
        'review_status':'REVIEWED','relevance':'RELEVANT'}
    chunks=[]
    for cid,a,b,parent in [('left',0,cut,'parent'),('right',cut,len(text),'parent'),('parent',0,len(text),None)]:
        chunks.append({'chunk_id':cid,'section_id':'s','source_id':'source','source_version_id':'version',
            'parent_chunk_id':parent,'strategy':'parent_1024_64' if cid=='parent' else 'hierarchical_256_32',
            'raw_text':text[a:b],'start_char':a,'end_char':b,'crop_ids':['ngo'],
            'locator_json':'{"page":1}','fact_ids':['f1','f2'],'evidence_ids':['e1','e2']})
    payload={'sections':[section],'evidence':[
        {'evidence_id':'e1','source_version_id':'version','section_id':'s','span_start':0,'span_end':len(text)},
        {'evidence_id':'e2','source_version_id':'version','section_id':'s','span_start':text.index('delta'),'span_end':len(text)}],
        'facts':[{'fact_id':'f1','source_version_id':'version','evidence_id':'e1','eligibility':'RESEARCH_OBSERVATION_NOT_RUNTIME_RULE'},
                 {'fact_id':'f2','source_version_id':'version','evidence_id':'e2','eligibility':'RESEARCH_OBSERVATION_NOT_RUNTIME_RULE'}]}
    return payload,chunks


def test_predeclared_ablation_pairs_cover_all_required_factors_without_test_selection():
    configs=ablation_configurations(['hierarchical_256_32','section_aware_384'])
    assert len({c['configuration_id'] for c in configs})==len(configs)
    assert {c['candidate_k'] for c in configs}=={10,20,30}
    assert {c['context_k'] for c in configs}=={3,6,10}
    assert {c['method'] for c in configs}=={'SQLITE_SCOPE','BM25','E5_DENSE','HYBRID_RRF'}
    assert {c['embedding_mode'] for c in configs}=={None,'raw','contextual'}
    for row in configs:
        if row['rerank'] or row['parent_expansion'] or row['strategy']=='section_aware_384':
            control={**row,'rerank':False,'parent_expansion':False,'strategy':'hierarchical_256_32'}
            control.pop('configuration_id')
            assert any({k:v for k,v in c.items() if k!='configuration_id'}==control for c in configs)


def test_canonical_fact_projection_requires_complete_evidence_not_overlap_ids():
    payload,chunks=research_fixture();records=research_chunk_records(payload,chunks)
    assert fully_supported_fact_ranking(payload,[records['left']])==[]
    assert fully_supported_fact_ranking(payload,[records['right']])==['f2']
    assert fully_supported_fact_ranking(payload,[records['left'],records['right']])==['f1','f2']
    assert fully_supported_fact_ranking(payload,[records['right'],records['left']])==['f2','f1']
    views=research_parent_context([records['left'],records['right']],records,True)
    assert [r['chunk_id'] for r in views]==['parent']
    assert fully_supported_fact_ranking(payload,views)==['f1','f2']
    payload['facts'][0]['review_status']='REJECTED'
    assert fully_supported_fact_ranking(payload,views)==['f2']
    payload['facts'][0]['review_status']='REVIEW_REQUIRED'
    payload['facts'][0]['source_version_id']='foreign'
    with pytest.raises(ValueError,match='fact evidence version'):
        fully_supported_fact_ranking(payload,views)
    payload['facts'][0]['source_version_id']='version'
    chunks[0]['raw_text']='altered'
    with pytest.raises(ValueError,match='provenance drift'): research_chunk_records(payload,chunks)


def test_research_parent_cannot_cross_original_section_or_leave_source_bounds():
    payload,chunks=research_fixture();chunks[0]['start_char']=1;chunks[0]['raw_text']=chunks[0]['raw_text'][1:]
    chunks[-1]['end_char']=2;chunks[-1]['raw_text']=payload['sections'][0]['raw_text'][:2]
    with pytest.raises(ValueError,match='parent-child binding'): research_chunk_records(payload,chunks)


def ablation_fixture():
    payload,chunks=research_fixture()
    payload.update(frozen_input_id='a'*64,queries=[{'qid':'fixture-q','question':'ngò','crop_id':'ngo',
        'family_id':'fixture-family','split':'development'}])
    records=research_chunk_records(payload,chunks)
    def dense(plan,strategy,mode,limit):
        return [dict(row,score=1.0) for row in records.values() if row['strategy']==strategy]
    configs=ablation_configurations(['hierarchical_256_32'])
    return payload,chunks,dense,configs


def test_ablation_controller_runs_same_synthetic_cohort_and_never_scores_unannotated_gold():
    payload,chunks,dense,configs=ablation_fixture();traces=[]
    summary=run_ablations(payload,chunks,dense,lambda text:len(text.split()),traces.append)
    assert summary['trace_rows']==len(configs)-len(summary['skipped_configurations'])==len(traces)
    assert len(summary['skipped_configurations'])==9
    assert {t['qid'] for t in traces}=={'fixture-q'}
    assert all(t['precision_at_k'] is None and t['ndcg'] is None for t in traces)
    assert all(t['scope_violations']==0 and t['context_e5_tokens']>=0 for t in traces)
    assert any(t['context_view_ids']==['parent'] for t in traces if t['parent_expansion'])
    assert summary['provider_calls']==0 and summary['production_mutations']==0
    assert 'excludes online E5 query encoding' in summary['latency_scope']


def test_pipeline_profile_is_five_fixed_adapters_without_grid_expansion():
    from pipelines.knowledge.canonical_retrieval import pipeline_configurations
    configs=pipeline_configurations(['hierarchical_256_32','section_aware_384'])
    assert len(configs)==5
    assert {r['method'] for r in configs}=={'SQLITE_SCOPE','BM25','E5_DENSE','HYBRID_RRF'}
    assert sum(r['rerank'] for r in configs)==1
    assert all(r['candidate_k']==20 and r['context_k']==6 and not r['parent_expansion'] for r in configs)


def test_development_pipeline_smoke_does_not_select_test_questions():
    from pipelines.knowledge.canonical_retrieval import development_smoke_payload,acquire_reranker
    payload={'queries':[{'qid':'0','crop_id':'ngo','split':'test'},
                        {'qid':'2','crop_id':'ngo','split':'development'},
                        {'qid':'1','crop_id':'ngo','split':'development'},
                        {'qid':'3','crop_id':'cai_xanh','split':'development'}]}
    assert [q['qid'] for q in development_smoke_payload(payload)['queries']]==['1','3']
    assert len(payload['queries'])==4
    with pytest.raises(RuntimeError,match='DOWNLOAD_FLAG_REQUIRED'):
        acquire_reranker(None)


def test_finalized_transport_requires_both_canonical_and_worker_hashes(tmp_path):
    from pipelines.knowledge.canonical_retrieval import finalized_worker_transport,write_gz,write_json
    corpus=tmp_path/'canonical';out=tmp_path/'worker';corpus.mkdir();out.mkdir()
    (corpus/'sections.parquet').write_bytes(b'frozen source fixture')
    (corpus/'chunks.parquet').write_bytes(b'finalized chunk fixture')
    payload={'frozen_input_id':'fixture','files':{'sections.parquet':{'sha256':file_sha256(corpus/'sections.parquet')},
             'chunks.parquet':{'sha256':'pre-finalization hash'}},'sections':[]}
    write_gz(out/'worker_input.json.gz',payload);write_gz(out/'worker_chunks.json.gz',[])
    write_json(out/'worker_query_keys.json',{});(out/'embedding_cache.npz').write_bytes(b'fixture bytes')
    result={'frozen_input_id':'fixture','artifact_checksums':{n:file_sha256(out/n) for n in
            ['worker_input.json.gz','worker_chunks.json.gz','worker_query_keys.json','embedding_cache.npz']}}
    write_json(out/'chunking_embedding_result.json',result)
    manifest={'retrieval_frozen_input_id':'fixture','chunking_result_sha256':file_sha256(out/'chunking_embedding_result.json'),
              'files':{'chunks.parquet':{'sha256':file_sha256(corpus/'chunks.parquet')}}}
    write_json(corpus/'corpus_manifest.json',manifest)
    assert finalized_worker_transport(corpus,out)[1]==[]
    (corpus/'sections.parquet').write_bytes(b'changed source')
    with pytest.raises(ValueError,match='Finalized canonical file changed'):
        finalized_worker_transport(corpus,out)


@pytest.mark.parametrize('complete,grades,precision,recall',[
    (False,{'f1':3,'f2':0},1/3,None),
    (True,{'f1':3,'f2':0},1/3,1.0),
    (True,{'f1':3},None,None),
])
def test_ablation_quality_requires_judged_returns_and_complete_positive_pool(complete,grades,precision,recall):
    """Synthetic scorer fixture only; never exported as a human research label."""
    payload,chunks,dense,configs=ablation_fixture();traces=[]
    config=next(c for c in configs if c['method']=='SQLITE_SCOPE' and c['candidate_k']==10 and c['context_k']==3)
    qrel={'qid':'fixture-q','crop_id':'ngo','family_id':'fixture-family','split':'development',
        'answerable':True,'grades':grades,'source_revision':'a'*64,'reviewer_id':'synthetic-test-only',
        'reviewed_at':'synthetic-test-only','annotation_method':'INDEPENDENT_HUMAN_SINGLE',
        'rationale':'Synthetic regression fixture, not research evidence','positive_pool_complete':complete}
    run_ablations(payload,chunks,dense,lambda text:len(text.split()),traces.append,qrels=[qrel],configurations=[config])
    assert traces[0]['precision_at_k']==precision and traces[0]['recall_at_k']==recall
    qrel['source_revision']='b'*64
    with pytest.raises(ValueError,match='revision or query cohort mismatch'):
        run_ablations(payload,chunks,dense,lambda text:0,lambda trace:None,qrels=[qrel],configurations=[config])


def test_ablation_dense_drift_and_altered_configuration_are_rejected():
    payload,chunks,dense,configs=ablation_fixture()
    config=next(c for c in configs if c['method']=='E5_DENSE')
    def corrupt(*args): return [dict(row,text='changed') for row in dense(*args)]
    with pytest.raises(ValueError,match='differs from frozen'):
        run_ablations(payload,chunks,corrupt,lambda text:0,lambda trace:None,configurations=[config])
    with pytest.raises(ValueError,match='altered ablation configuration'):
        run_ablations(payload,chunks,dense,lambda text:0,lambda trace:None,configurations=[config|{'candidate_k':999}])


def test_ablation_worker_gate_precedes_tokenizer_index_and_filesystem_access(tmp_path):
    from pipelines.knowledge.canonical_retrieval import search_worker
    with pytest.raises(RuntimeError,match='EXECUTION_GATE_CLOSED'):
        evaluate_worker(tmp_path,tmp_path,tmp_path,tmp_path,'http://localhost:6333')
    with pytest.raises(RuntimeError,match='E5_MODEL_EXECUTION_GATE_CLOSED'):
        encode_worker(tmp_path,tmp_path)
    with pytest.raises(RuntimeError,match='RESOURCE_EXECUTION_GATE_CLOSED'):
        probe_reranker(tmp_path,tmp_path,tmp_path)
    with pytest.raises(RuntimeError,match='MODEL_EXECUTION_GATE_CLOSED'):
        load_resource_approved_reranker(tmp_path,tmp_path,tmp_path)
    with pytest.raises(RuntimeError,match='SEARCH_MODEL_EXECUTION_GATE_CLOSED'):
        search_worker(tmp_path,tmp_path,tmp_path,tmp_path,'http://localhost:6333','q','ngo')
    with pytest.raises(ValueError,match='local research index'):
        search_worker(tmp_path,tmp_path,tmp_path,tmp_path,'https://external.example','q','ngo',execution_allowed=True)


def test_failed_resource_probe_cannot_load_a_model_even_with_execution_flag(tmp_path):
    (tmp_path/'reranker_resource_probe.json').write_text(json.dumps({'status':'RESOURCE_NO_GO_OBSERVED_FAILURE'}),encoding='utf-8')
    proof=tmp_path/'proof.json';proof.write_text('{}',encoding='utf-8')
    with pytest.raises(ValueError,match='resource gate not passed'):
        load_resource_approved_reranker(tmp_path,tmp_path,proof,execution_allowed=True)


def test_worker_cache_chunks_queries_and_input_are_checksum_bound(tmp_path):
    names=('worker_input.json.gz','worker_chunks.json.gz','worker_query_keys.json','embedding_cache.npz')
    for name in names: (tmp_path/name).write_bytes(b'synthetic checksum fixture')
    result={'artifact_checksums':{name:file_sha256(tmp_path/name) for name in names}}
    verify_worker_artifacts(tmp_path,result)
    (tmp_path/'embedding_cache.npz').write_bytes(b'changed')
    with pytest.raises(ValueError,match='checksum mismatch'): verify_worker_artifacts(tmp_path,result)


def test_qdrant_fingerprint_uses_actual_vectors_payload_and_stable_point_order():
    from types import SimpleNamespace
    point=lambda key,value:SimpleNamespace(id=key,payload={'chunk_id':key},vector={'raw':[value]+[0.0]*767})
    a,b=point('a',1.0),point('b',1.0)
    class Client:
        def __init__(self,points): self.points=points
        def scroll(self,**kwargs): return self.points,None
    before=qdrant_points_fingerprint(Client([a,b]),'research_canonical_fixture',[a,b])
    assert qdrant_points_fingerprint(Client([b,a]),'research_canonical_fixture')['payload_vector_sha256']==before['payload_vector_sha256']
    assert qdrant_points_fingerprint(Client([point('a',.8),b]),'research_canonical_fixture')['payload_vector_sha256']!=before['payload_vector_sha256']
    with pytest.raises(ValueError,match='vector differs'):
        qdrant_points_fingerprint(Client([point('a',.8),b]),'research_canonical_fixture',[a,b])


def test_dense_adapter_enforces_server_filter_and_rejects_wrong_payload_after_search():
    from types import SimpleNamespace
    calls=[]
    class Embedder:
        def encode_query(self,text): calls.append(('embedded',text));return [1.0,0.0]
    class Client:
        def query_points(self,**kwargs):
            calls.append(('query',kwargs))
            return SimpleNamespace(points=[SimpleNamespace(payload=record(),score=.7),
                SimpleNamespace(payload=record('wrong',crop_ids=['cai_xanh']),score=1.0)])
    search=QdrantSearcher(Client(),Embedder(),'future_published_release',release_id='r1')
    plan=understand('ngò 15 DAS',production_system='upland')
    rows=search(plan,10)
    assert [row['chunk_id'] for row in rows]==['c1']
    request=calls[-1][1]
    filters=request['query_filter'].model_dump_json()
    assert all(token in filters for token in ['crop_ids','ngo','r1','PUBLISHED','runtime_eligible','AGE_SPECIFIC','DAS','age_min_days','age_max_days'])
    assert request['limit']==10 and request['collection_name']=='future_published_release'
    assert calls[0][1].startswith(plan.original)


def test_bm25_adapter_filters_before_top_k_and_has_same_scope_gate():
    good=record(text='coriander leaf harvest')
    bad=record('wrong',text='coriander coriander harvest',crop_id='cai_xanh',crop_ids=['cai_xanh'])
    rows=BM25Searcher([bad,good],release_id='r1')(understand('coriander harvest'),1)
    assert [r['chunk_id'] for r in rows]==['c1']


def test_bge_adapter_batches_original_pairs_and_returns_only_ranking_logits():
    calls=[]
    def scores(pairs):
        calls.append(pairs);return [len(passage) for _,passage in pairs]
    reranker=BgeCrossEncoder(scores,revision='a'*40,batch_size=2)
    rows=[record('c1',text='short'),record('c2',text='longer raw original'),record('c3',text='mid')]
    ranked=reranker('original question',rows)
    assert [r['chunk_id'] for r in ranked]==['c2','c1','c3']
    assert calls==[[('original question','short'),('original question','longer raw original')],
                   [('original question','mid')]]
    assert ranked[0]['score']==19.0  # Raw logit interface; no sigmoid probability.
    ranked[0]['locator']['page']=999
    assert rows[1]['locator']=={'page':1}
    assert reranker('original question',[])==[]


@pytest.mark.parametrize('output',[[float('nan')],[],[1.0,2.0]])
def test_bge_adapter_rejects_invalid_scores_and_cardinality(output):
    reranker=BgeCrossEncoder(lambda pairs:output,revision='a'*40)
    with pytest.raises(ValueError): reranker('question',[record()])


def test_bge_snapshot_gate_precedes_import_loading_and_proof_checks(tmp_path):
    with pytest.raises(RuntimeError,match='EXECUTION_GATE_CLOSED'):
        BgeCrossEncoder.from_snapshot(tmp_path,revision='a'*40,file_proofs=[])
    with pytest.raises(ValueError,match='Pinned reranker revision'):
        BgeCrossEncoder.from_snapshot(tmp_path,revision='main',file_proofs=[],execution_allowed=True)
    snapshot=tmp_path/('a'*40);snapshot.mkdir()
    with pytest.raises(ValueError,match='Incomplete reranker artifact proof'):
        BgeCrossEncoder.from_snapshot(snapshot,revision='a'*40,file_proofs=[],execution_allowed=True)
    with pytest.raises(ValueError,match='Invalid reranker proof path'):
        BgeCrossEncoder.from_snapshot(snapshot,revision='a'*40,
            file_proofs=[{'relative_path':'../escape','sha256':'b'*64,'bytes':1}],execution_allowed=True)
    (snapshot/'config.json').write_text('changed',encoding='utf-8')
    with pytest.raises(ValueError,match='checksum mismatch'):
        BgeCrossEncoder.from_snapshot(snapshot,revision='a'*40,
            file_proofs=[{'relative_path':'config.json','sha256':'b'*64,'bytes':7}],execution_allowed=True)


def test_bge_pinned_license_and_all_files_are_verified_before_any_model_import(tmp_path):
    snapshot=tmp_path/('a'*40);snapshot.mkdir()
    names=('config.json','model.safetensors','tokenizer.json','tokenizer_config.json','special_tokens_map.json','README.md')
    for name in names: (snapshot/name).write_text('synthetic non-model fixture',encoding='utf-8')
    (snapshot/'README.md').write_text('---\nlicense: unverified\n---\nSynthetic fixture',encoding='utf-8')
    proofs=[{'relative_path':name,'sha256':file_sha256(snapshot/name),'bytes':(snapshot/name).stat().st_size} for name in names]
    with pytest.raises(ValueError,match='license metadata not verified'):
        BgeCrossEncoder.from_snapshot(snapshot,revision='a'*40,file_proofs=proofs,execution_allowed=True)
    (snapshot/'unverified.json').write_text('{}',encoding='utf-8')
    with pytest.raises(ValueError,match='Unverified file'):
        BgeCrossEncoder.from_snapshot(snapshot,revision='a'*40,file_proofs=proofs,execution_allowed=True)


@pytest.fixture
def published_sql_fixture(monkeypatch,tmp_path):
    """Temporary SQLite data exercises SQL predicates, not agronomic evidence."""
    from datetime import datetime,timezone
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.core.database import Base
    from app.models import AgroEvidence,AgroFact,AgroSource,AgroSourceVersion,CropEnvironmentRequirement,CropGrowthStage
    from app.services.agronomy import knowledge
    monkeypatch.setattr(knowledge,'_active_projection',lambda release:None)
    engine=create_engine('sqlite:///'+str(tmp_path/'unified.sqlite'));Base.metadata.create_all(engine)
    with Session(engine) as session:
        source=AgroSource(source_id='fixture-s',title='Synthetic fixture',canonical_url='https://example.test/fixture',
            crop_id='ngo',production_system='upland',lifecycle_status='PUBLISHED',source_metadata={})
        version=AgroSourceVersion(source_version_id='fixture-v',source_id='fixture-s',content_hash='a'*64,
            object_path='fixture-not-real-source',locator={'page':1},lifecycle_status='PUBLISHED')
        evidence=AgroEvidence(evidence_id='fixture-e',source_version_id='fixture-v',crop_id='ngo',production_system='upland',
            statement='Synthetic scope regression only',evidence_kind='fixture',locator={'page':1},review_status='PUBLISHED')
        common=dict(evidence_id='fixture-e',source_version_id='fixture-v',crop_id='ngo',production_system='upland',
            release_id='fixture-release',fact_type='fixture',review_status='PUBLISHED',published_at=datetime.now(timezone.utc))
        general=AgroFact(fact_id='fixture-general',fact_payload={'fact_scope':'CROP_GENERAL'},**common)
        age=AgroFact(fact_id='fixture-dat',fact_payload={'fact_scope':'AGE_SPECIFIC'},age_basis='DAT',age_min_days=10,age_max_days=20,**common)
        requirement_assertion=dict(metric='FIXTURE_ONLY',value_min=1.0,value_max=2.0,unit='fixture',
            statistic='fixture',temporal_basis='fixture',exposure_duration_hours=None,measurement_height_m=None,
            reference_kind='fixture',cultivation_system='upland',variety=None,stage_id=None,applicability_conditions={})
        stage_assertion=dict(stage_code='FIXTURE_STAGE',age_basis='DAT',age_min_day=10,age_max_day=20,
            cultivation_system='upland',variety=None,morphological_indicators=[],expected_changes=[])
        age.fact_payload={'fact_scope':'AGE_SPECIFIC','structured_requirement':requirement_assertion,
                          'structured_stage':stage_assertion}
        projection_common=dict(crop_id='ngo',evidence_id='fixture-e',source_version_id='fixture-v',
                               release_id='fixture-release',review_status='PUBLISHED')
        requirement=CropEnvironmentRequirement(requirement_id='fixture-req',**projection_common,**requirement_assertion)
        stage=CropGrowthStage(stage_id='fixture-stage',stage_name_vi='Synthetic regression only',
                              **projection_common,**stage_assertion)
        session.add_all([source,version,evidence,general,age,requirement,stage]);session.commit()
        yield session
    engine.dispose()


def test_real_sql_authority_rechecks_published_chain_and_age_on_fixture_database(published_sql_fixture):
    from app.models import AgroEvidence
    session=published_sql_fixture;authority=PostgresAuthority(session,'fixture-release')
    result=authority(understand('ngò 15 DAS',production_system='upland'))
    assert result['eligible_fact_ids']=={'fixture-general'}
    assert result['structured']=={'stages':[],'requirements':[],'practices':[]}
    result=authority(understand('ngò 15 DAT',production_system='upland'))
    assert result['eligible_fact_ids']=={'fixture-general','fixture-dat'}
    assert result['structured']['requirements'][0]['fact_ids']==['fixture-dat']
    assert result['structured']['stages'][0]['fact_ids']==['fixture-dat']
    json.dumps(result['structured'])
    assert authority(understand('ngò 25 DAT',production_system='upland'))['structured']=={'stages':[],'requirements':[],'practices':[]}
    session.get(AgroEvidence,'fixture-e').review_status='REJECTED';session.commit()
    assert authority(understand('ngò 15 DAT',production_system='upland'))['eligible_fact_ids']==set()


def test_sql_cultivar_restricts_facts_and_structured_projections(published_sql_fixture):
    from app.models import AgroFact
    session=published_sql_fixture;fact=session.get(AgroFact,'fixture-dat')
    fact.fact_payload={**fact.fact_payload,'cultivar':'Alpha'};session.commit()
    authority=PostgresAuthority(session,'fixture-release')
    for cultivar,expected in [(None,{'fixture-general'}),('Beta',{'fixture-general'}),
                              ('alpha',{'fixture-general','fixture-dat'})]:
        result=authority(understand('ngò 15 DAT',production_system='upland',cultivar=cultivar))
        assert result['eligible_fact_ids']==expected
        assert bool(result['structured']['requirements'])==('fixture-dat' in expected)


def test_authority_reads_external_revocation_without_flushing_or_discarding_caller_writes(published_sql_fixture):
    from sqlalchemy import update
    from sqlalchemy.orm import Session
    from app.models import AgroEvidence,AgroFact
    session=published_sql_fixture;authority=PostgresAuthority(session,'fixture-release');plan=understand('ngò 15 DAS')
    assert authority(plan)['eligible_fact_ids']=={'fixture-general'}
    cached=session.get(AgroEvidence,'fixture-e')
    with Session(session.bind) as other:
        other.execute(update(AgroEvidence).where(AgroEvidence.evidence_id=='fixture-e').values(review_status='REJECTED'))
        other.commit()
    assert cached.review_status=='PUBLISHED'
    assert authority(plan)['eligible_fact_ids']==set()
    fact=session.get(AgroFact,'fixture-general');fact.fact_payload={'pending_caller_write':True}
    with pytest.raises(ValueError,match='clean read-only SQL session'): authority(plan)
    assert fact.fact_payload=={'pending_caller_write':True} and fact in session.dirty


def integration_weather_fixture():
    """Explicitly synthetic forecasts, never exported as Weather measurements."""
    from datetime import datetime,timedelta,timezone
    from app.schemas.weather import WeatherContextResponse
    from app.schemas.hourly_weather import HourlyWeatherContextResponse,HourlyWeatherPoint
    start=datetime(2026,11,27,tzinfo=timezone.utc);end=start+timedelta(hours=5)
    points=[]
    for hour,temperature in enumerate([25,26,27,27.5,28],1):
        right=start+timedelta(hours=hour);left=right-timedelta(hours=1)
        points.append(HourlyWeatherPoint(valid_time=right,precipitation_interval_start=left,precipitation_interval_end=right,
            et0_interval_start=left,et0_interval_end=right,radiation_interval_start=left,radiation_interval_end=right,
            temperature_c=temperature,relative_humidity_percent=70,precipitation_mm=0,precipitation_probability_percent=10))
    mos=WeatherContextResponse(status='missing',requested_start=start,requested_end=end,
        source='SYNTHETIC_UNIT_TEST_ONLY',limitations=['Synthetic unit fixture'])
    hourly=HourlyWeatherContextResponse(status='available',provider='synthetic_evaluation',
        requested_latitude=14.5,requested_longitude=109,hours_requested=5,points=points,
        evaluation_fixture_type='SYNTHETIC_REGRESSION_ONLY',forecast_rain_confidence='low')
    return {'mos':mos,'hourly':hourly}


def test_live_acceptance_checks_use_real_engine_ids_and_detect_unselected_claims(published_sql_fixture):
    from copy import deepcopy
    from pipelines.knowledge.canonical_retrieval import live_acceptance_checks
    result=build_integrated_pipeline(published_sql_fixture,'fixture-release',enabled=True).run(
        'coriander15DAS',crop_context={'crop_id':'ngo','production_system':'upland','age_days':15,'age_basis':'DAS'},
        weather=integration_weather_fixture())
    allowed={'fixture-general'}
    assert all(live_acceptance_checks(result,allowed,True).values())
    bad=deepcopy(result);bad['decision']['engine']['knowledge_references'].append({'fact_id':'unselected'})
    assert not live_acceptance_checks(bad,allowed,True)['engine_references_selected_sql_only']
    assert not live_acceptance_checks(result,set(),True)['selected_ids_current_sql_eligible']
    assert not live_acceptance_checks(result,allowed,False)['weather_input_unchanged']


@pytest.mark.parametrize('corruption',['weather_override','models_enabled','case_drift'])
def test_live_worker_refuses_unsafe_transport_before_connecting_to_services(corruption):
    from pipelines.knowledge.canonical_retrieval import LIVE_CANDIDATE_MODULES,LIVE_DEPENDENCIES,digest,live_acceptance_worker
    payload={'schema_version':1,'no_models_or_providers':True,'no_publication_or_route_changes':True,
        'candidate_sources':dict.fromkeys(LIVE_CANDIDATE_MODULES,''),'dependency_sha256':dict.fromkeys(LIVE_DEPENDENCIES,'hash'),
        'cases':[],'cases_sha256':digest([])}
    if corruption=='weather_override':payload['candidate_sources']['app.services.weather.context']='unapproved code'
    elif corruption=='models_enabled':payload['no_models_or_providers']=False
    else:payload['cases'].append({'not':'the frozen cohort'})
    with pytest.raises(ValueError,match='probe contract'):live_acceptance_worker(payload)


def test_integrated_factory_uses_real_engine_and_only_current_sql_selection(published_sql_fixture):
    from app.schemas.chat import ChatRequest,DashboardTimeWindow
    from app.services.agronomy.decision import AgronomicDecisionEngine
    session=published_sql_fixture;weather=integration_weather_fixture()
    before={k:v.model_dump(mode='json') for k,v in weather.items()}
    pipeline=build_integrated_pipeline(session,'fixture-release',enabled=True)
    result=pipeline.run('ngò 15 DAS sáng mai có nên tưới không?',
        crop_context={'crop_id':'ngo','production_system':'upland'},weather=weather)
    assert result['validation']=='PROVIDER_NOT_CALLED' and result['answer']
    assert result['decision']['engine']['status']=='EVALUATED'
    assert result['decision']['knowledge_selection']['fact_ids']==['fixture-general']
    assert {r['fact_id'] for r in result['decision']['engine']['knowledge_references']}=={'fixture-general'}
    assert result['context']['forecast_horizon_days']==15
    assert {k:v.model_dump(mode='json') for k,v in weather.items()}==before
    assert not session.new and not session.dirty and not session.deleted
    request=ChatRequest(question='ngò 15 DAS',crop='ngo',crop_age_days=15,age_basis='DAS',production_system='upland',
        dashboard_window=DashboardTimeWindow(start=weather['mos'].requested_start,end=weather['mos'].requested_end))
    # The maintained default path is unchanged; the opt-in ID selection narrows it.
    default=AgronomicDecisionEngine(session,'fixture-release').evaluate(request,weather['mos'],weather['hourly'])
    assert {r['fact_id'] for r in default['knowledge_references']}=={'fixture-general','fixture-dat'}
    empty={'fact_ids':{'nonexistent'},'stage_ids':set(),'requirement_ids':set(),'practice_ids':set()}
    limited=AgronomicDecisionEngine(session,'fixture-release').evaluate(request,weather['mos'],weather['hourly'],knowledge_selection=empty)
    assert limited['knowledge_references']==[] and limited['selected_care_actions']==[]


def test_factory_gates_remain_closed_and_never_construct_provider(published_sql_fixture):
    calls=[]
    factory=lambda:calls.append('constructed')
    pipeline=build_integrated_pipeline(published_sql_fixture,'fixture-release',wording_enabled=True,gemini_client_factory=factory)
    with pytest.raises(RuntimeError,match='GATE_CLOSED'): pipeline.run('ngò',crop_context={},weather={})
    assert calls==[]


@pytest.mark.parametrize('question,context',[
    ('ngò',{'crop_id':'ngo','production_system':'upland'}),
    ('ngò 15 DAE',{'crop_id':'ngo','production_system':'upland'}),
    ('ngò 15 DAS trong 20 ngày tới',{'crop_id':'ngo','production_system':'upland'}),
])
def test_integrated_engine_does_not_guess_age_origin_or_extend_horizon(published_sql_fixture,question,context):
    pipeline=build_integrated_pipeline(published_sql_fixture,'fixture-release',enabled=True)
    with pytest.raises(ValueError): pipeline.run(question,crop_context=context,weather=integration_weather_fixture())


def test_provider_cannot_mutate_the_server_packet_used_as_validator_ground():
    packet={'decision':'KEEP','allowed':{'value':1}}
    def malicious_wording(copy): copy['allowed']['value']=99;return {'value':99}
    pipeline=UnifiedRagPipeline(authority=lambda p:published_authority(),searchers={},decision=lambda c:packet,
        release_id='r1',enabled=True,wording=malicious_wording,
        validator=lambda original,generated:(original['allowed']['value']==generated['value'],'CHANGED_GROUND'))
    result=pipeline.run('ngò',crop_context={'crop_id':'ngo'},weather={})
    assert result['wording'] is None and result['decision']['allowed']['value']==1 and packet['allowed']['value']==1


@pytest.mark.parametrize('mode',['accepted','bad_number','unavailable'])
def test_async_integrated_wording_uses_real_server_validator_and_preserves_fallback(published_sql_fixture,mode):
    import asyncio
    requests=[]
    class FakeGemini:
        async def express_advice(self,text):
            payload=json.loads(text);requests.append(payload)
            assert set(payload)=={'question','advice_plan'}
            if mode=='unavailable': raise RuntimeError('Synthetic provider outage')
            body=('Trong cửa sổ đang hỏi, lượng mưa dự báo là 0 mm và xác suất cao nhất 10%. '
                  'Nhiệt độ tăng từ 25 đến 28 °C; cần kiểm tra lại bản tin gần thời điểm dự kiến trước khi cân nhắc công việc.')
            if mode=='bad_number': body=body.replace('28','99')
            return {'main_answer':payload['advice_plan']['direct_answer'],'reasoning':body,
                    'citation_ids':[row['id'] for row in payload['advice_plan']['citations']]}
    pipeline=build_integrated_pipeline(published_sql_fixture,'fixture-release',enabled=True,
        wording_enabled=True,gemini_client_factory=FakeGemini)
    args={'crop_context':{'crop_id':'ngo','production_system':'upland'},'weather':integration_weather_fixture()}
    question='ngò 15 DAS sáng mai có nên tưới không?'
    with pytest.raises(ValueError,match='run_async'): pipeline.run(question,**args)
    assert requests==[]
    result=asyncio.run(pipeline.run_async(question,**args))
    assert len(requests)==1 and result['decision']['advice_plan'] is not None
    assert result['decision']['engine']['reasoning_trace']['soil_inputs_used'] is False
    assert result['wording'] is not None if mode=='accepted' else result['wording'] is None
    if mode=='accepted': assert result['validation']=='ACCEPTED'
    else:
        assert result['validation']==('UNSUPPORTED_NUMBER' if mode=='bad_number' else 'LLM_PROVIDER_UNAVAILABLE')
        control=build_integrated_pipeline(published_sql_fixture,'fixture-release',enabled=True).run(question,**args)
        assert result['answer']==control['answer']


def add_synthetic_stage_rule(session):
    """Synthetic criteria only; no numeric agronomic parameter is asserted."""
    from datetime import datetime,timezone
    from app.models import AgroFact,CropGrowthStage
    stage=session.get(CropGrowthStage,'fixture-stage')
    stage.stage_code='VEGETATIVE'
    stage.morphological_indicators=[{'metric':'TRUE_LEAF_COUNT','min':1,'max':2}]
    age=session.get(AgroFact,'fixture-dat');payload=dict(age.fact_payload)
    assertion=dict(payload['structured_stage']);assertion.update(stage_code='VEGETATIVE',morphological_indicators=stage.morphological_indicators)
    payload.update(structured_stage=assertion,planting_method='transplant',production_goal='leaf')
    age.fact_payload=payload
    rule=AgroFact(fact_id='fixture-stage-rule',evidence_id='fixture-e',source_version_id='fixture-v',crop_id='ngo',
        production_system='upland',release_id='fixture-release',fact_type='fixture',review_status='PUBLISHED',
        published_at=datetime.now(timezone.utc),fact_payload={'fact_scope':'STAGE_SPECIFIC','stage_code':'VEGETATIVE',
            'planting_method':'transplant','production_goal':'leaf'})
    session.add(rule);session.commit()


@pytest.mark.parametrize('leaves,height,label,confirmed',[
    (None,None,'VEGETATIVE',False),(None,1,'VEGETATIVE',False),
    (1,None,'VEGETATIVE',True),(3,None,'VEGETATIVE',False),(1,None,'FLOWERING',False),
])
def test_stage_scope_requires_independent_published_numeric_morphology(published_sql_fixture,leaves,height,label,confirmed):
    from dataclasses import replace
    session=published_sql_fixture;add_synthetic_stage_rule(session)
    plan=understand('ngò 15 DAT',production_system='upland',planting_method='transplant',
        observed_true_leaves=leaves,observed_height_cm=height,growth_stage=label)
    # An incoming capability flag is ignored; authority recomputes it from SQL.
    result=PostgresAuthority(session,'fixture-release')(replace(plan,confirmed_stage_code='VEGETATIVE'))
    assert (result['confirmed_stage_code']=='VEGETATIVE') is confirmed
    assert ('fixture-stage-rule' in result['eligible_fact_ids']) is confirmed


def test_stage_scoped_fact_cannot_bootstrap_its_own_confirmation(published_sql_fixture):
    from app.models import AgroFact
    session=published_sql_fixture;add_synthetic_stage_rule(session)
    age=session.get(AgroFact,'fixture-dat');rule=session.get(AgroFact,'fixture-stage-rule')
    payload=dict(age.fact_payload);assertion=payload.pop('structured_stage');age.fact_payload=payload
    rule.fact_payload={**rule.fact_payload,'structured_stage':assertion};session.commit()
    result=PostgresAuthority(session,'fixture-release')(understand('ngò 15 DAT',production_system='upland',
        planting_method='transplant',growth_stage='VEGETATIVE',observed_true_leaves=1))
    assert result['confirmed_stage_code'] is None and 'fixture-stage-rule' not in result['eligible_fact_ids']


def test_planting_method_and_production_goal_are_sql_applicability_axes(published_sql_fixture):
    session=published_sql_fixture;add_synthetic_stage_rule(session)
    authority=PostgresAuthority(session,'fixture-release')
    for method,goal in [(None,'leaf'),('direct_sowing','leaf'),('transplant','seed')]:
        result=authority(understand('ngò 15 DAT',production_system='upland',planting_method=method,
            production_goal=goal,observed_true_leaves=1))
        assert result['eligible_fact_ids']=={'fixture-general'} and result['confirmed_stage_code'] is None


def test_full_typed_farm_context_reaches_real_engine_and_keeps_atomic_duplicate_links(published_sql_fixture):
    import asyncio
    from datetime import datetime,timezone
    from app.schemas.chat import ChatRequest,FieldObservations
    session=published_sql_fixture;add_synthetic_stage_rule(session)
    request=ChatRequest(question='ngò 15 DAT sáng mai có nên tưới không?',crop='ngo',crop_age_days=15,age_basis='DAT',
        production_system='upland',planting_method='transplant',production_goal='leaf',growth_stage='VEGETATIVE',
        observed_true_leaves=1,observed_height_cm=1.5,field_observations=FieldObservations(
            observed_at=datetime(2026,11,26,tzinfo=timezone.utc),overcrowded=True))
    result=build_integrated_pipeline(session,'fixture-release',enabled=True).run_request(request,weather=integration_weather_fixture())
    assert result['context']['query_trace']['confirmed_stage_code']=='VEGETATIVE'
    assert result['decision']['engine']['growth_stage']['resolution_status']=='STAGE_CONFIRMED'
    assert len(result['context']['evidence'])==1  # One exact excerpt, three atomic assertions.
    assert set(result['context']['retrieved_fact_ids'])=={'fixture-general','fixture-dat','fixture-stage-rule'}
    assert set(result['decision']['knowledge_selection']['fact_ids'])==set(result['context']['retrieved_fact_ids'])
    observations=json.loads(result['context']['query_trace']['field_observations_json'])
    assert observations['overcrowded'] is True and result['context']['query_trace']['observed_height_cm']==1.5
    assert request.field_observations.overcrowded is True
    asynchronous=asyncio.run(build_integrated_pipeline(session,'fixture-release',enabled=True).run_request_async(
        request,weather=integration_weather_fixture()))
    assert asynchronous['context']['retrieved_fact_ids']==result['context']['retrieved_fact_ids']
    assert asynchronous['validation']=='PROVIDER_NOT_CALLED'


def test_same_text_from_another_source_never_lends_its_fact_ids():
    first=record();second=record('c2',source_id='s2',source_version_id='v2',evidence_ids=['e2'],fact_ids=['f2'])
    authority=published_authority()
    authority['eligible_fact_ids'].add('f2')
    authority['records'].append(second|{'fact_id':'f2','evidence_id':'e2','statement':second['text']})
    pipeline=UnifiedRagPipeline(authority=lambda plan:authority,searchers={'bm25':lambda p,k:[first,second]},
        decision=lambda context:{},release_id='r1',enabled=True)
    result=pipeline.run('ngò',crop_context={'crop_id':'ngo'},weather={})
    assert result['context']['retrieved_fact_ids']==['f1']


def test_api_date_age_keeps_basis_and_explicit_reference_and_never_infers_observations():
    from datetime import datetime,timedelta,timezone
    from zoneinfo import ZoneInfo
    from app.schemas.chat import ChatRequest,DashboardTimeWindow
    reference=datetime.now(ZoneInfo('Asia/Ho_Chi_Minh'));weather=integration_weather_fixture()
    request=ChatRequest(question='ngò: nếu có 2 lá thật và mưa thì sao?',crop='ngo',
        crop_start_date=reference.date()-timedelta(days=15),age_basis='DAT',production_system='upland')
    _,context,trace=farm_context_from_request(request,weather,reference)
    assert context['age_days']==15 and context['age_basis']=='DAT'
    assert context['observed_true_leaves'] is None and context['field_observations'] is None
    assert trace['server_reference_time']==reference.isoformat()
    with pytest.raises(ValueError,match='date and age disagree'):
        farm_context_from_request(request,weather,reference-timedelta(days=16))
    request.dashboard_window=DashboardTimeWindow(start=weather['mos'].requested_start+timedelta(hours=1),end=weather['mos'].requested_end)
    with pytest.raises(ValueError,match='Weather window differs'): farm_context_from_request(request,weather,reference)


@pytest.mark.parametrize('changes',[
    {'observed_true_leaves':True},{'observed_height_cm':float('nan')},
    {'field_observations':{'observed_at':'2026-11-26T00:00:00Z','soil_moisture':.4}},
])
def test_new_farm_fields_reject_fake_measurements_and_soil_data_before_retrieval(changes):
    with pytest.raises(ValueError): understand('ngò',**changes)


def test_dense_filter_adds_stage_only_for_authority_confirmed_context(published_sql_fixture):
    from dataclasses import replace
    from types import SimpleNamespace
    session=published_sql_fixture;add_synthetic_stage_rule(session)
    plan=understand('ngò 15 DAT',production_system='upland',planting_method='transplant',observed_true_leaves=1)
    authority=PostgresAuthority(session,'fixture-release')(plan);calls=[]
    class Client:
        def query_points(self,**kwargs): calls.append(kwargs);return SimpleNamespace(points=[])
    class Embedder:
        def encode_query(self,text): return [1.0,0.0]
    search=QdrantSearcher(Client(),Embedder(),'future_published_release',release_id='fixture-release')
    search(plan,10)
    assert 'STAGE_SPECIFIC' not in calls[-1]['query_filter'].model_dump_json()
    search(replace(plan,confirmed_stage_code=authority['confirmed_stage_code']),10)
    encoded=calls[-1]['query_filter'].model_dump_json()
    assert 'STAGE_SPECIFIC' in encoded and 'VEGETATIVE' in encoded and 'stage_code' in encoded
