"""Canonical provenance and physical-cleanup guard regressions."""
from pathlib import Path
import hashlib
import io
import json
import os
import zipfile
import pytest

from pipelines.knowledge.canonical_corpus import (
    UnionFind, allocated_size, canonical_schema, digest, license_proof,
    normalized, primary_doi, sha, checked_zip_members, read_xlsx_sections,
    supplement_provenance_checks,
    register_linked_image, register_review_images, review_origin_checks,
    apply_review,parquet,write,read,
)
from pipelines.knowledge.corpus_storage import (
    allowed_cleanup_path, checked_asset, checked_target, restore_record,
    unchanged, verify_archive,
)


@pytest.mark.parametrize('path',['data/weather/file.nc','reports/weather_ai/model.txt','.git/objects/xx',
    '.runtime/rag_research/run_20261122_v3/raw/source.pdf','reports/rag_benchmark/dataset/queries.jsonl',
    '.runtime/corpus_deep/../../data/weather/source.nc','../.runtime/corpus_deep/source.pdf'])
def test_cleanup_never_enters_protected_or_parent_paths(path):
    assert not allowed_cleanup_path(path)


def test_cleanup_only_accepts_explicit_superseded_roots():
    assert allowed_cleanup_path('.runtime/corpus_deep/20261125/raw/source.pdf')
    assert allowed_cleanup_path('reports/agricultural_corpus_expansion/old/table.csv')
    assert not allowed_cleanup_path('data/agri_rag/canonical/sources.parquet')


def test_primary_doi_never_uses_a_cited_reference():
    assert primary_doi({'source_metadata':{'references':['10.9999/unrelated']}}) is None
    assert primary_doi({'source_metadata':{'citation_doi':['10.1234/original']}})=='10.1234/original'


def test_license_does_not_treat_noncommercial_sharealike_as_cc_by():
    doc={'metadata':{'license':['Creative Commons Attribution-NonCommercial-ShareAlike 4.0 (CC BY-NC-SA 4.0)']},'text':''}
    assert license_proof(doc)['status']=='RIGHTS_REVIEW_REQUIRED'
    assert license_proof({'metadata':{'license':['https://creativecommons.org/licenses/by/4.0/']},'text':''})['license']=='CC-BY-4.0'
    assert license_proof({'metadata':{},'text':'FREE ACCESS; copyright publisher'})['license'] is None


def test_exact_work_union_does_not_equate_unrelated_sources():
    uf=UnionFind(); uf.union('S09','historical-entry')
    assert uf.find('S09')==uf.find('historical-entry')
    assert uf.find('S01')!=uf.find('P01')


def test_every_canonical_table_has_nonnull_primary_id_and_review_state():
    for name in ['sources','source_versions','sections','evidence','facts','chunks','growth_stages',
                 'care_practices','environmental_requirements','experimental_observations','entity_aliases','fact_semantic_mappings']:
        schema=canonical_schema(name)
        assert not schema.field(0).nullable
        for column in ['review_status','eligibility','applicability_json','provenance_json']:
            assert not schema.field(column).nullable


def test_normalization_changes_whitespace_not_source_numbers_or_accents():
    assert normalized('lá\n  12,50')=='lá 12,50'
    assert normalized('lá')!='la'


def test_unchanged_guard_detects_edited_report(tmp_path):
    path=tmp_path/'.runtime/corpus_deep/test.txt'; path.parent.mkdir(parents=True); path.write_text('original')
    record={'path':path.relative_to(tmp_path).as_posix(),'logical_bytes':path.stat().st_size,'sha256':sha(path)}
    assert unchanged(tmp_path,record)
    path.write_text('edited')
    assert not unchanged(tmp_path,record)


def test_restore_reuses_canonical_binary_and_refuses_overwrite(tmp_path):
    corpus=tmp_path/'data/agri_rag/canonical'; source=corpus/'assets/raw/original.pdf'
    source.parent.mkdir(parents=True); source.write_bytes(b'%PDF-original')
    record={'path':'.runtime/corpus_deep/old.pdf','action':'RESTORE_FROM_CANONICAL',
            'canonical_replacement':source.relative_to(tmp_path).as_posix(),'sha256':sha(source)}
    restored=restore_record(tmp_path,corpus,tmp_path/'reports',record)
    assert os.path.samefile(restored,source)
    restored.unlink(); restored.write_bytes(b'changed')
    with pytest.raises(FileExistsError): restore_record(tmp_path,corpus,tmp_path/'reports',record)
    assert source.read_bytes()==b'%PDF-original'


def test_canonical_recovery_cannot_read_an_arbitrary_external_path(tmp_path):
    with pytest.raises(ValueError): checked_asset(tmp_path,tmp_path/'data/agri_rag/canonical','README.md')


def test_parent_symlink_cannot_redirect_cleanup_into_weather(tmp_path):
    weather=tmp_path/'data/weather'; weather.mkdir(parents=True)
    parent=tmp_path/'.runtime/corpus_deep'; parent.mkdir(parents=True)
    try: (parent/'redirect').symlink_to(weather,target_is_directory=True)
    except OSError: pytest.skip('Creating a Windows symlink requires privileges on this host')
    with pytest.raises(ValueError): checked_target(tmp_path,'.runtime/corpus_deep/redirect/file.nc')


def archive_bytes(members):
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w') as archive:
        for name,body in members.items(): archive.writestr(name,body)
    return stream.getvalue()


@pytest.mark.parametrize('name',['../file.pdf','..\\file.pdf','/file.pdf','C:\\file.pdf','C:file.pdf','\\\\host\\file.pdf'])
def test_supplement_archive_paths_are_portable_and_never_extracted(name):
    with zipfile.ZipFile(io.BytesIO(archive_bytes({name:b'original'}))) as archive:
        with pytest.raises(ValueError,match='Unsafe'): checked_zip_members(archive)


def test_supplement_lineage_proves_original_member_bytes_and_same_work(tmp_path):
    article=tmp_path/'article.xml';article.write_text('<article>original-s001.zip</article>')
    parent=tmp_path/'parent.zip';parent.write_bytes(archive_bytes({'Table S1.xlsx':b'original workbook'}))
    versions=[{'source_version_id':'article','source_id':'work','rights_status':'VERIFIED_CC_BY_4_0',
        'asset_path':'article.xml','provenance_json':'{}'},
        {'source_version_id':'parent','source_id':'work','media_type':'application/zip','asset_path':'parent.zip','provenance_json':'{}'},
        {'source_version_id':'sheet','source_id':'work','binary_sha256':hashlib.sha256(b'original workbook').hexdigest(),
         'provenance_json':json.dumps({'article_source_version_id':'article','linked_supplement_name':'original-s001.zip',
             'container_source_version_id':'parent','container_member_name':'Table S1.xlsx'}),
         'license_proof_json':json.dumps({'article_source_version_id':'article'})}]
    assert all(supplement_provenance_checks(tmp_path,versions).values())
    versions[-1]['binary_sha256']='wrong'
    assert not supplement_provenance_checks(tmp_path,versions)['supplement_container_member_checksums']
    versions[-1]['source_id']='other study'
    result=supplement_provenance_checks(tmp_path,versions)
    assert not result['supplement_article_foreign_keys'] and not result['supplement_container_foreign_keys']
    versions[-1]['provenance_json']=json.dumps({'article_source_version_id':'missing'})
    assert not supplement_provenance_checks(tmp_path,versions)['supplement_article_foreign_keys']


