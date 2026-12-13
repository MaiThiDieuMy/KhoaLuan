"""Source-bound growth/care reference retrieval; never publishes or selects actions.

The maintained Decision Engine remains authoritative for operational decisions.
Only regenerable views whose hashes still bind to canonical may enter this path.
"""
from __future__ import annotations

from collections import OrderedDict
from copy import deepcopy
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import re
import threading
import os
import time
import unicodedata
from types import SimpleNamespace

from app.services.unified_retrieval import BM25,contains,fold,understand,record_intents


NAMES={'cai_xanh':'cải xanh','xa_lach':'xà lách','rau_muong':'rau muống cạn',
       'ngo':'ngò rí','cai_cuc':'cải cúc'}
LABEL='Tham khảo từ nguồn; chưa được kiểm chứng riêng cho Bình Định cũ.'
TOPIC_GROUPS={'TEMPERATURE':{'temperature'},'HUMIDITY':{'air_humidity'},
              'LIGHT':{'light_radiation'},'WATER':{'water'},'RAIN':{'adverse_conditions'},
              'WIND':{'adverse_conditions'},'HARVEST':{'age_morphology'},
              'MORPHOLOGY':{'age_morphology'},'STAGE':{'age_morphology'}}
CARE_TOPICS={'WATER':{'watering'},'RAIN':{'rain_wind_protection'},'WIND':{'rain_wind_protection'},
             'HARVEST':{'harvest'},'LIGHT':{'shading'},'CARE':{'sowing_planting'}}
_CACHE_LOCK=threading.RLock()
_QUERY_CACHE=OrderedDict()


def parse(value,default=None):
    return json.loads(value) if isinstance(value,str) and value else default


def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):h.update(block)
    return h.hexdigest()


def json_digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()


def purpose(text,variable=''):
    """Narrow source-purpose guard; never derive an agronomic threshold."""
    text=fold(text or '');variable=fold(variable or '')
    if re.search(r'\boven\b|say (?:mau|kho)|dry weights?|tissue digestion|acid digestion',text):
        return 'LAB_PROTOCOL'
    if re.search(r'block temperature|air flow rate was held|infrared gas analy[sz]er|\bli[- ]?(?:6400|6800)\b|centrifug',text):
        return 'LAB_PROTOCOL'
    if any(s in variable for s in ('postharvest','coldchain','seed_dormancy','seed_treatment')):
        return 'POSTHARVEST_OR_SEED_TREATMENT'
    return 'GROWTH_OR_CARE'


def plant_health_question(question):
    """Symptom/damage wording selects evidence; it never diagnoses a cause."""
    text=fold(question)
    plant_part=any(contains(text,s) for s in ('la','re','than','cay','leaf','leaves','plant','root'))
    damage=bool(re.search(r'\b(?:hu hai|bi hu|ton thuong|bi rach|bi dom|vet (?:nau|dom|chay)|'
                          r'bi heo|bi thoi|thoi re|bi chay|vang bat thuong|damaged|damage)\b',text))
    return plant_part and (damage or any(contains(text,s) for s in ('trieu chung','chan doan','diagnose','diagnosis')))


def question_plan(question):
    """Transparent source-routing contract, not agronomic/action authority.

    Preserve accented distinctions before folding. Explicit prohibition clauses
    are constraints, while permission questions ("có nên ... không?") remain.
    Ambiguous spraying never silently becomes pesticide use or irrigation.
    """
    original=unicodedata.normalize('NFC',question)
    clauses=re.split(r'[.!?;\n]+',original)
    guards=('khong tu ','khong duoc ','dung tu ','dung tu van ','khong tu van ',
            'dung gia dinh ','khong gia dinh ','chi dung nguong ','chi dua tren ')
    subject=' '.join(c.strip() for c in clauses if c.strip() and not fold(c.strip()).startswith(guards))
    # No requested clause: retain scope validation elsewhere, but do not turn
    # a prohibition-only input into an affirmative task.
    if not subject:return dict(topics=('GENERAL',),clarification_fields=['requested_task'],spray_kind=None,method_choice=False)
    text=fold(subject)
    # Topic inspection is not a crop/publication validator. check_request still
    # validates the complete original request before retrieval; predicates used
    # by other chat routes must not throw merely because several crops appear.
    result=[t for t in record_intents(subject) if t not in {'GENERAL','CARE'}]
    water_text=fold(re.sub(r'\btuổi\b','',subject,flags=re.I))
    water_text=re.sub(r'\b(?:ngay\s+tuoi|do\s+tuoi)\b','',water_text)
    water_text=re.sub(r'\btuoi\s+phan\b','',water_text)
    if 'WATER' in result and not any(contains(water_text,s) for s in ('tuoi','nuoc','water','irrigation')):
        result.remove('WATER')
    if any(contains(text,s) for s in ('bon','phan bon','loai phan','lieu phan','phan huu co',
                                    'phun phan','tuoi phan','fertilizer','fertilization')):
        result.append('FERTILIZATION')
    # A reported leaf count/height is context for the requested work, not a
    # second request for generic plant descriptions or field-demo outcomes.
    without_measurements=re.sub(r'\b\d+(?:[.,]\d+)?\s*(?:la that|true leaves)|'
                                r'\b(?:chieu cao|cao|height)\s*\d+(?:[.,]\d+)?\s*cm\b','',text)
    if ('MORPHOLOGY' in result and set(result)&{'FERTILIZATION','WATER','SPRAY'}
        and 'MORPHOLOGY' not in record_intents(without_measurements)):
        result.remove('MORPHOLOGY')
    if any(contains(text,s) for s in ('sau benh','sau hai','phong tru','thuoc','ipm','disease','pest')):result.append('PEST')
    # Do not let generic CARE select sowing/planting as the symptom fallback.
    if plant_health_question(subject):
        result=[t for t in result if t!='CARE']
        result.append('PEST')
    method_choice=bool(re.search(r'gieo.{0,55}(?:hay|hoac).{0,35}(?:trong|cay)|chua biet.{0,50}(?:gieo|cay)',text))
    # A crop-age clause, chamber description or cultivation-system noun is not
    # an instruction to plant. Stage-only factual questions stay stage queries.
    planting_text=re.sub(r'\bsau\s+(?:gieo|trồng|trong|cấy|cay|cắt|cat)\b|\bbuồng\s+trồng\b|\btrồng\s+cạn\b','',subject,flags=re.I)
    planting=bool(re.search(r'\b(?:gieo|sowing|transplant\w*)\b',fold(planting_text))
        or re.search(r'\b(?:trồng|cấy)\b',planting_text,flags=re.I)
        or re.search(r'^(?:trong|cay)\s+(?:ngay|rau|cay)|\btia cay\b',fold(planting_text)))
    physiology=bool(set(result)&{'TEMPERATURE','HUMIDITY','LIGHT','HARVEST','PEST','WATER','FERTILIZATION'})
    planting_request=planting and (not physiology or method_choice or bool(re.search(r'co nen gieo|nen gieo|dinh gieo|bat dau trong',text)))
    if planting_request:result.append('CARE')
    if 'STAGE' in result and (len(result)>1 or method_choice):result.remove('STAGE')
    if any(contains(text,s) for s in ('thu rau','thu la','thu hai','thu cat','cat rau')):result.append('HARVEST')
    # "Mấy giờ" asks for timing, not wind. Accent folding alone loses this.
    wind_text=fold(re.sub(r'\bgiờ\b','',subject,flags=re.I))
    wind_text=re.sub(r'\b(?:\d+|may|bao nhieu|luc|vao)\s+gio\b','',wind_text)
    if 'WIND' in result and not re.search(r'\b(?:gio|wind|gust)\b',wind_text):result.remove('WIND')
    spray_kind=None;clarifications=[]
    if re.search(r'\b(?:phun|spray\w*)\b',text):
        result.append('SPRAY')
        # Bind the material to spraying, not to a different task/symptom in
        # the same question. "bón gốc và phun gì?" does not name a foliar product.
        spray_kind=('water' if re.search(r'phun\s+(?:nuoc|suong)|water spray',text) else
            'foliar_fertilizer' if re.search(r'phun\s+(?:phan|dinh duong)|phan bon la|foliar',text) else
            'pesticide' if re.search(r'phun\s+(?:thuoc|bvtv)|nhan thuoc|loai thuoc|pesticide|fungicide|insecticide',text) else 'unspecified')
        if re.search(r'phun.{0,40}(?:hay|hoac).{0,20}(?:phan|nuoc|thuoc)',text):spray_kind='unspecified'
        if spray_kind=='unspecified':clarifications.append('spray_material')
        # Washing/misting leaves is not a request for root-zone irrigation.
        if spray_kind=='water' and 'WATER' in result and not re.search(r'\b(?:tuoi|irrigat\w*)\b',water_text):
            result.remove('WATER')
    if contains(text,'thuy sinh') and not result:result.append('WATER')
    if not result:
        if re.search(r'ke hoach|nhung viec|cong viec|moc thoi tiet|can chu y.*viec',text):result.append('WORK_PLAN')
        elif re.search(r'thoi tiet|du bao',text):result.append('WEATHER')
        else:result.append('GENERAL');clarifications.append('requested_task')
    return dict(topics=tuple(dict.fromkeys(result)),clarification_fields=clarifications,
                spray_kind=spray_kind,method_choice=method_choice)


def topics(question):
    return question_plan(question)['topics']


def forecast_requested(question):
    text=fold(question)
    if re.search(r'\bmai\b',text):return True
    if re.search(r'hai tuan|tuan nay|sau (?:dot )?mua|vua.*mua|ba ngay.*(?:toi|nua)',text):return True
    return bool(re.search(r'\bssr\b|hom nay|ngay mai|ngay kia|sang mai|chieu mai|toi mai|chieu nay|sang nay|toi nay|tuan toi|du bao|thoi tiet|may gio|trong .{0,12}gio|\d+\s*ngay\s*(?:toi|tiep|sap toi)|\d+\s*(?:h\b|gio\b)|\d{1,2}/\d{1,2}',text))


def requested_stage(request):
    if not request.growth_stage and question_plan(request.question)['method_choice']:return None
    text=fold(request.growth_stage or request.question)
    return next((code for phrase,code in [('nay mam','GERMINATION'),('cay con','SEEDLING'),
        ('phat trien la','LEAF_DEVELOPMENT'),('vegetative_growth','LEAF_DEVELOPMENT'),
        ('tai sinh','REGROWTH')] if contains(text,phrase)),request.growth_stage.upper() if request.growth_stage else None)


def check_request(request):
    plan=understand(request.question,crop_id=request.crop,age_basis=request.age_basis,age_days=request.crop_age_days)
    if request.production_system not in {None,'upland'}:
        raise ValueError('Unsupported cultivation system: reference chat currently supports upland crops')
    return plan


def source_stage(row):
    context=parse(row.get('context_json'),{})
    if 'germination' in str(context.get('variable') or row.get('variable') or ''):return 'GERMINATION'
    return row.get('growth_stage') or 'GENERAL'


def row_context(row):
    # An empty view context must not hide the original care-source conditions.
    return parse(row.get('context_json'),{}) or parse(row.get('canonical_fact_context_json'),{})


def source_variable(row):
    return fold(row.get('variable') or row.get('practice_type') or row_context(row).get('variable') or '')


def source_age_basis(row):
    """Read explicit source metadata, including care projections tagged GENERAL.

    This identifies an origin, never converts weeks/months or infers an age.
    """
    context=row_context(row)
    practice=context.get('structured_practice') or {}
    trigger=practice.get('trigger_conditions') or {}
    observation=context.get('normalized_observation') or {}
    return row.get('age_basis') or observation.get('age_basis') or trigger.get('age_basis')


def age_origin(basis):
    if basis in {'DAS','WEEKS_AFTER_SOWING','DAS;sourceexplicitcomparisonnotinferred'}:return 'SOWING'
    if basis in {'DAT','DAT_TRANSPLANT'}:return 'TRANSPLANTING'
    if basis=='DAC':return 'CUTTING'
    return basis


