"""Gated unified retrieval and context assembly; not routed into production.

SQL is authoritative at request time. Search/reranking cannot grant rights,
publication, crop, age or cultivation applicability. Weather and the existing
decision/wording validators are injected without changing their behavior.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from dataclasses import asdict, dataclass, replace
import hashlib
import inspect
import json
import math
from pathlib import Path
import re
from typing import Callable, Iterable, Mapping, Sequence
import unicodedata


CROPS={
 'cai_xanh':('cai xanh','brassica juncea','mustard greens','mustard'),
 'ngo':('ngo ri','rau mui','coriandrum sativum','coriander','cilantro','ngo'),
 'cai_cuc':('cai cuc','tan o','glebionis coronaria','chrysanthemum coronarium','garland chrysanthemum'),
 'rau_muong':('rau muong','ipomoea aquatica','water spinach','kangkong'),
 'xa_lach':('xa lach','lactuca sativa','lettuce'),
}
TOPICS={
 'TEMPERATURE':(('nhiet do','nong','lanh','temperature','heat','cold'),'air temperature heat cold'),
 'HUMIDITY':(('do am','humidity','rh','vpd'),'air relative humidity vapor pressure deficit VPD'),
 'LIGHT':(('anh sang','buc xa','nang','radiation','ppfd','dli','photoperiod','light'),'light radiation PPFD DLI photoperiod'),
 'WATER':(('tuoi','nuoc','water','irrigation'),'water requirement irrigation guidance'),
 'RAIN':(('mua','ngap','ung','rain','waterlogging'),'rain precipitation waterlogging drainage'),
 'WIND':(('gio','wind','gust'),'wind gust protection'),
 'HARVEST':(('thu hoach','harvest','cat tia'),'leaf harvest cutting regrowth'),
 'MORPHOLOGY':(('chieu cao','so la','la that','sinh khoi','height','biomass','leaf count'),'plant height true leaf count biomass age'),
 'STAGE':(('giai doan','nay mam','cay con','stage','germination','seedling'),'growth stage germination seedling morphology'),
 'CARE':(('cham soc','care','tia cay'),'care management practices'),
}


def fold(text: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFD',text.casefold()) if not unicodedata.combining(c)).replace('đ','d')


def contains(text: str,phrase: str) -> bool:
    return bool(re.search(r'(?<!\w)'+re.escape(phrase)+r'(?!\w)',text))


@dataclass(frozen=True)
class QueryPlan:
    original: str
    expanded: str
    crop_id: str | None
    intents: tuple[str,...]
    subqueries: tuple[str,...]
    age_basis: str | None
    age_days: int | None
    time_window_days: int | None
    production_system: str | None
    warnings: tuple[str,...]
    cultivar: str | None=None
    planting_method: str | None=None
    production_goal: str='leaf'
    growth_stage: str | None=None
    observed_true_leaves: int | None=None
    observed_height_cm: float | None=None
    field_observations_json: str | None=None
    confirmed_stage_code: str | None=None


def understand(question: str, *, crop_id: str | None=None, age_basis: str | None=None,
               age_days: int | None=None, production_system: str | None=None, cultivar: str | None=None,
               planting_method: str | None=None, production_goal: str='leaf', growth_stage: str | None=None,
               observed_true_leaves: int | None=None, observed_height_cm: float | None=None,
               field_observations=None,
               expand: bool=True) -> QueryPlan:
    if not question.strip(): raise ValueError('Question required')
    if crop_id is not None and crop_id not in CROPS: raise ValueError('Unsupported crop')
    if age_days is not None and (type(age_days) is not int or age_days<0): raise ValueError('Invalid age')
    if age_basis is not None and not isinstance(age_basis,str): raise ValueError('Unsupported age basis')
    if planting_method not in {None,'direct_sowing','transplant','cutting'}: raise ValueError('Invalid planting method')
    if production_goal not in {'leaf','seed'}: raise ValueError('Invalid production goal')
    if growth_stage is not None:
        if not isinstance(growth_stage,str) or not growth_stage.strip() or len(growth_stage)>120: raise ValueError('Invalid observed stage')
        growth_stage=growth_stage.strip().upper()
    if observed_true_leaves is not None and (type(observed_true_leaves) is not int or not 0<=observed_true_leaves<=200):
        raise ValueError('Invalid observed leaf count')
    if observed_height_cm is not None and (type(observed_height_cm) not in {int,float}
        or not math.isfinite(observed_height_cm) or not 0<=observed_height_cm<=2000):
        raise ValueError('Invalid observed plant height')
    observation_json=None
    if field_observations is not None:
        from app.schemas.chat import FieldObservations
        observations=FieldObservations.model_validate(field_observations)
        observation_json=json.dumps(observations.model_dump(mode='json'),sort_keys=True,ensure_ascii=False)
    if cultivar is not None:
        if not isinstance(cultivar,str) or not cultivar.strip() or len(cultivar)>120: raise ValueError('Invalid cultivar')
        cultivar=' '.join(cultivar.split())
    text=fold(question)
    original_normalized=unicodedata.normalize('NFC',question.casefold())
    if contains(original_normalized,'ngô') or any(contains(text,name) for name in ('zea mays','maize','corn')):
        raise ValueError('Unsupported maize scope; ngo denotes Coriandrum sativum')
    found={crop for crop,names in CROPS.items() if any(contains(text,name) for name in names)}
    if crop_id and found-{crop_id}: raise ValueError('Question crop contradicts explicit crop scope')
    if len(found)>1: raise ValueError('Split multi-crop requests before retrieval')
    crop_id=crop_id or next(iter(found),None)
    if re.search(r'\d+\s*[-\u2013\u2014]\s*\d+\s*(?:das\b|dat\b|dac\b|dae\b|ngay sau (?:gieo|trong|cat)\b|days? after)',text):
        raise ValueError('An age interval is not a confirmed point age')
    ages=[]
    for basis,pattern in [('DAS',r'(\d+)\s*(?:das\b|ngay sau gieo\b|days? after sowing\b)'),
                          ('DAT',r'(\d+)\s*(?:dat\b|ngay sau trong\b|days? after transplant(?:ing)?\b)'),
                          ('DAC',r'(\d+)\s*(?:dac\b|ngay sau cat\b|days? after cutting\b)'),
                          ('DAE',r'(\d+)\s*(?:dae\b|days? after exposure\b)')]:
        numeric=r'(?<!\w)([-+\u2212]?\d+(?:[.,]\d+)?)'
        for match in re.finditer(pattern.replace(r'(\d+)',numeric,1),text):
            if not match.group(1).isdigit(): raise ValueError('Invalid textual age')
            ages.append((basis,int(match.group(1))))
    if len(set(ages))>1: raise ValueError('Ambiguous age basis or measurement time')
    if ages:
        basis,days=ages[0]
        if age_basis and age_basis.upper()!=basis or age_days is not None and age_days!=days:
            raise ValueError('Question age contradicts explicit crop context')
        age_basis,age_days=basis,days
    if age_basis: age_basis=age_basis.upper()
    if age_basis not in {None,'DAS','DAT','DAC','DAE'}: raise ValueError('Unsupported age basis')
    if age_days is not None and (isinstance(age_days,bool) or not isinstance(age_days,int) or age_days<0): raise ValueError('Invalid age')
    intents=tuple(topic for topic,(markers,_) in TOPICS.items() if any(contains(text,m) for m in markers)) or ('GENERAL',)
    warnings=[]
    if age_days is not None and not age_basis: warnings.append('AGE_BASIS_UNSPECIFIED')
    if crop_id is None: warnings.append('CROP_UNSPECIFIED')
    if 'WATER' in intents: warnings.append('WATER_QUESTION_IS_NOT_WATER_DEFICIT_OBSERVATION')
    match=re.search(r'(\d+)\s*ngay\s*(?:toi|tiep|sap toi)',text)
    window=int(match.group(1)) if match else 1 if contains(text,'ngay mai') or contains(text,'sang mai') else None
    if window and window>15: warnings.append('REQUEST_EXCEEDS_EXISTING_15_DAY_FORECAST')
    anchors=[TOPICS[topic][1] for topic in intents if topic in TOPICS]
    scientific={'cai_xanh':'Brassica juncea','ngo':'Coriandrum sativum','cai_cuc':'Glebionis coronaria Chrysanthemum coronarium',
        'rau_muong':'Ipomoea aquatica','xa_lach':'Lactuca sativa'}.get(crop_id,'')
    cultivar_terms=['cultivar: '+cultivar] if cultivar else []
    expanded=question+'\nRetrieval terms: '+'; '.join([scientific,*cultivar_terms,*anchors]) if expand else question
    subs=tuple(question+'\nTopic: '+TOPICS[topic][1] for topic in intents if topic in TOPICS) if len(intents)>1 else (expanded,)
    return QueryPlan(question,expanded,crop_id,intents,subs,age_basis,age_days,window,production_system,tuple(warnings),
        cultivar,planting_method,production_goal,growth_stage,observed_true_leaves,observed_height_cm,observation_json)


def tokens(text: str) -> list[str]:
    return re.findall(r'\w+',fold(text))


def record_intents(text: str) -> tuple[str,...]:
    folded=fold(text)
    return tuple(topic for topic,(markers,_) in TOPICS.items() if any(contains(folded,marker) for marker in markers))


class BM25:
    """Same filtered corpus as dense retrieval; scores are not probabilities."""
    def __init__(self,texts: Sequence[str],k1: float=1.2,b: float=.75):
        self.docs=[Counter(tokens(text)) for text in texts]
        self.lengths=[sum(doc.values()) for doc in self.docs]
        self.average=sum(self.lengths)/max(1,len(self.lengths)); self.k1=k1; self.b=b
        df=Counter(term for doc in self.docs for term in doc)
        self.idf={term:math.log(1+(len(texts)-n+.5)/(n+.5)) for term,n in df.items()}

    def score(self,query: str) -> list[float]:
        result=[]
        for doc,length in zip(self.docs,self.lengths):
            norm=self.k1*(1-self.b+self.b*length/max(self.average,1))
            result.append(sum(self.idf.get(term,0)*doc[term]*(self.k1+1)/(doc[term]+norm)
                for term in set(tokens(query)) if doc[term]))
        return result


def rrf(rankings: Sequence[Sequence[str]],constant: int=60) -> list[tuple[str,float]]:
    scores=Counter()
    for ranking in rankings:
        seen=set()
        for rank,item in enumerate(ranking,1):
            if item in seen: continue
            seen.add(item); scores[item]+=1/(constant+rank)
    return sorted(scores.items(),key=lambda item:(-item[1],item[0]))


def scope_mappings(record: Mapping):
    mappings=[record]
    payload=record.get('fact_payload')
    if isinstance(payload,Mapping): mappings.append(payload)
    for base in list(mappings):
        for name in ('applicability','applicability_conditions','trigger_conditions','normalized_observation',
                     'structured_stage','structured_requirement','structured_practice'):
            if isinstance(base.get(name),Mapping): mappings.append(base[name])
    return mappings


def cultivar_rejection(record: Mapping,cultivar: str | None) -> str | None:
    """Respect explicit genotype constraints; never infer cultivar aliases.

    Case/Unicode/whitespace normalization retains accents and punctuation.
    Multiple declarations are conjunctive; a list within one declaration is
    an explicit alternative set, not permission to pool their observations.
    """
    def key(value): return unicodedata.normalize('NFC',' '.join(value.split())).casefold()
    for mapping in scope_mappings(record):
        for field in ('cultivar','variety'):
            value=mapping.get(field)
            if value is None: continue
            values=[value] if isinstance(value,str) else value
            if (not isinstance(values,(list,tuple)) or not values
                or any(not isinstance(v,str) or not v.strip() for v in values)):
                return 'INVALID_CULTIVAR_SCOPE'
            if cultivar is None or key(cultivar) not in {key(v) for v in values}:
                return 'CULTIVAR_MISMATCH_OR_UNSPECIFIED'
    return None


def production_rejection(record: Mapping,plan: QueryPlan) -> str | None:
    for mapping in scope_mappings(record):
        for name,actual in (('production_goal',plan.production_goal),('planting_method',plan.planting_method),
                            ('cultivation_method',plan.planting_method)):
            value=mapping.get(name)
            if value is None: continue
            allowed=[value] if isinstance(value,str) else value
            if (not isinstance(allowed,(list,tuple)) or not allowed
                or any(not isinstance(v,str) or not v.strip() for v in allowed)):
                return 'INVALID_PRODUCTION_SCOPE'
            if actual not in allowed: return 'PRODUCTION_GOAL_OR_PLANTING_METHOD_MISMATCH'
    return None


def hard_filter(record: Mapping,plan: QueryPlan,*,research: bool=False,release_id: str | None=None) -> str | None:
    if not plan.crop_id: return 'CROP_UNSPECIFIED'
    crops=record.get('crop_ids') or [record.get('crop_id')]
    if plan.crop_id not in crops: return 'CROP_MISMATCH'
    if research:
        if record.get('rights_status')!='VERIFIED_CC_BY_4_0' or record.get('eligibility')!='RESEARCH_RETRIEVAL_ONLY': return 'RIGHTS_OR_REVIEW'
    else:
        if not release_id or record.get('release_id')!=release_id or record.get('review_status')!='PUBLISHED': return 'PUBLICATION_GATE'
        if record.get('runtime_eligible') is not True: return 'SQL_ELIGIBILITY'
    system=record.get('production_system')
    if plan.production_system and system!=plan.production_system: return 'SYSTEM_MISMATCH_OR_UNSPECIFIED'
    if plan.crop_id=='rau_muong' and not research and (plan.production_system!='upland' or system!='upland'): return 'UPLAND_SCOPE_REQUIRED'
    if rejection:=cultivar_rejection(record,plan.cultivar): return rejection
    if rejection:=production_rejection(record,plan): return rejection
    scope=record.get('fact_scope') or record.get('scope')
    if scope=='AGE_SPECIFIC':
        lower,upper=record.get('age_min_days'),record.get('age_max_days')
        if (plan.age_days is None or not plan.age_basis or record.get('age_basis')!=plan.age_basis
            or lower is None or upper is None or not lower<=plan.age_days<=upper): return 'AGE_SCOPE_MISMATCH'
    elif scope=='STAGE_SPECIFIC':
        # Only an authority-derived stage may satisfy this scope. The observed
        # label and an index-supplied stage_confirmed boolean never grant it.
        if not plan.confirmed_stage_code: return 'STAGE_UNCONFIRMED'
        if record.get('stage_code')!=plan.confirmed_stage_code: return 'STAGE_SCOPE_MISMATCH'
    elif scope not in {'CROP_GENERAL','SOURCE_STUDY_ONLY'}: return 'SCOPE_UNSPECIFIED'
    if not research and scope=='SOURCE_STUDY_ONLY': return 'RESEARCH_IS_NOT_RUNTIME_RULE'
    if not record.get('locator'): return 'LOCATOR_MISSING'
    return None


def select_context(candidates: Sequence[Mapping],plan: QueryPlan,k: int,*,research: bool=False,
                   release_id: str | None=None) -> list[dict]:
    if k not in {3,6,10}: raise ValueError('Context k must be3/6/10')
    available=[dict(row) for row in candidates if hard_filter(row,plan,research=research,release_id=release_id) is None]
    for row in available:
        if not row.get('intents'): row['intents']=record_intents(row['text'])
    selected=[]; seen_text=set(); source_counts=Counter(); covered=set()
    while available and len(selected)<k:
        # Modest deterministic diversity/subquery coverage, never a new
        # relevance score or probability. Hard filters already applied.
        ranks={row['chunk_id']:rank for rank,row in enumerate(available,1)}
        def utility(row):
            topic_coverage=len(set(row.get('intents',[]))&set(plan.intents)-covered)
            return 1/(60+ranks[row['chunk_id']])+.001*topic_coverage-.002*source_counts[row['source_id']]
        row=max(available,key=utility); available.remove(row)
        key=hashlib.sha256(re.sub(r'\s+',' ',row['text']).strip().encode()).hexdigest()
        evidence=set(row.get('evidence_ids',[]))
        # Same full evidence span can cover multiple distinct table rows, so
        # remove exact text duplicates, not all chunks sharing a page evidence.
        if key in seen_text: continue
        seen_text.add(key); selected.append(row); source_counts[row['source_id']]+=1
        covered.update(row.get('intents',[]))
    return selected


class BM25Searcher:
    def __init__(self,records: Sequence[Mapping],*,research: bool=False,release_id: str | None=None):
        self.records=[dict(r) for r in records];self.index=BM25([r['text'] for r in self.records])
        self.research=research;self.release_id=release_id

    def __call__(self,plan: QueryPlan,limit: int) -> list[dict]:
        scores=self.index.score(plan.expanded)
        ids=[i for i,row in enumerate(self.records) if scores[i]>0 and hard_filter(row,plan,research=self.research,release_id=self.release_id) is None]
        ids.sort(key=lambda i:(-scores[i],self.records[i]['chunk_id']))
        return [dict(self.records[i],score=scores[i]) for i in ids[:limit]]


class QdrantSearcher:
    """Read-only dense adapter with server-side and post-retrieval gates."""
    def __init__(self,client,embedder,collection: str,*,research: bool=False,release_id: str | None=None,
                 corpus_manifest_id: str | None=None,vector_name: str | None=None,strategy: str | None=None):
        if research and (not collection.startswith('research_canonical_') or not corpus_manifest_id):
            raise ValueError('Research dense search requires an isolated manifest collection')
        if not research and (collection.startswith('research_') or not release_id):
            raise ValueError('Runtime search requires a published release collection')
        self.client=client;self.embedder=embedder;self.collection=collection;self.research=research
        self.release_id=release_id;self.manifest_id=corpus_manifest_id;self.vector_name=vector_name;self.strategy=strategy

    def __call__(self,plan: QueryPlan,limit: int) -> list[dict]:
        from qdrant_client import models
        if not plan.crop_id: return []
        if not self.research and plan.crop_id=='rau_muong' and plan.production_system!='upland': return []
        field=lambda key,value:models.FieldCondition(key=key,match=models.MatchValue(value=value))
        must=[field('crop_ids',plan.crop_id)]
        if self.research:
            must.extend([field('corpus_manifest_id',self.manifest_id),field('rights_status','VERIFIED_CC_BY_4_0'),
                field('eligibility','RESEARCH_RETRIEVAL_ONLY'),field('scope','SOURCE_STUDY_ONLY')])
        else:
            must.extend([field('release_id',self.release_id),field('review_status','PUBLISHED'),field('runtime_eligible',True)])
            scopes=[models.Filter(must=[field('fact_scope','CROP_GENERAL')])]
            if plan.age_basis and plan.age_days is not None:
                scopes.append(models.Filter(must=[field('fact_scope','AGE_SPECIFIC'),field('age_basis',plan.age_basis),
                    models.FieldCondition(key='age_min_days',range=models.Range(lte=plan.age_days)),
                    models.FieldCondition(key='age_max_days',range=models.Range(gte=plan.age_days))]))
            if plan.confirmed_stage_code:
                scopes.append(models.Filter(must=[field('fact_scope','STAGE_SPECIFIC'),
                    field('stage_code',plan.confirmed_stage_code)]))
            must.append(models.Filter(should=scopes))
        if plan.production_system: must.append(field('production_system',plan.production_system))
        if self.strategy: must.append(field('strategy',self.strategy))
        kwargs={'collection_name':self.collection,'query':self.embedder.encode_query(plan.expanded),
            'query_filter':models.Filter(must=must),'limit':limit,'with_payload':True}
        if self.vector_name: kwargs['using']=self.vector_name
        hits=self.client.query_points(**kwargs).points
        result=[]
        for hit in hits:
            row=dict(hit.payload or {},score=float(hit.score))
            if self.research and row.get('corpus_manifest_id')!=self.manifest_id: continue
            if hard_filter(row,plan,research=self.research,release_id=self.release_id) is None: result.append(row)
        return result


class BgeCrossEncoder:
    """Local BGE raw-logit adapter; no download or implicit model execution.

    Pair lengths must fit the configured budget without truncation. Scores are
    ranking logits, never calibrated probabilities or agronomic confidence.
    The injected backend also permits interface tests without loading a model.
    """
    MODEL='BAAI/bge-reranker-v2-m3'

    def __init__(self,score_pairs: Callable,*,revision: str,batch_size: int=2):
        if not re.fullmatch(r'[0-9a-f]{40}',revision): raise ValueError('Pinned reranker revision required')
        if isinstance(batch_size,bool) or not isinstance(batch_size,int) or not 1<=batch_size<=30:
            raise ValueError('Invalid reranker batch size')
        self.score_pairs=score_pairs;self.revision=revision;self.batch_size=batch_size

    @classmethod
    def from_snapshot(cls,snapshot,*,revision: str,file_proofs: Sequence[Mapping],
                      execution_allowed: bool=False,device: str='cpu',batch_size: int=2,max_length: int=512):
        if execution_allowed is not True: raise RuntimeError('RERANKER_MODEL_EXECUTION_GATE_CLOSED')
        if not re.fullmatch(r'[0-9a-f]{40}',revision): raise ValueError('Pinned reranker revision required')
        if device not in {'cpu','cuda:0'}: raise ValueError('Explicit CPU or first CUDA device required')
        if isinstance(max_length,bool) or not isinstance(max_length,int) or not 16<=max_length<=512:
            raise ValueError('Invalid reranker token budget')
        # Validate the constructor configuration before any model loading.
        cls(lambda pairs:[],revision=revision,batch_size=batch_size)
        snapshot=Path(snapshot).resolve()
        if not snapshot.is_dir() or snapshot.name!=revision: raise ValueError('Reranker snapshot/revision mismatch')
        proofs={}
        for proof in file_proofs:
            relative=proof['relative_path'];path=(snapshot/relative).resolve()
            cache_blobs=snapshot.parent.parent/'blobs'
            cached_blob=(snapshot.parent.name=='snapshots'
                and snapshot.parent.parent.name=='models--BAAI--bge-reranker-v2-m3'
                and path.is_relative_to(cache_blobs))
            relative_path=Path(relative)
            if (relative_path.is_absolute() or '..' in relative_path.parts
                or not (path.is_relative_to(snapshot) or cached_blob) or relative in proofs):
                raise ValueError('Invalid reranker proof path')
            expected=proof['sha256']
            if not re.fullmatch(r'[0-9a-f]{64}',expected): raise ValueError('Invalid reranker file checksum')
            digest=hashlib.sha256()
            with path.open('rb') as stream:
                for block in iter(lambda:stream.read(1024*1024),b''): digest.update(block)
            if path.stat().st_size!=proof['bytes'] or digest.hexdigest()!=expected:
                raise ValueError('Reranker artifact checksum mismatch')
            proofs[relative]=expected
        # Only a single safetensors weight is supported in this first adapter;
        # do not fall back to pickle, remote code or unverified tokenizer files.
        required={'config.json','model.safetensors','tokenizer.json','tokenizer_config.json','special_tokens_map.json','README.md'}
        if not required<=proofs.keys(): raise ValueError('Incomplete reranker artifact proof')
        actual={p.relative_to(snapshot).as_posix() for p in snapshot.rglob('*') if p.is_file()}
        if actual!=set(proofs): raise ValueError('Unverified file in reranker snapshot')
        card=(snapshot/'README.md').read_text(encoding='utf-8-sig')
        frontmatter=re.match(r'(?s)^---\s*\n(.*?)\n---',card)
        if not frontmatter or not re.search(r'(?m)^license:\s*apache-2\.0\s*$',frontmatter.group(1)):
            raise ValueError('Pinned BGE model-card license metadata not verified')
        import torch
        from transformers import AutoModelForSequenceClassification,AutoTokenizer
        if device=='cuda:0' and not torch.cuda.is_available(): raise ValueError('CUDA is unavailable')
        tokenizer=AutoTokenizer.from_pretrained(str(snapshot),local_files_only=True,trust_remote_code=False)
        model=AutoModelForSequenceClassification.from_pretrained(str(snapshot),local_files_only=True,
            trust_remote_code=False,use_safetensors=True,torch_dtype=torch.float32)
        if model.config.num_labels!=1: raise ValueError('Expected one BGE ranking logit')
        model=model.to(device);model.eval()
        def score_pairs(pairs):
            lengths=[len(tokenizer(q,p,add_special_tokens=True,truncation=False)['input_ids']) for q,p in pairs]
            if any(n>max_length for n in lengths): raise ValueError('RERANKER_TOKEN_BUDGET_EXCEEDED; no silent truncation')
            encoded=tokenizer(pairs,padding=True,truncation=False,return_tensors='pt')
            encoded={key:value.to(device) for key,value in encoded.items()}
            with torch.inference_mode():
                return model(**encoded,return_dict=True).logits.reshape(-1).float().cpu().tolist()
        result=cls(score_pairs,revision=revision,batch_size=batch_size)
        result.config={'model':cls.MODEL,'revision':revision,'device':device,'dtype':'float32',
            'maximum_pair_tokens':max_length,'truncation':'REJECT','local_files_only':True,
            'trust_remote_code':False,'weight_format':'safetensors','artifact_sha256':proofs,
            'license_metadata':'apache-2.0 in checksum-verified pinned model card',
            'score_semantics':'raw ranking logit, not probability'}
        return result

    def __call__(self,question: str,records: Sequence[Mapping]) -> list[dict]:
        if not isinstance(question,str) or not question.strip(): raise ValueError('Original question required')
        if len(records)>30: raise ValueError('Reranker candidate pool exceeds research limit')
        ids=[row['chunk_id'] for row in records]
        if len(set(ids))!=len(ids): raise ValueError('Duplicate reranker candidates')
        result=[]
        for start in range(0,len(records),self.batch_size):
            batch=records[start:start+self.batch_size]
            if any(not isinstance(row.get('text'),str) or not row['text'].strip() for row in batch):
                raise ValueError('Reranker requires original raw candidate text')
            scores=list(self.score_pairs([(question,row['text']) for row in batch]))
            if len(scores)!=len(batch): raise ValueError('Reranker score cardinality mismatch')
            scores=[float(score) for score in scores]
            if not all(math.isfinite(score) for score in scores): raise ValueError('Invalid reranker score')
            result.extend(deepcopy(dict(row))|{'score':score} for row,score in zip(batch,scores))
        return sorted(result,key=lambda row:(-row['score'],row['chunk_id']))


class PostgresAuthority:
    """Reuse the maintained PostgreSQL publication/rights/curated chain."""
    def __init__(self,session,release_id: str): self.session,self.release_id=session,release_id

    def __call__(self,plan: QueryPlan) -> dict:
        from sqlalchemy import select
        from app.models import AgroFact
        from app.services.agronomy.knowledge import load_knowledge,published_fact_eligible
        from app.services.agronomy.editor import fact_supports_row
        from app.services.agronomy.decision import resolve_stage,STAGES
        from app.services.agro_rag_v2.retrieval import resolve_fact_scope
        if not plan.crop_id: raise ValueError('SQL crop scope is required')
        if self.session.new or self.session.dirty or self.session.deleted:
            raise ValueError('Unified retrieval requires a clean read-only SQL session')
        # Refresh publication chains at each authority boundary instead of
        # retaining stale ORM identity-map values from an earlier lookup.
        self.session.expire_all()
        result=load_knowledge(self.session,self.release_id,'published',crop_id=plan.crop_id,production_system=plan.production_system)
        rows=[row for row in result['records'] if row['crop_id']==plan.crop_id]
        ids=[row['fact_id'] for row in rows]
        facts={f.fact_id:f for f in self.session.scalars(select(AgroFact).where(AgroFact.fact_id.in_(ids))).all()} if ids else {}
        prepared=[]
        for row in rows:
            fact=facts[row['fact_id']];payload=fact.fact_payload or {}
            try:
                scope=resolve_fact_scope(payload,age_basis=fact.age_basis,age_min_days=fact.age_min_days,
                    age_max_days=fact.age_max_days,stage_code=payload.get('stage_code'))
            except ValueError: continue
            row.update(chunk_id='sql-'+row['fact_id'],section_id=None,text=row['statement'],crop_ids=[row['crop_id']],
                evidence_ids=[row['evidence_id']],fact_scope=scope,age_basis=fact.age_basis,
                age_min_days=fact.age_min_days,age_max_days=fact.age_max_days,
                stage_code=payload.get('stage_code'),
                runtime_eligible=published_fact_eligible(self.session,fact,self.release_id),score=0.0)
            prepared.append(row)
        def same_scope(row):
            crop=row.get('crop_id') if isinstance(row,dict) else row.crop_id
            system=(row.get('cultivation_system') or row.get('production_system')) if isinstance(row,dict) else getattr(row,'cultivation_system',None)
            cultivar_record=row if isinstance(row,dict) else {'variety':row.variety,
                'applicability_conditions':getattr(row,'applicability_conditions',None),
                'trigger_conditions':getattr(row,'trigger_conditions',None)}
            return (crop==plan.crop_id and (not plan.production_system or system==plan.production_system)
                and cultivar_rejection(cultivar_record,plan.cultivar) is None
                and production_rejection(cultivar_record,plan) is None)
        def supported_by(row,candidates):
            return [fid for fid,fact in candidates.items()
                if fact.evidence_id==row.evidence_id and fact.source_version_id==row.source_version_id
                and fact.crop_id==row.crop_id and fact.production_system==row.cultivation_system
                and fact_supports_row(fact,row)]
        # Stage-scoped claims cannot supply the evidence that confirms their
        # own applicability. Start with published general/age-scoped support.
        base_plan=replace(plan,confirmed_stage_code=None)
        seed_facts={row['fact_id']:facts[row['fact_id']] for row in prepared
            if row['fact_scope']!='STAGE_SPECIFIC' and hard_filter(row,base_plan,release_id=self.release_id) is None}
        stage_candidates=[row for row in result['stages'] if same_scope(row) and supported_by(row,seed_facts)]
        resolution=resolve_stage(stage_candidates,age_days=plan.age_days,age_basis=plan.age_basis,
            cultivation_system=plan.production_system,variety=plan.cultivar,observed_stage=plan.growth_stage,
            planting_method=plan.planting_method,observed_true_leaves=plan.observed_true_leaves,
            observed_height_cm=plan.observed_height_cm)
        confirmed=(resolution['stage_code'] if resolution['resolution_status']=='STAGE_CONFIRMED'
                   and resolution['stage_code'] in STAGES else None)
        resolved_plan=replace(base_plan,confirmed_stage_code=confirmed)
        rows=[row for row in prepared if hard_filter(row,resolved_plan,release_id=self.release_id) is None]
        scoped_facts={row['fact_id']:facts[row['fact_id']] for row in rows}
        structured={}; accepted_stages=set()
        for key in ('stages','requirements','practices'):
            projected=[]
            for row in result['practice_rows' if key=='practices' else key]:
                if not same_scope(row): continue
                if key=='stages':
                    if (plan.age_days is None or not plan.age_basis or row.age_basis!=plan.age_basis
                        or row.age_min_day is None or row.age_max_day is None
                        or not row.age_min_day<=plan.age_days<=row.age_max_day): continue
                elif row.stage_id and row.stage_id not in accepted_stages: continue
                support=supported_by(row,scoped_facts)
                if not support: continue
                item={column.name:deepcopy(getattr(row,column.name)) for column in row.__table__.columns}
                item['fact_ids']=sorted(support);projected.append(item)
                if key=='stages': accepted_stages.add(row.stage_id)
            structured[key]=projected
        # The existing version JSON can hold explicitly published source
        # context. Reading it needs no schema migration or publication write.
        # Empty in current releases unless an editor has approved full text.
        from app.models import AgroSourceVersion
        published_sections=[]
        for vid in sorted({row['source_version_id'] for row in rows}):
            version=self.session.get(AgroSourceVersion,vid)
            if version is None: continue
            registry=(version.locator or {}).get('published_full_sections',[])
            if not isinstance(registry,list): continue
            for section in registry:
                checked=published_section(section,version,self.release_id)
                if checked is not None: published_sections.append(checked)
        return {'records':rows,'eligible_fact_ids':set(scoped_facts),'published_sections':published_sections,
            'release_id':self.release_id,'structured':structured,'confirmed_stage_code':confirmed,
            'stage_resolution':resolution|{'runtime_stage_scope_granted':confirmed is not None}}


class SQLStructuredSearcher:
    def __init__(self,authority: PostgresAuthority): self.authority=authority
    def __call__(self,plan: QueryPlan,limit: int) -> list[dict]:
        # SQL supplies deterministic, structurally eligible records; this score
        # has no semantic-relevance or confidence interpretation.
        return sorted(self.authority(plan)['records'],key=lambda row:row['fact_id'])[:limit]


def published_section(section,version,release_id):
    """Validate SQL-owned full-text approval; never infer it from a fact ID.

    This is a reader contract for a future explicit editor publication. It
    neither creates approval metadata nor turns canonical agent reviews into
    released sections. The original version hash and exact text are pinned.
    """
    if not isinstance(section,Mapping): return None
    if (section.get('release_id')!=release_id or section.get('review_status')!='PUBLISHED'
        or not all(isinstance(section.get(k),str) and section[k].strip() for k in ('reviewer','reviewed_at'))
        or not re.fullmatch(r'[0-9a-f]{64}',version.content_hash or '')
        or section.get('source_content_hash')!=version.content_hash
        or section.get('crop_id') not in CROPS
        or not isinstance(section.get('production_system'),str) or not section['production_system'].strip()
        or not isinstance(section.get('section_id'),str) or not section['section_id']
        or not isinstance(section.get('locator'),dict) or not section['locator']): return None
    rights=section.get('rights_review')
    if (not isinstance(rights,Mapping) or rights.get('status')!='APPROVED_FOR_FULL_SECTION_RETRIEVAL'
        or not all(isinstance(rights.get(k),str) and rights[k].strip()
                   for k in ('license_id','proof_url','reviewer','reviewed_at'))): return None
    text=section.get('text')
    if (not isinstance(text,str) or not text.strip()
        or hashlib.sha256(text.encode('utf-8')).hexdigest()!=section.get('text_sha256')): return None
    spans=section.get('evidence_spans')
    if not isinstance(spans,dict) or not spans: return None
    for eid,span in spans.items():
        if not isinstance(eid,str) or not eid or not isinstance(span,dict): return None
        a,b=span.get('start_char'),span.get('end_char')
        if type(a) is not int or type(b) is not int or not 0<=a<b<=len(text): return None
    return deepcopy(dict(section))|{'source_version_id':version.source_version_id,'source_id':version.source_id}


def sql_bound_context(record: Mapping, authority: Mapping) -> dict | None:
    """Bind runtime text and provenance to the current published SQL snapshot.

    A full-section child/parent needs a current SQL version registry approval,
    exact offsets/hash and complete linked evidence spans. Without that proof,
    only literal spans of published evidence statements are accepted. Research
    sections are never implicitly published by an eligible fact ID.
    """
    fact_ids=record.get('fact_ids'); evidence_ids=record.get('evidence_ids')
    if (not isinstance(fact_ids,(list,tuple)) or not fact_ids
        or not all(isinstance(fid,str) and fid for fid in fact_ids)
        or len(set(fact_ids))!=len(fact_ids)
        or not isinstance(evidence_ids,(list,tuple)) or not evidence_ids
        or not all(isinstance(eid,str) and eid for eid in evidence_ids)):
        return None
    if not set(fact_ids)<=authority['eligible_fact_ids']: return None
    by_id={row['fact_id']:row for row in authority['records']}
    if any(fid not in by_id for fid in fact_ids): return None
    bound=[by_id[fid] for fid in fact_ids]
    if set(evidence_ids)!={row['evidence_id'] for row in bound}: return None
    identity=('source_id','source_version_id','crop_id','production_system',
              'release_id','fact_scope','age_basis','age_min_days','age_max_days','stage_code')
    if any(any(record.get(key)!=row.get(key) for key in identity) for row in bound): return None
    text=record.get('text')
    if not isinstance(text,str) or not text.strip(): return None
    if not isinstance(record.get('chunk_id'),str) or not record['chunk_id']: return None
    approved=None
    if 'section_text_sha256' in record:
        matches=[s for s in authority.get('published_sections',[])
            if (s['source_version_id'],s['section_id'],s['release_id'])==
               (record.get('source_version_id'),record.get('section_id'),record.get('release_id'))]
        if len(matches)!=1: return None
        approved=matches[0];a,b=record.get('start_char'),record.get('end_char')
        if (type(a) is not int or type(b) is not int or not 0<=a<b<=len(approved['text'])
            or record['section_text_sha256']!=approved['text_sha256']
            or approved['text'][a:b]!=text or approved['source_id']!=record.get('source_id')
            or approved['crop_id']!=record.get('crop_id')
            or approved['production_system']!=record.get('production_system')): return None
        for row in bound:
            span=approved['evidence_spans'].get(row['evidence_id'])
            if (not span or not a<=span['start_char']<span['end_char']<=b
                or approved['text'][span['start_char']:span['end_char']]!=row['statement']): return None
        locator=approved['locator']|{'chunk_start_char':a,'chunk_end_char':b}
        if record.get('locator')!=locator: return None
    else:
        if any(record.get('locator')!=row.get('locator') for row in bound): return None
        if not all(text in row['statement'] for row in bound): return None
    # SQL owns provenance, scope, limitations and publication metadata. The
    # index contributes only the verified raw span and chunk/ranking fields.
    result=dict(bound[0])
    result.update({key:record[key] for key in
        ('chunk_id','section_id','parent_chunk_id','text','score') if key in record})
    result.update(fact_ids=list(fact_ids),evidence_ids=list(dict.fromkeys(evidence_ids)),
                  crop_ids=[bound[0]['crop_id']])
    if approved:
        result.update(start_char=a,end_char=b,section_text_sha256=approved['text_sha256'],locator=locator,
            context_binding='PUBLISHED_FULL_SECTION_EXACT_SPAN',
            source_context_role='CONTEXT_ONLY; decision claims require the selected published SQL facts')
    return result


class PublishedSectionSearcher:
    """BM25 over currently SQL-approved sections, with independent fact bindings.

    Rebuild this small in-memory view from the fresh authority snapshot on each
    call. No model, persistent index, publication write or inferred permission.
    A section is one lexical document even if several eligible facts link to it.
    """
    def __init__(self,authority: PostgresAuthority,release_id: str):
        self.authority,self.release_id=authority,release_id

    def __call__(self,plan: QueryPlan,limit: int) -> list[dict]:
        snapshot=self.authority(plan)
        if snapshot['release_id']!=self.release_id: raise ValueError('SQL release changed')
        resolved=replace(plan,confirmed_stage_code=snapshot.get('confirmed_stage_code'))
        records=[];documents={}
        for section in snapshot.get('published_sections',[]):
            key=(section['source_version_id'],section['section_id'],section['text_sha256'])
            for fact in snapshot['records']:
                if fact['source_version_id']!=section['source_version_id']: continue
                identity=[self.release_id,*key,fact['fact_id']]
                chunk_id='sql-section-'+hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:32]
                raw=fact|{'chunk_id':chunk_id,'section_id':section['section_id'],'parent_chunk_id':None,
                    'text':section['text'],'section_text_sha256':section['text_sha256'],
                    'start_char':0,'end_char':len(section['text']),
                    'fact_ids':[fact['fact_id']],'evidence_ids':[fact['evidence_id']],
                    'locator':section['locator']|{'chunk_start_char':0,'chunk_end_char':len(section['text'])}}
                bound=sql_bound_context(raw,snapshot)
                if bound is None or hard_filter(bound,resolved,release_id=self.release_id): continue
                records.append((key,bound));documents[key]=section['text']
        keys=sorted(documents)
        scores=dict(zip(keys,BM25([documents[key] for key in keys]).score(plan.expanded)))
        ranked=[row|{'score':scores[key]} for key,row in records if scores[key]>0]
        return sorted(ranked,key=lambda row:(-row['score'],row['chunk_id']))[:limit]


class ExistingDecisionAdapter:
    """Feed selected IDs into the maintained Engine; never supply new rules."""
    def __init__(self,session,release_id): self.session,self.release_id=session,release_id

    def __call__(self,context):
        from app.schemas.chat import ChatRequest,DashboardTimeWindow
        from app.schemas.weather import WeatherContextResponse
        from app.schemas.hourly_weather import HourlyWeatherContextResponse
        from app.services.agronomy.decision import AgronomicDecisionEngine
        from app.services.agronomy.explanation import build_explanation
        from app.services.agronomy.presentation import advisory_sections
        if context.get('release_id')!=self.release_id or context.get('forecast_horizon_days')!=15:
            raise ValueError('Unified decision release/horizon mismatch')
        query=context['query_trace']
        if query.get('age_basis') not in {None,'DAS','DAT','DAC'}:
            raise ValueError('Exposure age is not a farm sowing/transplant/cutting age')
        if query.get('time_window_days') and query['time_window_days']>15:
            raise ValueError('Requested window exceeds the maintained15-day forecast')
        if query.get('age_days') is None or query.get('age_basis') is None or not query.get('production_system'):
            raise ValueError('Farm age, age basis and production system required for Decision Engine integration')
        forecasts=context['weather_forecast']
        if set(forecasts)-{'mos','hourly'} or 'mos' not in forecasts:
            raise ValueError('Pass existing server MOS/hourly contexts only')
        weather=WeatherContextResponse.model_validate(forecasts['mos']).model_copy(deep=True)
        hourly=(HourlyWeatherContextResponse.model_validate(forecasts['hourly']).model_copy(deep=True)
                if forecasts.get('hourly') is not None else None)
        if weather.requested_start is None or weather.requested_end is None:
            raise ValueError('Explicit server forecast window required')
        window=DashboardTimeWindow(start=weather.requested_start,end=weather.requested_end)
        if any(not 0<=row.lead_time_hours<=15*24 for row in weather.values):
            raise ValueError('MOS value exceeds the maintained15-day forecast')
        request=ChatRequest(question=query['original'],crop=query['crop_id'],
            crop_age_days=query.get('age_days'),age_basis=query.get('age_basis'),
            production_system=query.get('production_system'),variety=query.get('cultivar'),
            planting_method=query.get('planting_method'),production_goal=query.get('production_goal','leaf'),
            growth_stage=query.get('growth_stage'),observed_true_leaves=query.get('observed_true_leaves'),
            observed_height_cm=query.get('observed_height_cm'),
            field_observations=json.loads(query['field_observations_json']) if query.get('field_observations_json') else None,
            rag_version='v2',advisory_usage_mode='published',dashboard_window=window)
        structured=context['structured']
        selection={'fact_ids':{fid for row in context['evidence']+context['parent_context'] for fid in row['fact_ids']},
            'stage_ids':{row['stage_id'] for row in structured['stages']},
            'requirement_ids':{row['requirement_id'] for row in structured['requirements']},
            'practice_ids':{row['practice_id'] for row in structured['practices']}}
        selection['fact_ids'].update(context.get('retrieved_fact_ids',[]))
        selection['fact_ids'].update(fid for rows in structured.values() for row in rows for fid in row['fact_ids'])
        advisory=AgronomicDecisionEngine(self.session,self.release_id,mode='published').evaluate(
            request,weather,hourly,knowledge_selection=selection)
        sections=advisory_sections(advisory,request.question)
        explanation=build_explanation(advisory,request,hourly,sections) if hourly is not None else None
        return {'version':'unified-existing-engine-v1','question':query['original'],'engine':advisory,
            'sections':sections,'explanation_packet':explanation,
            'advice_plan':explanation['advice_plan'] if explanation else None,
            'knowledge_selection':{key:sorted(ids) for key,ids in selection.items()}}


class WordingUnavailable(RuntimeError):
    def __init__(self,code): super().__init__(code);self.code=code


class GeminiPlanWording:
    """Lazy async adapter: Gemini receives the decided plan, never raw rules."""
    def __init__(self,client_factory=None): self.client_factory=client_factory

    async def __call__(self,packet):
        if not packet.get('advice_plan'): raise WordingUnavailable('NO_SERVER_ADVICE_PLAN')
        from app.services.llm.gemini import GeminiClient,GeneratedAdviceText
        try:
            client=(self.client_factory or GeminiClient)()
            value=await client.express_advice(json.dumps({'question':packet['question'],
                'advice_plan':packet['advice_plan']},ensure_ascii=False))
            if hasattr(value,'model_dump'): value=value.model_dump(mode='json')
            return GeneratedAdviceText.model_validate(value).model_dump(mode='json')
        except Exception as exc:
            code=getattr(exc,'code','LLM_PROVIDER_UNAVAILABLE')
            if not isinstance(code,str) or not re.fullmatch('[A-Z_]{1,64}',code): code='LLM_PROVIDER_UNAVAILABLE'
            raise WordingUnavailable(code) from exc


def validate_existing_wording(packet,generated):
    from app.services.agronomy.explanation import validate_synthesis
    explanation=packet.get('explanation_packet')
    if not explanation: return False,'NO_SERVER_ADVICE_PLAN'
    return validate_synthesis(explanation,generated)


def render_existing_wording(packet,generated):
    from app.services.agronomy.explanation import explanation_sections
    from app.services.agronomy.presentation import render_sections
    sections=deepcopy(packet['sections'])
    if packet.get('explanation_packet'):
        sections=explanation_sections(sections,packet['explanation_packet'],synthesis=generated)
    return {'answer':render_sections(sections,'published'),'sections':sections}


def build_integrated_pipeline(session,release_id,*,searchers=None,enabled=False,wording_enabled=False,
                              gemini_client_factory=None,reranker=None,parent_loader=None,full_section_search=False):
    """Unrouted coordinator; both the release and provider gates default closed."""
    if type(wording_enabled) is not bool: raise ValueError('Wording gate must be an explicit boolean')
    if type(full_section_search) is not bool: raise ValueError('Full-section search gate must be an explicit boolean')
    if searchers and 'sql' in searchers: raise ValueError('The SQL searcher is owned by the authority adapter')
    if searchers and full_section_search and 'published_sections' in searchers:
        raise ValueError('Published-section search is owned by the authority adapter')
    authority=PostgresAuthority(session,release_id)
    adapters={'sql':SQLStructuredSearcher(authority),**(searchers or {})}
    if full_section_search: adapters['published_sections']=PublishedSectionSearcher(authority,release_id)
    return UnifiedRagPipeline(authority=authority,
        searchers=adapters,
        decision=ExistingDecisionAdapter(session,release_id),release_id=release_id,enabled=enabled,
        reranker=reranker,parent_loader=parent_loader,
        wording=GeminiPlanWording(gemini_client_factory) if wording_enabled else None,
        validator=validate_existing_wording,renderer=render_existing_wording)


def farm_context_from_request(request,weather,reference_time=None):
    """Forward the maintained typed Farm Context without inferring observations.

    Date age uses an explicit server reference (recorded even when defaulting
    to now). A start date supplies elapsed days, never DAS/DAT/DAC by itself.
    Weather and conditional question text never create field observations.
    """
    from datetime import datetime,timezone
    from zoneinfo import ZoneInfo
    from app.schemas.chat import ChatRequest
    from app.schemas.weather import WeatherContextResponse
    if isinstance(request,Mapping):
        for name in ('crop_age_days','observed_true_leaves'):
            if request.get(name) is not None and type(request[name]) is not int: raise ValueError('Invalid integer Farm Context field')
        if type(request.get('observed_height_cm')) is bool: raise ValueError('Invalid observed plant height')
    parsed=(request.model_copy(deep=True) if isinstance(request,ChatRequest) else ChatRequest.model_validate(request))
    reference=reference_time or datetime.now(timezone.utc)
    if not isinstance(reference,datetime) or reference.tzinfo is None: raise ValueError('Timezone-aware server reference required')
    age=parsed.crop_age_days
    if parsed.crop_start_date is not None:
        elapsed=(reference.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).date()-parsed.crop_start_date).days
        if not 0<=elapsed<=3650 or age is not None and age!=elapsed: raise ValueError('Crop date and age disagree at server reference')
        age=elapsed
    if parsed.dashboard_window is not None:
        mos=WeatherContextResponse.model_validate(weather['mos'])
        if mos.requested_start!=parsed.dashboard_window.start or mos.requested_end!=parsed.dashboard_window.end:
            raise ValueError('Server Weather window differs from the requested dashboard window')
    context={'crop_id':parsed.crop,'age_days':age,'age_basis':parsed.age_basis,
        'production_system':parsed.production_system,'cultivar':parsed.variety,
        'planting_method':parsed.planting_method,'production_goal':parsed.production_goal,
        'growth_stage':parsed.growth_stage,'observed_true_leaves':parsed.observed_true_leaves,
        'observed_height_cm':parsed.observed_height_cm,
        'field_observations':parsed.field_observations.model_dump(mode='json') if parsed.field_observations else None}
    trace={'server_reference_time':reference.isoformat(),
        'crop_start_date':parsed.crop_start_date.isoformat() if parsed.crop_start_date else None,
        'elapsed_age_days':age,'observation_policy':'EXPLICIT_TYPED_FIELDS_ONLY; no forecast/hypothetical-question inference'}
    return parsed.question,context,trace


class UnifiedRagPipeline:
    """Replacement-ready orchestration behind an explicit closed release gate.

    Search adapters expose search(plan, limit)->records. A reranker exposes
    (original_question, records)->same records with scores; it cannot introduce
    IDs. Wording is optional and must pass the existing server validator.
    """
    def __init__(self,*,authority: Callable,searchers: Mapping[str,Callable],decision: Callable,
                 release_id: str,enabled: bool=False,reranker: Callable | None=None,
                 parent_loader: Callable | None=None,wording: Callable | None=None,validator: Callable | None=None,
                 renderer: Callable | None=None):
        self.authority=authority; self.searchers=searchers; self.decision=decision; self.release_id=release_id
        if type(enabled) is not bool: raise ValueError('Release gate must be an explicit boolean')
        self.enabled=enabled; self.reranker=reranker; self.parent_loader=parent_loader
        self.wording=wording; self.validator=validator
        self.renderer=renderer

    def _prepare(self,question: str,*,crop_context: dict,weather: dict,candidate_k: int=20,context_k: int=6):
        if not self.enabled: raise RuntimeError('UNIFIED_RETRIEVAL_RELEASE_GATE_CLOSED')
        allowed={'crop_id','age_basis','age_days','production_system','cultivar','planting_method','production_goal',
                 'growth_stage','observed_true_leaves','observed_height_cm','field_observations'}
        if set(crop_context)-allowed: raise ValueError('Unsupported crop input; soil/sensors/irrigation schedules are not inputs')
        if candidate_k not in {10,20,30}: raise ValueError('Candidate k must be10/20/30')
        plan=understand(question,**crop_context)
        if not plan.crop_id: raise ValueError('A supported crop scope is required')
        authority=self.authority(plan)
        if authority['release_id']!=self.release_id: raise ValueError('SQL release changed')
        plan=replace(plan,confirmed_stage_code=authority.get('confirmed_stage_code'))
        records={}; rankings=[]
        for name,search in self.searchers.items():
            found=[]
            for row in search(plan,candidate_k):
                row=sql_bound_context(row,authority)
                if row is None: continue
                if hard_filter(row,plan,release_id=self.release_id): continue
                records[row['chunk_id']]=dict(row); found.append(row['chunk_id'])
            rankings.append(found)
        fused=rrf(rankings)[:candidate_k]
        pool=[records[cid]|{'score':score} for cid,score in fused]
        if self.reranker and pool:
            ranked=self.reranker(plan.original,deepcopy(pool))
            ranked_ids=[r['chunk_id'] for r in ranked];pool_ids=[r['chunk_id'] for r in pool]
            if len(ranked_ids)!=len(pool_ids) or len(set(ranked_ids))!=len(ranked_ids) or set(ranked_ids)!=set(pool_ids):
                raise ValueError('Reranker changed candidate IDs or duplicated candidates')
            # Use original immutable metadata/text; only accept finite scores.
            scores={r['chunk_id']:float(r['score']) for r in ranked}
            if not all(math.isfinite(v) for v in scores.values()): raise ValueError('Invalid reranker score')
            pool=sorted([row|{'score':scores[row['chunk_id']]} for row in pool],key=lambda row:-row['score'])
        # Recheck SQL immediately before assembling a decision packet.
        fresh=self.authority(plan)
        if fresh['release_id']!=self.release_id: raise ValueError('SQL release changed')
        plan=replace(plan,confirmed_stage_code=fresh.get('confirmed_stage_code'))
        pool=[bound for row in pool if (bound:=sql_bound_context(row,fresh)) is not None
              and hard_filter(bound,plan,release_id=self.release_id) is None]
        selected=select_context(pool,plan,context_k,release_id=self.release_id)
        def support_key(row):
            if row.get('context_binding')=='PUBLISHED_FULL_SECTION_EXACT_SPAN':
                # One displayed full-section view can support several distinct
                # eligible SQL assertions,each already rechecked in full above.
                return ('SQL_SECTION',row['source_version_id'],row['section_id'],
                    row['section_text_sha256'],row['start_char'],row['end_char'])
            return (row['source_version_id'],tuple(sorted(row['evidence_ids'])),
                json.dumps(row['locator'],sort_keys=True,ensure_ascii=False),re.sub(r'\s+',' ',row['text']).strip())
        selected_support={support_key(row) for row in selected}
        # One displayed excerpt may carry several distinct SQL assertions. Keep
        # their applicable IDs without merging scopes, values or studies.
        retrieved_fact_ids=sorted({fid for row in pool if support_key(row) in selected_support for fid in row['fact_ids']})
        parents=[]
        if self.parent_loader:
            for row in selected:
                parent=self.parent_loader(deepcopy(row))
                if not parent: continue
                if (parent.get('source_version_id')!=row['source_version_id'] or parent.get('section_id')!=row['section_id']
                    or hard_filter(parent,plan,release_id=self.release_id)): continue
                parent=sql_bound_context(parent,fresh)
                if parent is None: continue
                if row.get('context_binding')=='PUBLISHED_FULL_SECTION_EXACT_SPAN':
                    if (parent.get('context_binding')!='PUBLISHED_FULL_SECTION_EXACT_SPAN'
                        or row.get('parent_chunk_id')!=parent['chunk_id']
                        or not parent['start_char']<=row['start_char']<row['end_char']<=parent['end_char']): continue
                if parent not in parents: parents.append(parent)
        context={'query_trace':asdict(plan),'evidence':selected,'parent_context':parents,
            'retrieved_fact_ids':retrieved_fact_ids,
            'structured_facts':fresh['records'],'structured':fresh.get('structured',{}),
            'weather_forecast':weather,'crop_context':crop_context,'forecast_horizon_days':15,
            'release_id':self.release_id,
            'stage_resolution':fresh.get('stage_resolution'),
            'score_semantics':'ranking score, not probability or agronomic confidence'}
        packet=self.decision(deepcopy(context))
        return context,packet

    def _result(self,context,packet,generated,reason):
        result={'context':context,'decision':packet,'wording':generated,'validation':reason}
        if self.renderer:
            rendered=self.renderer(deepcopy(packet),deepcopy(generated))
            if set(rendered)!={'answer','sections'}: raise ValueError('Invalid server renderer contract')
            result.update(rendered)
        return result

    def _validate(self,context,packet,generated):
        if not isinstance(generated,Mapping): return self._result(context,packet,None,'INVALID_WORDING_PAYLOAD')
        accepted,reason=self.validator(deepcopy(packet),deepcopy(dict(generated)))
        if type(accepted) is not bool: raise ValueError('Validator must return a boolean decision')
        return self._result(context,packet,dict(generated) if accepted else None,reason)

    def run(self,question: str,*,crop_context: dict,weather: dict,candidate_k: int=20,context_k: int=6) -> dict:
        context,packet=self._prepare(question,crop_context=crop_context,weather=weather,candidate_k=candidate_k,context_k=context_k)
        if self.wording is None: return self._result(context,packet,None,'PROVIDER_NOT_CALLED')
        if self.validator is None: raise ValueError('Wording requires server claim/numeric/citation/applicability validator')
        if inspect.iscoroutinefunction(self.wording) or inspect.iscoroutinefunction(getattr(self.wording,'__call__',None)):
            raise ValueError('Use run_async for async wording')
        try: generated=self.wording(deepcopy(packet))
        except WordingUnavailable as exc: return self._result(context,packet,None,exc.code)
        if inspect.isawaitable(generated):
            if inspect.iscoroutine(generated): generated.close()
            raise ValueError('Use run_async for async wording')
        return self._validate(context,packet,generated)

    async def run_async(self,question: str,*,crop_context: dict,weather: dict,candidate_k: int=20,context_k: int=6) -> dict:
        context,packet=self._prepare(question,crop_context=crop_context,weather=weather,candidate_k=candidate_k,context_k=context_k)
        if self.wording is None: return self._result(context,packet,None,'PROVIDER_NOT_CALLED')
        if self.validator is None: raise ValueError('Wording requires server claim/numeric/citation/applicability validator')
        try:
            generated=self.wording(deepcopy(packet))
            if inspect.isawaitable(generated): generated=await generated
        except WordingUnavailable as exc: return self._result(context,packet,None,exc.code)
        return self._validate(context,packet,generated)

    def run_request(self,request,*,weather: dict,reference_time=None,candidate_k: int=20,context_k: int=6):
        if not self.enabled: raise RuntimeError('UNIFIED_RETRIEVAL_RELEASE_GATE_CLOSED')
        question,context,trace=farm_context_from_request(request,weather,reference_time)
        result=self.run(question,crop_context=context,weather=weather,candidate_k=candidate_k,context_k=context_k)
        result['context']['request_normalization']=trace
        return result

    async def run_request_async(self,request,*,weather: dict,reference_time=None,candidate_k: int=20,context_k: int=6):
        if not self.enabled: raise RuntimeError('UNIFIED_RETRIEVAL_RELEASE_GATE_CLOSED')
        question,context,trace=farm_context_from_request(request,weather,reference_time)
        result=await self.run_async(question,crop_context=context,weather=weather,candidate_k=candidate_k,context_k=context_k)
        result['context']['request_normalization']=trace
        return result