def test_original_worksheet_loses_neither_coordinates_nor_precision_and_never_recalculates(tmp_path):
    members={'xl/workbook.xml':'<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Table S1" sheetId="1" r:id="r1"/></sheets></workbook>',
        'xl/_rels/workbook.xml.rels':'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" Target="worksheets/sheet1.xml"/></Relationships>',
        'xl/sharedStrings.xml':'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><t>Height (cm)</t></si></sst>',
        'xl/worksheets/sheet1.xml':'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><dimension ref="A1:C3"/><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c></row><row r="3"><c r="A3" s="2"><v>0.12345678901234567</v></c><c r="C3"><f>A3*2</f><v>999</v></c></row></sheetData></worksheet>'}
    path=tmp_path/'original.xlsx';path.write_bytes(archive_bytes(members));before=sha(path)
    parts=read_xlsx_sections(path);loc=parts[0]['locator']
    assert sha(path)==before and loc['sheet']=='Table S1' and loc['range']=='A1:C3'
    assert [cell['address'] for cell in loc['cells']]==['A1','A3','C3']
    assert loc['cells'][1]['value_source_text']=='0.12345678901234567'
    assert loc['cells'][2]['formula_source_text']=='A3*2' and loc['cells'][2]['value_source_text']=='999'
    assert loc['formula_count']==1 and 'cached=999' in parts[0]['text']
    members['xl/_rels/workbook.xml.rels']=members['xl/_rels/workbook.xml.rels'].replace('Target="worksheets/sheet1.xml"','Target="https://example.org/sheet" TargetMode="External"')
    path.write_bytes(archive_bytes(members))
    with pytest.raises(ValueError,match='External'): read_xlsx_sections(path)


def test_inspected_article_image_must_have_original_figure_link_and_retains_bytes(tmp_path):
    from PIL import Image
    from pipelines.knowledge.canonical_corpus import parquet,read
    corpus=tmp_path/'canonical';corpus.mkdir();article=tmp_path/'article.html';asset=tmp_path/'figure.png'
    article.write_text('<figure><img src="//example.org/figure.png"><figcaption>Figure1 original</figcaption></figure>')
    Image.new('RGB',(5,5),'white').save(asset);original_hash=sha(asset)
    version={'source_version_id':'article','asset_path':'article.html','binary_sha256':sha(article),'rights_status':'VERIFIED_CC_BY_4_0'}
    parquet(corpus/'source_versions.parquet',[version])
    with pytest.raises(ValueError,match='not an original'): register_linked_image(tmp_path,corpus,asset,'article','https://example.org/unlinked.png')
    assert not (corpus/'review_assets.json').exists()
    register_linked_image(tmp_path,corpus,asset,'article','https://example.org/figure.png')
    rows=read(corpus/'review_assets.json')
    assert rows[0]['sha256']==original_hash and sha(asset)==original_hash
    assert review_origin_checks(tmp_path,[version],rows)
    rows[0]['article_image_url']='https://example.org/injected.png'
    assert not review_origin_checks(tmp_path,[version],rows)


def test_original_ooxml_raster_binding_checks_pixels_without_png_dpi_rescaling(tmp_path):
    import pymupdf
    from PIL import Image
    from pipelines.knowledge.canonical_corpus import parquet,read
    buffer=io.BytesIO();Image.new('RGB',(16,16),'white').save(buffer,format='TIFF',dpi=(144,144))
    original=tmp_path/'original.docx';original.write_bytes(archive_bytes({'word/media/image1.tiff':buffer.getvalue()}))
    corpus=tmp_path/'canonical';corpus.mkdir();render=tmp_path/'.runtime/canonical_stage/review/inspected.png';render.parent.mkdir(parents=True)
    with pymupdf.open(stream=buffer.getvalue(),filetype='tiff') as doc: doc[0].get_pixmap().save(render)
    version={'source_version_id':'original','asset_path':'original.docx','binary_sha256':sha(original)}
    parquet(corpus/'source_versions.parquet',[version]);parquet(corpus/'sections.parquet',[{'source_version_id':'original','candidate_ids':['P07']}])
    register_review_images(tmp_path,corpus,[render],'original','word/media/image1.tiff')
    assert review_origin_checks(tmp_path,[version],read(corpus/'review_assets.json'))
    changed=Image.open(render);changed.putpixel((0,0),(0,0,0));changed.save(render)
    with pytest.raises(ValueError,match='pixels differ'): register_review_images(tmp_path,corpus,[render],'original','word/media/image1.tiff')


def image_table_review_fixture(tmp_path,monkeypatch):
    """Small real-Parquet review integration; whole legacy audit is separate."""
    from pipelines.knowledge import canonical_corpus as mod
    corpus=tmp_path/'canonical';corpus.mkdir();image=corpus/'table.png';image.write_bytes(b'original-table-image-fixture')
    source={'source_id':'work','crop_ids':['cai_cuc'],'aliases':['S16'],'provenance_json':'{}',
            'review_status':'fixture','eligibility':'RESEARCH_ONLY','applicability_json':'{}'}
    version={'source_version_id':'version','source_id':'work','binary_sha256':'original-article-hash','rights_status':'RIGHTS_REVIEW_REQUIRED',
        'representation_roles':[],'applicability_json':'{}','provenance_json':'{}','review_status':'fixture','eligibility':'RESEARCH_ONLY'}
    caption={'section_id':'caption','source_id':'work','source_version_id':'version','candidate_ids':['S16'],'crop_ids':['cai_cuc'],
        'raw_text':'Original Table1 caption','raw_text_sha256':'caption-hash','provenance_json':'{}',
        'extraction_view':'PRIMARY_STRUCTURAL','page_physical':5,
        'review_status':'PENDING','eligibility':'RESEARCH_ONLY','applicability_json':'{}','retrieval_eligible':False,'rights_status':'RIGHTS_REVIEW_REQUIRED'}
    template={'fact_id':'template','evidence_id':'existing','source_version_id':'template-version','crop_id':'cai_cuc','origin':'fixture',
        'study_design_json':None,'runtime_eligible':False,'already_published':True,'provenance_json':'{}',
        'review_status':'PENDING','eligibility':'RESEARCH_ONLY','applicability_json':'{"local_transfer":"VERIFIED_LOCAL"}'}
    existing={'evidence_id':'existing','source_id':'work','source_version_id':'template-version','section_id':'caption','crop_id':'cai_cuc',
        'quote_raw':'old source','provenance_json':'{}','review_status':'fixture','eligibility':'RESEARCH_ONLY','applicability_json':'{}'}
    template_version=version|{'source_version_id':'template-version'}
    datasets={'sources':[source],'source_versions':[version,template_version],'sections':[caption],'evidence':[existing],'facts':[template],'experimental_observations':[]}
    for name,rows in datasets.items(): parquet(corpus/(name+'.parquet'),rows,canonical_schema(name))
    write(corpus/'corpus_manifest.json',{'status':'UNPUBLISHED_RESEARCH_CANONICAL','counts':{k:len(v) for k,v in datasets.items()},'files':{}})
    write(corpus/'review_assets.json',[{'sha256':sha(image),'asset_path':image.relative_to(tmp_path).as_posix(),'source_version_id':'version'}])
    text='Month | Treatment | Leaf number | Third harvest\nApril | 20-5 | 23±0.2 a | '
    sid='section-'+digest(['original-article-hash','ORIGINAL_IMAGE_TABLE_TRANSCRIPTION',sha(image),text])[:28]
    quote='April | 20-5 | 23±0.2 a';eid='evidence-'+digest(['version',sid,'cai_cuc',quote])[:28]
    plan={'new_structural_sections':[{'section_id':sid,'source_version_id':'version','original_image_sha256':sha(image),
        'caption_section_id':'caption','caption_section_sha256':'caption-hash','raw_text':text,'heading_path':['Table1'],
        'table_rows':[['April','20-5','23±0.2 a','']],'table_columns':['Month','Treatment','Leaf number','Third harvest']}],
        'section_decisions':[{'section_id':sid,'raw_text_sha256':__import__('hashlib').sha256(text.encode()).hexdigest(),
            'relevance':'RELEVANT_SOURCE_MEASUREMENTS','retrieval_eligible':False,'reason':'fixture visual transcription'}],
        'new_evidence':[{'evidence_id':eid,'section_id':sid,'crop_id':'cai_cuc','quote_raw':quote}],
        'fact_decisions':[],'additional_measurements':[{'template_fact_id':'template','evidence_id':eid,'candidate_id':'S16',
            'definition':{'variable':'main_stem_leaf_count','value':23,'unit':'leaves','measurement_time':'first harvest','treatment':'20-5'},
            'required_source_tokens':['23'],'fact_metadata':{'age_basis':None,'age_min_days':None,'age_max_days':None,'growth_stage':'HARVEST'},
            'review_note':'original row fixture','statistical_note':'SE0.2,n3'}]}
    path=tmp_path/'decisions.json';write(path,plan)
    # This test isolates the review transaction; real validate_canonical is run
    # against the complete canonical store, including original legacy aliases.
    monkeypatch.setattr(mod,'validate_canonical',lambda *args: {'passed':True})
    return corpus,path,plan,sid,eid