def care_timing_reference(row,request=None):
    """Expose an existing source clock without computing a due date or stage.

    Only structured care metadata is read. Unknown units/origins and conflicting
    age bounds stay unavailable; raw numbers are never mined as a schedule.
    """
    if row.get('care_group') not in {'watering','fertilization'}:return None
    context=row_context(row);practice=context.get('structured_practice') or {}
    trigger=parse(row.get('trigger_conditions_json'),{}) or practice.get('trigger_conditions') or {}
    timing=parse(row.get('timing_json'),{}).get('timing') or practice.get('timing')
    if timing:return timing
    observation=context.get('normalized_observation') or {}

    def interval(low,high=...):
        high=low if high is ... else high
        if any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or v<0 for v in (low,high)) or low>high:
            return None
        return f'{low:g}' if low==high else f'{low:g}–{high:g}'

    def age_clock(value):
        basis={'DAS':'sau gieo','DAT':'sau cấy','DAC':'sau cắt'}.get(value.get('age_basis'))
        low=value.get('age_min_days',value.get('age_min'));high=value.get('age_max_days',value.get('age_max'))
        span=interval(low,high) if low is not None and high is not None else None
        return f'{span} ngày {basis}' if span and basis else None

    alternatives=trigger.get('source_alternatives')
    if alternatives:
        if request is not None and getattr(request,'planting_method',None):
            matching=[b for b in alternatives if b.get('planting_method')==request.planting_method]
            if matching:alternatives=matching
        parts=[]
        for branch in alternatives:
            leaves=branch.get('true_leaf_count');clock=age_clock(branch)
            if branch.get('planting_method')=='direct_sowing' and isinstance(leaves,list) and len(leaves)==2:
                span=interval(*leaves)
                if span:parts.append(f'gieo trực tiếp: {span} lá thật')
            elif branch.get('planting_method')=='transplant' and clock:parts.append('cấy cây con: '+clock)
            else:return None
        return ' hoặc '.join(parts) if len(parts)==len(alternatives) else None
    clocks=list(dict.fromkeys(c for c in (age_clock(trigger),age_clock(observation)) if c))
    if len(clocks)>1:return None
    if clocks:return clocks[0]
    for lowkey,highkey in [('days_after_first_topdress_min','days_after_first_topdress_max'),
                           ('days_since_first_topdress_min','days_since_first_topdress_max')]:
        if lowkey in trigger and highkey in trigger:
            span=interval(trigger[lowkey],trigger[highkey])
            return f'{span} ngày sau lần bón thúc thứ nhất; không phải tuổi sau gieo/cấy' if span else None
    value=trigger.get('days_after_previous_fertilization')
    if isinstance(value,list) and len(value)==2:
        span=interval(*value)
        origin='lần bón thúc thứ nhất' if trigger.get('fertilizer_phase')=='topdress_2' else 'lần bón trước'
        return f'{span} ngày sau {origin}; không phải tuổi sau gieo/cấy' if span else None
    value=trigger.get('days_to_harvest')
    if value is not None:
        span=interval(*value) if isinstance(value,list) and len(value)==2 else interval(value) if isinstance(value,(int,float)) else None
        minimum='ít nhất ' if re.search(r'it nhat|at least',fold(row.get('source_statement') or '')) else ''
        return f'{minimum}{span} ngày trước thu hoạch; cần ngày thu dự kiến' if span else None
    # Qualitative/event-only clocks remain in their original action/conditions.
    # In particular "during the first 5–7 days" is not a DAT5–DAT7 interval.
    return None


def harvest_criterion(row):
    """An observed harvest cue, not merely a plant description or an age."""
    text=fold(row.get('value_text') or row.get('action') or '')
    variable=source_variable(row)
    return bool(re.search(r'harvest_criterion|baby_leaf_length|prebolting_harvest|fully_expanded_leaf',variable)
                or re.search(r'harvestable.*leaves|harvest.*before.*flower|thu.*truoc.*ra hoa',text))


def source_conflict(row):
    limit=fold(str(row_context(row).get('limitations') or ''))
    return bool(row.get('conflict_note') or re.search(r'xung dot|conflicting|unresolved conflict',limit))


def care_source_role(row):
    """Read narrow care prerequisites, not a universal stage equivalence.

    The action/excerpt is inspected before a multi-topic source page. A seedling
    selection criterion or recent planting event is distinct from crop age.
    """
    text=fold(row.get('action') or row.get('value_text') or row.get('source_statement') or '')
    system=fold(row.get('production_system') or '')
    if row.get('care_group')=='shading' and re.search(r'newly\s+(?:planted|transplanted)|cay moi trong|vua cay',text):
        return 'NEWLY_PLANTED_SHADE_REFERENCE'
    if (row.get('care_group')=='pest_disease' and 'nursery' in system and len(text.split())<60
        and re.search(r'cay con|seedling',text) and re.search(r'khong bi sau|sach sau|disease.free|healthy',text)):
        return 'NURSERY_SELECTION_CRITERION'
    return None


def recent_planting_mentioned(question):
    """Only explicit topic context, never a field observation or age conversion.

    A conditional question may ask for the same conditional reference; no event
    is marked observed. Negation/future plans cannot satisfy the prerequisite.
    """
    clauses=re.split(r'[.!?;\n]+',fold(question))
    return any(re.search(r'\b(?:vua\s+(?:moi\s+)?(?:cay|trong)|cay\s+moi\s+(?:cay|trong)|newly\s+(?:planted|transplanted))\b',c)
        and not re.search(r'\b(?:chua|khong|dinh|se|du kien)\s+(?:moi\s+)?(?:cay|trong)|'
                          r'\bkhong\s+(?:phai\s+)?(?:la\s+)?(?:cay\s+moi|vua\s+(?:cay|trong))',c) for c in clauses)


def condition_gaps(request,claims,intents):
    """Missing evidence is distinct from general context or a retrieved passage."""
    stage=requested_stage(request)
    gaps=[]
    for topic in ('TEMPERATURE','HUMIDITY'):
        if topic not in intents:continue
        compatible=[r for r in claims if r.get('condition_group') in TOPIC_GROUPS[topic]]
        specific=[r for r in compatible if not stage or source_stage(r)==stage]
        numeric=any(re.search(r'\d+[^\n]{0,12}(?:°C|ºC|oC|%|degC)',display_statement(r)) for r in specific)
        reason='MISSING_TOPIC' if not compatible else 'MISSING_STAGE_REFERENCE' if not specific else 'MISSING_NUMERIC_REFERENCE' if not numeric else None
        if reason:gaps.append({'topic':topic,'crop_id':request.crop,'stage':stage,
            'reason':reason,'numeric_reference_available':numeric,'runtime_eligible':False})
    return gaps


def topic_rejection(row,request,question_topics):
    """A broad view group is not proof that a claim answers this question."""
    text=fold(row.get('value_text') or row.get('action') or row.get('source_statement') or '')
    variable=source_variable(row)
    question=fold(request.question)
    if (row.get('practice_type')=='RAIN_PROTECTION' and re.search(r'\b(?:thoat nuoc|tieu nuoc|muong|ranh|drain\w*)\b',question)
            and not re.search(r'\b(?:che|nha luoi|nylon|nilon|cover|shelter)\b',question)):
        return 'COVER_IS_NOT_DRAINAGE_GUIDANCE'
    harvest=bool(re.search(r'thu hoach|thu hai|thu la|thu rau|harvest',text))
    regrowth=bool(re.search(r'tai sinh|sau cat|sau thu|lua (?:sau|tiep)|regrowth|second cut|successive',question))
    plan=question_plan(request.question)
    if 'SPRAY' in question_topics:
        group=row.get('care_group') or row.get('condition_group')
        independent_water='WATER' in question_topics and bool(re.search(r'\b(?:tuoi|irrigat\w*)\b',question))
        independent_fertilizer='FERTILIZATION' in question_topics and bool(re.search(r'(?<!phan )\bbon\b|\btuoi phan\b',question))
        if plan['spray_kind']=='unspecified' and not (
            group in {'water','watering'} and independent_water or group=='fertilization' and independent_fertilizer):
            return 'SPRAY_MATERIAL_UNSPECIFIED'
        if group=='rain_wind_protection' and not re.search(r'che|chan|shelter|cover',question):return 'COVER_IS_NOT_SPRAY_GUIDANCE'
        if plan['spray_kind']=='foliar_fertilizer' and group=='fertilization' and not independent_fertilizer and not re.search(r'phun|foliar|spray',text):
            return 'SOIL_FERTILIZATION_IS_NOT_FOLIAR'
    if 'HARVEST' in question_topics:
        if len(text.split())>120 and re.search(r'hoat chat|luan phien.*thuoc|pesticide rotation',text):
            return 'MIXED_HARVEST_PESTICIDE_PASSAGE'
        if request.crop=='xa_lach' and any(s in variable for s in ('bibb','romaine','headed','head_lettuce')):
            type_context=question+' '+fold(request.variety or '')
            if not re.search(r'bibb|romaine|cos\b|cuon|bup|head(?:ed|ing)?',type_context):
                return 'UNCONFIRMED_LETTUCE_TYPE'
        if any(s in variable for s in ('seedling_quality','transplant','botanical','leaf_width','leaf_length')) and not harvest:
            return 'NOT_HARVEST_READINESS'
        if row.get('condition_group')=='age_morphology' and not ('harvest' in variable or harvest):
            return 'NOT_HARVEST_READINESS'
        if not regrowth and (source_stage(row)=='REGROWTH' or any(s in variable for s in ('regrowth','ratoon','second_cut'))):
            return 'REGROWTH_IS_NOT_FIRST_HARVEST'
        if not re.search(r'bao quan|sau thu hoach|ve sinh|storage|post.?harvest',question) and (
            row.get('practice_type')=='POST_HARVEST' or 'postharvest' in variable):
            return 'POSTHARVEST_IS_NOT_READINESS'
    if set(question_topics)&{'RAIN','WIND'}:
        if request.production_goal=='leaf' and (any(s in variable for s in ('flowering','pollination')) or re.search(r'tro hoa|rung hoa',text)):
            return 'REPRODUCTIVE_NOT_LEAF_PROTECTION'
        if 'post_flood' in variable and not re.search(r'sau (?:mua|ngap|lu)|da (?:ngap|ung)|post.?flood',question):
            return 'RECOVERY_IS_NOT_PREVENTION'
        if row.get('condition_group')=='adverse_conditions' or row.get('care_group')=='rain_wind_protection':
            hazard_text=text+' '+variable.replace('_',' ')
            drainage=(row.get('practice_type')=='DRAINAGE' and bool(re.search(
                r'\b(?:thoat nuoc|tieu nuoc|muong|ranh|drain\w*)\b',question)))
            # A routine drainage record need not repeat the word "rain" to
            # answer a drainage-preparation question. Keep its own triggers;
            # do not replace it with post-flood recovery merely for keywords.
            rain='RAIN' in question_topics and (drainage or bool(re.search(r'\b(?:mua|ngap|ung|rain\w*|flood\w*|waterlog\w*)\b',hazard_text)))
            wind='WIND' in question_topics and bool(re.search(r'\b(?:gio|wind\w*|gust\w*)\b',hazard_text))
            if not (rain or wind):return 'OTHER_WEATHER_HAZARD'
    if 'WATER' in question_topics and variable in {'kc','etc','et0'} and not re.search(r'\bkc\b|\betc\b|\bet0\b|he so|boc thoat|evapotranspiration',question):
        return 'COEFFICIENT_IS_NOT_WATERING_DOSE'
    return None


def _fingerprint(corpus,views):
    files=[corpus/'corpus_manifest.json',views/'view_receipt.json',
           views/'crop_growth_conditions.parquet',views/'crop_care_practices.parquet']
    files.extend(sorted(corpus.glob('*.parquet')))
    return tuple((str(p),p.stat().st_size,p.stat().st_mtime_ns) for p in files)


@lru_cache(maxsize=2)
def _load(corpus_path,view_path,fingerprint):
    import pyarrow.parquet as pq
    corpus,views=Path(corpus_path),Path(view_path)
    receipt=json.loads((views/'view_receipt.json').read_text(encoding='utf-8'))
    if receipt.get('kind')!='REGENERABLE_DERIVED_VIEWS_NOT_CORPUS':raise ValueError('Unknown reference view producer')
    if receipt['canonical_manifest_sha256']!=digest(corpus/'corpus_manifest.json'):
        raise ValueError('Reference views are stale relative to canonical')
    for name,expected in receipt['input_parquet_sha256'].items():
        if Path(name).name!=name or digest(corpus/name)!=expected:raise ValueError('Canonical reference binding changed')
    for name in ('crop_growth_conditions.parquet','crop_care_practices.parquet'):
        if digest(views/name)!=receipt['outputs_sha256'][name]:raise ValueError('Reference view checksum changed')
    facts={r['fact_id']:r for r in pq.read_table(corpus/'facts.parquet').to_pylist()}
    evidence={r['evidence_id']:r for r in pq.read_table(corpus/'evidence.parquet').to_pylist()}
    versions={r['source_version_id']:r for r in pq.read_table(corpus/'source_versions.parquet').to_pylist()}
    tables={}
    for name in ('crop_growth_conditions','crop_care_practices'):
        rows=pq.read_table(views/(name+'.parquet')).to_pylist()
        for row in rows:
            ev=evidence[row['evidence_id']];version=versions[row['source_version_id']]
            if (ev['source_version_id']!=row['source_version_id'] or ev['source_id']!=row['source_id']
                or version['source_id']!=row['source_id'] or ev['statement']!=row['source_statement']):
                raise ValueError('Reference evidence/source binding changed')
            bound=[facts[fid] for fid in row['fact_ids']]
            if not bound or any(f['evidence_id']!=row['evidence_id'] or f['crop_id']!=row['crop_id']
                or f['source_version_id']!=row['source_version_id'] or f['review_status'] in {'REJECTED','SUPERSEDED'} for f in bound):
                raise ValueError('Reference fact binding rejected')
        tables[name]=rows
    return tables,receipt['canonical_manifest_sha256']


