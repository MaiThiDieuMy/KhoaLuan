import json
from pathlib import Path
import zipfile

import pytest

from pipelines import research_evidence as evidence


def fixture(tmp_path):
    source=tmp_path/'measured.json';source.write_text('{"executions": 12}',encoding='utf8')
    config=dict(full_objective_complete=False,
        sections={name:'# Frozen evidence\n' for name in evidence.SECTIONS},
        requirements=[dict(requirement_id='R1',decision='PARTIAL GO',result='Measured only')],
        artifacts=[dict(source='measured.json',sha256=evidence.sha(source),copy_as='tables/measure.json')],
        claim_checks=[dict(id='executions',source='measured.json',pointer=['executions'],expected=12)])
    path=tmp_path/'config.json';path.write_text(json.dumps(config),encoding='utf8')
    return path,config


def test_assembly_is_bound_to_raw_measurement_and_preserves_prior_runs(tmp_path):
    path,_=fixture(tmp_path);out=tmp_path/'out'
    result=evidence.build(path,out,tmp_path)
    assert result['verified'] and result['full_objective_complete'] is False
    assert evidence.verify(out,tmp_path)['referenced_inputs']==1
    with pytest.raises(FileExistsError):evidence.build(path,out,tmp_path)
    (out/'tables/measure.json').write_text('{}')
    with pytest.raises(ValueError,match='output changed'):evidence.verify(out,tmp_path)


@pytest.mark.parametrize('change,reason',[
    ('false_claim','differs from measured'), ('completion','cannot certify'),
    ('missing_section','nine research'), ('duplicate_id','Duplicate'),
    ('path_escape','escapes'),
])
def test_bad_claim_scope_or_destination_is_rejected_before_assembly(tmp_path,change,reason):
    path,config=fixture(tmp_path)
    if change=='false_claim':config['claim_checks'][0]['expected']=0
    elif change=='completion':config['full_objective_complete']=True
    elif change=='missing_section':config['sections'].pop(evidence.SECTIONS[0])
    elif change=='duplicate_id':config['requirements']*=2
    elif change=='path_escape':config['artifacts'][0]['copy_as']='../escape'
    path.write_text(json.dumps(config),encoding='utf8')
    with pytest.raises(ValueError,match=reason):evidence.build(path,tmp_path/'out',tmp_path)
    assert not (tmp_path/'out').exists()


def test_lossy_console_encoding_is_rejected_before_sealing(tmp_path):
    path,config=fixture(tmp_path)
    config['sections'][evidence.SECTIONS[0]]='Th?c nghi?m ki?m ch?ng k?t qu?'
    path.write_text(json.dumps(config),encoding='utf8')
    with pytest.raises(ValueError,match='lossy text encoding'):
        evidence.build(path,tmp_path/'out',tmp_path)
    assert not (tmp_path/'out').exists()


def test_docx_extraction_preserves_math_tables_and_visible_revisions_without_editing_source(tmp_path):
    source=tmp_path/'input.docx'
    xml=f'''<w:document xmlns:w="{evidence.W[1:-1]}" xmlns:m="{evidence.M[1:-1]}"><w:body>
      <w:p><w:pPr><w:pStyle w:val="H1"/></w:pPr><w:r><w:t>CHƯƠNG 7 KẾT QUẢ</w:t></w:r></w:p>
      <w:p><w:r><w:t>Old </w:t></w:r><w:del><w:r><w:delText>deleted</w:delText></w:r></w:del>
      <w:ins><w:r><w:t>visible</w:t></w:r></w:ins><m:oMath><m:r><m:t>x=1</m:t></m:r></m:oMath></w:p>
      <w:tbl><w:tr><w:tc><w:p><w:r><w:t>A</w:t></w:r></w:p><w:p><w:r><w:t>B</w:t></w:r></w:p></w:tc>
      <w:tc><w:p><w:r><w:t>42</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:body></w:document>'''
    with zipfile.ZipFile(source,'w') as archive:
        archive.writestr('word/document.xml',xml)
        archive.writestr('word/styles.xml',f'<w:styles xmlns:w="{evidence.W[1:-1]}"><w:style w:styleId="H1"><w:name w:val="heading 1"/></w:style></w:styles>')
    before=source.read_bytes();blocks,metadata=evidence.docx_blocks(source)
    assert blocks[0]['chapter']=='7' and blocks[0]['heading']
    assert blocks[1]['text']=='Old visiblex=1' and 'deleted' not in blocks[1]['text']
    assert blocks[2]['rows']==[['A\nB','42']] and blocks[2]['table_number']==1
    assert metadata['tracked_insertions']==metadata['tracked_deletions']==1
    out=tmp_path/'prepared';result=evidence.thesis_prepare([source],out)
    assert result['document_edits']==0 and not result['layout_approval']
    assert source.read_bytes()==before
    with pytest.raises(FileExistsError):evidence.thesis_prepare([source],out)


def reconciliation_fixture(tmp_path):
    source=tmp_path/'input.docx'
    with zipfile.ZipFile(source,'w') as z:
        z.writestr('word/document.xml',f'<w:document xmlns:w="{evidence.W[1:-1]}"><w:body><w:p><w:r><w:t>Measured cohort has 12 cases, no independent labels.</w:t></w:r></w:p></w:body></w:document>')
    extracted=tmp_path/'extracted';evidence.thesis_prepare([source],extracted)
    (tmp_path/'measurement.json').write_text('{"cases":12}')
    plan=dict(document_id='document_01',document_sha256=evidence.sha(source),reviews=[dict(
        review_id='R1',block_index=0,decision='KEEP_WITH_SCOPE',quote='12 cases',
        finding='Counts are not independent accuracy.',proposed_text='Keep the stated limitation.',evidence_paths=['measurement.json'])])
    path=tmp_path/'review.json';path.write_text(json.dumps(plan),encoding='utf8')
    return extracted,path,plan


def test_thesis_reconciliation_binds_exact_quote_and_keeps_source_unchanged(tmp_path):
    extracted,path,_=reconciliation_fixture(tmp_path)
    before=(tmp_path/'input.docx').read_bytes()
    result=evidence.thesis_reconcile(extracted,path,tmp_path/'reviewed',root=tmp_path)
    assert result['source_quotes_verified']==1 and result['docx_edits']==0
    assert not result['all_paragraphs_semantically_verified']
    assert (tmp_path/'input.docx').read_bytes()==before


@pytest.mark.parametrize('change,reason',[
    ('quote','quote does not match'),('document','another thesis'),('evidence','evidence missing'),
    ('duplicate','Duplicate thesis review'),('path','escapes'),
])
def test_thesis_reconciliation_rejects_wrong_location_or_unbound_evidence(tmp_path,change,reason):
    extracted,path,plan=reconciliation_fixture(tmp_path)
    if change=='quote':plan['reviews'][0]['quote']='Unseen text invented by the reviewer'
    elif change=='document':plan['document_sha256']='other-document'
    elif change=='evidence':plan['reviews'][0]['evidence_paths']=['absent.json']
    elif change=='duplicate':plan['reviews']*=2
    elif change=='path':plan['reviews'][0]['evidence_paths']=['../escape.json']
    path.write_text(json.dumps(plan),encoding='utf8')
    with pytest.raises(ValueError,match=reason):evidence.thesis_reconcile(extracted,path,tmp_path/'reviewed',root=tmp_path)
    assert not (tmp_path/'reviewed').exists()