@pytest.mark.parametrize('title,valid',[('Original Table1 caption',True),('Invented full experiment title',False)])
def test_source_title_correction_requires_original_text_and_retains_history(tmp_path,monkeypatch,title,valid):
    import pyarrow.parquet as pq
    corpus,path,_,_,_=image_table_review_fixture(tmp_path,monkeypatch)
    before=pq.read_table(corpus/'sources.parquet').to_pylist()
    plan={'section_decisions':[],'fact_decisions':[],'source_scope_reviews':[{
        'candidate_id':'S16','bibliography_section_id':'caption','bibliography_section_sha256':'caption-hash',
        'authors':['Fixture author'],'publication_year':2009,'reviewed_title':title}]}
    write(path,plan)
    if not valid:
        with pytest.raises(ValueError,match='exact original anchor'):apply_review(tmp_path,corpus,tmp_path/'report',path)
        assert pq.read_table(corpus/'sources.parquet').to_pylist()==before
        return
    apply_review(tmp_path,corpus,tmp_path/'report',path)
    source=pq.read_table(corpus/'sources.parquet').to_pylist()[0]
    history=json.loads(source['provenance_json'])['title_review_history']
    assert source['title']==title and history[0]['previous_title']==before[0]['title']
    apply_review(tmp_path,corpus,tmp_path/'report',path)
    assert len(json.loads(pq.read_table(corpus/'sources.parquet').to_pylist()[0]['provenance_json'])['title_review_history'])==1


@pytest.mark.parametrize('problem',[None,'foreign_evidence','runtime_promotion','unknown_new_fact'])
def test_saved_plan_replays_new_fact_context_correction_on_a_fresh_base_without_bypassing_guards(tmp_path,monkeypatch,problem):
    import pyarrow.parquet as pq
    corpus,path,plan,_,eid=image_table_review_fixture(tmp_path,monkeypatch)
    original=plan['additional_measurements'][0]['definition']
    fid='fact-'+digest([eid,original])[:27]
    corrected=original|{'source_warning':'Later source-context correction, no value change.'}
    action={'fact_id':fid,'evidence_id':eid,'disposition':'SOURCE_CONTEXT_CORRECTED_RIGHTS_HELD',
            'reason':'Synthetic fresh-plan replay fixture','changes':{'definition_json':json.dumps(corrected)}}
    if problem=='foreign_evidence':action['evidence_id']='foreign'
    elif problem=='runtime_promotion':action['changes']['runtime_eligible']=True
    elif problem=='unknown_new_fact':action['fact_id']='not-created-by-this-plan'
    plan['fact_decisions']=[action];write(path,plan)
    before=pq.read_table(corpus/'facts.parquet').to_pylist()
    if problem:
        with pytest.raises(ValueError):apply_review(tmp_path,corpus,tmp_path/'report',path)
        assert pq.read_table(corpus/'facts.parquet').to_pylist()==before
        assert pq.read_table(corpus/'experimental_observations.parquet').num_rows==0
        return
    apply_review(tmp_path,corpus,tmp_path/'report',path)
    rows=pq.read_table(corpus/'facts.parquet').to_pylist();fact=next(r for r in rows if r['fact_id']==fid)
    assert json.loads(fact['definition_json'])==corrected and json.loads(fact['value_json'])==23
    assert fact['evidence_id']==eid and not fact['runtime_eligible'] and not fact['already_published']
    prior=json.loads(fact['provenance_json'])['pre_change_values_first_recorded_here']['definition_json']['value']
    assert json.loads(prior)==original
    observation=pq.read_table(corpus/'experimental_observations.parquet').to_pylist()[0]
    assert observation['measurement_definition_json']==fact['definition_json']
    apply_review(tmp_path,corpus,tmp_path/'report',path)
    assert pq.read_table(corpus/'facts.parquet').to_pylist()==rows


def test_image_table_review_retains_missing_cells_and_is_idempotent(tmp_path,monkeypatch):
    import pyarrow.parquet as pq
    corpus,path,plan,sid,eid=image_table_review_fixture(tmp_path,monkeypatch)
    apply_review(tmp_path,corpus,tmp_path/'report',path)
    first=pq.read_table(corpus/'facts.parquet').to_pylist()
    apply_review(tmp_path,corpus,tmp_path/'report',path)
    assert len(pq.read_table(corpus/'facts.parquet'))==len(first)==2
    assert len(pq.read_table(corpus/'experimental_observations.parquet'))==1
    evidence=next(e for e in pq.read_table(corpus/'evidence.parquet').to_pylist() if e['evidence_id']==eid)
    assert 'NOT_DIGITAL_SOURCE_QUOTE' in evidence['verification_status']
    section=next(s for s in pq.read_table(corpus/'sections.parquet').to_pylist() if s['section_id']==sid)
    assert not section['retrieval_eligible'] and section['rights_status']=='RIGHTS_REVIEW_REQUIRED'
    assert section['extraction_view']=='PRIMARY_STRUCTURAL' and section['page_physical']==5
    assert json.loads(section['locator_json'])['table_rows'][0][-1]==''
    assert all(not f['runtime_eligible'] for f in first)
    assert next(f for f in first if f['fact_id']!='template')['source_version_id']=='version'
    assert next(f for f in first if f['fact_id']=='template')['source_version_id']=='template-version'
    extracted=next(f for f in first if f['fact_id']!='template')
    assert not extracted['already_published']
    assert json.loads(extracted['applicability_json'])['local_transfer']=='UNVALIDATED'
    assert next(f for f in first if f['fact_id']=='template')['already_published']