@lru_cache(maxsize=2)
def _load_source_records(corpus_path,fingerprint,*,stage_only=False):
    """Original canonical assertions with verified source identity, not SQL rules.

    Stage-only callers retain their original inventory and validation boundary.
    Identifiers come
    from canonical transport columns, never legacy IDs inside a payload.
    """
    import pyarrow.parquet as pq
    from app.services.agronomy.knowledge import classify_fact
    corpus=Path(corpus_path)
    facts=pq.read_table(corpus/'facts.parquet').to_pylist()
    candidates=[]
    for fact in facts:
        payload=parse(fact.get('definition_json'),{})
        if stage_only and not any(payload.get(key) for key in (
            'normalized_observation','lifecycle_observations','morphological_stage_definitions',
            'source_supported_stage_intervals','structured_stage')):
            continue
        candidates.append((fact,payload))
    if not candidates:return []
    manifest=parse((corpus/'corpus_manifest.json').read_text(encoding='utf-8'),{})
    for name in ('facts','evidence','source_versions','sources'):
        expected=manifest.get('files',{}).get(name+'.parquet',{}).get('sha256')
        if not expected or digest(corpus/(name+'.parquet'))!=expected:
            raise ValueError('Stage canonical binding changed: '+name)
    evidence={r['evidence_id']:r for r in pq.read_table(corpus/'evidence.parquet').to_pylist()}
    versions={r['source_version_id']:r for r in pq.read_table(corpus/'source_versions.parquet').to_pylist()}
    sources={r['source_id']:r for r in pq.read_table(corpus/'sources.parquet').to_pylist()}
    records=[]
    for fact,payload in candidates:
        ev=evidence.get(fact['evidence_id']);version=versions.get(fact['source_version_id'])
        source=sources.get(version['source_id']) if version else None
        if not ev or not version or not source or ev['source_version_id']!=fact['source_version_id'] or ev['source_id']!=version['source_id']:
            raise ValueError('Stage fact/evidence/source binding changed')
        if any(r.get('review_status') in {'REJECTED','SUPERSEDED'} for r in (fact,ev,version,source)):
            continue
        if payload.get('review_status') in {'REJECTED','SUPERSEDED'} or (payload.get('review') or {}).get('status') in {'REJECTED','SUPERSEDED'}:continue
        locator=parse(ev.get('locator_json'),{})
        urls=source.get('canonical_urls') or []
        if (not isinstance(locator,dict) or not locator or not ev.get('statement') or not urls
            or not re.fullmatch(r'[0-9a-fA-F]{64}',version.get('binary_sha256') or '')):
            continue
        if ev.get('crop_id') and ev['crop_id']!=fact['crop_id']:raise ValueError('Stage crop/evidence binding changed')
        records.append(dict(fact_id=fact['fact_id'],crop_id=fact['crop_id'],
            record_kind=classify_fact(SimpleNamespace(fact_type=fact['fact_type'],fact_payload=payload)),
            production_system=fact.get('production_system'),fact_payload=payload,
            observation=payload.get('normalized_observation'),review_status=fact['review_status'],
            applicability=deepcopy(payload.get('applicability')),limitations=deepcopy(payload.get('limitations')),
            evidence_id=ev['evidence_id'],source_version_id=version['source_version_id'],source_id=source['source_id'],
            source_title=source['title'],source_url=urls[0],locator=locator,
            content_hash=version['binary_sha256'],object_path=version.get('asset_path'),
            source_excerpt=ev['statement'],rights_status=version.get('rights_status'),
            source_aliases=source.get('aliases') or [],version_aliases=version.get('legacy_version_ids') or [],
            evidence_aliases=ev.get('aliases') or [],fact_aliases=fact.get('aliases') or [],
            release_id=None,preview_labels=[]))
    return records


@lru_cache(maxsize=2)
def _load_stage_records(corpus_path,fingerprint):
    """Keep the existing stage inventory independent of work-context retrieval."""
    return _load_source_records(corpus_path,fingerprint,stage_only=True)


def reference_stage_context(request,records):
    """Keep the resolver's certainty/provenance; never pretend it was user input."""
    from app.services.agronomy.lifecycle import resolve_lifecycle
    context=resolve_lifecycle(request,dict(mode='reference',records=records))
    by_fact={r['fact_id']:r for r in records}
    for citation in context.get('citations',[]):
        record=by_fact[citation['fact_id']]
        citation.update(source_excerpt=record['source_excerpt'],rights_status=record.get('rights_status'),
            **{k:record[k] for k in ('source_aliases','version_aliases','evidence_aliases','fact_aliases')})
    context['applied_to_retrieval']=bool(context['status']=='RESOLVED' and not requested_stage(request)
        and not question_plan(request.question)['method_choice'])
    context['source_crop_scopes']=sorted({by_fact[fid]['fact_payload']['source_crop_scope']
        for fid in context.get('fact_ids',[]) if by_fact[fid]['fact_payload'].get('source_crop_scope')})
    context['use']='REFERENCE_RELEVANCE_ONLY_NOT_ACTION_AUTHORITY'
    # A supplemental regional observation can describe its own source context
    # without silently becoming a hard filter on operational retrieval.
    contexts=[by_fact[fid].get('source_context') for fid in context.get('fact_ids',[])
        if by_fact[fid].get('reference_context_only')]
    if contexts:
        context.update(source_contexts=contexts,applied_to_retrieval=False)
    return context


def effective_stage(request,stage_context=None):
    reported=requested_stage(request)
    return reported or ((stage_context or {}).get('stage_code') if (stage_context or {}).get('applied_to_retrieval') else None)


def scope_rejection(row,request,question_topics,*,stage_context=None):
    if row['crop_id']!=request.crop:return 'CROP'
    definition=row_context(row)
    source_text=row.get('value_text') or row.get('source_statement') or ''
    source_purpose=purpose(source_text,row.get('variable',''))
    if source_purpose=='LAB_PROTOCOL' or (source_purpose!='GROWTH_OR_CARE' and 'HARVEST' not in question_topics):
        return 'METHOD_OR_STORAGE'
    if re.search(r'(?<!\d)\d{2,}0\s*C\b',display_statement(row)):
        return 'UNRESOLVED_NUMERIC_OCR'
    action=fold(row.get('action') or '')
    practice=definition.get('structured_practice') or {}
    trigger=practice.get('trigger_conditions') or {}
    if (request.crop_age_days is not None and request.crop_age_days>0
        and (re.search(r'truoc gieo|bon lot|before sowing|pre[- ]plant',action)
             or trigger.get('fertilizer_phase')=='basal')):
        return 'PREPLANT_ACTION_FOR_EXISTING_CROP'
    interpretation=row.get('interpretation','')
    research=bool(re.search(r'thi nghiem|nghien cuu|experiment|study',fold(request.question)))
    if not research and interpretation.startswith(('EXPERIMENTAL_','OBSERVED_ENVIRONMENT')):return 'EXPERIMENT_NOT_GUIDANCE'
    if not research and row.get('knowledge_type') in {'EXPERIMENTAL_RESPONSE','PHYSIOLOGICAL_RESEARCH'}:return 'RESPONSE_NOT_GUIDANCE'
    if (not research and row.get('condition_group') in {'temperature','air_humidity','light_radiation','water'}
        and interpretation=='SOURCE_OBSERVATION_NOT_OPTIMUM'):
        return 'MEASURED_ENVIRONMENT_NOT_GUIDANCE'
    system=fold(row.get('production_system') or '')
    upland=request.production_system=='upland' or request.crop=='rau_muong'
    if request.crop=='rau_muong' and system in {'not_reported','not reported','unspecified'}:
        return 'UNSPECIFIED_SYSTEM_FOR_UPLAND'
    if upland and any(s in system for s in ('hydropon','aquatic','dwc','nft','phytotron','chamber','petri')):
        return 'OTHER_SYSTEM'
    # Some projections retain scope in variable/source wording rather than the
    # system column. Positive water-system cues must still veto upland use.
    variable=source_variable(row)
    if upland and (any(s in variable for s in ('hydroponic','water_grown','wet_first_harvest','ratoon_cut'))
        or re.search(r'water[-_ ]grown|paddy[-_ ]field',system)
        or re.search(r'tren mat nuoc|above (?:the )?water|lam loang dung dich dinh duong',fold(source_text))):
        return 'OTHER_SYSTEM'
    if row.get('system_applicability','').startswith(('EXCLUDED_','MIXED_SYSTEM')):return 'OTHER_SYSTEM'
    goal=fold(str(definition.get('production_goal') or definition.get('product_scope') or ''))
    # Product scope applies to light, watering and other care as well as harvest.
    # A care projection can store its original variable only in fact context.
    product_scope=' '.join((variable,fold(definition.get('variable') or ''),goal))
    if (request.production_goal=='leaf' and re.search(r'sprout|microgreen|rau mam',product_scope)
        and not re.search(r'rau mam|sprout|microgreen',fold(request.question))):
        return 'SPROUT_IS_NOT_LEAF_CROP'
    if request.production_goal=='leaf' and (goal in {'seed','seed production'} or 'seed_crop_duration' in variable):
        return 'SEED_GOAL'
    if request.production_goal=='seed' and goal in {'leaf','leaf_harvest','leaf production'}:return 'LEAF_GOAL'
    if request.variety and row.get('cultivar') and fold(request.variety)!=fold(row['cultivar']):return 'CULTIVAR'
    if row.get('conflict_note') or any(fold(s) in fold(row.get('review_status','')) for s in ('REJECTED','SUPERSEDED')):
        return 'CONFLICT_OR_REJECTED'
    role=care_source_role(row)
    if role=='NEWLY_PLANTED_SHADE_REFERENCE' and not recent_planting_mentioned(request.question):
        return 'STAGE_EVENT_NOT_ESTABLISHED'
    if (role=='NURSERY_SELECTION_CRITERION' and 'PEST' in question_topics
        and not re.search(r'(?:chon|mua)\s+(?:cay|giong)|tieu chuan.{0,30}(?:cay|giong)|'
                          r'(?:cay con|cay giong).{0,35}dem (?:cay|trong)|select.{0,20}seedling|purchase.{0,20}seedling|transplant.ready',fold(request.question))):
        return 'NURSERY_SELECTION_IS_NOT_DIAGNOSIS'
    stage=source_stage(row)
    explicit_stage=effective_stage(request,stage_context)
    text=fold(request.question)
    if explicit_stage and stage not in {'GENERAL',explicit_stage.upper()}:return 'STAGE'
    if not explicit_stage and stage not in {'GENERAL','HARVEST','HARVEST_READY','READY_TO_HARVEST'}:
        if ('STAGE' not in question_topics and 'HARVEST' not in question_topics
            and not (role=='NEWLY_PLANTED_SHADE_REFERENCE' and recent_planting_mentioned(request.question))):
            return 'UNREQUESTED_STAGE'
    if (stage_context or {}).get('applied_to_retrieval') and stage!='GENERAL':
        # A matching stage label retrieves conditional context, not proof of
        # equivalent stages across papers or of a transplant/cutting event.
        observation=definition.get('normalized_observation') or {}
        stage_definition=definition.get('structured_stage') or {}
        method=definition.get('planting_method') or observation.get('planting_method') or stage_definition.get('planting_method')
        if method and method!=request.planting_method:return 'STAGE_PLANTING_METHOD'
        variety=row.get('cultivar') or definition.get('variety') or observation.get('variety') or stage_definition.get('variety')
        if variety and (not request.variety or fold(variety)!=fold(request.variety)):return 'STAGE_CULTIVAR_UNCONFIRMED'
        if role is None and re.search(r'newly planted|newly transplanted|cay moi trong|vua cay',fold(source_text)):
            return 'STAGE_EVENT_NOT_ESTABLISHED'
        if source_age_basis(row) in {'DAS','DAT','DAC'} and source_age_basis(row)==request.age_basis and request.crop_age_days is not None:
            low,high=row.get('age_min_days'),row.get('age_max_days')
            if (low is not None and request.crop_age_days<low) or (high is not None and request.crop_age_days>high):
                return 'STAGE_SOURCE_AGE_WINDOW'
    if request.age_basis and source_age_basis(row) and age_origin(source_age_basis(row))!=age_origin(request.age_basis):
        return 'AGE_BASIS'
    if 'TEMPERATURE' in question_topics and 'soil' in variable and not contains(text,'dat'):return 'SOIL_IS_NOT_AIR'
    if 'TEMPERATURE' in question_topics and row.get('condition_group')=='temperature':
        if any(s in variable for s in ('increment','conceptual_vpd','coldchain')):return 'OTHER_TEMPERATURE_PURPOSE'
    return topic_rejection(row,request,question_topics)


