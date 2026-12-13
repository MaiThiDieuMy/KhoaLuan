"""Evidence-integrity regressions for the isolated research pipeline."""
from pathlib import Path
import pytest

from pipelines.knowledge.corpus_expansion import (
    canonical, exact_span, is_pdf, parse_document, select_asset, verify_annotation, write,
)


def test_pdf_bom_is_recognized_without_modifying_original_bytes():
    assert is_pdf(b'\xef\xbb\xbf\xef\xbb\xbf%PDF-1.7\r\n')
    assert not is_pdf(b'<html>PDF download</html>')


def test_jstage_body_inside_tab_list_keeps_paragraphs():
    doc = parse_document(b'<body><ul><li><div><p>Actual methods.</p><p>Actual results.</p></div></li></ul></body>', '')
    assert [p['text'] for p in doc['parts']] == ['Actual methods.', 'Actual results.']
    assert doc['text'][doc['parts'][1]['start_offset']:doc['parts'][1]['end_offset']] == 'Actual results.'


def test_jats_float_tables_retain_headers_and_notes():
    doc = parse_document(b'<?xml version="1.0"?><article><body><sec><title>Results</title><p>Trial.</p></sec></body>'
                         b'<floats-group><table-wrap id="t1"><caption><p>Biomass</p></caption><table><tr><th>g</th>'
                         b'<th>Control</th></tr><tr><td>3</td><td>4</td></tr></table><table-wrap-foot><p>n=3</p>'
                         b'</table-wrap-foot></table-wrap></floats-group></article>', '')
    tab = doc['parts'][-1]
    assert tab['table_rows'] == [['g', 'Control'], ['3', '4']]
    assert 'n=3' in tab['text'] and 'Biomass' in tab['text']


@pytest.mark.parametrize('text,quote', [('absent', '3 DAS'), ('3 DAS, 3 DAS', '3 DAS')])
def test_missing_or_ambiguous_anchor_is_rejected(text, quote):
    with pytest.raises(ValueError, match='missing or ambiguous'):
        exact_span(text, quote)


def test_unrelated_download_cannot_replace_article(tmp_path):
    main = parse_document(b'<article><h1>Lettuce physiology response</h1><h2>Methods</h2><p>Lettuce trial.</p></article>', '')
    wrong = parse_document(b'<body><p>Instrument application note calibration.</p></body>', '')
    write(tmp_path/'main.json', main)
    write(tmp_path/'wrong.json', wrong)
    assets = [{'role':'manifest_url', 'status':'DOWNLOADED', 'parsed_path':str(tmp_path/'main.json')},
              {'role':'linked_fulltext', 'status':'DOWNLOADED', 'parsed_path':str(tmp_path/'wrong.json')}]
    selected = select_asset({'title':'Lettuce physiology response'}, assets)
    assert selected is assets[0]
    assert assets[1]['identity_disposition'] == 'REJECT_LINKED_DOCUMENT_IDENTITY_MISMATCH'


def test_number_without_source_token_fails_and_fixed_rh_is_not_optimum():
    doc = parse_document(b'<article><h2>Methods</h2><p>RH fixed at 85% for 96 h.</p></article>', '')
    ann = {'part_index':1, 'crop_id':'rau_muong', 'quote':'RH fixed at 85% for 96 h.',
           'growth_stage':'SEEDLING', 'knowledge_type':'EXPERIMENTAL_CONDITION',
           'measurements':[{'variable':'air_relative_humidity', 'value':85, 'unit':'%'}]}
    with pytest.raises(ValueError, match='exact source value text'):
        verify_annotation(ann, doc, {'candidate_id':'P04','crop_ids':['rau_muong']})
    ann['measurements'][0]['value_source_text'] = '85%'
    ev = verify_annotation(ann, doc, {'candidate_id':'P04','crop_ids':['rau_muong']})
    assert ev['knowledge_type'] == 'EXPERIMENTAL_CONDITION'
    assert ev['runtime_eligible'] is False and ev['establishes_stage_interval'] is False
    assert ev['age_basis'] is None


def test_canonical_tracking_and_same_document_query():
    assert canonical('http://www.example.org/paper/?utm_source=x&articlesBySameAuthorPage=4') == 'https://example.org/paper'


def test_number_must_be_grounded_beyond_a_shared_unit_token():
    doc = parse_document(b'<p>Air temperature 25 C.</p>', '')
    ann = {'part_index':0, 'crop_id':'ngo', 'quote':'Air temperature 25 C.', 'growth_stage':'GENERAL',
           'knowledge_type':'EXPERIMENTAL_CONDITION',
           'measurements':[{'variable':'air_temperature','value':999,'unit':'C','value_source_text':'C'}]}
    with pytest.raises(ValueError, match='999'):
        verify_annotation(ann, doc, {'candidate_id':'fixture','crop_ids':['ngo']})