def test_first_source_reference_requires_no_borrowed_template_and_never_becomes_an_experiment(tmp_path,monkeypatch):
    import pyarrow.parquet as pq
    corpus,path,plan,_,_=image_table_review_fixture(tmp_path,monkeypatch)
    action=plan['additional_measurements'][0];action.pop('template_fact_id')
    action.update(standalone_reference=True,observation_projection=False,knowledge_type='AGRONOMIC_REFERENCE')
    # A work with no preexisting fact can still receive an exact anchored
    # source reference; source/crop identity must come from that evidence.
    parquet(corpus/'facts.parquet',[],canonical_schema('facts'))
    write(path,plan);apply_review(tmp_path,corpus,tmp_path/'report',path)
    rows=pq.read_table(corpus/'facts.parquet').to_pylist();assert len(rows)==1
    row=rows[0]
    assert row['source_version_id']=='version' and row['crop_id']=='cai_cuc'
    assert row['fact_type']=='STRUCTURED_SOURCE_REFERENCE' and not row['already_published'] and not row['runtime_eligible']
    assert row['eligibility']=='RESEARCH_REFERENCE_NOT_RUNTIME_RULE'
    assert json.loads(row['provenance_json'])['metadata_template_fact_id'] is None
    assert pq.read_table(corpus/'experimental_observations.parquet').num_rows==0
    apply_review(tmp_path,corpus,tmp_path/'report',path)
    assert pq.read_table(corpus/'facts.parquet').num_rows==1


@pytest.mark.parametrize('change',[{'observation_projection':True},{'template_fact_id':'template'},
                                  {'knowledge_type':'EXPERIMENTAL_RESPONSE'}])
def test_standalone_reference_cannot_borrow_metadata_or_claim_replication(tmp_path,monkeypatch,change):
    corpus,path,plan,_,_=image_table_review_fixture(tmp_path,monkeypatch)
    action=plan['additional_measurements'][0];action.pop('template_fact_id')
    action.update({'standalone_reference':True,'observation_projection':False,'knowledge_type':'AGRONOMIC_REFERENCE'}|change)
    before=sha(corpus/'facts.parquet');write(path,plan)
    with pytest.raises(ValueError,match='explicit nonexperimental references'):apply_review(tmp_path,corpus,tmp_path/'report',path)
    assert sha(corpus/'facts.parquet')==before


@pytest.mark.parametrize('problem',['wrong_version','changed_caption','missing_token','other_work','eligible_wrong_relevance'])
def test_image_transcription_cannot_borrow_another_source_or_unquoted_value(tmp_path,monkeypatch,problem):
    corpus,path,plan,sid,eid=image_table_review_fixture(tmp_path,monkeypatch)
    original=sha(corpus/'facts.parquet')
    if problem=='wrong_version':
        rows=read(corpus/'review_assets.json');rows[0]['source_version_id']='other';write(corpus/'review_assets.json',rows)
    elif problem=='changed_caption': plan['new_structural_sections'][0]['caption_section_sha256']='wrong'
    elif problem=='missing_token': plan['additional_measurements'][0]['required_source_tokens']=['999999']
    elif problem=='other_work':
        import pyarrow.parquet as pq
        rows=pq.read_table(corpus/'evidence.parquet').to_pylist();rows[0]['source_id']='unrelated';parquet(corpus/'evidence.parquet',rows,canonical_schema('evidence'))
    else:
        import pyarrow.parquet as pq
        rows=pq.read_table(corpus/'source_versions.parquet').to_pylist();rows[0]['rights_status']='VERIFIED_CC_BY_4_0';parquet(corpus/'source_versions.parquet',rows,canonical_schema('source_versions'))
        plan['section_decisions'][0].update(retrieval_eligible=True,relevance='RELEVANT_SOURCE_INTERPRETATION')
    write(path,plan)
    with pytest.raises(ValueError): apply_review(tmp_path,corpus,tmp_path/'report',path)
    assert sha(corpus/'facts.parquet')==original


def test_duplicate_full_section_addresses_are_reconciled_without_excerpt_matching():
    from pipelines.knowledge.canonical_corpus import merge_original_section_locator_aliases,normalized
    text='Figure1. Complete original caption.'
    sid='section-'+digest(['binary',None,['Results'],normalized(text),'PRIMARY_STRUCTURAL'])[:28]
    section={'section_id':sid,'source_version_id':'version-binary','raw_text':text,'locator_json':'{"part_index":1}'}
    old={'raw_sha256':'binary','page_physical':None,'heading_path':['Results'],'text':text,'part_index':7,'locator':'HTML block8'}
    assert merge_original_section_locator_aliases([section],[old])==[sid]
    alias=json.loads(section['locator_json'])['equivalent_original_parts'][0]
    assert alias['part_index']==7 and alias['archived_row_sha256']==digest(old)
    assert section['raw_text']==text
    assert merge_original_section_locator_aliases([section],[old])==[]
    assert merge_original_section_locator_aliases([section],[old|{'text':'Complete original caption.'}])==[]
    assert merge_original_section_locator_aliases([section],[old|{'raw_sha256':'other-binary'}])==[]
    assert merge_original_section_locator_aliases([section],[old|{'heading_path':['Other section']}])==[]


@pytest.mark.parametrize('problem',[None,'task_drift','unreviewed','changed_section','foreign_image'])
def test_original_asset_completion_requires_explicit_reviewed_same_source_proofs(problem):
    from pipelines.knowledge.canonical_corpus import original_asset_review_support
    old={'section_id':'N02:asset:x','section_kind':'FIGURE_TABLE_SUPPLEMENT_REVIEW','raw_sha256':'binary','candidate_id':'N02'}
    action={'candidate_id':'N02','original_task_row_sha256':digest(old),'support_section_hashes':{'section':'full-text-hash'},
        'review_asset_sha256s':['image'],'reason':'Original supplement read; numeric graph values unavailable'}
    sections={'section':{'source_id':'work','raw_text_sha256':'full-text-hash','review_status':'REVIEWED'}}
    versions={'version-binary':{'source_id':'work'},'supplement':{'source_id':'work'},'foreign':{'source_id':'other-work'}}
    assets={'image':{'source_version_id':'supplement'}}
    if problem=='task_drift': old['raw_sha256']='different'
    elif problem=='unreviewed': sections['section']['review_status']='PENDING'
    elif problem=='changed_section': sections['section']['raw_text_sha256']='changed'
    elif problem=='foreign_image': assets['image']['source_version_id']='foreign'
    if problem:
        with pytest.raises(ValueError): original_asset_review_support(old,action,sections,versions,assets)
    else: assert original_asset_review_support(old,action,sections,versions,assets)==['section']


def test_storage_inventory_includes_canonical_transport_and_service_receipts():
    from pipelines.knowledge.canonical_corpus import rag_path
    assert rag_path('.runtime/canonical_retrieval/current/worker_input.json.gz')
    assert rag_path('.runtime/canonical_service_before/service_inventory.json')
    assert rag_path('.runtime/canonical_stage/review/table.png')
    assert not rag_path('data/weather/geography/study_area.geojson')


def pdf_recovery_fixture(tmp_path,monkeypatch):
    import pymupdf
    import pyarrow.parquet as pq
    corpus,_,_,_,_=image_table_review_fixture(tmp_path,monkeypatch)
    asset=corpus/'assets/raw/original.pdf';asset.parent.mkdir(parents=True)
    with pymupdf.open() as doc:
        for text in ['Left column original 70-85% soil.','Second page original warning.']:
            doc.new_page().insert_text((40,40),text)
        doc.save(asset)
    versions=pq.read_table(corpus/'source_versions.parquet').to_pylist()
    versions[0].update(asset_path=asset.relative_to(tmp_path).as_posix(),media_type='application/pdf',binary_sha256=sha(asset))
    parquet(corpus/'source_versions.parquet',versions,canonical_schema('source_versions'))
    return corpus,asset