class CanonicalReferenceRetriever:
    """Lazy immutable snapshot + BM25; structured answers bypass heavy models."""
    def __init__(self,corpus,views,supplement=None):
        self.corpus,self.views=Path(corpus),Path(views)
        self.supplement=supplement

    def search(self,request,limit=6,*,include_candidates=False):
        started=time.perf_counter()
        check_request(request)
        intents=topics(request.question)
        with _CACHE_LOCK:
            fingerprint=_fingerprint(self.corpus,self.views)
            tables,manifest=_load(str(self.corpus),str(self.views),fingerprint)
            stage_context=(reference_stage_context(request,_load_stage_records(str(self.corpus),fingerprint))
                if request.crop_age_days is not None or request.observed_true_leaves is not None or request.observed_height_cm is not None else None)
        stage=effective_stage(request,stage_context)
        groups=set().union(*(TOPIC_GROUPS.get(i,set()) for i in intents))
        care=set().union(*(CARE_TOPICS.get(i,set()) for i in intents))
        if 'FERTILIZATION' in intents:care.add('fertilization')
        if 'PEST' in intents:care.add('pest_disease')
        candidates=[];rejected={}
        for table,rows in tables.items():
            for row in rows:
                if row['crop_id']!=request.crop:continue
                group=row.get('condition_group') or row.get('care_group')
                if group not in (groups if table=='crop_growth_conditions' else care):continue
                if rejection:=scope_rejection(row,request,intents,stage_context=stage_context):
                    rejected[rejection]=rejected.get(rejection,0)+1;continue
                candidates.append((table,row))
        documents=[(r.get('value_text') or r.get('action') or '')+' '+str(r.get('variable') or r.get('practice_type'))
                   for _,r in candidates]
        scores=BM25(documents).score(request.question) if documents else []
        # Rank inside each requested group, so one topic cannot crowd out another.
        buckets={}
        for (table,row),score in zip(candidates,scores):
            group=row.get('condition_group') or row.get('care_group')
            if 'HARVEST' in intents and harvest_criterion(row):group='harvest_criteria'
            reference=row.get('interpretation','').startswith('SOURCE_REFERENCE')
            values=parse(row.get('reported_value_json'),{})
            numeric=any(values.get(k) is not None for k in ('min','max','value_min','value_max','reference_value','value'))
            vietnamese=bool(re.search(r'[àáảãạăâđèéêìíòóôơùúưỳý]',row.get('value_text') or row.get('action') or ''))
            stage_match=source_stage(row)==stage if stage else True
            harvest_age='HARVEST' in intents and ('harvest' in (row.get('variable') or '')
                and age_origin(source_age_basis(row))==age_origin(request.age_basis) and request.age_basis is not None)
            explicit_system=('HARVEST' not in intents or request.production_system!='upland'
                             or str(row.get('production_system') or '').startswith('upland'))
            rank=(not source_conflict(row),stage_match,harvest_age,explicit_system,
                  reference,not bool(row.get('cultivar')),vietnamese,float(score),numeric)
            buckets.setdefault(group,[]).append((rank,table,row))
        selected=[];seen=set()
        # A care question leads with the appropriate action, then its supporting
        # conditions. An age/readiness question leads with the growth reference.
        group_order=sorted(buckets,key=lambda group:(0 if group in care else 1) if set(intents)&{'WATER','FERTILIZATION','RAIN','WIND'}
            else (0 if group in groups else 1 if group=='harvest_criteria' else 2))
        for depth in range(2):
            for group in group_order:
                if group=='harvest_criteria' and depth>0:continue
                bucket=buckets[group]
                ranked=sorted(bucket,key=lambda x:(x[0],x[2]['view_row_id']),reverse=True)
                unique=[];local=set()
                for item in ranked:
                    identity=(item[2]['evidence_id'],item[2].get('variable') or item[2].get('practice_type'))
                    if identity not in local:unique.append(item);local.add(identity)
                if depth>=len(unique):continue
                _,table,row=unique[depth]
                key=(row['evidence_id'],row.get('value_text') or row.get('action'))
                if key in seen:continue
                claim=deepcopy(row)|{'view':table}
                if (stage_context or {}).get('applied_to_retrieval'):
                    relation=('CROP_GENERAL' if source_stage(row)=='GENERAL' else
                        'SAME_ASSERTION_REFERENCE' if set(row['fact_ids'])&set(stage_context['fact_ids']) else 'STAGE_LABEL_REFERENCE_ONLY')
                    claim['stage_linkage']=dict(relation=relation,stage_fact_ids=stage_context['fact_ids'],
                        source_fact_ids=row['fact_ids'],reviewed_cross_source_equivalence=False,runtime_eligible=False)
                selected.append(claim);seen.add(key)
                if len(selected)>=limit:break
            if len(selected)>=limit:break
        gaps=condition_gaps(request,selected,intents)
        supplemental=[]
        supplement_status='NOT_NEEDED' if selected else 'NOT_CONFIGURED'
        supplement_status='NOT_CONFIGURED_FOR_GAP' if gaps and self.supplement is None else supplement_status
        plan=question_plan(request.question)
        if (not selected or gaps) and self.supplement and not plan['clarification_fields'] and not set(intents)&{'GENERAL','WORK_PLAN','WEATHER'}:
            try:
                supplemental=self.supplement(request,intents,limit)
                supplement_status='RESEARCH_CONTEXT_ONLY' if supplemental else 'NO_COMPATIBLE_CONTEXT'
            except Exception as error:
                supplement_status='UNAVAILABLE_'+type(error).__name__
        answered_groups={r.get('condition_group') or r.get('care_group') for r in selected}
        missing_topics=[topic for topic in intents if not (TOPIC_GROUPS.get(topic,set())|CARE_TOPICS.get(topic,set())|
            ({'fertilization'} if topic=='FERTILIZATION' else {'pest_disease'} if topic=='PEST' else set()))&answered_groups]
        numeric_gaps=[topic for topic in ('TEMPERATURE','HUMIDITY') if topic in intents
            and topic not in missing_topics and not any(
                r.get('condition_group') in TOPIC_GROUPS[topic] and re.search(r'\d+[^\n]{0,12}(?:°C|ºC|oC|%|degC)',display_statement(r))
                for r in selected)]
        return {**({'eligible_candidates':[deepcopy(row)|{'view':table} for table,row in candidates]} if include_candidates else {}),
                'claims':selected,'supplemental_contexts':supplemental,'topics':list(intents),'crop_id':request.crop,
                **({'clarification_fields':plan['clarification_fields']} if plan['clarification_fields'] else {}),
                **({'stage_context':stage_context,'effective_stage':stage} if stage_context is not None else {}),
                'question':request.question,'requested_stage':requested_stage(request),'missing_topics':missing_topics,
                'request_age_days':request.crop_age_days,'request_age_basis':request.age_basis,
                'request_planting_method':request.planting_method,
                'numeric_gap_topics':numeric_gaps,
                'condition_gaps':gaps,
                'stage_specific_available':any(source_stage(r)==requested_stage(request) for r in selected) if requested_stage(request) else None,
                'canonical_manifest_sha256':manifest,'rejected':rejected,
                'retrieval_seconds':time.perf_counter()-started,'model_used':bool(getattr(self.supplement,'model_used',supplemental)) if supplement_status not in {'NOT_NEEDED','NOT_CONFIGURED','NOT_CONFIGURED_FOR_GAP'} else False,
                'model_timings':getattr(self.supplement,'last_timings',{}) if supplement_status not in {'NOT_NEEDED','NOT_CONFIGURED','NOT_CONFIGURED_FOR_GAP'} else {},
                'mode':'reference','runtime_eligible':False,'supplement_status':supplement_status}


def display_statement(row):
    """Repair only degree-glyph OCR that a typed canonical value confirms.

    Keep the verbatim original in the claim packet. Never guess a missing bound.
    """
    text=(row.get('value_text') or row.get('action') or row['source_statement']).strip()
    values=parse(row.get('reported_value_json'),{})
    context=parse(row.get('context_json'),{})
    numbers=set()
    for value in [values,*context.get('environment_references',[])]:
        if not str(value.get('unit') or '').startswith(('degC','°C','C','degreeC')):continue
        for key in ('min','max','value_min','value_max','reference_value'):
            number=value.get(key)
            if isinstance(number,(int,float)) and not isinstance(number,bool):numbers.add(f'{number:g}')
        if isinstance(value.get('value'),list):
            numbers.update(f'{n:g}' for n in value['value'] if isinstance(n,(int,float)) and not isinstance(n,bool))
    for number in sorted(numbers,key=len,reverse=True):
        text=re.sub(r'(?<![\d.])'+re.escape(number)+r'0\s*C\b',number+' °C',text)
    text=re.sub(r'(?<=\d)\s*[oº]\s*C\b',' °C',text)
    return text


