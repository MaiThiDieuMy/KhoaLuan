"""Research-integrity regressions for coverage and original locator repair."""
from pipelines.knowledge.corpus_deep_extraction import (
    check_evidence, coverage, matches_requirement, normalized_span,
    requirement_policy, semantic_mapping,
)


def test_unicode_whitespace_repair_preserves_case_and_accents():
    text = '  Cây\ncó  3 lá thật.'
    span = normalized_span(text, 'Cây có 3 lá thật.')
    assert span and text[span[0]:span[1]] == 'Cây\ncó  3 lá thật.'
    assert normalized_span(text, 'Cay co 3 la that.') is None
    assert normalized_span(text, 'cây có 3 lá thật.') is None


def evidence(statement, locator):
    return dict(evidence_id='e',source_version_id='v',crop_id='cai_xanh',statement=statement,locator=locator)


def test_repeated_excerpt_is_disambiguated_by_original_printed_page():
    parts = [dict(part_index=i,page_physical=i+10,text=f'{i+200}\nRepeated sentence.',locator='page') for i in range(2)]
    result = check_evidence(evidence('Repeated sentence.',{'printed_page':201}),parts,'sha')
    assert result['locator_status']=='CONFIRMED_PAGE'
    assert result['repaired_locator']['page_physical']==11


def test_cross_page_sentence_is_verified_at_the_cited_pages():
    parts=[dict(part_index=0,page_physical=1,text='10\nAfter planting water',locator='p1'),
           dict(part_index=1,page_physical=2,text='11\nuntil establishment.',locator='p2')]
    result=check_evidence(evidence('After planting water until establishment.',{'pdf_pages_zero_based':[0,1]}),parts,'sha')
    assert result['locator_status']=='CONFIRMED_MULTI_PAGE'
    assert result['verification_status']=='VERIFIED_RESEARCH'


def test_wrong_crop_page_is_not_verified_by_a_duplicate_sentence_elsewhere():
    parts=[dict(part_index=0,page_physical=1,text='Mustard actual care.',locator='p1'),
           dict(part_index=1,page_physical=2,text='Lettuce sentence.',locator='p2')]
    result=check_evidence(evidence('Lettuce sentence.',{'pdf_page_zero_based':0}),parts,'sha')
    assert result['verification_status']=='EVIDENCE_FOUND_UNVERIFIED'


def test_conditions_never_satisfy_environment_reference_or_an_optimum():
    req=dict(crop_id='ngo',growth_stage='GENERAL',variable='air_temperature',knowledge_type='ENVIRONMENT_REFERENCE')
    obs={**req,'knowledge_type':'EXPERIMENTAL_CONDITION'}
    assert not matches_requirement(req,obs)


def test_general_never_fills_a_stage_specific_requirement():
    req=dict(crop_id='ngo',growth_stage='SEEDLING',variable='growth_stage',knowledge_type='GROWTH_OBSERVATION')
    assert not matches_requirement(req,{**req,'growth_stage':'GENERAL'})


def test_rwc_never_satisfies_atmospheric_humidity():
    req=dict(crop_id='ngo',growth_stage='GENERAL',variable='air_relative_humidity',knowledge_type='ENVIRONMENT_REFERENCE')
    assert not matches_requirement(req,{**req,'variable':'leaf_relative_water_content'})


def test_scope_exclusions_and_optional_research_stay_out_of_denominator():
    result=coverage(requirement_policy(),[],{crop:1 for crop in ('ngo','cai_xanh','xa_lach','cai_cuc','rau_muong')})
    assert not any(r['denominator_included'] for r in result if r['status'] in {'NOT_APPLICABLE','NOT_REQUIRED_FOR_RUNTIME'})
    assert not any(r['denominator_included'] for r in result if r['priority']=='B')
    assert len(result)<200
    regrowth=[r for r in result if r['growth_stage']=='REGROWTH' and r['denominator_included']]
    assert {r['crop_id'] for r in regrowth}=={'rau_muong','cai_cuc'}