def test_pdf_page_recovery_is_explicit_preserves_old_spans_and_rights(tmp_path,monkeypatch):
    from pipelines.knowledge import canonical_corpus as mod
    import pyarrow.parquet as pq
    corpus,asset=pdf_recovery_fixture(tmp_path,monkeypatch);original_sha=sha(asset)
    before=pq.read_table(corpus/'sections.parquet').to_pylist()
    for pages in [[],[0],[True],[1,3]]:
        with pytest.raises(ValueError): mod.recover_pdf_pages(tmp_path,corpus,tmp_path/'report','version',pages)
        assert pq.read_table(corpus/'sections.parquet').to_pylist()==before
    mod.recover_pdf_pages(tmp_path,corpus,tmp_path/'report','version',[2,2])
    rows=pq.read_table(corpus/'sections.parquet').to_pylist();assert len(rows)==len(before)+1
    row=rows[-1];assert row['page_physical']==2 and 'Second page original warning.' in row['raw_text']
    assert row['review_status']=='PENDING' and not row['retrieval_eligible']
    assert row['rights_status']=='RIGHTS_REVIEW_REQUIRED'
    loc=json.loads(row['locator_json']);assert loc['pdf_page_zero_based']==1 and loc['text_blocks'][0]['bbox']
    assert rows[0]==before[0] and sha(asset)==original_sha
    mod.recover_pdf_pages(tmp_path,corpus,tmp_path/'report','version',[2])
    assert pq.read_table(corpus/'sections.parquet').to_pylist()==rows
    asset.write_bytes(b'changed original')
    with pytest.raises(ValueError,match='checksum drift'): mod.recover_pdf_pages(tmp_path,corpus,tmp_path/'report','version',[1])
    assert pq.read_table(corpus/'sections.parquet').to_pylist()==rows


def test_historical_pdf_render_requires_correct_version_and_exact_pixels(tmp_path,monkeypatch):
    import pymupdf
    import pyarrow.parquet as pq
    from pipelines.knowledge import canonical_corpus as mod
    corpus,asset=pdf_recovery_fixture(tmp_path,monkeypatch)
    sid='source-'+'a'*24
    for name in ['sources','sections','source_versions']:
        rows=pq.read_table(corpus/(name+'.parquet')).to_pylist()
        for row in rows: row['source_id']=sid
        parquet(corpus/(name+'.parquet'),rows,canonical_schema(name))
    mod.recover_pdf_pages(tmp_path,corpus,tmp_path/'report','version',[1])
    render=tmp_path/'.runtime/canonical_stage/review'/f'{sid}_p1.png';render.parent.mkdir(parents=True)
    with pymupdf.open(asset) as doc: doc[0].get_pixmap().save(render)
    with pytest.raises(ValueError,match='explicit version'): mod.register_review_images(tmp_path,corpus,[render])
    mod.register_review_images(tmp_path,corpus,[render],'version')
    receipt=read(corpus/'review_assets.json')[-1]
    assert receipt['candidate_id'] is None and receipt['source_id']==sid and receipt['page_physical']==1
    with pymupdf.open(asset) as doc: doc[1].get_pixmap().save(render)
    with pytest.raises(ValueError,match='pixels differ'): mod.register_review_images(tmp_path,corpus,[render],'version')


def test_full_html_recovery_preserves_originals_sections_and_rights(tmp_path,monkeypatch):
    from pipelines.knowledge import canonical_corpus as mod
    import pyarrow.parquet as pq
    corpus,_,_,_,_=image_table_review_fixture(tmp_path,monkeypatch)
    html=tmp_path/'chapter.html'
    html.write_text('<html><title>Original chapter</title><body><h1>Methods</h1><p>Original caveat <table><tr><td>Lettuce</td><td>75</td></tr></table> original final caveat</p></body></html>')
    original_sha=sha(html)
    versions=pq.read_table(corpus/'source_versions.parquet').to_pylist()
    versions[0].update(asset_path='chapter.html',media_type='text/html',binary_sha256=original_sha)
    parquet(corpus/'source_versions.parquet',versions,canonical_schema('source_versions'))
    sources=pq.read_table(corpus/'sources.parquet').to_pylist();sources[0]['canonical_urls']=['https://example.org/chapter']
    parquet(corpus/'sources.parquet',sources,canonical_schema('sources'))
    before=pq.read_table(corpus/'sections.parquet').to_pylist()
    with pytest.raises(ValueError,match='Choose full structure'):
        mod.recover_html_text(tmp_path,corpus,tmp_path/'report','version',[1],True)
    assert pq.read_table(corpus/'sections.parquet').to_pylist()==before
    mod.recover_html_text(tmp_path,corpus,tmp_path/'report','version',full_structure=True)
    rows=pq.read_table(corpus/'sections.parquet').to_pylist()
    added=[r for r in rows if r['section_id']!='caption']
    assert any(r['section_kind']=='table' and 'Lettuce 75' in r['raw_text'] for r in added)
    assert any('original final caveat' in r['raw_text'] for r in added)
    assert all(r['review_status']=='PENDING' and not r['retrieval_eligible'] for r in added)
    assert all(r['rights_status']=='RIGHTS_REVIEW_REQUIRED' for r in added)
    assert next(r for r in rows if r['section_id']=='caption')==before[0]
    assert sha(html)==original_sha
    mod.recover_html_text(tmp_path,corpus,tmp_path/'report','version',full_structure=True)
    assert pq.read_table(corpus/'sections.parquet').num_rows==len(rows)


def test_full_html_article_body_without_dom_uses_real_part_offsets_not_fabricated_dom(tmp_path,monkeypatch):
    from pipelines.knowledge import canonical_corpus as mod,corpus_expansion
    import pyarrow.parquet as pq
    corpus,_,_,_,_=image_table_review_fixture(tmp_path,monkeypatch)
    html=tmp_path/'body.html';html.write_text('<p>Original article body.</p>')
    versions=pq.read_table(corpus/'source_versions.parquet').to_pylist()
    versions[0].update(asset_path='body.html',media_type='text/html',binary_sha256=sha(html))
    parquet(corpus/'source_versions.parquet',versions,canonical_schema('source_versions'))
    sources=pq.read_table(corpus/'sources.parquet').to_pylist();sources[0]['canonical_urls']=['https://example.org/body']
    parquet(corpus/'sources.parquet',sources,canonical_schema('sources'))
    monkeypatch.setattr(corpus_expansion,'parse_document',lambda raw,url:{'metadata':{'html_title':'Body'},'parts':[
        {'kind':'p','heading_path':[],'text':'Original article body.','locator':'HTML block 1','part_index':0,'start_offset':0,'end_offset':22}]})
    mod.recover_html_text(tmp_path,corpus,tmp_path/'report','version',full_structure=True)
    rows=pq.read_table(corpus/'sections.parquet').to_pylist();row=next(r for r in rows if r['raw_text']=='Original article body.')
    locator=json.loads(row['locator_json'])
    assert locator['recovered_dom_start'] is None and locator['part_index']==0 and locator['parsed_text_end']==22
    assert row['review_status']=='PENDING' and not row['retrieval_eligible']
    mod.recover_html_text(tmp_path,corpus,tmp_path/'report','version',full_structure=True)
    assert pq.read_table(corpus/'sections.parquet').num_rows==len(rows)