def vietnamese_statement(row):
    """Reviewed full-sentence translations, with literal source numbers/units.

    No model translation, unit/age conversion or threshold extraction. Unmatched
    text stays verbatim; the original remains in the immutable claim packet.
    """
    # The reviewed care projection of this passage dropped its leaf-count
    # boundary. Render the original Vietnamese evidence rather than infer that
    # boundary from DAS or silently apply the abbreviated action to older crops.
    # Exact matching deliberately leaves other passages/projections untouched.
    scoped_cover_quote=('Đối với các loại rau gieo hạt trực tiếp như cải ngọt, cải xanh...: '
        'Che nilon trắng trong giai đoạn từ khi gieo hạt tới khi cây có 4-5 lá thật, '
        'khi tưới thì thu cuốn nilon trắng lại và tưới nhẹ qua lớp lưới trắng.')
    if row.get('source_statement')==scoped_cover_quote:
        return scoped_cover_quote
    if (row.get('variable')=='soil_moisture_reference'
            and row.get('source_statement')=='Độ ẩm đất thích hợp 70 - 85%.'
            and parse(row.get('reported_value_json'),{}).get('unit')=='percent; denominator and measurement method unspecified'):
        return ('Nguồn ghi độ ẩm đất 70 - 85%, nhưng chưa nêu cơ sở tính phần trăm hoặc cách đo. '
                'Đây không phải độ ẩm không khí và chưa đủ để tính lượng nước tưới.')
    if (row.get('variable')=='moisture_unspecified'
            and row.get('source_statement')=='Cải cúc là cây ưa ẩm, độ ẩm thích hợp cho cây sinh trưởng, phát triển khoảng 70- 80%.'
            and parse(row.get('reported_value_json'),{}).get('unit')=='percent_unspecified'):
        return ('Nguồn ghi cải cúc ưa ẩm và nêu mức 70- 80%, nhưng chưa xác định là độ ẩm không khí hay đất, '
                'cũng chưa rõ cơ sở tính phần trăm. Chưa dùng mức này làm ngưỡng tưới hoặc đối chiếu dự báo.')
    text=display_statement(row)
    flat=' '.join(text.split())
    translations={
        'Cây rau diếp, xà lách yêu cầu thời gian chiếu sáng ngày 10-12 giờ/ngày để câyo sinh trưởng và phát triển tốt và cho năng suất cao.':
        'Nguồn nêu xà lách cần thời gian chiếu sáng 10-12 giờ/ngày để sinh trưởng, phát triển và cho năng suất cao.',
        'Both high temperatures (70 to 80 degrees F) and dry soil can trigger plants to bolt and flower, turning the leaves bitter and stopping leaf production.':
        'Nhiệt độ cao (70 đến 80 °F) cùng với đất khô có thể khiến cây vươn ngồng, ra hoa, làm lá đắng và ngừng cho lá.',
        'Planting: Sow leaf or butterhead types as soon as soil can be worked in the spring, or in late summer. Crisphead and cos (Romain) types may be transplanted in early spring and fall. Tolerates partial shade (4-6 hours of direct light/day) but grows well with full sun in spring and fall. Baby leaf lettuce can be grown entirely in indirect light in summer.':
        'Trong khí hậu của nguồn, xà lách lá hoặc xà lách búp mềm được gieo khi có thể làm đất vào mùa xuân, hoặc cuối hè; dạng cuốn giòn và cos (Romain) có thể cấy đầu xuân và mùa thu. Cây chịu bóng một phần (4-6 giờ ánh sáng trực tiếp/ngày), nhưng phát triển tốt dưới nắng đầy đủ vào xuân và thu. Xà lách thu lá non có thể trồng hoàn toàn dưới ánh sáng gián tiếp vào mùa hè.',
        'The evapotranspiration increases fast, from 2–3 mm/day in the first weeks to 6–8 mm for a full-grown crop.':
        'Lượng bốc thoát hơi nước tăng nhanh: từ 2–3 mm/ngày trong những tuần đầu lên 6–8 mm khi cây trưởng thành. Nguồn không ghi rõ khoảng tính của mức 6–8 mm; đây không phải lượng tưới đã xác định cho ruộng.',
        'Water spinach responds well at optimal temperature of 20-30 °C.':
        'Nguồn nêu rau muống sinh trưởng thuận lợi ở nhiệt độ 20-30 °C.',
        'If leafy harvest is the goal, grow cilantro in a cool or semi-shaded location during the warm season. The herb grows best from direct seeding or from starts, though its long taproot makes transplanting difficult.':
        'Nếu trồng ngò để lấy lá, nguồn gợi ý nơi mát hoặc có bóng râm một phần vào mùa nóng. Có thể gieo trực tiếp hoặc dùng cây giống; rễ cọc dài khiến việc cấy khó khăn.',
        'Light Preference Full Sun, Semi-Shade Water Preference Moderate Water Plant Growth Rate Fast':
        'Cây ưa nắng đầy đủ hoặc bóng râm một phần, nhu cầu nước vừa phải và sinh trưởng nhanh theo mô tả của nguồn.',
        'It suffers from very wet conditions or heavy rainfall.':
        'Cây bị ảnh hưởng bất lợi khi quá ẩm ướt hoặc mưa lớn.',
        'Harvest the leaves before flowering, as they quickly wither after flowering. Remove the immature inflorescence stalk to prolong the harvest period.':
        'Thu lá trước khi cây ra hoa vì lá nhanh héo sau ra hoa. Nguồn hướng dẫn bỏ cuống cụm hoa còn non để kéo dài thời gian thu.',
        'Seedlings can be harvested 4-5 weeks from sowing when they are 5-10 cm tall. They can be pulled, or cut several times over a period of about one month. Alternatively, plants are harvested when they are vegetatively mature (15-25 cm high at 6-8 weeks from sowing) and either pulled or harvested by repeated cuttings over a 3-month period.':
        'Nguồn mô tả hai cách thu riêng:\n'
        '– Thu cây non: sau 4-5 tuần từ gieo, khi cao 5-10 cm; nhổ cả cây hoặc cắt nhiều lần trong khoảng một tháng.\n'
        '– Thu cây đã phát triển thân lá: ở 6-8 tuần từ gieo, khi cao 15-25 cm; nhổ cả cây hoặc cắt nhiều lần trong khoảng 3 tháng.',
        'avoid bolting in dry season and physical leaf damage':
        'Tránh để cây vươn ngồng trong mùa khô và tránh làm tổn thương lá.',
        'It tolerates very high rainfall, but not frost. It prefers full sun but where summer temperatures are very high, it is sometimes grown as a ground cover beneath climbing plants. Water spinach should be sheltered from strong winds.':
        'Cây chịu được mưa rất lớn nhưng không chịu được sương giá. Cây ưa nắng đầy đủ; ở nơi mùa hè rất nóng, nguồn mô tả cách trồng làm cây phủ mặt đất dưới cây leo. Nguồn khuyến nghị che chắn cây khỏi gió mạnh.',
        'Pick fresh leaves any time after the plants are about 6 inches tall but before they bolt (the leaves may develop a disagreeable flavor at this stage). Removing the older, outside leaves will encourage the plant to produce new leaves, but the younger leaves have more intense flavor.':
        'Theo nguồn, có thể hái lá tươi khi cây cao khoảng 6 inch và trước khi vươn ngồng; khi vươn ngồng, lá có thể có vị khó chịu. Hái các lá già phía ngoài giúp cây ra lá mới; lá non có hương vị đậm hơn.',
        'Leaves can be harvested either by removing individual baby leaves (2 to 3 inches long) for a continuous harvest or by cutting the whole plant at or above the soil surface.':
        'Với cách thu lá non (baby leaf), nguồn mô tả hái từng lá dài 2 đến 3 inch để thu liên tục, hoặc cắt cả cây tại hay phía trên mặt đất.'}
    if flat in translations:return translations[flat]
    span=r'([0-9]+(?:\s*(?:to|–|—|-)\s*[0-9]+)?)'
    def interval(text):return re.sub(r'\s+to\s+',' đến ',text)
    patterns=[
        (r'Harvesting may start ([0-9–— ()-]+) days after sowing\.',
         lambda m:f'Nguồn ghi có thể bắt đầu thu sau {m[1]} ngày tính từ gieo; giữ nguyên cách ghi khoảng tuổi của nguồn.'),
        (r'Once-over harvest of direct sown plants takes place ([0-9–— -]+) days after sowing\.',
         lambda m:f'Với cây gieo trực tiếp và thu một lần, nguồn nêu thời điểm thu {m[1]} ngày sau gieo.'),
        (r'leaf lettuce is ready '+span+r' days after seeding and '+span+r' days after transplanting\.',
         lambda m:f'Với xà lách ăn lá, nguồn nêu thời điểm thu {interval(m[1])} ngày sau gieo hoặc {interval(m[2])} ngày sau cấy. Hai mốc này có điểm bắt đầu khác nhau.'),
        (r'Upland cultivation\. Harvest takes place from '+span+r' days after sowing\. In Thailand, Malaysia, Singapore, Taiwan and China, uprooting the plants '+span+r' days after sowing is common practice\. The stems of these seedlings are big and tender but crisp\. Ratooning is only practised in home gardens\.',
         lambda m:f'Với rau muống trồng cạn, nguồn nêu thời điểm thu {interval(m[1])} ngày sau gieo. Tại Thái Lan, Malaysia, Singapore, Đài Loan và Trung Quốc, nguồn mô tả cách nhổ cả cây vào {interval(m[2])} ngày sau gieo; thân cây lúc này to, non nhưng giòn. Thu tái sinh chỉ được nguồn mô tả trong vườn hộ.'),
        (r'Under good conditions plants grow rapidly and leaves are harvestable after ([0-9]+) weeks when plants have developed ([0-9–— -]+) fully expanded leaves\.?',
         lambda m:f'Trong điều kiện tốt của nguồn, cây phát triển nhanh và có thể thu lá sau {m[1]} tuần khi có {m[2]} lá đã mở hoàn toàn. Giữ nguyên đơn vị tuần của nguồn.')]
    for pattern,render in patterns:
        match=re.fullmatch(pattern,flat)
        if match:return render(match)
    return text


def scope_clarification(request,error):
    """Explain a rejected comparison without silently changing its age origin."""
    reason=str(error).lower()
    if 'maize' in reason:
        return 'Trong hệ thống này, ngò rí là Coriandrum sativum; ngô Zea mays là loài khác, ngoài phạm vi năm cây đang hỗ trợ. Hãy xác nhận bạn đang hỏi ngò rí hay ngô.'
    text=fold(request.question)
    if 'age' in reason and re.search(r'sau gieo|\bdas\b|after sowing',text) and re.search(r'sau cay|sau trong|\bdat\b|after transplant',text):
        return 'Không thể coi tuổi sau cấy (DAT) là tuổi sau gieo (DAS). DAS tính từ ngày gieo; DAT tính từ ngày cấy. Muốn biết tuổi sau gieo của cây đã cấy, cần ngày gieo hoặc tuổi cây con khi cấy; không tự cộng một số ngày mặc định. Mốc tuổi đang nhập chưa đủ để kết luận cây đã thu hoạch được.'
    if 'age' in reason:return 'Mốc tuổi hoặc số ngày trong câu hỏi chưa khớp thông tin cây đang nhập. Cần xác nhận đang tính từ ngày gieo, ngày cấy hay lần cắt trước; không tự đổi giữa các mốc này.'
    return 'Cần thống nhất đúng loài cây, mốc tuổi và hệ trồng cạn trong câu hỏi.'