def test_repeated_excerpt_exports_one_evidence_and_distinct_facts(tmp_path, monkeypatch):
    from pipelines.knowledge import corpus_expansion as mod
    source = {'candidate_id':'Pfixture','title':'Leaf response trial','url':'https://fixture.invalid/paper',
              'crop_ids':['ngo'],'sections':['Methods'], 'applicability_and_exclusions':'fixture only'}
    for i, name in enumerate(mod.MANIFESTS):
        write(tmp_path/name, {'sources':[source] if i == 0 else []})
    cache, snapshot = tmp_path/'cache', tmp_path/'snapshot'
    raw = b'<article><h2>Methods</h2><p>Temperature 25 C and RH 70%.</p></article>'
    raw_path = cache/'raw'/'fixture.html'
    raw_path.parent.mkdir(parents=True)
    raw_path.write_bytes(raw)
    parsed_path = cache/'parsed'/'fixture.json'
    write(parsed_path, parse_document(raw, source['url']))
    write(cache/'candidates'/'Pfixture.json', {'assets':[{'status':'DOWNLOADED','role':'manifest_url',
        'requested_url':source['url'],'final_url':source['url'],'raw_path':str(raw_path),
        'parsed_path':str(parsed_path),'sha256':mod.sha(raw)}]})
    write(snapshot/'tables.json', {k:[] for k in ['agro_sources','agro_source_versions','agro_evidence',
        'agro_facts','crop_growth_stages','crop_environment_requirements','crop_care_practices']})
    ann={'candidate_id':'Pfixture','part_index':1,'crop_id':'ngo','quote':'Temperature 25 C and RH 70%.',
         'growth_stage':'GENERAL','knowledge_type':'EXPERIMENTAL_CONDITION','applicability':'fixtureonly'}
    write(cache/'annotations.json', [{**ann,'measurements':[{'variable':'air_temperature','value':25,'unit':'C','value_source_text':'25'}]},
        {**ann,'measurements':[{'variable':'air_relative_humidity','value':70,'unit':'%','value_source_text':'70'}]}])
    monkeypatch.setattr(mod,'CROPS', {'ngo':('Coriandrum sativum','ngò')})
    monkeypatch.setattr(mod,'STAGES', ('GENERAL',))
    monkeypatch.setattr(mod,'VARIABLES', ('air_temperature','air_relative_humidity'))
    monkeypatch.setattr(mod,'KINDS', ('EXPERIMENTAL_CONDITION',))
    mod.build(tmp_path,snapshot,cache,tmp_path/'out',cache/'annotations.json','fixtureoffline')
    manifest=mod.read(tmp_path/'out'/'run_manifest.json')
    assert manifest['candidate_evidence'] == 1 and manifest['candidate_facts'] == 2
    assert manifest['live_counts']['agro_sources'] is None
    facts=[mod.json.loads(s) for s in (tmp_path/'out'/'candidate_facts.jsonl').read_text(encoding='utf8').splitlines()]
    assert len({f['fact_id'] for f in facts}) == 2
    assert all(f['runtime_eligible'] is False for f in facts)


def test_binary_image_acquisition_verifies_actual_format_and_never_saves_challenge_body(tmp_path,monkeypatch):
    import io
    from PIL import Image
    from pipelines.knowledge import corpus_expansion as mod
    bodies=[b'<html>Access denied</html>']
    class Response:
        status_code=200
        url='https://example.org/figure.png'
        headers={'Content-Type':'image/png'}
        def __enter__(self): return self
        def __exit__(self,*args): return None
        def raise_for_status(self): pass
        def iter_content(self,size): yield bodies[0]
    monkeypatch.setattr(mod.requests,'get',lambda *args,**kwargs:Response())
    row=mod.fetch_linked_image(Response.url,tmp_path/'denied')
    assert row['status']=='FAILED' and not list((tmp_path/'denied').glob('raw/*'))
    image=io.BytesIO();Image.new('RGB',(3,4),'white').save(image,format='PNG');bodies[0]=image.getvalue()
    row=mod.fetch_linked_image(Response.url,tmp_path/'valid')
    assert row['status']=='DOWNLOADED_ORIGINAL_IMAGE_REVIEW_REQUIRED' and (row['width'],row['height'])==(3,4)
    assert Path(row['raw_path']).read_bytes()==bodies[0]
    limited=mod.fetch_linked_image(Response.url,tmp_path/'limit',max_bytes=1)
    assert limited['status']=='FAILED' and not list((tmp_path/'limit').glob('raw/*'))


def test_malformed_fao_paragraphs_retain_pre_table_conditions_and_source_order():
    raw=b'<html><body><h1>FAO chapter</h1><p>Standard conditions only.<p>ETc = Kc ETo<p><table><tr><th>Crop</th><th>Kc</th></tr><tr><td>Lettuce</td><td>1.00</td></tr></table><p>No local stage duration is established.</body></html>'
    doc=parse_document(raw,'https://example.org/chapter')
    assert doc['metadata']['recovered_visible_text_chars']>0
    for text in ['Standard conditions only.','ETc = Kc ETo','No local stage duration is established.']:
        assert doc['text'].count(text)==1
    assert doc['text'].index('Standard conditions only.')<doc['text'].index('Lettuce')<doc['text'].index('No local stage')
    assert len([p for p in doc['parts'] if p['kind']=='table'])==1
    assert 'Lettuce' not in ' '.join(p['text'] for p in doc['parts'] if p['kind']=='html_text_run')
    assert all(doc['text'][p['start_offset']:p['end_offset']]==p['text'] for p in doc['parts'])