def test_jats_recovery_preserves_title_table_caveats_positions_and_original_rights(tmp_path,monkeypatch):
    from pipelines.knowledge import canonical_corpus as mod
    import pyarrow.parquet as pq
    corpus,_,_,_,_=image_table_review_fixture(tmp_path,monkeypatch)
    original=tmp_path/'original.xml'
    original.write_text('<article article-type="research-article"><front><article-meta><title-group><article-title>Study of <italic>Brassica juncea</italic> in context</article-title></title-group></article-meta></front><body><sec id="methods"><title>Methods</title><p id="a">Same words, different context.</p><p id="b">Same words, different context.</p><p id="container">Original paragraph before floats.<table-wrap id="tbl1"><caption><p>Table caveat: unknown age.</p></caption><table><tr><th>Crop</th><th>Value</th></tr><tr><td>Mustard</td><td>6</td></tr></table></table-wrap><fig id="fig1"><caption><p>Caption only; no numeric figure data.</p></caption><graphic xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="gr1.jpg"/></fig>Original final caveat.</p></sec></body></article>')
    versions=pq.read_table(corpus/'source_versions.parquet').to_pylist()
    versions[0].update(asset_path='original.xml',media_type='application/xml',binary_sha256=sha(original))
    parquet(corpus/'source_versions.parquet',versions,canonical_schema('source_versions'))
    sources=pq.read_table(corpus/'sources.parquet').to_pylist();sources[0]['canonical_urls']=['https://example.org/article']
    parquet(corpus/'sources.parquet',sources,canonical_schema('sources'))
    before=pq.read_table(corpus/'sections.parquet').to_pylist();original_sha=sha(original)
    with pytest.raises(ValueError,match='full structure'):mod.recover_html_text(tmp_path,corpus,tmp_path/'report','version',jats=True)
    with pytest.raises(ValueError,match='text/html'):mod.recover_html_text(tmp_path,corpus,tmp_path/'report','version',full_structure=True)
    mod.recover_html_text(tmp_path,corpus,tmp_path/'report','version',full_structure=True,jats=True)
    rows=pq.read_table(corpus/'sections.parquet').to_pylist();added=rows[len(before):]
    title=next(r for r in added if r['section_kind']=='article_title')
    assert ' '.join(title['raw_text'].split())=='Study of Brassica juncea in context'
    repeated=[r for r in added if r['raw_text']=='Same words, different context.']
    assert len(repeated)==2
    assert {json.loads(r['locator_json'])['source_locator'] for r in repeated}=={'JATS a','JATS b'}
    table=next(r for r in added if r['section_kind']=='table-wrap');locator=json.loads(table['locator_json'])
    assert locator['table_rows']==[['Crop','Value'],['Mustard','6']] and 'unknown age' in table['raw_text']
    figure=next(r for r in added if r['section_kind']=='fig')
    assert json.loads(figure['locator_json'])['source_asset_references']==['gr1.jpg']
    assert 'no numeric figure data' in figure['raw_text']
    parent=next(r for r in added if json.loads(r['locator_json'])['source_locator']=='JATS container')
    assert 'Original final caveat.' in parent['raw_text'] and 'unknown age' in parent['raw_text']
    assert all(r['review_status']=='PENDING' and not r['retrieval_eligible'] and r['rights_status']=='RIGHTS_REVIEW_REQUIRED' for r in added)
    assert all(json.loads(r['locator_json'])['recovered_dom_start'] is None for r in added)
    assert rows[:len(before)]==before and sha(original)==original_sha
    mod.recover_html_text(tmp_path,corpus,tmp_path/'report','version',full_structure=True,jats=True)
    assert pq.read_table(corpus/'sections.parquet').to_pylist()==rows


def test_full_html_recovery_preserves_identical_words_at_distinct_original_positions(tmp_path,monkeypatch):
    from pipelines.knowledge import canonical_corpus as mod,corpus_expansion
    import pyarrow.parquet as pq
    corpus,_,_,_,_=image_table_review_fixture(tmp_path,monkeypatch)
    html=tmp_path/'chapter.html';html.write_text('<p>Original repeated context.</p>')
    versions=pq.read_table(corpus/'source_versions.parquet').to_pylist()
    versions[0].update(asset_path='chapter.html',media_type='text/html',binary_sha256=sha(html))
    parquet(corpus/'source_versions.parquet',versions,canonical_schema('source_versions'))
    sources=pq.read_table(corpus/'sources.parquet').to_pylist();sources[0]['canonical_urls']=['https://example.org/chapter']
    parquet(corpus/'sources.parquet',sources,canonical_schema('sources'))
    parts=[{'kind':'p','heading_path':['Shared title'],'text':'Same words, separate crop condition.',
        'locator':f'HTML block {index}','part_index':index,'start_offset':index*50,'end_offset':index*50+36,
        'html_dom_start':index,'html_dom_end':index} for index in [2,8]]
    monkeypatch.setattr(corpus_expansion,'parse_document',lambda raw,url:{'metadata':{'html_title':'Chapter'},'parts':parts})
    mod.recover_html_text(tmp_path,corpus,tmp_path/'report','version',full_structure=True)
    rows=pq.read_table(corpus/'sections.parquet').to_pylist()
    repeated=[r for r in rows if r['raw_text']=='Same words, separate crop condition.']
    assert len(repeated)==2
    assert {json.loads(r['locator_json'])['recovered_dom_start'] for r in repeated}=={2,8}
    mod.recover_html_text(tmp_path,corpus,tmp_path/'report','version',full_structure=True)
    assert pq.read_table(corpus/'sections.parquet').to_pylist()==rows


def test_html_position_matching_reuses_old_locators_without_equating_missing_addresses():
    from pipelines.knowledge.canonical_corpus import same_html_part_position
    part={'locator':'HTML block 17','html_dom_start':70,'html_dom_end':71}
    assert same_html_part_position({'locator_json':'{"locator":"HTML block 17"}'},part)
    assert not same_html_part_position({'locator_json':'{"locator":"HTML block 18"}'},part)
    assert not same_html_part_position({'locator_json':'{}'},part)
    assert not same_html_part_position({'locator_json':'{"recovered_dom_start":69,"recovered_dom_end":71,"source_locator":"HTML block 17"}'},part)