def reference_note(text,topics=()):
    """Reviewed display translations only; unknown restrictions stay verbatim.

    Original metadata remains in the retrieval packet/trace. Never summarise an
    unseen restriction with a generic disclaimer or infer a new field threshold.
    """
    translations={
        'QTSX25 Brassica juncea cai canh, source lists VA.54/cai mo. Upland leaf production in Hung Yen; local Hoai Nhon transfer unvalidated.':
            'Cải xanh (cải canh) trồng cạn lấy lá ở Hưng Yên; quy trình nêu giống VA.54/cải mỡ, chưa kiểm chứng áp dụng tại Hoài Nhơn.',
        'Leaf lettuce theo extension North Carolina; không có DAS/DAT hoặc stage.':
            'Xà lách ăn lá theo hướng dẫn tại Bắc Carolina; chưa có tuổi sau gieo, sau cấy hoặc giai đoạn cụ thể.',
        'Nguồn Hoa Kỳ; soil dry không suy ra từ forecast, giống/mùa Việt Nam khác.':
            'Tham khảo tại Hoa Kỳ; không suy tình trạng khô của ruộng chỉ từ dự báo, giống và mùa vụ tại Việt Nam có thể khác.',
        'Same QTSX25 sectionIII.1 says20–30DAS butVI says20–35DAS. Preserve conflict and both locators; neither defines biological stage interval.':
            'Các mốc tuổi trong cùng quy trình chưa thống nhất: mục III.1 ghi 20–30 ngày sau gieo, mục VI ghi 20–35 ngày sau gieo. Giữ cả hai vị trí đối chiếu; không dùng chúng làm ranh giới giai đoạn sinh học.',
        'Rau muống theo bài kỹ thuật Ấn Độ, scope trồng cạn được nguồn xác định; không có DAS/DAT.':
            'Rau muống trồng cạn trong hướng dẫn tại Ấn Độ; chưa có tuổi tính từ gieo hoặc cấy.',
        'Rau muống cạn theo nguồn kỹ thuật Ấn Độ; không có DAS/DAT hoặc stage.':
            'Rau muống trồng cạn trong hướng dẫn tại Ấn Độ; chưa có tuổi sau gieo, sau cấy hoặc giai đoạn cụ thể.',
        'Rau muống theo quy trình Đà Nẵng; không có DAS/DAT hoặc stage.':
            'Rau muống trong quy trình Đà Nẵng; chưa có tuổi sau gieo, sau cấy hoặc giai đoạn cụ thể.',
        'Mùa mưa không được xác lập bằng forecast ngày và không có loại bệnh cụ thể.':
            'Dự báo của một ngày chưa xác nhận địa phương đang trong mùa mưa và không xác định cây mắc bệnh gì.',
        'Không suy có hoa hoặc đến tuổi thu chỉ từ forecast hoặc tuổi.':
            'Không kết luận cây đã có hoa hoặc thu hoạch được chỉ từ dự báo hay số ngày tuổi.',
        'Không ấn định lượng tưới chỉ từ forecast.':
            'Không xác định lượng nước tưới chỉ từ dự báo thời tiết.',
        'Quy trình Hưng Yên, canh tác upland, mốc ngày sau gieo':
            'Quy trình Hưng Yên cho trồng cạn; tuổi tính từ ngày gieo.',
        'Nguồn nêu 15–20 °C nhưng không định nghĩa thống kê nhiệt và thời gian phơi nhiễm; không so trực tiếp với forecast giờ.':
            'Khoảng 15–20 °C chưa nêu cách tính nhiệt độ và thời gian cây tiếp xúc; chưa đủ để đối chiếu trực tiếp từng giờ dự báo.',
        'Review agronomic transfer and reuse rights before publication; no dosage implied.':
            'Cần kiểm chứng khả năng áp dụng tại địa phương và quyền tái sử dụng trước khi công bố; nguồn này không xác lập liều dùng.',
        'Source observation only; cultivar and local transfer require review; not a stage interval.':
            'Đây là quan sát trong nguồn, không phải khoảng tuổi của một giai đoạn; cần đối chiếu giống và khả năng áp dụng tại địa phương.',
        'Conditional source reference only, not a universal stage duration. No local calibration, automatic rights grant, inferred intervals or DAS/DAT/DAC conversion.':
            'Chỉ tham khảo trong điều kiện nguồn, không phải thời lượng giai đoạn chung. Chưa hiệu chuẩn tại địa phương hay xác nhận quyền tái sử dụng; không tự suy khoảng tuổi hoặc đổi giữa tuổi sau gieo, sau cấy và sau cắt.',
        'Confirm upland leaf/tender-shoot water spinach and actual field conditions.':
            'Xác nhận rau muống trồng cạn lấy lá/ngọn non và điều kiện thực tế tại ruộng.',
        'Do not infer field condition, disease or fertilizer/water amount from forecast.':
            'Không suy tình trạng ruộng, bệnh hoặc lượng phân/nước cần dùng chỉ từ dự báo.',
        'Coriandrum sativum, upland leaf production, Hưng Yên source context; local transfer pending':
            'Ngò rí trồng cạn lấy lá theo nguồn Hưng Yên; chưa kiểm chứng áp dụng tại địa phương.',
        'Outdoor upland leaf coriander in Hưng Yên; Hoài Nhơn transfer pending':
            'Ngò rí lấy lá trồng cạn ngoài trời theo nguồn Hưng Yên; chưa kiểm chứng áp dụng tại Hoài Nhơn.',
        'No numeric temperature, statistic, exposure period, cultivar calibration or forecast-comparison threshold. Does not establish flowering at 15 DAS.':
            'Nguồn chỉ mô tả định tính, chưa có khoảng nhiệt độ, cách tính, thời gian tiếp xúc hay hiệu chuẩn theo giống để đối chiếu dự báo. Không suy cây đã ra hoa chỉ từ tuổi sau gieo.',
        'No PAR, radiation dose, sunshine duration or shade percentage. Does not support an automatic shading threshold.':
            'Nguồn không có bức xạ quang hợp, lượng bức xạ, thời gian nắng hoặc tỷ lệ che; chưa đủ để xác lập ngưỡng che nắng tự động.',
        'Mâu thuẫn với mục III p.211 (30–50 DAS); không hợp nhất hai khoảng hoặc dùng cho cải canh.':
            'Mốc này mâu thuẫn với mục III, trang 211 (30–50 ngày sau gieo); giữ riêng hai khoảng, không hợp nhất hoặc áp dụng cho cải canh.',
        'Độ ẩm không định nghĩa là RH không khí, độ ẩm đất, % đồng ruộng hay đại lượng khác; không nhập thành RH/weather threshold.':
            'Nguồn chưa xác định đây là độ ẩm không khí, độ ẩm đất, phần trăm sức chứa ẩm đồng ruộng hay đại lượng khác; không dùng làm ngưỡng đối chiếu thời tiết.',
    }
    for crop,name in NAMES.items():
        translations[crop+'; upland; source conditions only']=f'{name.capitalize()} trồng cạn; chỉ tham khảo trong điều kiện nguồn.'
    leaf_prefix='Edible leaf production; cultivar and local Hoai Nhon applicability unvalidated. '
    for suffix,scope in {
        'Exclude seed/oil/ornamental production.':'Không áp dụng cho trồng lấy hạt, tinh dầu hoặc làm cảnh.',
        'Leaf lettuce only; exclude cupping/heading.':'Chỉ áp dụng cho xà lách ăn lá, không áp dụng cho dạng cuốn/búp.',
        'Upland only; exclude aquatic water spinach.':'Chỉ áp dụng trồng cạn, không áp dụng rau muống thủy sinh.',
    }.items():
        translations[leaf_prefix+suffix]='Rau ăn lá; chưa kiểm chứng theo giống và điều kiện Hoài Nhơn. '+scope
    # These two long source-review logs have reviewed display summaries bound
    # to their complete original bytes. An edited log falls back to verbatim.
    review_summaries={
        '742ee1bf658d15ad1918e8a9211f981ee26f5851d644fe0593c4ae4cd90c4752':
            'Đây là tài liệu tập huấn rau miền Bắc, không phải thí nghiệm xà lách. Các ví dụ và mốc trong tài liệu không tự xác lập lịch bón/tưới, tuổi cây hay ngưỡng thời tiết cho ruộng này; quy định cũ cần kiểm tra hiệu lực. '
            'Nước giếng sau ngập cần kiểm tra hoặc có nguồn thay thế phù hợp; dự báo không chẩn đoán ô nhiễm. Không tự dùng nội dung về clo để chỉ định sản phẩm, liều hay xử lý nước. Chưa xác nhận áp dụng tại Gia Lai hoặc quyền tái sử dụng.',
        '12eaa0ba616ef87b458389d9efd29dbac09221c8c63b35b832ff9cf1fb161eda':
            'Hướng dẫn sau ngập của Lâm Đồng chỉ xét rau chưa đến kỳ thu, đã quan sát ngập dưới 48 giờ và còn xanh, có thể phục hồi sau rút nước; không phải ngưỡng chịu ngập đã đo. '
            'Mưa dự báo không xác nhận ruộng ngập hoặc rau an toàn để ăn/bán. Không tự áp dụng hóa chất, liều, cải tạo đất, khử trùng ống tưới hay lịch tưới từ tài liệu; cần kiểm tra pháp lý, an toàn thực phẩm và khả năng áp dụng tại Gia Lai. Các mốc phơi thuộc bối cảnh khác nhau, không dùng thay nhau; năm xuất bản và quyền tái sử dụng chưa được xác nhận.',
    }
    fingerprint=hashlib.sha256(text.encode('utf-8')).hexdigest()
    # This exact document review covers both fertilizer and water. In a
    # fertilizer-only answer, water-treatment warnings describe an unselected
    # topic, not a condition of the cited organic-fertilizer practice. The full
    # review stays in source_review_notes; unfamiliar/edited logs stay verbatim.
    if fingerprint=='742ee1bf658d15ad1918e8a9211f981ee26f5851d644fe0593c4ae4cd90c4752' and set(topics)=={'FERTILIZATION'}:
        return ('Đây là tài liệu tập huấn rau miền Bắc, không phải thí nghiệm xà lách. '
                'Các ví dụ và mốc trong tài liệu không tự xác lập lịch bón, tuổi cây hay ngưỡng thời tiết cho ruộng này; '
                'quy định cũ cần kiểm tra hiệu lực. Chưa xác nhận áp dụng tại Gia Lai hoặc quyền tái sử dụng.')
    return translations.get(text,review_summaries.get(fingerprint,text))


