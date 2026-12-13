"""Read-only corpus reconciliation, locator repair and applicability-aware review.

The run05 Cartesian matrix is a historical artifact, never an acquisition queue.
All writes are local candidate artifacts. No models, embeddings or publication.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import json
from pathlib import Path
import re
import sys
import unicodedata
from urllib.parse import urljoin

from . import corpus_expansion as core

CONFIG = 'configs/rag_sources/agro_deep_extraction_targets.json'
DEEP_VARIABLES = (*core.VARIABLES, 'transplant_age', 'projected_plant_area',
                  'stomatal_guard_cell_length', 'stomatal_guard_cell_width', 'leaf_dry_matter_content',
                  'incubation_temperature', 'temperature_compartment_unspecified',
                  'leaf_serration_days', 'herbage_yield', 'biomass_yield_unspecified')
DEEP_KINDS = (*core.KINDS, 'ENVIRONMENT_REFERENCE', 'SOURCE_REFERENCE')


def rows(path):
    return [json.loads(line) for line in Path(path).read_text(encoding='utf-8-sig').splitlines() if line]


def public_asset(url, cache):
    """One verified system-CA fallback for a requests CA-bundle error.

    Keep the failed receipt; never disable certificate verification, solve an
    access challenge or repeatedly retry a failed publisher endpoint.
    """
    first=core.fetch_asset(url,cache)
    if not str(first.get('blocker','')).startswith('SSLError:'):
        return first
    receipt=cache/'requests'/(core.sha(url+':system_ca_verified')+'.json')
    if receipt.exists():
        row=core.read(receipt)
        if row.get('raw_path') and core.sha(Path(row['raw_path']).read_bytes())!=row['sha256']:
            raise ValueError('System-CA original changed')
        return row
    import ssl
    import urllib.request
    row={'requested_url':url,'attempted_at':core.now(),'transport':'urllib system trust store; certificate and hostname verification enabled',
         'previous_failed_attempt':first}
    try:
        request=urllib.request.Request(url,headers={'User-Agent':'AgroWeatherResearch/1.0 (source verification)'})
        with urllib.request.urlopen(request,timeout=40,context=ssl.create_default_context()) as response:
            raw=response.read(); row.update(http_status=response.status,final_url=response.url,content_type=response.headers.get('Content-Type'))
        digest=core.sha(raw); path=cache/'raw'/(digest+('.pdf' if core.is_pdf(raw) else '.html'))
        path.parent.mkdir(parents=True,exist_ok=True); path.write_bytes(raw)
        doc=core.parse_document(raw,row['final_url']); parsed=cache/'parsed'/(digest+'.json'); core.write(parsed,doc)
        blocker=core.access_blocker(doc['text'])
        row.update(sha256=digest,raw_path=str(path.resolve()),parsed_path=str(parsed.resolve()),bytes=len(raw),
                   fetched_at=core.now(),status='HOLD_ACCESS_CHALLENGE' if blocker else 'DOWNLOADED',blocker=blocker)
    except Exception as error:
        row.update(status='FAILED',blocker=type(error).__name__+': '+str(error))
    core.write(receipt,row)
    return row


@lru_cache(maxsize=600)
def unicode_text(value):
    chars, offsets = [], []
    for i, ch in enumerate(value):
        for c in unicodedata.normalize('NFKD', ch):
            if c.isspace():
                if chars and chars[-1] != ' ':
                    chars.append(' ')
                    offsets.append(i)
            else:
                chars.append(c)
                offsets.append(i)
    return ''.join(chars).strip(), offsets


def normalized_span(text, quote):
    """Compatibility Unicode + whitespace only; preserve case and diacritics.

    Character maps recover an original-text locator rather than locating an
    accent-stripped surrogate. Combining marks remain significant.
    """
    hay, positions = unicode_text(text)
    needle, _ = unicode_text(quote)
    at = hay.find(needle) if needle else -1
    if at < 0:
        return None
    return positions[at], positions[at + len(needle) - 1] + 1


def original_parts(raw_path):
    raw = Path(raw_path).read_bytes()
    if core.is_pdf(raw):
        import fitz
        with fitz.open(stream=raw, filetype='pdf') as pdf:
            return [{'part_index': i, 'page_physical': i + 1, 'kind': 'page',
                     'locator': f'PDF physical page {i + 1}', 'heading_path': [],
                     'text': p.get_text('text')} for i, p in enumerate(pdf)]
    if raw.lstrip().startswith(b'<?xml'):
        return core.parse_document(raw, '')['parts']
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(raw, 'html.parser')
    for tag in soup(['script', 'style', 'noscript']):
        tag.decompose()
    # Reproduce historical text including inter-node newlines. The unique
    # anchor offsets become a repaired locator; prose section names stay held.
    return [{'part_index': 0, 'page_physical': None, 'kind': 'html_document',
             'heading_path': [], 'locator': 'Original HTML text', 'text': soup.get_text('\n')}]


def check_evidence(evidence, parts, raw_sha):
    quote, locator = evidence['statement'], evidence.get('locator') or {}
    expected = locator.get('pdf_pages_zero_based')
    if expected is None and locator.get('pdf_page_zero_based') is not None:
        expected = [locator['pdf_page_zero_based']]
    expected = [i + 1 for i in expected] if isinstance(expected, list) else []
    if not expected and isinstance(locator.get('printed_page'), int):
        expected = [p['page_physical'] for p in parts if p.get('page_physical') and
                    p['text'].strip().splitlines()[0].strip() == str(locator['printed_page'])]
    matches = []
    for part in parts:
        text = part['text']
        at = text.find(quote)
        span = (at, at + len(quote)) if at >= 0 else normalized_span(text, quote)
        if span:
            matches.append((part, span, 'EXACT' if at >= 0 else 'UNICODE_WHITESPACE_ONLY'))
    preferred = [m for m in matches if m[0].get('page_physical') in expected]
    if not preferred and len(expected) > 1:
        selected = [p for p in parts if p.get('page_physical') in expected]
        # PDF running page numbers interrupt a sentence across a page break.
        # Remove only a standalone first-line running number, never body digits.
        joined = '\n'.join(re.sub(r'^\s*\d+\s*\n', '', p['text'], count=1) for p in selected)
        if normalized_span(joined, quote):
            return {'evidence_id': evidence['evidence_id'], 'source_version_id': evidence['source_version_id'],
                    'crop_id': evidence['crop_id'], 'original_locator': locator, 'original_statement': quote,
                    'raw_sha256': raw_sha, 'text_status': 'UNICODE_WHITESPACE_AND_RUNNING_PAGE_HEADER',
                    'locator_status': 'CONFIRMED_MULTI_PAGE', 'match_count': 1,
                    'repaired_locator': {'page_physical': expected, 'part_indices': [p['part_index'] for p in selected],
                                        'method': 'join specified pages after removing standalone first-line page number'},
                    'matched_original_text': joined, 'verification_status': 'VERIFIED_RESEARCH', 'runtime_eligible': False}
    chosen = (preferred or matches or [None])[0]
    result = {'evidence_id': evidence['evidence_id'], 'source_version_id': evidence['source_version_id'],
              'crop_id': evidence['crop_id'], 'original_locator': locator, 'original_statement': quote,
              'raw_sha256': raw_sha, 'match_count': len(matches), 'runtime_eligible': False}
    if not chosen:
        result.update(text_status='CONTENT_MISMATCH_OR_EXTRACTION_GAP', locator_status='UNRESOLVED',
                      verification_status='EVIDENCE_FOUND_UNVERIFIED')
        return result
    part, (start, end), kind = chosen
    actual = part['text'][start:end]
    result.update(text_status=kind, matched_original_text=actual,
                  repaired_locator={'part_index': part['part_index'], 'page_physical': part.get('page_physical'),
                                    'locator': part['locator'], 'span_start': start, 'span_end': end,
                                    'heading_path': part.get('heading_path', [])},
                  locator_status=('CONFIRMED_PAGE' if preferred else 'CORRECTED_PAGE' if expected else
                                  'RESOLVED_UNIQUE_TEXT_ANCHOR' if len(matches) == 1 else 'AMBIGUOUS_ANCHOR'),
                  original_section_validation='PAGE_AND_ANCHOR_ONLY' if expected else 'SECTION_LABEL_NOT_INDEPENDENTLY_CONFIRMED',
                  verification_status='VERIFIED_RESEARCH' if preferred or (not expected and len(matches) == 1) else 'EVIDENCE_FOUND_UNVERIFIED')
    return result


def acquire(root, previous, cache, snapshot):
    config = core.read(root / CONFIG)
    old_sources = rows(previous / 'agro_sources.jsonl') + core.candidates(root)
    old_sources += rows(previous / 'candidate_evidence.jsonl')
    dedup = []
    for source in config['sources']:
        hits = []
        for old in old_sources:
            same_url = core.canonical(old.get('canonical_url') or old.get('url') or old.get('source_url') or '') == core.canonical(source['url'])
            old_doi = old.get('doi') or core.metadata_doi(old)
            same_doi = bool(source.get('doi') and old_doi and source['doi'].lower() == old_doi.lower())
            same_title = core.fold(source['title']) == core.fold(old.get('title') or old.get('original_title') or '')
            if same_url or same_doi or same_title:
                hits.append(old.get('source_id') or old.get('candidate_id'))
        dedup.append({'candidate_id': source['candidate_id'], 'url': source['url'], 'doi': source.get('doi'),
                      'title': source['title'], 'authors': source.get('authors'), 'year': source.get('year'),
                      'existing_matches': sorted(set(hits)), 'pre_download_status': 'SAME_DOCUMENT' if hits else 'NO_EXACT_REGISTRY_MATCH',
                      'limitations': 'Authors/year/title similarity and citation lineage require fulltext check; unavailable fields are null. No independence inferred from a new URL.'})
    core.table(cache / 'pre_acquisition_dedup.csv', dedup)
    def task(source):
        assets = [{**public_asset(source['url'], cache), 'role': 'manifest_url'}]
        urls = [source.get('explicit_pdf'), source.get('public_xml')]
        if assets[0]['status'] == 'DOWNLOADED' and assets[0].get('parsed_path'):
            doc = core.read(assets[0]['parsed_path'])
            urls += doc['metadata'].get('citation_pdf_url', [])
            urls += [l['url'] for l in doc['links'] if re.search(r'pdf|download', core.fold(l['text']))
                     and any(s in l['url'] for s in ('.pdf', '/download/', '/_pdf'))]
        for url in list(dict.fromkeys(u for u in urls if u))[:3]:
            assets.append({**public_asset(urljoin(source['url'], url), cache), 'role': 'linked_fulltext'})
        core.write(cache / 'candidates' / (source['candidate_id'] + '.json'), {'candidate_id': source['candidate_id'], 'assets': assets})
        print(source['candidate_id'], [(a['status'], a.get('bytes')) for a in assets], flush=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(task, config['sources']))
    for recovery in config['recoveries']:
        a = {**core.fetch_asset(recovery['url'], cache), 'role': 'verified_public_alternate'}
        core.write(cache / 'candidates' / (recovery['candidate_id'] + '.json'), {'candidate_id': recovery['candidate_id'], 'assets': [a]})
    tables = core.read(snapshot / 'tables.json')
    selected = [s for s in tables['agro_sources'] if core.canonical(s['canonical_url']) == core.canonical(config['historical_recovery']['canonical_url'])]
    if not selected:
        raise ValueError('Historical S01 decision PDF not found')
    versions = [v for v in tables['agro_source_versions'] if v['source_id'] in {s['source_id'] for s in selected}]
    assets = []
    for digest in sorted({v['content_hash'] for v in versions}):
        raw = next((snapshot / 'raw').glob(digest + '.*'))
        if core.sha(raw.read_bytes()) != digest:
            raise ValueError('Historical PDF hash mismatch')
        parsed = cache / 'parsed' / (digest + '.json')
        if not parsed.exists():
            core.write(parsed, core.parse_document(raw.read_bytes(), config['historical_recovery']['canonical_url']))
        assets.append({'status': 'DOWNLOADED', 'role': 'historical_same_document', 'sha256': digest,
                       'raw_path': str(raw.resolve()), 'parsed_path': str(parsed.resolve()),
                       'requested_url': config['historical_recovery']['canonical_url'],
                       'original_source_ids': [s['source_id'] for s in selected],
                       'original_version_ids': [v['source_version_id'] for v in versions if v['content_hash'] == digest],
                       'fresh_download': False})
    core.write(cache / 'candidates' / 'S01.json', {'candidate_id': 'S01', 'assets': assets})


VARIABLE_ALIASES = {
    'fully_expanded_leaf_count': 'leaf_count', 'true_leaf_count': 'leaf_count', 'leaves_per_plant': 'leaf_count',
    'germination_percentage': 'germination_rate', 'reported_germination_time': 'germination_days',
    'regrowth_harvest_after_first_cut': 'regrowth', 'harvest_ready_window': 'harvest_age',
    'first_thinned_seedling_harvest': 'harvest_age', 'experimental_harvest_timing': 'harvest_age',
    'leaf_harvest_start': 'harvest_age', 'first_harvest_after_planting': 'harvest_age',
    'experimental_transplant_timing': 'growth_stage', 'transplant_ready_window': 'growth_stage',
    'source_high_temperature': 'air_temperature', 'source_optimal_temperature': 'air_temperature',
    'source_suitable_temperature': 'air_temperature', 'source_growth_temperature': 'air_temperature',
    'source_air_relative_humidity': 'air_relative_humidity', 'source_daylight_duration': 'photoperiod',
    'Kc_initial': 'kc', 'Kc_development': 'kc', 'Kc_mid_season': 'kc', 'Kc_late_season': 'kc',
    'irrigation_frequency': 'irrigation', 'germination_temperature': 'temperature_compartment_unspecified',
    'rain': 'heavy_rainfall', 'temperature': 'air_temperature', 'water': 'water_requirement',
    'water_stress': 'water_deficit', 'light': 'light_reference', 'humidity': 'moisture_unspecified',
    'AIR_TEMPERATURE': 'air_temperature', 'TEMPERATURE_UNSPECIFIED': 'temperature_compartment_unspecified',
    'RELATIVE_HUMIDITY': 'air_relative_humidity', 'RAINFALL': 'heavy_rainfall', 'KC': 'kc',
    'SHORTWAVE_RADIATION': 'solar_radiation', 'LIGHT_REFERENCE': 'light_reference',
    'WIND_SPEED': 'wind', 'WATER_NEED_REFERENCE': 'water_requirement',
    'MOISTURE_UNSPECIFIED': 'moisture_unspecified', 'MOISTURE_ON_LEAVES': 'leaf_wetness_duration',
}
PRACTICES = {'FERTILIZATION': 'nutrition', 'PEST_DISEASE_MONITORING': 'pest_disease', 'WATERING_CHECK': 'irrigation',
             'IPM': 'ipm', 'THINNING': 'care_practice', 'TRANSPLANTING': 'care_practice', 'HARVEST': 'harvest_practice',
             'RAIN_PROTECTION': 'heavy_rainfall', 'DRAINAGE': 'care_practice', 'SHADING': 'shading',
             'REGROWTH_CARE': 'regrowth', 'POST_HARVEST': 'harvest_practice', 'FLOOD_RECOVERY': 'care_practice'}
STAGE_ALIASES = {'HARVEST_READY': 'HARVEST', 'READY_TO_HARVEST': 'HARVEST', 'EARLY_SEEDLING': 'SEEDLING',
                 'EARLY_VEGETATIVE': 'LEAF_DEVELOPMENT', 'VEGETATIVE_GROWTH': 'LEAF_DEVELOPMENT',
                 'SIX_TO_EIGHT_FULLY_EXPANDED_LEAVES': 'LEAF_DEVELOPMENT',
                 'THREE_TO_FOUR_TRUE_LEAVES': 'SEEDLING', 'TWO_TO_THREE_TRUE_LEAVES': 'SEEDLING',
                 'FOUR_TO_FIVE_LEAVES': 'SEEDLING', 'POST_TRANSPLANT_ESTABLISHMENT': 'SEEDLING',
                 'LEAF_HARVEST_START': 'HARVEST', 'EXPERIMENTAL_TRANSPLANT': 'SEEDLING',
                 'EXPERIMENTAL_WHOLE_PLANT_HARVEST': 'HARVEST', 'THINNED_SEEDLING_FIRST_HARVEST': 'HARVEST'}


def semantic_mapping(fact, evidence, verification, group):
    """Interpret explicit structured fields, preserving every unhandled payload.

    Never derive morphology from age or a chemical recommendation from dosage.
    General records retain GENERAL even if their prose mentions a stage.
    """
    p = fact['fact_payload']
    mappings = []
    stage = p.get('stage_code') or evidence.get('stage_code')
    stage = STAGE_ALIASES.get(stage, stage) if stage else 'GENERAL'
    if stage not in core.STAGES:
        stage = 'GENERAL'
    def add(variable, kind, value=None, path='', specific_stage=None):
        variable = VARIABLE_ALIASES.get(variable, variable)
        if not variable:
            return
        mappings.append({'variable': variable, 'knowledge_type': kind, 'growth_stage': specific_stage or stage,
                         'source_value': value, 'payload_path': path})
    for i, m in enumerate(p.get('measurements', [])):
        variable = VARIABLE_ALIASES.get(m.get('variable'),m.get('variable'))
        kind = 'GROWTH_OBSERVATION' if variable in core.GROWTH | {'growth_stage','transplant_age'} else 'ENVIRONMENT_REFERENCE'
        add(variable, kind, m, f'measurements[{i}]', 'REGROWTH' if variable=='regrowth' else 'HARVEST' if variable=='harvest_age' else None)
    for i, env in enumerate(p.get('environment_references', [])):
        add(env.get('metric') or env.get('source_variable'), 'ENVIRONMENT_REFERENCE', env, f'environment_references[{i}]')
    if 'structured_requirement' in p and not p.get('environment_references'):
        add(p['structured_requirement'].get('metric'), 'ENVIRONMENT_REFERENCE', p['structured_requirement'], 'structured_requirement')
    if 'structured_practice' in p:
        practice = p['structured_practice']
        add(PRACTICES.get(practice['practice_type'], 'care_practice'), 'CARE_RECOMMENDATION', practice, 'structured_practice')
    for i, definition in enumerate(p.get('morphological_stage_definitions', [])):
        code = definition.get('stage_code')
        mapped = STAGE_ALIASES.get(code, code)
        add('growth_stage', 'GROWTH_OBSERVATION', definition, f'morphological_stage_definitions[{i}]', mapped if mapped in core.STAGES else 'GENERAL')
    for i, observation in enumerate(p.get('lifecycle_observations', [])):
        code = observation.get('stage_estimate_code')
        mapped = STAGE_ALIASES.get(code, code)
        add('growth_stage', 'GROWTH_OBSERVATION', observation, f'lifecycle_observations[{i}]', mapped if mapped in core.STAGES else 'GENERAL')
    if not mappings and p.get('normalized_observation',{}).get('stage_estimate_code'):
        observation=p['normalized_observation']; code=observation['stage_estimate_code']; mapped=STAGE_ALIASES.get(code,code)
        add('growth_stage','GROWTH_OBSERVATION',observation,'normalized_observation',mapped if mapped in core.STAGES else 'GENERAL')
    if not mappings and p.get('growth_observation'):
        observation=p['growth_observation']
        variable='germination_days' if observation.get('event')=='seed_germination' else 'plant_height' if observation.get('height_min_cm') is not None else 'growth_quality_observation'
        add(variable,'GROWTH_OBSERVATION',observation,'growth_observation')
    if not mappings:
        kind = p.get('canonical_record_kind') or p.get('record_kind')
        if kind == 'HARVEST_WINDOW' or 'harvest' in fact['fact_type']:
            add('harvest_age' if fact.get('age_basis') else 'harvest_practice', 'GROWTH_OBSERVATION', p, 'fact_payload', 'HARVEST')
        elif p.get('measurement'):
            add(p['measurement'], 'GROWTH_OBSERVATION', p, 'measurement')
        elif 'fertili' in fact['fact_type'] or 'nutrient' in fact['fact_type']:
            add('nutrition', 'SOURCE_REFERENCE', p, 'fact_payload')
        elif 'true_leaf' in fact['fact_type'] or 'thinning' in fact['fact_type'] or 'transplant' in fact['fact_type']:
            add('growth_stage', 'GROWTH_OBSERVATION', p, 'fact_payload')
        elif p.get('weather_dimensions'):
            for dimension in p['weather_dimensions']:
                add(dimension, 'ENVIRONMENT_REFERENCE', p, 'weather_dimensions')
        else:
            explicit_types={'upland_production_scope':'production_system','leaf_vs_seed_goal':'production_goal',
                            'lettuce_type_scope_reference':'cultivar_group','lettuce_type_morphology_comparison':'head_lettuce_comparator',
                            'soil_environment_reference':'soil_context','cai_cuc_seed_treatment_reference':'seed_treatment_context',
                            'cai_cuc_repeated_cut_reference':'regrowth','ambiguous_irrigation_period_reference':'irrigation',
                            'source_observation_reference':'germination_days'}
            add(explicit_types.get(fact['fact_type'],'unresolved_source_observation'), 'SOURCE_REFERENCE', p, 'fact_payload',
                'REGROWTH' if fact['fact_type']=='cai_cuc_repeated_cut_reference' else None)
    return {'fact_id': fact['fact_id'], 'evidence_id': fact['evidence_id'], 'crop_id': fact['crop_id'],
            'source_version_id': fact['source_version_id'], 'document_group': group,
            'fact_type': fact['fact_type'], 'original_review_status': fact['review_status'],
            'original_payload': p, 'semantic_mappings': mappings, 'age_basis': fact.get('age_basis'),
            'age_min_days': fact.get('age_min_days'), 'age_max_days': fact.get('age_max_days'),
            'mapping_method': 'EXPLICIT_SCHEMA_FIELDS_V1',
            'mapping_status': 'PARTIAL' if any(m['variable']=='unresolved_source_observation' for m in mappings) else 'MAPPED_WITH_SCOPE_LIMITS',
            'source_verification': verification['verification_status'],
            'field_applicability': 'UNVALIDATED_LOCAL_TRANSFER', 'runtime_eligible': False,
            'limitations': p.get('limitations'), 'establishes_stage_interval': False,
            'duplicate_parent_fact_id': p.get('normalization_parent_fact_id')}


def requirement_policy():
    """Proposed information requirements, not scientific parameter claims."""
    result = []
    for crop in core.CROPS:
        for stage in ('GERMINATION', 'SEEDLING', 'LEAF_DEVELOPMENT', 'HARVEST'):
            result.append(dict(crop_id=crop, growth_stage=stage, variable='growth_stage', knowledge_type='GROWTH_OBSERVATION',
                               priority='A', required_for_runtime=True, rationale='Stage/event definition and separately recorded age basis; no interval inferred'))
        for variable, stage, kind, rationale in [
            ('leaf_count','LEAF_DEVELOPMENT','GROWTH_OBSERVATION','Observed morphology aids stage estimation'),
            ('harvest_age','HARVEST','GROWTH_OBSERVATION','Source-bound harvest event and age basis'),
            ('air_temperature','GENERAL','ENVIRONMENT_REFERENCE','Air temperature reference; assay/soil/leaf temperature cannot substitute'),
            ('air_relative_humidity','GENERAL','ENVIRONMENT_REFERENCE','Atmospheric RH; never leaf RWC'),
            ('vpd','GENERAL','ENVIRONMENT_REFERENCE','Atmospheric water demand; chronic chamber response alone is insufficient for field rules'),
            ('radiation','GENERAL','ENVIRONMENT_REFERENCE','Keep PPFD/DLI/shortwave definitions distinct'),
            ('heavy_rainfall','GENERAL','ENVIRONMENT_REFERENCE','Weather exposure and qualitative rain protection'),
            ('wind','GENERAL','ENVIRONMENT_REFERENCE','Wind exposure or source-backed protection'),
            ('kc_etc','GENERAL','ENVIRONMENT_REFERENCE','Source-system Kc/ETc model references; no irrigation dose'),
            ('care_practice','GENERAL','CARE_RECOMMENDATION','Conditional nonchemical care guidance'),
            ('harvest_practice','HARVEST','CARE_RECOMMENDATION','Harvest criteria/practice for leaf-production goal')]:
            result.append(dict(crop_id=crop,growth_stage=stage,variable=variable,knowledge_type=kind,priority='A',required_for_runtime=True,rationale=rationale))
        for variable in sorted(core.PHYSIOLOGY | {'fresh_biomass','dry_biomass','leaf_area'}):
            result.append(dict(crop_id=crop,growth_stage='GENERAL',variable=variable,knowledge_type='PHYSIOLOGICAL_RESEARCH',
                               priority='B',required_for_runtime=False,rationale='Optional research inventory across source stages; not required for every stage'))
        # Exclusions are cultivation-system scope decisions, not claims that a
        # species can never regrow. Only two supplied source systems support it.
        result.append(dict(crop_id=crop,growth_stage='REGROWTH',variable='regrowth',knowledge_type='GROWTH_OBSERVATION',
                           priority='A',required_for_runtime=crop in {'rau_muong','cai_cuc'},
                           exclusion=None if crop in {'rau_muong','cai_cuc'} else 'NOT_APPLICABLE',
                           rationale='Repeated-cut source system only; other selected systems are single-harvest scope'))
        result.append(dict(crop_id=crop,growth_stage='GENERAL',variable='soil_runtime_input',knowledge_type='INPUT_POLICY',
                           priority='C',required_for_runtime=False,exclusion='NOT_REQUIRED_FOR_RUNTIME',rationale='User excludes soil runtime inputs; study soil context is retained separately'))
    return result


def matches_requirement(req, observation):
    if req['crop_id'] != observation['crop_id']:
        return False
    var, target = observation['variable'], req['variable']
    variables = {'radiation': {'solar_radiation','ppfd','par','dli','light_reference','shading','photoperiod'},
                 'kc_etc': {'kc','etc','et0'}, 'care_practice': {'care_practice','irrigation','shading','ipm','pest_disease','heavy_rainfall'},
                 'growth_stage': {'growth_stage','germination_days','true_leaf_days','transplant_age','harvest_age'}}
    if var not in variables.get(target, {target}):
        return False
    if req['knowledge_type'] == 'PHYSIOLOGICAL_RESEARCH':
        return observation['knowledge_type'] in {'GROWTH_OBSERVATION','EXPERIMENTAL_RESPONSE','SOURCE_REFERENCE'}
    if req['growth_stage'] != observation['growth_stage']:
        return False
    kind = observation['knowledge_type']
    if req['knowledge_type'] == 'ENVIRONMENT_REFERENCE':
        return kind in {'ENVIRONMENT_REFERENCE','OPTIMAL_RANGE','OBSERVED_ENVIRONMENT','STRESS_THRESHOLD','CARE_RECOMMENDATION'}
    return kind == req['knowledge_type']


def legacy_conflict_note(mapping):
    payload=mapping['original_payload']
    explicit=payload.get('source_table_conflict')
    if explicit:
        return explicit
    if 'conflict' in mapping['fact_type']:
        return mapping.get('limitations') or 'Explicit legacy conflict classification; context review required'
    return None


def coverage(requirements, observations, pending_by_crop):
    result = []
    for req in requirements:
        found = [o for o in observations if matches_requirement(req,o)]
        verified = [o for o in found if o['source_verification']=='VERIFIED_RESEARCH']
        if req.get('exclusion'):
            status = req['exclusion']
        elif any(o.get('conflict_note') for o in found):
            status = 'CONFLICTED'
        elif verified:
            status = 'VERIFIED_RESEARCH' if not req['required_for_runtime'] else 'PARTIAL'
        elif found:
            status = 'EVIDENCE_FOUND_UNVERIFIED'
        elif pending_by_crop.get(req['crop_id']):
            status = 'NOT_REVIEWED'
        else:
            status = 'MISSING_SOURCE'
        result.append({**req,'status':status,'requirement_policy':'PROPOSED_INFORMATION_REQUIREMENT_V1',
                       'denominator_included':bool(req['required_for_runtime'] and status not in {'NOT_APPLICABLE','NOT_REQUIRED_FOR_RUNTIME'}),
                       'evidence_ids':sorted({o['evidence_id'] for o in found}), 'measurement_count':len(found),
                       'source_stages':sorted({o['growth_stage'] for o in found}),
                       'document_groups':sorted({o['document_group'] for o in found}),
                       'verified_research_evidence_count':len({o['evidence_id'] for o in verified}),
                       'verified_applicable_count':0, 'local_transfer_validated':False,
                       'remaining_action':'Review pending source sections and scope; external search only after those reviews' if pending_by_crop.get(req['crop_id']) else 'Targeted discovery for this meaningful gap' if not found else 'Independent scope/local applicability review'})
    # Additional observed combinations are inventoried, not made requirements.
    grouped = defaultdict(list)
    for o in observations:
        grouped[o['crop_id'],o['growth_stage'],o['variable'],o['knowledge_type']].append(o)
    keys = {(r['crop_id'],r['growth_stage'],r['variable'],r['knowledge_type']) for r in result}
    for key, values in sorted(grouped.items()):
        if key in keys: continue
        result.append(dict(zip(['crop_id','growth_stage','variable','knowledge_type'],key),
                           priority='C' if key[3]=='EXPERIMENTAL_CONDITION' else 'OBSERVED',required_for_runtime=False,
                           denominator_included=False,rationale='Actual observed combination; no Cartesian expansion',
                           status='CONFLICTED' if any(o.get('conflict_note') for o in values) else 'VERIFIED_RESEARCH' if all(o['source_verification']=='VERIFIED_RESEARCH' for o in values) else 'EVIDENCE_FOUND_UNVERIFIED',
                           evidence_ids=sorted({o['evidence_id'] for o in values}),measurement_count=len(values),
                           document_groups=sorted({o['document_group'] for o in values}),verified_applicable_count=0,
                           local_transfer_validated=False))
    return result


def build(args):
    out, cache, previous, snapshot = args.out, args.cache, args.previous, args.snapshot
    if not out or out.exists():
        raise ValueError('Use a new output directory')
    out.mkdir(parents=True)
    started = core.now()
    code_sha = core.sha(Path(__file__).read_bytes())
    tables = core.read(snapshot / 'tables.json')
    historical = {k: rows(previous / (k + '.jsonl')) for k in ('agro_sources','agro_source_versions','agro_evidence','agro_facts')}
    receipt = core.read(snapshot / 'snapshot_receipt.json') if (snapshot / 'snapshot_receipt.json').exists() else None
    comparisons = {}
    for name, live_rows in tables.items():
        old = historical.get(name)
        comparisons[name] = {'live_count':len(live_rows) if receipt else None,'snapshot_count':len(live_rows),
                             'historical_count':len(old) if old is not None else None,
                             'rows_equal_to_run05':sorted(live_rows,key=core.dump)==sorted(old,key=core.dump) if old is not None else None}
    original_files = {}
    versions = {v['source_version_id']:v for v in tables['agro_source_versions']}
    by_hash = defaultdict(list)
    for v in versions.values():
        digest = v['content_hash']
        raw = next((snapshot/'raw').glob(digest+'.*'))
        if core.sha(raw.read_bytes()) != digest: raise ValueError('Original bytes changed')
        original_files[digest] = raw
        by_hash[digest].append(v)
    points = core.read(snapshot/'active_qdrant_points.json')
    old_points = core.read(Path('.runtime/rag_research/run_20261122_v3/active_qdrant_points.json'))
    point_hash = lambda ps:core.sha(core.dump(sorted(ps,key=lambda p:str(p['id']))))
    live = {'captured_at':receipt.get('captured_at') if receipt else None,'status':'LIVE_READ_ONLY' if receipt else 'HISTORICAL_ONLY',
            'blocker':None if receipt else 'Live snapshot not available', 'tables':comparisons,
            'original_versions_hash_verified':len(versions), 'distinct_original_assets':len(original_files),
            'release_id':receipt.get('release_id') if receipt else None,
            'collections':receipt.get('collections') if receipt else None,
            'active_points_count':len(points),'active_points_canonical_sha256':point_hash(points),
            'active_points_equal_to_historical':point_hash(points)==point_hash(old_points),
            'snapshot_tables_sha256':core.sha((snapshot/'tables.json').read_bytes()),
            'writes':{'postgres':0,'minio':0,'qdrant':0,'providers':0,'publication':0},
            'snapshot_method':'PostgreSQL REPEATABLE READ, READ ONLY; MinIO get_bytes; Qdrant get/scroll with vectors. No service startup, migration or active-release change.'}
    core.write(out/'live_inventory.json',live)
    # Recompute the old evidence against immutable originals, including page
    # boundaries. A saved diagnostic is never used as verification ground truth.
    raw_parts = {digest:original_parts(path) for digest,path in original_files.items()}
    verified = [check_evidence(e,raw_parts[versions[e['source_version_id']]['content_hash']],versions[e['source_version_id']]['content_hash']) for e in tables['agro_evidence']]
    import csv
    with (previous/'baseline_evidence_qc.csv').open(encoding='utf-8-sig',newline='') as stream:
        old_qc={r['evidence_id']:r['status'] for r in csv.DictReader(stream)}
    for r in verified: r['previous_run05_text_status']=old_qc.get(r['evidence_id'])
    qc = {r['evidence_id']:r for r in verified}
    core.table(out/'evidence_verification.csv',verified)
    core.write(out/'evidence_verification.json',verified)
    groups = core.read(previous/'source_lineage_groups.json')
    sources = {s['candidate_id']:s for s in core.candidates(args.root)}
    sources.update({s['candidate_id']:{**s,'applicability_and_exclusions':'Study-specific research; local field transfer unvalidated'} for s in core.read(args.root/CONFIG)['sources']})
    docs, assets_all = {}, []
    old_cache = args.root/'.runtime/corpus_expansion/20261125'
    for cid,s in sources.items():
        path = cache/'candidates'/(cid+'.json')
        if not path.exists(): path=old_cache/'candidates'/(cid+'.json')
        assets = core.read(path)['assets']
        # Include former failed URLs alongside recovered representations.
        if path.parent.parent==cache and (old_cache/'candidates'/(cid+'.json')).exists():
            prior=core.read(old_cache/'candidates'/(cid+'.json'))['assets']
            assets=assets+[a for a in prior if a.get('sha256') not in {b.get('sha256') for b in assets}]
        for a in assets:
            if a['status']=='DOWNLOADED' and core.sha(Path(a['raw_path']).read_bytes())!=a['sha256']:
                raise ValueError('Acquired original checksum changed')
        asset=core.select_asset(s,assets)
        for a in assets: assets_all.append({'candidate_id':cid,**a})
        if not asset: continue
        d=core.read(asset['parsed_path']); d['asset']=asset; docs[cid]=d
        equal=by_hash.get(asset['sha256'],[])
        if equal:
            groups[cid]=groups[equal[0]['source_id']]
        elif cid not in groups:
            groups[cid]='document-'+core.sha(s.get('doi') or core.canonical(s['url']))[:16]
    # Shared technical prose is derivative support, not independent replication.
    for cid in ('S05','S06'):
        groups[cid]='lineage-quangnam-leafy-technical-guidance'
    for s in tables['agro_sources']:
        if 'nid/2210/' in s['canonical_url']: groups[s['source_id']]=groups['S06']
    source_inventory=[{'inventory_role':'LIVE_REGISTRY',**s,'document_group':groups[s['source_id']]} for s in tables['agro_sources']]
    source_inventory += [{'inventory_role':'CANDIDATE_ALIAS','candidate_id':cid,'title':s['title'],'crop_ids':s['crop_ids'],
                          'corrected_crop_ids':['cai_xanh'] if cid=='S20' else s['crop_ids'],
                          'canonical_url':s['url'],'doi':s.get('doi'),'document_group':groups.get(cid),
                          'downloadable':cid in docs,'fully_reviewed':False} for cid,s in sources.items()]
    version_inventory=[{'inventory_role':'LIVE_REGISTRY',**v,'raw_path':str(original_files[v['content_hash']].resolve())} for v in versions.values()]
    for a in assets_all:
        version_inventory.append({'inventory_role':'CANDIDATE_ASSET','candidate_id':a['candidate_id'],
            'source_version_id':next((v['source_version_id'] for v in by_hash.get(a.get('sha256'),[])),None) or ('candidate-version-'+a['sha256'] if a.get('sha256') else None),
            'content_hash':a.get('sha256'),'raw_path':a.get('raw_path'),'parsed_path':a.get('parsed_path'),
            'url':a['requested_url'],'status':a['status'],'role':a['role'],'identity_disposition':a.get('identity_disposition'),
            'rights_status':'REVIEW_BEFORE_REUSE','fresh_download':a.get('fresh_download',a['role']!='historical_same_document')})
    core.table(out/'source_versions_inventory.csv',version_inventory)
    bibliography=[]
    for cid,s in sources.items():
        doc=docs.get(cid); md=doc['metadata'] if doc else {}
        bibliography.append({'candidate_id':cid,'screening_title':s['title'],
            'original_metadata_title':md.get('article_title') or md.get('citation_title'),
            'authors':s.get('authors') or md.get('citation_author'),'year':s.get('year') or md.get('citation_date') or md.get('citation_publication_date'),
            'requested_doi':s.get('doi'),'original_metadata_doi':core.metadata_doi(doc) if doc else None,
            'document_group':groups.get(cid),'original_sha256':doc['asset']['sha256'] if doc else None,
            'bibliography_status':'PARTIAL_OR_SOURCE_METADATA; source first page and explicit review assertions retained' if doc else 'NOT_AVAILABLE',
            'note':s.get('bibliographic_note'),'independent_replication_verified':False})
    core.table(out/'bibliographic_reconciliation.csv',bibliography)
    core.write(out/'snapshot_asset_pins.json',[{'candidate_id':cid,'raw_sha256':d['asset']['sha256'],
        'raw_path':d['asset']['raw_path'],'parsed_path':d['asset']['parsed_path'],
        'parsed_sha256':core.sha(Path(d['asset']['parsed_path']).read_bytes()),
        'metadata':d['metadata'], 'linked_and_visual_parts':[{k:p.get(k) for k in
            ('part_index','locator','linked_asset_sha256','linked_raw_path','image_sha256','image_path')}
            for p in d['parts'] if p.get('linked_asset_sha256') or p.get('image_sha256')]} for cid,d in docs.items()])
    core.jsonl(out/'document_sections.jsonl',[{'candidate_id':cid,'raw_sha256':d['asset']['sha256'],**p} for cid,d in docs.items() for p in d['parts']])
    core.table(out/'source_lineage_groups.csv',[{'registry_or_candidate_id':key,'document_group':val,
               'lineage_basis':'SAME_RAW_HASH_OR_RUN05_CANONICAL_DOI_TEXT_CHECKS; S05/S06 shared guidance grouped conservatively',
               'research_family':'AMITRANO_LETTUCE_VPD_SERIES_NOT_ASSUMED_INDEPENDENT_EXPERIMENTS' if key in {'P07','N03','N04'} else None,
               'independent_replication_verified':False} for key,val in groups.items()])
    evidences={e['evidence_id']:e for e in tables['agro_evidence']}
    mapping=[semantic_mapping(f,evidences[f['evidence_id']],qc[f['evidence_id']],groups[versions[f['source_version_id']]['source_id']]) for f in tables['agro_facts']]
    core.table(out/'legacy_fact_semantic_mapping.csv',mapping)
    core.jsonl(out/'legacy_fact_semantic_mapping.jsonl',mapping)
    observations=[]
    for f in mapping:
        for i,m in enumerate(f['semantic_mappings']):
            value=m.get('source_value') or {}
            quantitative=value.get('value') if isinstance(value,dict) else None
            observations.append({'measurement_id':f['fact_id']+':mapping:'+str(i),'origin':'LEGACY_SEMANTIC_MAPPING',
                'fact_id':f['fact_id'],'evidence_id':f['evidence_id'],'crop_id':f['crop_id'],'source_version_id':f['source_version_id'],
                'document_group':f['document_group'],**m,'age_basis':f['age_basis'],'value':quantitative,
                'unit':value.get('unit') if isinstance(value,dict) else None,
                'source_verification':f['source_verification'],'mapping_status':f['mapping_status'],
                'conflict_note':legacy_conflict_note(f),
                'runtime_eligible':False,'local_transfer_validated':False,'source_design_and_scope':f['original_payload']})
    previous_facts=rows(previous/'candidate_facts.jsonl')
    evidence_aliases=[]
    new_annotations=core.read(args.annotations) if args.annotations else []
    reviewed_evidence={}
    merged_new_facts=[]
    for ann in new_annotations:
        cid=ann['candidate_id']; doc=docs[cid]
        if ann['asset_sha256']!=doc['asset']['sha256']: raise ValueError('Annotation version differs from selected bytes')
        e=core.verify_annotation(ann,doc,sources[cid],DEEP_VARIABLES,DEEP_KINDS)
        p=doc['parts'][ann['part_index']]
        if p.get('image_sha256') and core.sha(Path(p['image_path']).read_bytes())!=p['image_sha256']:
            raise ValueError('Visual transcription image changed')
        raw=doc['asset']['sha256']
        same=[v for v in by_hash.get(raw,[]) if next(s for s in tables['agro_sources'] if s['source_id']==v['source_id'])['crop_id']==ann['crop_id']]
        version_id=same[0]['source_version_id'] if same else 'candidate-version-'+raw
        e.update(raw_sha256=raw,source_version_id=version_id,document_group=groups[cid],origin='DEEP_EXTRACTION')
        reviewed_evidence.setdefault(e['evidence_id'],e)
        for j,m in enumerate(ann['measurements']):
            merged_new_facts.append({**e,**m,'variable':m['variable'],'value':m.get('value'),
                'measurement_id':'deep-m-'+core.sha(core.dump([raw,ann['crop_id'],ann['quote'],ann['growth_stage'],ann['knowledge_type'],m]))[:24],
                'source_verification':'VERIFIED_RESEARCH','local_transfer_validated':False})
    for ann in core.read(previous/'reviewed_annotations.json'):
        cid=ann['candidate_id']; digest=ann['asset_sha256']
        original=next((old_cache/'parsed').glob(digest+'.json'))
        d=core.read(original)
        e=core.verify_annotation(ann,d,sources[cid])
        verified.append({'evidence_id':e['evidence_id'],'candidate_id':cid,'raw_sha256':digest,
            'original_statement':ann['quote'],'repaired_locator':e['locator'],'text_status':'EXACT_RUN05_RECHECKED',
            'locator_status':'CONFIRMED_PART_AND_OFFSETS','verification_status':'VERIFIED_RESEARCH',
            'runtime_eligible':False,'scope':'Text/locator/explicit fields checked; independent expert approval pending'})
    verified += [{'evidence_id':e['evidence_id'],'candidate_id':e['candidate_id'],'source_version_id':e['source_version_id'],
        'raw_sha256':e['raw_sha256'],'original_statement':e['quote'],'repaired_locator':e['locator'],
        'text_status':'VISUAL_TRANSCRIPTION' if docs[e['candidate_id']]['parts'][e['part_index']]['kind']=='manual_visual_table_transcription' else 'EXACT_DEEP_REVIEW',
        'locator_status':'CONFIRMED_PART_AND_OFFSETS','verification_status':'VERIFIED_RESEARCH','runtime_eligible':False,
        'scope':'Source research only; no local validation'} for e in reviewed_evidence.values()]
    # Repeated assertions on one excerpt are one verification entry.
    verified=list({r['evidence_id']:r for r in verified}.values())
    core.table(out/'evidence_verification.csv',verified)
    core.write(out/'evidence_verification.json',verified)
    # Normalize evidence identity across same-version overlapping excerpts. An
    # augmented quote is preserved in measurements; historical statements stay
    # immutable and no second evidence record is minted for an existing anchor.
    all_candidates=previous_facts+merged_new_facts
    for f in all_candidates:
        definition = next((m for m in f.get('measurements',[]) if all(f.get(k)==v for k,v in m.items())),None)
        if definition is None: raise ValueError('Flattened measurement lost its treatment/context fields')
        raw=f.get('raw_sha256') or f.get('asset_sha256')
        legacy=[e for e in tables['agro_evidence'] if e['crop_id']==f['crop_id'] and versions[e['source_version_id']]['content_hash']==raw]
        quote=core.fold(f['quote'])
        matches=[e for e in legacy if (core.fold(e['statement']) in quote or quote in core.fold(e['statement'])) and min(len(quote),len(core.fold(e['statement'])))>=30]
        original_id=f['evidence_id']
        if matches:
            f={**f,'evidence_id':matches[0]['evidence_id'],'source_version_id':matches[0]['source_version_id']}
            evidence_aliases.append({'candidate_evidence_id':original_id,'retained_historical_evidence_id':f['evidence_id'],
                                     'reason':'Same crop, raw version and contained excerpt; new measurements are an augmentation, not new evidence'})
        f={**f,'origin':f.get('origin','RUN05_CANDIDATE'),'document_group':groups[f['candidate_id']],
           'measurement_definition':definition,
           'measurement_id':f.get('measurement_id') or f['fact_id'],
           'source_verification':f.get('source_verification','EXACT_LOCAL_SNAPSHOT'),
           'runtime_eligible':False,'local_transfer_validated':False}
        if f['source_verification']=='EXACT_LOCAL_SNAPSHOT': f['source_verification']='VERIFIED_RESEARCH'
        observations.append(f)
    # Exact semantic duplicates across old/new candidate passes collapse while
    # different treatment, time, organ, scope and source values remain distinct.
    seen={}; unique=[]
    for o in observations:
        signature=core.sha(core.dump([o.get('fact_id') if o['origin']=='LEGACY_SEMANTIC_MAPPING' else None,
            o['crop_id'],o['source_version_id'],o['evidence_id'],o['variable'],o['knowledge_type'],o['growth_stage'],
            o.get('source_value') if o['origin']=='LEGACY_SEMANTIC_MAPPING' else o['measurement_definition']]))
        if signature in seen: continue
        seen[signature]=o['measurement_id']; unique.append(o)
    observations=unique
    core.table(out/'structured_measurements.csv',observations)
    core.jsonl(out/'structured_measurements.jsonl',observations)
    core.table(out/'evidence_identity_crosswalk.csv',list({core.dump(r):r for r in evidence_aliases}.values()))
    core.jsonl(out/'deep_reviewed_evidence.jsonl',[e for key,e in reviewed_evidence.items() if key not in {r['candidate_evidence_id'] for r in evidence_aliases}])
    core.write(out/'reviewed_annotations.json',new_annotations)
    if args.reviews: (out/'section_review_decisions.json').write_bytes(args.reviews.read_bytes())
    # A paragraph hit never certifies the surrounding page or unseen figures.
    reviews=core.read(args.reviews) if args.reviews else {}
    ledger=[]
    for cid,doc in docs.items():
        version='candidate-version-'+doc['asset']['sha256']
        known=reviews.get(cid,{})
        reviewed=set(known.get('reviewed_parts',[])); irrelevant=set(known.get('irrelevant_parts',[]))
        for p in doc['parts']:
            refs=[e['evidence_id'] for e in reviewed_evidence.values() if e['candidate_id']==cid and e['part_index']==p['part_index']]
            old_refs=sorted({f['evidence_id'] for f in previous_facts if f['candidate_id']==cid and f['locator']['part_index']==p['part_index'] and f.get('raw_sha256')==doc['asset']['sha256']})
            status='REVIEWED' if p['part_index'] in reviewed or p['kind'] in {'manual_visual_table_transcription','supplement_table'} else 'PENDING'
            relevant='IRRELEVANT' if p['part_index'] in irrelevant else 'RELEVANT'
            if relevant=='IRRELEVANT': status='REVIEWED'
            ledger.append({'section_id':cid+':'+doc['asset']['sha256'][:12]+':'+str(p['part_index']),
                'candidate_id':cid,'source_version_id':version,'raw_sha256':doc['asset']['sha256'],
                'page_physical':p.get('page_physical'),'page_heading':p.get('heading_path'),'locator':p['locator'],
                'part_index':p['part_index'],'section_kind':p['kind'],'relevance':relevant,'review_status':status,
                'reason':known.get('reason','Full section review pending; exact excerpt review is recorded separately') if status=='REVIEWED' else 'Downloaded and parsed; full section not certified by an excerpt hit',
                'extracted_evidence_ids':sorted(set(refs+old_refs)),
                'missing_tables_figures_supplements':known.get('missing_assets',[]) if p['part_index']==0 else [],
                'linked_asset_sha256':p.get('linked_asset_sha256'),'image_sha256':p.get('image_sha256')})
            for eid in sorted(set(refs+old_refs)):
                if status=='PENDING':
                    ledger.append({**ledger[-1],'section_id':ledger[-1]['section_id']+':excerpt:'+eid,
                        'section_kind':'EXACT_EXCERPT_ONLY','review_status':'REVIEWED','reason':'Reviewed exact excerpt; surrounding section remains pending','extracted_evidence_ids':[eid]})
        for issue in known.get('missing_assets',[]):
            ledger.append({'section_id':cid+':asset:'+core.sha(issue)[:12],'candidate_id':cid,'source_version_id':version,
                           'raw_sha256':doc['asset']['sha256'],'section_kind':'FIGURE_TABLE_SUPPLEMENT_REVIEW',
                           'relevance':'RELEVANT','review_status':'PENDING','reason':issue,'extracted_evidence_ids':[],
                           'missing_tables_figures_supplements':[issue]})
    for cid in sorted(set(sources)-set(docs)):
        ledger.append({'section_id':cid+':fulltext-unavailable','candidate_id':cid,'source_version_id':None,
                       'section_kind':'UNAVAILABLE_FULLTEXT','relevance':'RELEVANT','review_status':'PENDING',
                       'page_heading':sources[cid].get('sections'),
                       'reason':'No accepted downloadable original; see acquisition_receipts.csv. No access-challenge bypass or repeated retry.',
                       'extracted_evidence_ids':[],'missing_tables_figures_supplements':['Original fulltext unavailable']})
    # Each legacy evidence has its repaired section anchor, never 256 new facts.
    for e in qc.values():
        ledger.append({'section_id':'legacy:'+e['evidence_id'],'source_version_id':e['source_version_id'],
                       'raw_sha256':e['raw_sha256'],'section_kind':'LEGACY_EXACT_EXCERPT_ONLY',
                       'page_heading':e.get('repaired_locator'),'relevance':'RELEVANT',
                       'review_status':'REVIEWED' if e['verification_status']=='VERIFIED_RESEARCH' else 'PENDING',
                       'reason':e['text_status']+'; '+e['locator_status'],'extracted_evidence_ids':[e['evidence_id']]})
    core.table(out/'section_review_ledger.csv',ledger)
    for s in source_inventory:
        cid=s.get('candidate_id')
        if cid:
            relevant=[r for r in ledger if r.get('candidate_id')==cid and r['relevance']=='RELEVANT']
            s['fully_reviewed']=bool(relevant) and all(r['review_status']=='REVIEWED' for r in relevant)
            s['reviewed_sections']=sum(r['review_status']=='REVIEWED' for r in relevant)
            s['pending_sections']=sum(r['review_status']=='PENDING' for r in relevant)
    core.table(out/'source_inventory.csv',source_inventory)
    pending={crop:sum(r['review_status']=='PENDING' and r.get('candidate_id') in sources and crop in sources[r['candidate_id']]['crop_ids'] for r in ledger) for crop in core.CROPS}
    req=requirement_policy()
    cov=coverage(req,observations,pending)
    core.table(out/'applicable_knowledge_coverage.csv',cov)
    core.table(out/'runtime_required_coverage.csv',[r for r in cov if r.get('priority')=='A' or r['status'] in {'NOT_APPLICABLE','NOT_REQUIRED_FOR_RUNTIME'}])
    core.table(out/'physiological_research_coverage.csv',[r for r in cov if r.get('priority')=='B'])
    targets=[{**r,'query':core.CROPS[r['crop_id']][0]+' '+r['variable'].replace('_',' ')+' methods results leaf production',
              'dedup_before_acquisition':'DOI/title/authors/year/raw hash/source lineage; check all local inventories'}
             for r in cov if r['status']=='MISSING_SOURCE' and r.get('required_for_runtime')]
    core.table(out/'remaining_search_targets.csv',targets,['crop_id','growth_stage','variable','knowledge_type','status','query','dedup_before_acquisition'] if not targets else None)
    core.table(out/'pending_review_tasks.csv',[r for r in ledger if r['review_status']=='PENDING'])
    core.table(out/'acquisition_receipts.csv',assets_all)
    for name in ['pre_acquisition_dedup.csv','supplement_receipts.json']:
        if (cache/name).exists(): (out/name).write_bytes((cache/name).read_bytes())
    correction={'candidate_id':'S20','supplied_crop_ids':sources['S20']['crop_ids'],'corrected_crop_ids':['cai_xanh'],
                'scientific_name':'Brassica juncea','same_historical_source_id':'43985196-fab4-4e45-841a-710bb7477225',
                'correction_layer':'LOCAL_CANDIDATE_ONLY','history':'Run05 identified the title/Methods mismatch. This run uses corrected mapping; original screening manifest and active records are immutable.'}
    core.write(out/'source_scope_correction_history.json',correction)
    denominator=sum(bool(r.get('denominator_included')) for r in cov)
    candidate_rows=[o for o in observations if o['origin']!='LEGACY_SEMANTIC_MAPPING']
    summary={'created_at':started,'completed_at':core.now(),'source_registry_records':len(tables['agro_sources']),
        'source_registry_versions':len(versions),'candidate_aliases':len(sources),'candidate_documents_downloaded':len(docs),
        'distinct_downloaded_content_hashes':len(set(original_files)|{a['sha256'] for a in assets_all if a['status']=='DOWNLOADED' and a.get('identity_disposition')!='REJECT_LINKED_DOCUMENT_IDENTITY_MISMATCH'}),
        'document_lineage_groups':len(set(groups[s['source_id']] for s in tables['agro_sources'])|{groups[cid] for cid in docs}),
        'independent_experimental_replications':'NOT_VERIFIED; document and lineage groups are not replication counts',
        'fully_reviewed_candidate_documents':[s['candidate_id'] for s in source_inventory if s.get('fully_reviewed')],
        'sections_reviewed':sum(r['review_status']=='REVIEWED' for r in ledger),'sections_pending':sum(r['review_status']=='PENDING' for r in ledger),
        'relevant_full_sections_reviewed':sum(r['review_status']=='REVIEWED' and r['relevance']=='RELEVANT' and 'EXCERPT_ONLY' not in r['section_kind'] for r in ledger),
        'exact_excerpt_entries_reviewed':sum(r['review_status']=='REVIEWED' and 'EXCERPT_ONLY' in r['section_kind'] for r in ledger),
        'irrelevant_sections_screened':sum(r['relevance']=='IRRELEVANT' for r in ledger),
        'legacy_evidence_checked':len(qc),'legacy_verification':dict(Counter(r['verification_status'] for r in qc.values())),
        'legacy_text_checks':dict(Counter(r['text_status'] for r in qc.values())), 'legacy_locator_checks':dict(Counter(r['locator_status'] for r in qc.values())),
        'legacy_facts_mapped':len(mapping),'legacy_mapping_status':dict(Counter(r['mapping_status'] for r in mapping)),
        'new_reviewed_assertions':len(new_annotations),'new_unique_evidence_after_historical_reuse':len([e for key,e in reviewed_evidence.items() if key not in {r['candidate_evidence_id'] for r in evidence_aliases} and key not in {f['evidence_id'] for f in previous_facts}]),
        'new_structured_measurements_after_dedup':sum(o.get('origin')=='DEEP_EXTRACTION' for o in observations),
        'new_quantitative_measurement_rows':sum(o.get('origin')=='DEEP_EXTRACTION' and o.get('value') is not None for o in observations),
        'new_qualitative_observation_rows':sum(o.get('origin')=='DEEP_EXTRACTION' and o.get('value') is None for o in observations),
        'all_candidate_measurements':len(candidate_rows),'legacy_semantic_mapping_rows':len(observations)-len(candidate_rows),
        'coverage_cells':len(cov),'coverage_status':dict(Counter(r['status'] for r in cov)),
        'required_runtime_denominator':denominator,'required_with_source_evidence':sum(r.get('denominator_included',False) and bool(r.get('evidence_ids')) for r in cov),
        'verified_applicable_required':0,'verified_applicable_coverage':0.0,'external_search_targets':len(targets),
        'writes':live['writes'],'code_sha256':code_sha,'input_snapshot_sha256':live['snapshot_tables_sha256'],
        'previous_run_manifest_sha256':core.sha((previous/'run_manifest.json').read_bytes()),
        'annotations_sha256':core.sha(args.annotations.read_bytes()) if args.annotations else None,
        'section_review_decisions_sha256':core.sha(args.reviews.read_bytes()) if args.reviews else None,
        'core_code_sha256':core.sha(Path(core.__file__).read_bytes()),
        'environment':{'python':sys.version,'platform':core.platform.platform(),
                       'packages':{name:core.importlib.metadata.version(name) for name in ['requests','beautifulsoup4','PyMuPDF']}},
        'requirements_policy':'PROPOSED scope policy; optional research goals do not enter runtime denominator',
        'seed_policy':'No training, stochastic sampling, model/provider inference or embedding; explicit source annotations only',
        'decision':'GO for isolated research review; NO-GO for runtime promotion; deep review remains incomplete where ledger says PENDING'}
    core.write(out/'run_manifest.json',summary)
    report_deep(out,summary,live)
    source_dir=out/'sources'
    for rel in [CONFIG,'pipelines/knowledge/corpus_deep_extraction.py','pipelines/knowledge/corpus_expansion.py','tests/test_corpus_deep_extraction.py']:
        src=args.root/rel
        if src.exists():
            dest=source_dir/rel; dest.parent.mkdir(parents=True,exist_ok=True); dest.write_bytes(src.read_bytes())
    for name in ['review_extract.py','section_decisions.py','inspect_review.py']:
        if (cache/name).exists():
            dest=source_dir/'review_recipes'/name; dest.parent.mkdir(parents=True,exist_ok=True); dest.write_bytes((cache/name).read_bytes())
    if code_sha!=core.sha(Path(__file__).read_bytes()): raise RuntimeError('Code changed during build')
    core.write(out/'output_checksums.json',{str(p.relative_to(out)):core.sha(p.read_bytes()) for p in sorted(out.rglob('*')) if p.is_file()})
    print(core.dump(summary))


def report_deep(out,s,live):
    text=f'''# Agricultural corpus deep extraction and coverage repair

Status: EXPERIMENTAL research artifacts. {s['decision']}.

Live inventory was captured at {live['captured_at']}. The registry contains {s['source_registry_records']} source records and {s['source_registry_versions']} versions; all version hashes were checked. See live_inventory.json for row-level equality with run05, Qdrant collection state, active-point digest and active release. A registry row is crop-specific and is not an independent study.

## Measured progress

There are {s['candidate_documents_downloaded']} downloaded candidates among {s['candidate_aliases']} candidate aliases, {s['distinct_downloaded_content_hashes']} distinct downloaded original/representation hashes, and {s['document_lineage_groups']} provisional document/lineage groups across the historical and acquired corpora. These are not independently replicated experimental studies. S01 and P01 reuse the same decision/study; S05/S06 share technical guidance; S02/S04 and S07/S08 keep conservative lineage grouping. P07/N03/N04 are flagged as a shared author research series; independence of their underlying experimental cohorts is unverified.

Fully reviewed documents within the requested nonchemical agricultural scope: {core.dump(s['fully_reviewed_candidate_documents'])}. Ledger counts: {s['sections_reviewed']} reviewed entries and {s['sections_pending']} pending entries. Of the reviewed entries, {s['relevant_full_sections_reviewed']} are complete relevant source parts, {s['exact_excerpt_entries_reviewed']} are excerpts, and {s['irrelevant_sections_screened']} are irrelevant parts screened by scope/heading policy. These units can be paragraphs, table blocks or physical PDF pages; they are not interchangeable independent study counts. Unseen pages, figures and supplements remain PENDING, even if an excerpt from that page was already used. Downloaded does not mean fully exploited.

All {s['legacy_evidence_checked']} legacy evidence were checked against original bytes and page/text anchors: {core.dump(s['legacy_text_checks'])}; locator results: {core.dump(s['legacy_locator_checks'])}. Unicode normalization preserves case and accents; it only allows Unicode compatibility decomposition and whitespace. A PDF sentence interrupted by a standalone running page number is checked across the specified pages. The original excerpt and locator remain in the export, alongside the matched original text and repaired locator. No quote is silently corrected and no wrong-crop page is accepted just because its sentence matches.

All {s['legacy_facts_mapped']} legacy facts have schema-based semantic mapping records: {core.dump(s['legacy_mapping_status'])}. Full original payloads, parent normalization IDs, applicability, limitations and age bases are retained. An unresolved observation is explicitly PARTIAL; schema mapping is not independent agronomic approval. GENERAL is not propagated into stage-specific coverage. No age is converted into a full stage interval.

New review produced {s['new_reviewed_assertions']} assertions, {s['new_unique_evidence_after_historical_reuse']} unique additional evidence after historical/run05 reuse, and {s['new_structured_measurements_after_dedup']} additional structured measurement/observation rows after deduplication ({s['new_quantitative_measurement_rows']} quantitative, {s['new_qualitative_observation_rows']} qualitative). The combined candidate inventory has {s['all_candidate_measurements']} rows. Legacy semantic mappings add {s['legacy_semantic_mapping_rows']} separate rows and are not counted as new experimental measurements. Measurement rows can hold a source-reported range/list or a qualitative observation; they are not a count of independent samples. Exact measurement definitions preserve genotype, treatment, age/time and organ even when numerical values coincide.

## What was extracted

N01: all 29 cultivar codes in Tables 2, 4 and 5, preserving temperature column order 25/20/15/10 C, final germination percentage, onset and GT50. These scanned tables use explicitly labeled agent visual transcriptions with image checksums. SGI is not substituted for germination percentage; the incubator setpoint is not established field air optimum. The paper's first observation is at 3 DAS; values at that boundary retain this observation resolution. Independent replication is not invented.

P01: DOI, title, crop and final-page CC BY4.0 license checked on the recovered original PDF. Treatment conditions, fresh/dry biomass and reported photosynthesis/stomatal responses retain the ozone interaction, chamber design, watering and exposure duration. DAE means days after exposure. Author control temperatures are not promoted into local optima.

P07: publisher-linked supplemental Tables S2/S3/S4 provide fresh/dry weight and leaf count at 5/10/17/23 DAT, with means, SE and n=5. Table S1 is projected plant area, not leaf area. Supplement network-scale anomalies remain held. N02 retains VPD cycle durations, daily means, acute gas-exchange conditions, three-week biomass/leaf-area changes and leaf count. The contradictory LMA descriptions are preserved, and graph heights are not digitized.

N03: nursery environment, four-leaf transfer observation, low/high VPD, and original eight cultivar×watering×VPD FW/DW cells from the publisher's table representation. Water supply stays in study context. Inconsistent 16/23 DAT,12/22 DAT and five-day switch descriptions are not reconciled. N04 retains RWC and leaf-area means plus guard-cell length/width and dry-matter content, keeping cultivar marginal means separate from treatment interactions. RWC is not RH, LDMC is not tissue water content, and contradictory LMA/EWT unit conventions are not silently converted.

N06: original leaf-harvest age and the nine-system table of afternoon air temperatures and leaf yields, paired with soil-temperature context. This small field comparison does not establish air-temperature thresholds or validate its soil-dependent regression for runtime. S15 adds original monthly height/yield cells; NA crop failure stays NA. S05/S06 nursery timing is explicitly transplant age, not time to a specified leaf count; chemical sections are policy-excluded.

N05: recovered through normal HTTPS with the system CA trust store, certificate and hostname verification enabled; failed requests-bundle receipts remain in provenance. The printed paper is Raj and Anitha, Journal of Tropical Agriculture55(2):200-204,2017; the landing page was issued online in2018. Its title/authors/year were reconciled after recovery, while the original pre-acquisition check explicitly had incomplete bibliography. Five varieties ×rain-shelter/open-field cells in Tables1-5 give germination days, leaves at30DAS and harvest, herbage/biomass yield, height at60DAS and days to serration. Biomass dryness/freshness, harvest age and unspecified day origins are not invented; serration is not converted into bolting. No quantitative microclimate was supplied by this study.

S20 is mapped to Brassica juncea at the candidate layer. Correction history and the original manifest label are retained. The historical registry already has the same PDF for cai_xanh; active records remain untouched.

## Coverage policy and actual coverage

The old 11,025-cell Cartesian product is superseded for planning. It remains only in run05 as a historical artifact. This export contains {s['coverage_cells']} meaningful requirement/observed combinations, with statuses {core.dump(s['coverage_status'])}. Requirement selection is a PROPOSED information-design policy, not an invented agronomic parameter. Runtime A requirements use meaningful source references and morphology events; research B goals are optional inventory questions across source stages, never requirements at every stage. Actual experimental-condition combinations are retained separately and cannot satisfy an optimum/reference requirement.

Required runtime denominator: {s['required_runtime_denominator']}; {s['required_with_source_evidence']} requirements have some source evidence. Locally VERIFIED_APPLICABLE: 0/{s['required_runtime_denominator']} (0%). Source presence is not runtime readiness. NOT_APPLICABLE and NOT_REQUIRED_FOR_RUNTIME are excluded. Regrowth is required only for the selected water-spinach/garland-chrysanthemum cutting systems; other selected systems are explicitly single-harvest scope. Soil is excluded from runtime, while experiment soil/water context remains visible.

External search targets after the review gate: {s['external_search_targets']}. An empty external-search file does not mean no knowledge gaps: NOT_REVIEWED cells are routed to pending_review_tasks.csv, rather than exported as speculative literature searches. MISSING_SOURCE is used only after the relevant existing-source review gate is clear. Missing semantic mapping is never declared missing literature.

## Limits and reproducibility

This phase does not certify exhaustive review of all 27 run05 downloaded candidates. Remaining section/table/figure/supplement work and blocked original candidates are explicitly enumerated; N05 was recovered. It does not claim local agronomic applicability, pesticide legality, independent experimental replication or full reuse rights where not verified. Source-derived conflicts and unavailable metrics remain visible. Rights on P01 were checked; a FREE ACCESS label alone is not a reuse license.

Run the module's acquire command for resumable normal public requests and build with the saved live snapshot, explicit annotations and section-review decisions. Raw originals are content-addressed under ignored .runtime paths; raw, parsed, linked-table and visual provenance are retained. sources/ archives code/config/tests and output_checksums.json pins every output. No source documents, generated indexes or temporary reports should be committed.

PostgreSQL writes 0; MinIO uploads 0; Qdrant mutations/embeddings 0; Gemini/Groq/Judge calls 0; publication 0. Weather/MOS was not changed. The next work is the pending section ledger, independent semantic/context review, then local applicability validation before any runtime promotion.
'''
    (out/'CORPUS_DEEP_EXTRACTION_REPORT.md').write_text(text,encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['acquire', 'build'])
    parser.add_argument('--root', type=Path, default=Path.cwd())
    parser.add_argument('--previous', type=Path, required=True)
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--snapshot', type=Path, required=True)
    parser.add_argument('--out', type=Path)
    parser.add_argument('--annotations', type=Path)
    parser.add_argument('--reviews', type=Path)
    args = parser.parse_args()
    if args.command == 'acquire':
        acquire(args.root, args.previous, args.cache, args.snapshot)
    else:
        build(args)


if __name__ == '__main__':
    main()