def test_visible_html_review_reopens_on_source_or_full_run_proof_drift(tmp_path,monkeypatch):
    from pipelines.knowledge import canonical_corpus as mod
    from pipelines.knowledge.corpus_expansion import parse_document
    import pyarrow.parquet as pq
    corpus,_,_,_,_=image_table_review_fixture(tmp_path,monkeypatch)
    html=tmp_path/'chapter.html';html.write_text('<html><body><h1>Methods</h1><p>Uncovered source caveat<table><tr><td>Lettuce</td></tr></table> final source text</p></body></html>')
    versions=pq.read_table(corpus/'source_versions.parquet').to_pylist()
    versions[0].update(asset_path='chapter.html',media_type='text/html',binary_sha256=sha(html))
    parquet(corpus/'source_versions.parquet',versions,canonical_schema('source_versions'))
    sources=pq.read_table(corpus/'sources.parquet').to_pylist();sources[0]['canonical_urls']=['https://example.org/chapter'];sources[0]['title']='Fixture chapter'
    parquet(corpus/'sources.parquet',sources,canonical_schema('sources'))
    runs=[p for p in parse_document(html.read_bytes(),'https://example.org/chapter')['parts'] if p['kind']=='html_text_run']
    assert runs
    import hashlib
    proof=[{'dom_start':p['html_dom_start'],'dom_end':p['html_dom_end'],'raw_text_sha256':hashlib.sha256(p['text'].encode()).hexdigest(),'characters':len(p['text'])} for p in runs]
    action={'source_version_id':'version','binary_sha256':sha(html),'run_proofs':proof,'reason':'Original caveats reviewed','disposition':'REFERENCE_RIGHTS_HELD'}
    def save_plan(value):
        content=json.dumps(value,ensure_ascii=False).encode();hash_=hashlib.sha256(content).hexdigest()
        decision=corpus/'assets/review_decisions'/(hash_+'.json');decision.parent.mkdir(parents=True,exist_ok=True);decision.write_bytes(content)
        manifest=read(corpus/'corpus_manifest.json');manifest.update(review_decisions_asset=decision.relative_to(corpus).as_posix(),review_decisions_sha256=hash_);write(corpus/'corpus_manifest.json',manifest)
        return decision
    decision=save_plan({'html_gap_reviews':[action]})
    report=tmp_path/'report';mod.html_gap_review(tmp_path,corpus,report)
    assert read(report/'html_gap_review.json')['all_current_visible_run_reviews_complete']
    for field,value in [('binary_sha256','another-source'),('run_proofs',proof[:-1])]:
        save_plan({'html_gap_reviews':[action|{field:value}]})
        mod.html_gap_review(tmp_path,corpus,report)
        assert read(report/'html_gap_review.json')['pending_version_ids']==['version']
    decision=save_plan({'html_gap_reviews':[action]})
    decision.write_text('{}')
    with pytest.raises(ValueError,match='content checksum drift'): mod.html_gap_review(tmp_path,corpus,report)


def coverage_fixture():
    cell={'coverage_id':'cell','crop_id':'ngo','growth_stage':'GENERAL','variable':'air_relative_humidity',
        'knowledge_type':'ENVIRONMENT_REFERENCE','current_status':'NOT_REVIEWED','previous_status':'NOT_REVIEWED',
        'denominator_included':True,'required_for_runtime':True,'priority':'HIGH'}
    fact={'fact_id':'fact','evidence_id':'ev','source_version_id':'v','crop_id':'ngo','variable':None,
        'growth_stage':None,'knowledge_type':None,'review_status':'REVIEW_REQUIRED',
        'eligibility':'MIRROR_ONLY_RECHECK_POSTGRES_FOR_RUNTIME'}
    mapping={'mapping_id':'mapping','fact_id':'fact','evidence_id':'ev','source_version_id':'v',
        'crop_id':'ngo','variable':'air_relative_humidity','growth_stage':'GENERAL','knowledge_type':'ENVIRONMENT_REFERENCE'}
    evidence=[{'evidence_id':'ev','section_id':'s','source_version_id':'v'}]
    sections=[{'section_id':'s','source_version_id':'v'}]
    versions=[{'source_version_id':'v','rights_status':'RIGHTS_REVIEW_REQUIRED'}]
    policy={'related_variable_families':{'air_relative_humidity':{'variables':['air_relative_humidity','leaf_relative_water_content'],
        'search_terms':'air relative humidity response'}},'gap_decisions':[]}
    return cell,fact,mapping,evidence,sections,versions,policy


def test_current_coverage_uses_semantic_mapping_without_counting_it_as_another_fact():
    from pipelines.knowledge.canonical_corpus import reconcile_coverage_cells
    cell,fact,mapping,evidence,sections,versions,policy=coverage_fixture()
    rows=reconcile_coverage_cells([cell],[fact],[mapping],evidence,sections,versions,[],policy)
    row=rows[0]
    assert row['current_exact_fact_ids']==['fact'] and row['current_exact_mapping_ids']==['mapping']
    assert row['verified_applicable_count']==0 and row['source_rights_statuses']==['RIGHTS_REVIEW_REQUIRED']
    assert row['current_status']=='EXACT_CANONICAL_RECORDS_PRESENT_SCOPE_VALIDATION_REQUIRED'
    fact.update(variable=mapping['variable'],growth_stage='GENERAL',knowledge_type='ENVIRONMENT_REFERENCE')
    row=reconcile_coverage_cells([cell],[fact],[mapping],evidence,sections,versions,[],policy)[0]
    assert row['current_exact_fact_ids']==['fact']


@pytest.mark.parametrize('change',[{'variable':'leaf_relative_water_content'},{'growth_stage':'SEEDLING'},
                                  {'knowledge_type':'EXPERIMENTAL_CONDITION'}])
def test_related_organ_stage_or_experiment_condition_never_fills_exact_coverage(change):
    from pipelines.knowledge.canonical_corpus import reconcile_coverage_cells
    cell,fact,mapping,evidence,sections,versions,policy=coverage_fixture()
    mapping.update(change)
    row=reconcile_coverage_cells([cell],[fact],[mapping],evidence,sections,versions,[],policy)[0]
    assert row['current_exact_fact_ids']==[] and row['current_related_fact_ids']==['fact']
    assert row['current_status']=='RELATED_RECORDS_REQUIRE_STAGE_TYPE_OR_DEFINITION_REVIEW'


def test_coverage_rejects_foreign_mapping_and_preserves_conflict_hold():
    from pipelines.knowledge.canonical_corpus import reconcile_coverage_cells
    cell,fact,mapping,evidence,sections,versions,policy=coverage_fixture()
    mapping['source_version_id']='foreign'
    with pytest.raises(ValueError,match='binding drift'):
        reconcile_coverage_cells([cell],[fact],[mapping],evidence,sections,versions,[],policy)
    mapping['source_version_id']='v';cell.update(previous_status='CONFLICTED',current_status='ORIGINAL_CONFLICT_HELD')
    ledger=[{'entity_type':'fact','fact_id':'fact','disposition':'SOURCE_AMBIGUITY_RETAINED'}]
    row=reconcile_coverage_cells([cell],[fact],[mapping],evidence,sections,versions,ledger,policy)[0]
    assert row['current_status']=='ORIGINAL_CONFLICT_HELD' and row['current_held_fact_ids']==['fact']


@pytest.mark.parametrize('disposition,held',[
    ('FULL_CONTEXT_REVIEWED_RIGHTS_HELD',False),
    ('TABLE_VALUES_RETAINED_SUMMARY_RANGE_HELD',True),
    ('SOURCE_AMBIGUITY_RETAINED_RIGHTS_HELD',True),
])
def test_rights_hold_is_separate_from_scientific_conflict_coverage(disposition,held):
    from pipelines.knowledge.canonical_corpus import reconcile_coverage_cells
    cell,fact,mapping,evidence,sections,versions,policy=coverage_fixture()
    ledger=[{'entity_type':'fact','fact_id':'fact','disposition':disposition}]
    row=reconcile_coverage_cells([cell],[fact],[mapping],evidence,sections,versions,ledger,policy)[0]
    assert row['current_held_fact_ids']==(['fact'] if held else [])
    assert row['current_exact_fact_ids']==['fact']


@pytest.mark.parametrize('dispositions,status',[
    ([], 'PENDING_CELL_ADJUDICATION'),
    (['ORIGINAL_PDF_REVIEWED_RIGHTS_HELD'],'SCOPED_SOURCE_OBSERVATION_LOCAL_VALIDATION_REQUIRED'),
    (['TABLE_VALUES_RETAINED_SUMMARY_RANGE_HELD'],'RAW_OBSERVATIONS_RETAINED_DERIVED_SUMMARY_HELD'),
    (['ORIGINAL_PDF_REVIEWED_RIGHTS_HELD','SOURCE_AGE_LABEL_AMBIGUITY_RETAINED'],'SOURCE_AMBIGUITY_RETAINED_USE_SCOPED_TABLE_CELLS_ONLY'),
])
def test_historical_conflict_adjudication_uses_the_same_scientific_rights_separation(dispositions,status):
    from pipelines.knowledge.canonical_corpus import reviewed_conflict_status
    assert reviewed_conflict_status(dispositions)==status