def reference_sections(packet,request):
    """Render source-bound text/reviewed translations; never combine ranges."""
    from app.services.agronomy.presentation import locator_text,farmer_wording
    statements=[];sources=[];notes=[];claim_keys=[];review_notes=[]
    unknown_harvest_origin='Một số mốc tuổi trong nguồn chưa xác định rõ tính từ gieo hay từ trồng/cấy; không coi các mốc này tương đương tuổi đã nhập.'
    # Different harvest modes/age origins and fertilizer schedules are not a
    # single recipe. Keep each claim's existing limitations beside that claim,
    # rather than leaving a detached pool of restrictions at the answer's end.
    source_bound_conditions=bool(set(packet['topics']) & {'HARVEST','FERTILIZATION','WATER'})
    for row in packet['claims']:
        note_start=len(notes)
        evidence=row['evidence_id']
        number=next((i+1 for i,s in enumerate(sources) if s['evidence_id']==evidence),None)
        if number is None:
            sources.append({'source_id':row['source_id'],'source_version_id':row['source_version_id'],
                'evidence_id':evidence,'fact_ids':list(row['fact_ids']),'title':row['source_title'],
                'source_url':row['source_url'],'locator':parse(row['source_locator_json'],{}),
                'page_or_section':locator_text(parse(row['source_locator_json'],{})),
                'verification_status':('EXACT_SPAN_REVIEWED_WORK_REFERENCE' if row.get('reference_projection')=='REVIEWED_WORK_NOT_CANONICAL_FACT' else 'CANONICAL_SOURCE_BOUND_REFERENCE'),'reference_eligible':True,
                'source_excerpt':row['source_statement'],
                'rights_status':row['rights_status']})
            number=len(sources)
        else:
            sources[number-1]['fact_ids']=list(dict.fromkeys([*sources[number-1]['fact_ids'],*row['fact_ids']]))
        text=farmer_wording(vietnamese_statement(row))
        # Bind contextual rendering to the saved packet so the strict renderer
        # validator and offline replay use exactly the same planting method.
        timing=care_timing_reference(row,SimpleNamespace(planting_method=packet.get('request_planting_method')))
        if timing and fold(timing) not in fold(text):
            notes.append('Mốc đối chiếu trong nguồn: '+timing.rstrip('.')+'.')
        context=row_context(row)
        scope=source_stage(row)
        stage_name={'GERMINATION':'nảy mầm','SEEDLING':'cây con','LEAF_DEVELOPMENT':'phát triển lá',
                    'HARVEST':'thu hoạch','REGROWTH':'tái sinh'}.get(scope,scope)
        qualifier='Điều kiện chung cho cây' if scope=='GENERAL' else 'Giai đoạn/phạm vi: '+stage_name
        if care_source_role(row)=='NEWLY_PLANTED_SHADE_REFERENCE':
            qualifier+='; chỉ tham khảo cho cây mới trồng khi nắng nóng, nguồn không cho ngưỡng nhiệt độ kích hoạt'
        if row.get('stage_linkage',{}).get('relation')=='STAGE_LABEL_REFERENCE_ONLY':
            qualifier='Nguồn có cùng nhãn '+stage_name+'; chưa xác nhận tương đương giai đoạn giữa hai nguồn'
        if row.get('knowledge_type') in {'GROWTH_OBSERVATION','EXPERIMENTAL_RESPONSE','EXPERIMENTAL_CONDITION'}:
            qualifier='Quan sát/điều kiện trong nguồn, không phải khoảng tối ưu'
        if row.get('cultivar'):
            cultivar=str(row['cultivar'])
            cultivar={'unspecified; mixed leafy-crop group':'chưa xác định; nguồn chung cho nhóm rau ăn lá'}.get(cultivar,cultivar)
            qualifier+='; giống: '+cultivar
        if row.get('system_applicability')=='UPLAND_APPLICABILITY_UNRESOLVED':
            qualifier+='; nguồn chung cho loài, chưa xác nhận áp dụng riêng cho trồng cạn'
        elif row.get('production_system') and row['production_system']!='upland':
            system=str(row['production_system'])
            system={
                'fieldleafvegetables':'rau ăn lá ngoài đồng',
                'Vietnam2014teaching reference;explicit covered/open/sprout modes,not replicatedcroptrial':'tài liệu giảng dạy Việt Nam 2014; gồm có mái che, ngoài trời và rau mầm; không phải thí nghiệm lặp lại riêng cây',
                'Chapter-specific source production system, not locally calibrated':'hệ trồng của từng chương hướng dẫn; chưa kiểm chứng tại địa phương',
                'Outdoor source guidance; leaf/seed goals separated':'ngoài trời; tách riêng mục tiêu lấy lá và lấy hạt',
                'Original Vietnam extension context; no assumed local field calibration':'hướng dẫn khuyến nông Việt Nam; chưa mặc định áp dụng đúng tại ruộng địa phương',
                'upland leafy-Brassica group':'nhóm rau cải ăn lá trồng cạn',
                'Tropical Africa/monograph source reference; cultivation/type clauses retained':'tham khảo tại châu Phi nhiệt đới; giữ nguyên điều kiện về dạng cây và cách trồng',
                'gardenleafcilantro':'ngò rí lấy lá trong vườn',
                'vegetableGlebioniscoronaria':'cải cúc làm rau',
                'vegetabletangho;pullingorrepeatedcutting':'cải cúc làm rau; nhổ cả cây hoặc cắt nhiều lần',
            }.get(system,system)
            if system.startswith('upland;uprooting'):system='trồng cạn; thu bằng cách nhổ cả cây'
            elif system.startswith(('US home/extension','US extension/home-garden')):
                system='tham khảo khuyến nông/vườn hộ Hoa Kỳ; chưa kiểm chứng áp dụng tại Gia Lai'
            qualifier+='; hệ/phạm vi: '+system
        # Display the already recorded cultivar group before its harvest range;
        # do not make readers assign conflicting ranges from detached footnotes.
        group=context.get('citation_locator',{}).get('cultivar_group')
        if 'HARVEST' in packet['topics'] and group in {'cai_canh','cai_be'}:
            text={'cai_canh':'Tham khảo cải canh: ','cai_be':'Tham khảo cải bẹ: '}[group]+text
        statements.append(f'{text.strip()} [{number}] ({qualifier}.)')
        claim_keys.append(row['view_row_id'])
        if row.get('age_basis'):
            basis={'DAS':'ngày sau gieo (DAS)','DAT':'ngày sau cấy (DAT)','DAC':'ngày sau cắt (DAC)',
                   'WEEKS_AFTER_SOWING':'tuần sau gieo'}.get(row['age_basis'],row['age_basis'])
            notes.append('Mốc tuổi nguồn: '+basis+'; không đổi sang mốc tuổi khác hoặc tự gán khoảng giai đoạn.')
        for key in ('applicability','limitations'):
            value=context.get(key)
            if isinstance(value,str) and value:
                # Only known, redundant review metadata moves out of prose.
                # Agronomic preconditions/restrictions below are never hidden.
                audit_only=value in {
                    'Review agronomic transfer and reuse rights before publication; no dosage implied.',
                    'Conditional source reference only, not a universal stage duration. No local calibration, automatic rights grant, inferred intervals or DAS/DAT/DAC conversion.',
                    *[crop+'; upland; source conditions only' for crop in NAMES],
                }
                if audit_only:review_notes.append({'view_row_id':row['view_row_id'],'field':key,'text':value})
                else:
                    rendered_note=reference_note(value,packet['topics'])
                    notes.append(rendered_note)
                    # Keep the complete source-review log in the typed trace.
                    # The public summary still carries all actionable limits.
                    if len(value)>600:
                        review_notes.append({'view_row_id':row['view_row_id'],'field':key,'text':value,
                            'display_summary':rendered_note})
        for key in ('preconditions_json','restrictions_json'):
            value=parse(row.get(key))
            if value:notes.append(('Điều kiện nguồn: ' if key=='preconditions_json' else 'Hạn chế nguồn: ')+('; '.join(reference_note(v) for v in value) if isinstance(value,list) else reference_note(str(value))))
        if ('HARVEST' in packet['topics'] and not source_age_basis(row)
                and re.search(r'\d+.*(?:ngày|days)',display_statement(row))):
            notes.append(unknown_harvest_origin)
        if source_bound_conditions and len(notes)>note_start:
            attached=list(dict.fromkeys(notes[note_start:]))
            statements[-1]+='\n\nPhạm vi và điều kiện của ['+str(number)+']:\n'+'\n'.join('– '+note for note in attached)
            del notes[note_start:]
    # The same evidence can have multiple view projections of one action.
    # Consolidate only an identical action, citation number and scope; retain
    # all claim IDs and the union of exact condition lines. Different actions,
    # sources or qualifiers never merge, even when their URLs are the same.
    bound={};consolidated=[]
    for statement in statements:
        head,separator,tail=statement.partition('\n\nPhạm vi và điều kiện của [')
        if head not in bound:
            bound[head]=len(consolidated);consolidated.append(statement);continue
        index=bound[head];prior=consolidated[index]
        old_head,old_separator,old_tail=prior.partition('\n\nPhạm vi và điều kiện của [')
        if separator:
            new_title,_,new_lines=tail.partition('\n')
            if old_separator:
                old_title,_,old_lines=old_tail.partition('\n')
                if old_title!=new_title:
                    consolidated.append(statement);continue
                lines=list(dict.fromkeys([*old_lines.splitlines(),*new_lines.splitlines()]))
                consolidated[index]=head+'\n\nPhạm vi và điều kiện của ['+old_title+'\n'+'\n'.join(lines)
            else:consolidated[index]=statement
    statements=consolidated
    research_ids=[]
    for context in packet.get('supplemental_contexts',[]):
        # Quote eligible original context as research only. No translation,
        # threshold extraction or instruction is inferred from the passage.
        source_context=context.get('source_context',{})
        number=len(sources)+1
        sources.append({'source_id':context['source_id'],'source_version_id':context['source_version_id'],
            'evidence_id':context['chunk_id'],'fact_ids':[],
            'title':source_context.get('source_title') or source_context.get('study_title') or 'Ngữ cảnh nghiên cứu',
            'source_url':source_context.get('source_url'),'locator':context['locator'],
            'page_or_section':locator_text(context['locator']),
            'verification_status':'CANONICAL_ORIGINAL_RESEARCH_CONTEXT','reference_eligible':True,
            'rights_status':'EXISTING_RIGHTS_ELIGIBLE_INDEX_ONLY'})
        statements.append('Trích ngữ cảnh nghiên cứu, chưa đủ để kết luận điều kiện thích hợp hoặc lịch chăm sóc: '
                          +context['text'].strip()+f' [{number}]')
        research_ids.append(context['chunk_id'])
    topic_names={'TEMPERATURE':'nhiệt độ','HUMIDITY':'độ ẩm không khí','LIGHT':'ánh sáng/bức xạ',
                 'WATER':'nước/tưới','FERTILIZATION':'bón phân','PEST':'sâu bệnh','STAGE':'giai đoạn sinh trưởng',
                 'HARVEST':'thời điểm/tiêu chí thu hoạch','RAIN':'phòng tránh mưa','WIND':'phòng tránh gió',
                 'SPRAY':'điều kiện phun đúng sản phẩm/mục đích','WEATHER':'dự báo thời tiết',
                 'WORK_PLAN':'kế hoạch công việc cụ thể','GENERAL':'công việc cần hỗ trợ'}
    if packet.get('missing_topics') and not packet.get('condition_gaps'):
        notes.append('Chưa có dữ liệu phù hợp về '+', '.join(topic_names.get(t,t) for t in packet['missing_topics'])
                     +' cho cây/phạm vi đang hỏi; không tự điền số liệu.')
    if packet.get('numeric_gap_topics'):
        notes.append('Nguồn hiện có mới nêu định tính về '+', '.join(topic_names[t] for t in packet['numeric_gap_topics'])
                     +'; chưa có khoảng hoặc ngưỡng số phù hợp để trả lời chính xác bao nhiêu.')
    if packet.get('requested_stage') and not packet.get('stage_specific_available') and not packet.get('condition_gaps'):
        stage={'GERMINATION':'nảy mầm','SEEDLING':'cây con','LEAF_DEVELOPMENT':'phát triển lá',
               'HARVEST':'thu hoạch','REGROWTH':'tái sinh'}.get(packet['requested_stage'],packet['requested_stage'])
        notes.append('Chưa có dữ liệu riêng cho giai đoạn '+stage+'; các tham khảo chung không xác lập điều kiện riêng cho giai đoạn này.')
    caveat=None
    question=packet.get('question','')
    if purpose(question)=='LAB_PROTOCOL':
        caveat='Thông số sấy mẫu thuộc phương pháp xử lý mẫu; không dùng làm nhiệt độ sinh trưởng.'
    elif 'thuy sinh' in fold(question) and request.crop=='rau_muong':
        caveat='Không áp dụng nguyên thông số thủy sinh cho rau muống cạn; cần nguồn đúng hệ trồng.'
    elif re.search(r'thi nghiem|buong trong',fold(question)) and re.search(r'toi uu|chung minh',fold(question)):
        caveat='Điều kiện cố định trong thí nghiệm chưa chứng minh khoảng tối ưu ngoài đồng.'
    elif 'PEST' in packet['topics']:
        caveat='Chưa đủ căn cứ chẩn đoán để chọn thuốc, liều hoặc xác suất bệnh; cần quan sát và xác minh tại ruộng.'
        if plant_health_question(question):
            caveat='Chỉ dự báo thời tiết chưa đủ để xác định nguyên nhân cây bị hư hại. Cần quan sát triệu chứng và dấu vết tại ruộng trước khi kết luận.'
    if 'SPRAY' in packet['topics']:
        plan=question_plan(question)
        caveat=('Bạn định phun thuốc bảo vệ thực vật, phân bón lá hay nước? Cần biết chất và mục đích trước khi đối chiếu hướng dẫn phun.'
            if plan['spray_kind']=='unspecified' else
            'Việc so sánh mưa và gió không tự xác nhận được phép phun. Cần đối chiếu đúng sản phẩm, mục đích và hướng dẫn sử dụng trước khi chốt thao tác.')
    elif set(packet['topics'])&{'GENERAL','WORK_PLAN'}:
        caveat='Bạn muốn bố trí tưới, bón, gieo/cấy, thu hoạch hay công việc nào khác để đối chiếu đúng căn cứ?'
    if not statements and not packet.get('condition_gaps'):
        statements=['Chưa tìm được thông tin phù hợp đúng phạm vi câu hỏi trong dữ liệu hiện có.']
    if any(t in packet['topics'] for t in ('WATER','FERTILIZATION')):
        notes.append('Chưa xác định lượng hoặc số giờ tưới/bón từ các tham khảo này; cần căn cứ phù hợp trước khi chốt lịch.')
    readiness=None
    if 'HARVEST' in packet['topics']:
        if packet.get('request_age_days') is not None:
            basis=packet.get('request_age_basis')
            age_label={'DAS':'ngày sau gieo (DAS)','DAT':'ngày sau cấy (DAT)','DAC':'ngày sau cắt (DAC)'}.get(basis,'ngày (chưa rõ mốc)')
            readiness=f'Chưa thể kết luận cây đã sẵn sàng thu hoạch chỉ từ tuổi {packet["request_age_days"]} {age_label}. Cần đối chiếu giống/dạng rau, cách thu và dấu hiệu thực tế với nguồn dưới đây.'
        else:readiness='Cần xác nhận giống/dạng rau, mốc tuổi và cách thu trước khi đối chiếu thời điểm thu trong nguồn.'
        if any(source_conflict(r) for r in packet['claims']):
            readiness+=' Có mốc trong nguồn còn xung đột; chưa dùng mốc đó để quyết định thu.'
        # Unresolved age origins are attached to the affected claim above.
    gaps=packet.get('condition_gaps',[])
    gap_messages=[]
    for gap in gaps:
        variable='nhiệt độ' if gap['topic']=='TEMPERATURE' else 'độ ẩm không khí'
        stage={'GERMINATION':'nảy mầm','SEEDLING':'cây con','LEAF_DEVELOPMENT':'phát triển lá','REGROWTH':'tái sinh'}.get(gap['stage'],gap['stage'])
        scope=f' riêng cho giai đoạn {stage}' if stage else ''
        gap_messages.append(f'Chưa có khoảng {variable} thích hợp{scope} của {NAMES.get(request.crop,"cây đang hỏi")} trong dữ liệu hiện có.')
    if gap_messages:
        gap_messages.append('Các tham khảo chung hoặc trích đoạn nghiên cứu bên dưới không thay thế số liệu còn thiếu này.' if packet['claims'] or research_ids else 'Cần bổ sung nguồn đúng đại lượng và giai đoạn này.')
        caveat='\n'.join([*gap_messages,*([caveat] if caveat else [])])
    stage_note=None
    stage_context=packet.get('stage_context') or {}
    if stage_context.get('applied_to_retrieval'):
        numbers=[]
        for citation in stage_context.get('citations',[]):
            number=next((i+1 for i,s in enumerate(sources) if s['evidence_id']==citation['evidence_id']),None)
            if number is None:
                sources.append({k:citation.get(k) for k in ('source_id','source_version_id','evidence_id','source_url','locator','source_excerpt','rights_status')}|
                    dict(fact_ids=[citation['fact_id']],title=citation['source_title'],page_or_section=locator_text(citation.get('locator')),
                        verification_status='CANONICAL_SOURCE_BOUND_REFERENCE',reference_eligible=True))
                number=len(sources)
            else:
                sources[number-1]['fact_ids']=list(dict.fromkeys([*sources[number-1]['fact_ids'],citation['fact_id']]))
            if number not in numbers:numbers.append(number)
        refs=' '.join(f'[{n}]' for n in numbers)
        if refs:
            name=stage_context['stage_name_vi'].lower()
            if stage_context['resolution_status']=='STAGE_CONFIRMED':
                stage_note=f'Đối chiếu dấu hiệu hình thái đã cung cấp với nguồn: {name} {refs}.'
            else:
                basis={'DAS':'sau gieo','DAT':'sau cấy','DAC':'sau cắt'}.get(stage_context['age_basis'],stage_context['age_basis'])
                stage_note=f'Theo mốc tuổi trong nguồn, cây {stage_context["age_days"]} ngày {basis} được ước tính ở giai đoạn {name} {refs}; cần kiểm tra hình thái thực tế.'
            if 'rau cai broad crop group' in stage_context.get('source_crop_scopes',[]):
                stage_note+=' Nguồn mô tả chung nhóm rau cải, chưa xác nhận riêng cho ruộng này.'
    lead=statements[0] if statements else ''
    crop_name=NAMES.get(request.crop,'cây đang hỏi')
    if lead and not lead.startswith('Với ') and fold(crop_name) not in fold(lead.split('\n\nPhạm vi và điều kiện của [',1)[0]):
        lead=f'Với {crop_name}, '+lead
    lead=re.sub(r', (Kiểm tra|Theo dõi|Duy trì|Giữ)(?=\s)',lambda m:', '+m[1][0].lower()+m[1][1:],lead)
    return {**({'stage_context_note':stage_note} if stage_note else {}),
            'main_answer':('\n\n'.join(t for t in (stage_note,caveat,readiness) if t)+'\n\n' if stage_note or caveat or readiness else '')+lead,
            'reasons':statements[1:],'steps':[],'conditional_references':[],
            'notes':list(dict.fromkeys(notes)),'sources':sources,'reference_label':LABEL,
            'canonical_claim_ids':claim_keys,'research_context_ids':research_ids,
            'source_review_notes':review_notes}