def test_unreviewed_mapping_is_not_a_missing_document():
    req=dict(crop_id='ngo',growth_stage='GENERAL',variable='wind',knowledge_type='ENVIRONMENT_REFERENCE',required_for_runtime=True)
    assert coverage([req],[],{'ngo':1})[0]['status']=='NOT_REVIEWED'
    assert coverage([req],[],{})[0]['status']=='MISSING_SOURCE'


def test_legacy_kc_is_an_environment_reference_not_a_growth_measurement():
    fact=dict(fact_id='f',evidence_id='e',crop_id='ngo',source_version_id='v',fact_type='crop_coefficient_reference',review_status='REVIEW_REQUIRED',
              fact_payload={'measurements':[{'variable':'Kc_initial','value':.7,'unit':'dimensionless'}],'limitations':'source reference'})
    mapped=semantic_mapping(fact,{}, {'verification_status':'VERIFIED_RESEARCH'},'group')
    assert mapped['semantic_mappings'][0]['variable']=='kc'
    assert mapped['semantic_mappings'][0]['knowledge_type']=='ENVIRONMENT_REFERENCE'
    assert not mapped['runtime_eligible']


def test_source_support_does_not_claim_local_applicability():
    req=dict(crop_id='ngo',growth_stage='GENERAL',variable='air_temperature',knowledge_type='ENVIRONMENT_REFERENCE',required_for_runtime=True)
    obs={**req,'evidence_id':'e','document_group':'d','source_verification':'VERIFIED_RESEARCH'}
    result=coverage([req],[obs],{})[0]
    assert result['status']=='PARTIAL' and result['verified_applicable_count']==0


def test_system_ca_fallback_still_checks_certificate_and_hostname(tmp_path, monkeypatch):
    import ssl
    import urllib.request
    from pipelines.knowledge import corpus_deep_extraction as module
    monkeypatch.setattr(module.core,'fetch_asset',lambda url,cache: {'status':'FAILED','blocker':'SSLError: stale bundle'})
    calls=[]
    class Response:
        status=200
        url='https://publisher.example/article'
        headers={'Content-Type':'text/html'}
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def read(self): return b'<article><p>Original source.</p></article>'
    def open_verified(request,timeout,context):
        assert context.check_hostname and context.verify_mode==ssl.CERT_REQUIRED
        calls.append(request.full_url)
        return Response()
    monkeypatch.setattr(urllib.request,'urlopen',open_verified)
    first=module.public_asset(Response.url,tmp_path)
    second=module.public_asset(Response.url,tmp_path)
    assert first['status']==second['status']=='DOWNLOADED'
    assert len(calls)==1


def test_access_challenge_never_uses_system_ca_fallback(tmp_path,monkeypatch):
    import urllib.request
    from pipelines.knowledge import corpus_deep_extraction as module
    monkeypatch.setattr(module.core,'fetch_asset',lambda url,cache: {'status':'HOLD_ACCESS_CHALLENGE','blocker':'ACCESS_CHALLENGE'})
    monkeypatch.setattr(urllib.request,'urlopen',lambda *a,**kw: (_ for _ in ()).throw(AssertionError('must not retry challenge')))
    assert module.public_asset('https://publisher.example',tmp_path)['status']=='HOLD_ACCESS_CHALLENGE'


def test_empty_legacy_conflict_field_does_not_create_a_conflict():
    from pipelines.knowledge.corpus_deep_extraction import legacy_conflict_note
    assert legacy_conflict_note({'fact_type':'reference','original_payload':{'source_table_conflict':None}}) is None
    assert legacy_conflict_note({'fact_type':'reference','original_payload':{'source_table_conflict':False}}) is None
    assert legacy_conflict_note({'fact_type':'reference','original_payload':{'source_table_conflict':'Table/prose disagree'}})=='Table/prose disagree'