@pytest.mark.parametrize('history,expected',[
    ({},False),
    ({'value':'fresh_biomass','recorded_before_decision_sha256':'unbound'},False),
    ({'value':'other_variable','recorded_before_decision_sha256':'a'*64},False),
    ({'value':'fresh_biomass','recorded_before_decision_sha256':'a'*64},True),
])
def test_repaired_yield_label_retains_bound_review_history_without_filling_biomass_coverage(history,expected):
    from pipelines.knowledge.canonical_corpus import historical_variable_review_facts,reconcile_coverage_cells
    cell,fact,mapping,evidence,sections,versions,policy=coverage_fixture()
    fact.update(variable='herbage_yield',provenance_json=json.dumps({'pre_change_values_first_recorded_here':{'variable':history}}))
    cell.update(variable='fresh_biomass',knowledge_type='PHYSIOLOGICAL_RESEARCH')
    policy['related_variable_families']['fresh_biomass']={'variables':['fresh_biomass','herbage_yield']}
    assert bool(historical_variable_review_facts([fact],'fresh_biomass')) is expected
    row=reconcile_coverage_cells([cell],[fact],[],evidence,sections,versions,[],policy)[0]
    assert row['current_exact_fact_ids']==[] and row['current_related_fact_ids']==['fact']
    assert row['verified_applicable_count']==0


def test_source_context_requires_explicit_original_fingerprint_not_a_verified_quote():
    from pipelines.knowledge.canonical_corpus import pending_source_contexts,source_context_fingerprint
    source={'source_id':'work','title':'Fixture','crop_ids':['ngo'],'provenance_json':'{}'}
    version={'source_id':'work','source_version_id':'v','binary_sha256':'binary','asset_path':'original'}
    section={'source_id':'work','section_id':'s','raw_text_sha256':'text','review_status':'REVIEWED',
             'relevance':'RELEVANT','extraction_view':'EXACT_SPAN_SUPPORT'}
    action={'source_id':'work','status':'PRIORITY_CONTEXT_REVIEWED','reason':'Explicit synthetic fixture review',
            'context_sha256':source_context_fingerprint(source,[section],[version])}
    policy={'source_context_reviews':[action]}
    pending,reviewed=pending_source_contexts([source],[section],[version],policy)
    assert len(pending)==1 and not reviewed
    section['extraction_view']='PRIMARY_STRUCTURAL'
    action['context_sha256']=source_context_fingerprint(source,[section],[version])
    assert pending_source_contexts([source],[section],[version],policy)==([],['work'])
    version['binary_sha256']='changed'
    assert pending_source_contexts([source],[section],[version],policy)[0]


def test_search_targets_require_explicit_current_zero_record_gap_and_open_review_gate():
    from pipelines.knowledge.canonical_corpus import genuine_search_targets,reconcile_coverage_cells
    cell,fact,mapping,evidence,sections,versions,policy=coverage_fixture()
    rows=reconcile_coverage_cells([cell],[],[],[],[],versions,[],policy)
    policy['gap_decisions']=[{'coverage_id':'cell','decision':'GAP_IN_ACQUIRED_PRIORITY_REVIEWED_CORPUS','reason':'Synthetic reviewed absent record fixture'}]
    assert genuine_search_targets(rows,policy,{'ready':False},{'manifest':'hash'})==[]
    targets=genuine_search_targets(rows,policy,{'ready':True},{'manifest':'hash'})
    assert len(targets)==1 and 'Coriandrum sativum' in targets[0]['search_query'] and not targets[0]['runtime_eligible']
    assert 'site:' not in targets[0]['search_query'] and 'not global literature absence' in targets[0]['gap_scope']
    rows[0]['current_related_fact_ids']=['existing']
    with pytest.raises(ValueError,match='conflicts with current'):
        genuine_search_targets(rows,policy,{'ready':True},{'manifest':'hash'})


def discovery_fixture():
    target={'coverage_id':'cell','crop_id':'ngo','variable':'vpd','runtime_eligible':False,
            'status':'PROPOSED_DISCOVERY_QUERY_NOT_EXECUTED','search_query':'proposed query'}
    receipt={'schema_version':1,'scope':'BOUNDED_DISCOVERY_NO_CANONICAL_PROMOTION','runtime_eligible':False,
        'input_proof':{'manifest':'current'},
        'source_screens':[{'candidate_id':'candidate','coverage_ids':['cell'],'runtime_eligible':False}],
        'target_reviews':[{'coverage_id':'cell','crop_id':'ngo','variable':'vpd','queries':['actually searched variant'],
            'candidate_ids':['candidate'],'status':'RELATED_ONLY_BOUNDED_SEARCH_GAP_REMAINS',
            'reason':'Synthetic leaf-chamber condition does not establish ambient response'}]}
    return target,receipt


def test_bounded_discovery_preserves_gap_query_and_cannot_promote_coverage():
    from pipelines.knowledge.canonical_corpus import bind_discovery_reviews
    target,receipt=discovery_fixture()
    row=bind_discovery_reviews([target],receipt,{'manifest':'current'},'a'*64)[0]
    assert row['status']=='RELATED_ONLY_BOUNDED_SEARCH_GAP_REMAINS'
    assert not row['runtime_eligible'] and row['search_query']=='proposed query'
    assert row['discovery_queries_executed']==1 and json.loads(row['discovery_candidate_ids'])==['candidate']
    assert target['status']=='PROPOSED_DISCOVERY_QUERY_NOT_EXECUTED'


def test_stale_discovery_history_is_not_reused_for_a_changed_corpus():
    from pipelines.knowledge.canonical_corpus import bind_discovery_reviews
    target,receipt=discovery_fixture()
    row=bind_discovery_reviews([target],receipt,{'manifest':'new'},'a'*64)[0]
    assert row['status']=='DISCOVERY_HISTORY_STALE_CURRENT_REVIEW_REQUIRED'
    assert row['discovery_queries_executed']==0 and json.loads(row['discovery_candidate_ids'])==[]


@pytest.mark.parametrize('corruption',['runtime','unknown_candidate','cross_crop','cross_target','false_completion','duplicate_target','string_queries'])
def test_discovery_rejects_false_approval_or_misbound_search_history(corruption):
    from pipelines.knowledge.canonical_corpus import bind_discovery_reviews
    target,receipt=discovery_fixture();action=receipt['target_reviews'][0]
    if corruption=='runtime': receipt['source_screens'][0]['runtime_eligible']=True
    elif corruption=='unknown_candidate': action['candidate_ids']=['unknown']
    elif corruption=='cross_crop': action['crop_id']='xa_lach'
    elif corruption=='cross_target': receipt['source_screens'][0]['coverage_ids']=['other']
    elif corruption=='false_completion': action['status']='VERIFIED_APPLICABLE'
    elif corruption=='string_queries': action['queries']='abc'
    else: receipt['target_reviews'].append(dict(action))
    with pytest.raises(ValueError):bind_discovery_reviews([target],receipt,{'manifest':'current'},'a'*64)