@lru_cache(maxsize=1)
def _models(e5_path,e5_proof,reranker_path,reranker_proof,artifact_fingerprint):
    """One worker-owned CPU model lifecycle; local files only, never downloads."""
    import torch
    from sentence_transformers import SentenceTransformer
    from app.services.unified_retrieval import BgeCrossEncoder
    for proof in json.loads(e5_proof):
        path=Path(e5_path)/proof['relative_path']
        if path.stat().st_size!=proof['bytes'] or digest(path)!=proof['sha256']:raise ValueError('E5 artifact changed')
    torch.set_num_threads(4)
    embedder=SentenceTransformer(e5_path,device='cpu',local_files_only=True)
    embedder.max_seq_length=512;embedder.eval()
    proof=json.loads(reranker_proof)
    reranker=BgeCrossEncoder.from_snapshot(Path(reranker_path),revision=proof['revision'],file_proofs=proof['files'],
                                          execution_allowed=True,device='cpu',batch_size=2,max_length=512)
    return embedder,reranker


class CanonicalHybridSupplement:
    """Optional BM25/E5/RRF/BGE over existing eligible original chunks only.

    Invoked only when structured views cannot answer. It returns research
    context, never an executable action or a newly inferred optimal range.
    """
    def __init__(self,settings):
        self.settings=settings;self.last_timings={};self.model_used=False

    def __call__(self,request,intents,limit):
        return self.search(request,intents,limit)

    def search(self,request,intents,limit,*,primary=False):
        """The explicit primary path always searches; legacy fallback is unchanged."""
        import pyarrow.parquet as pq
        from qdrant_client import QdrantClient
        from app.services.unified_retrieval import QdrantSearcher,rrf
        root=self.settings.rag_canonical_worker_path
        index_path=self.settings.rag_canonical_views_path.parent/'qdrant_evaluation_index.json'
        index=json.loads(index_path.read_text(encoding='utf-8'))
        e5=json.loads((root/'input_receipt.json').read_text(encoding='utf-8'))
        proof=json.loads((root/'reranker_model_proof.json').read_text(encoding='utf-8'))
        resource=json.loads((root/'reranker_resource_probe.json').read_text(encoding='utf-8'))
        result=json.loads((root/'chunking_embedding_result.json').read_text(encoding='utf-8'))
        expected_index=json_digest([result['frozen_input_id'],index['chunk_corpus_sha256'],result['model_config']])
        expected_collection='research_canonical_'+expected_index[:12]+'_e5_'+json_digest(result['model_config'])[:8]
        if (not index['collection'].startswith('research_canonical_') or index['frozen_input_id']!=e5['frozen_input_id']
            or index['index_manifest_id']!=expected_index or index['collection']!=expected_collection
            or index['model_config']!=result['model_config'] or index['worker_result_sha256']!=digest(root/'chunking_embedding_result.json')
            or resource['status']!='RESOURCE_GO_FOR_OFFLINE_EVALUATION_ONLY'
            or resource['model_proof_sha256']!=digest(root/'reranker_model_proof.json')
            or resource['worker_result_sha256']!=digest(root/'chunking_embedding_result.json')):
            raise ValueError('Hybrid artifact binding invalid')
        started=time.perf_counter()
        if digest(self.settings.rag_canonical_corpus_path/'chunks.parquet')!=index['chunk_corpus_sha256']:
            raise ValueError('Hybrid chunk source changed')
        rows=pq.read_table(self.settings.rag_canonical_corpus_path/'chunks.parquet').to_pylist()
        sources={r['source_id']:r for r in pq.read_table(self.settings.rag_canonical_corpus_path/'sources.parquet',
            columns=['source_id','title','canonical_urls']).to_pylist()}
        rows=[r for r in rows if r['strategy']=='hierarchical_256_32' and r['parent_chunk_id'] is not None
              and r['eligibility']=='RESEARCH_RETRIEVAL_ONLY' and request.crop in r['crop_ids']
              and parse(r['provenance_json'],{}).get('rights_status')=='VERIFIED_CC_BY_4_0'
              and purpose(r['raw_text'])=='GROWTH_OR_CARE']
        if request.production_system=='upland' or request.crop=='rau_muong':
            rows=[r for r in rows if not any(s in fold(parse(r['context_json'],{}).get('shared_fact_metadata',{}).get('production_system') or '')
                for s in ('aquatic','hydropon','chamber','dwc','nft','petri'))]
        self.last_timings['scope_prefilter_ms']=(time.perf_counter()-started)*1000
        self.last_timings['scope_prefilter_candidates']=len(rows)
        if not rows:
            self.last_trace=dict(mode='PRIMARY_HYBRID' if primary else 'GAP_SUPPLEMENT',
                status='NO_SCOPE_ELIGIBLE_ORIGINAL_CHUNKS',qdrant_query_executed=False,bge_executed=False)
            return []
        model_revision='d128750597153bb5987e10b1c3493a34e5a4502a'
        hf=Path(os.environ.get('HF_HOME',str(Path.home()/'.cache/huggingface')))
        e5_path=hf/'hub/models--intfloat--multilingual-e5-base/snapshots'/model_revision
        if not e5_path.exists():raise FileNotFoundError('Pinned local E5 cache unavailable; no download attempted')
        model_root=(root/proof['snapshot_relative_path']).resolve()
        if not model_root.is_relative_to(root.resolve()):raise ValueError('Reranker path escapes worker root')
        for name,expected in e5['files'].items():
            if name=='chunks.parquet':continue
            if Path(name).name!=name or digest(self.settings.rag_canonical_corpus_path/name)!=expected['sha256']:
                raise ValueError('Hybrid canonical inputs changed')
        fingerprint=tuple((str(p),p.stat().st_size,p.stat().st_mtime_ns) for p in
            [*[e5_path/f['relative_path'] for f in e5['model_file_proofs']],*[model_root/f['relative_path'] for f in proof['files']]])
        started=time.perf_counter()
        with _CACHE_LOCK:
            embedder,reranker=_models(str(e5_path),json.dumps(e5['model_file_proofs'],sort_keys=True),
                                     str(model_root),json.dumps(proof,sort_keys=True),fingerprint)
        self.last_timings['model_lifecycle_ms']=(time.perf_counter()-started)*1000;self.model_used=True
        by_id={r['chunk_id']:r for r in rows}
        plan=understand(request.question,crop_id=request.crop,age_basis=request.age_basis,age_days=request.crop_age_days)
        class QueryEmbedding:
            def encode_query(self,text):
                text='query: '+text
                key=(index['index_manifest_id'],model_revision,text)
                with _CACHE_LOCK:
                    if key in _QUERY_CACHE:
                        _QUERY_CACHE.move_to_end(key)
                        owner.last_timings['query_embedding_cache_hit']=True
                        return list(_QUERY_CACHE[key])
                if len(embedder.tokenizer.encode(text,add_special_tokens=True,truncation=False))>512:
                    raise ValueError('Query token budget exceeded; no truncation')
                with _CACHE_LOCK:
                    vector=embedder.encode([text],normalize_embeddings=True,show_progress_bar=False)[0].tolist()
                    owner.last_timings['query_embedding_cache_hit']=False
                    _QUERY_CACHE[key]=vector
                    if len(_QUERY_CACHE)>128:_QUERY_CACHE.popitem(last=False)
                    return list(vector)
        owner=self
        client=QdrantClient(url=self.settings.qdrant_url,timeout=10)
        dense=QdrantSearcher(client,QueryEmbedding(),index['collection'],research=True,
            corpus_manifest_id=index['frozen_input_id'],vector_name='contextual',strategy='hierarchical_256_32')
        started=time.perf_counter()
        try:hits=dense(plan,10)
        finally:client.close()
        self.last_timings['e5_qdrant_ms']=(time.perf_counter()-started)*1000
        if any(h.get('index_manifest_id')!=expected_index or h.get('model_config_hash')!=json_digest(result['model_config']) for h in hits):
            raise ValueError('Dense hit index/model identity changed')
        hits=[h for h in hits if h['chunk_id'] in by_id and h['text']==by_id[h['chunk_id']]['raw_text']
              and all(h[k]==by_id[h['chunk_id']][k] for k in ('source_id','source_version_id','section_id'))]
        started=time.perf_counter()
        scores=BM25([r['raw_text'] for r in rows]).score(request.question) if rows else []
        lexical=[rows[i]['chunk_id'] for i in sorted(range(len(rows)),key=lambda i:-scores[i]) if scores[i]>0][:10]
        self.last_trace=dict(mode='PRIMARY_HYBRID' if primary else 'GAP_SUPPLEMENT',
            index_manifest_id=expected_index,collection=index['collection'],
            corpus_sha256=index['chunk_corpus_sha256'],bm25_ids=lexical,
            dense_ids=[r['chunk_id'] for r in hits],qdrant_query_executed=True,
            e5_query_cache_hit=self.last_timings.get('query_embedding_cache_hit'),
            context_k=limit,rrf_constant=60,provider_called=False)
        pool=[]
        fused=rrf([lexical,[r['chunk_id'] for r in hits]])[:6]
        self.last_trace['rrf_ids']=[cid for cid,_ in fused]
        for cid,score in fused:
            r=by_id[cid];context=json.loads(r['context_json']);system=fold(context.get('shared_fact_metadata',{}).get('production_system') or '')
            if request.production_system=='upland' or request.crop=='rau_muong':
                if any(s in system for s in ('aquatic','hydropon','chamber','dwc','nft','petri')):continue
            source=sources[r['source_id']]
            context={**context,'source_title':source['title'],'source_url':(source['canonical_urls'] or [None])[0]}
            pool.append({'chunk_id':cid,'text':r['raw_text'],'source_id':r['source_id'],
                'source_version_id':r['source_version_id'],'locator':json.loads(r['locator_json']),
                'source_context':context,'score':score,'interpretation':'RESEARCH_CONTEXT_NOT_OPTIMUM_OR_ACTION'})
        self.last_timings['bm25_rrf_filter_ms']=(time.perf_counter()-started)*1000
        started=time.perf_counter()
        with _CACHE_LOCK:
            ranked=reranker(request.question,pool)[:min(limit,6 if primary else 3)] if pool else []
        self.last_timings['reranking_ms']=(time.perf_counter()-started)*1000
        self.last_timings['reranking_candidates']=len(pool)
        self.last_trace.update(bge_executed=bool(pool),ranked_ids=[r['chunk_id'] for r in ranked],
            ranked_scores=[r['score'] for r in ranked],timings=dict(self.last_timings))
        return ranked


def validate_reference_sections(packet,sections):
    # A deterministic source renderer has no reason to accept extra prose.
    # Compare every public field, so appending a new number, instruction or
    # citation cannot pass merely because the original statement remains.
    expected=reference_sections(packet,SimpleNamespace(crop=packet.get('crop_id')))
    if sections!=expected:return False,'SOURCE_RENDER_CHANGED'
    return True,'EXACT_SOURCE_REFERENCE_RENDERED'
