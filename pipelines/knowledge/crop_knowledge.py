"""Read-only, cross-source growth/care views over the canonical Parquet corpus.

Exports are disposable query results, not a second corpus or runtime rules.
No model, source acquisition, database connection or agronomic imputation occurs.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
import unicodedata

import pyarrow as pa
import pyarrow.parquet as pq


CROPS = {'cai_xanh': 'Cải xanh', 'xa_lach': 'Xà lách',
         'rau_muong': 'Rau muống cạn', 'ngo': 'Ngò rí', 'cai_cuc': 'Cải cúc'}
STAGES = {'GENERAL': 'Chung / chưa có giai đoạn cụ thể', 'GERMINATION': 'Nảy mầm',
          'SEEDLING': 'Cây con', 'LEAF_DEVELOPMENT': 'Phát triển lá',
          'HARVEST': 'Thu hoạch', 'REGROWTH': 'Tái sinh'}
GROUPS = {'age_morphology': 'Ngày tuổi / đặc điểm sinh trưởng',
          'temperature': 'Nhiệt độ', 'air_humidity': 'Độ ẩm không khí',
          'light_radiation': 'Ánh sáng / bức xạ', 'water': 'Nhu cầu nước',
          'adverse_conditions': 'Điều kiện bất lợi'}
CARE_GROUPS = {'sowing_planting': 'Gieo / trồng', 'watering': 'Tưới nước',
               'fertilization': 'Bón phân', 'shading': 'Che nắng',
               'rain_wind_protection': 'Phòng mưa / gió',
               'pest_disease': 'Phòng trừ sâu bệnh', 'harvest': 'Thu hoạch'}
CARE_KINDS = {'CARE_ACTION', 'CARE_RECOMMENDATION', 'WEATHER_CARE_GUIDANCE'}
REFERENCES = {'ENVIRONMENT_REFERENCE', 'AGRONOMIC_REFERENCE', 'GENERAL_REFERENCE',
              'CROP_PROFILE', 'BOTANICAL_DESCRIPTION'}


def unpack(value):
    return json.loads(value) if isinstance(value, str) and value else value or {}


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def folded(value):
    return ''.join(c for c in unicodedata.normalize('NFKD', str(value or '').lower())
                   if not unicodedata.combining(c)).replace('đ', 'd')


def growth_group(variable):
    """Classify explicit variables; never infer a numeric value from prose."""
    v = folded(variable)
    if any(s in v for s in ('relative_humidity', 'air_humidity')):
        return 'air_humidity'
    if any(s in v for s in ('temperature', 'thermal', 'cool_growth', 'soil_germination')):
        return 'temperature'
    if v in {'ppfd', 'dli'} or any(s in v for s in ('photoperiod', 'irradiance', 'radiation', 'illuminance', 'light_reference', 'sun_reference')):
        return 'light_radiation'
    if v in {'kc', 'vpd', 'soil_moisture', 'moisture_unspecified'} or any(s in v for s in
            ('evapotranspiration', 'cycle_water_volume', 'soil_water', 'soil_moisture', 'water_requirement', 'irrigation_requirement')):
        return 'water'
    if any(s in v for s in ('bolting', 'drought', 'flood', 'freeze', 'frost', 'wetness',
                            'wind', 'stress', 'heat_toler', 'heat_adapt', 'heat_head', 'heat_day', 'rainfall')):
        return 'adverse_conditions'
    if any(s in v for s in ('germination', 'harvest_age', 'harvest_criterion', 'harvest_sowing',
                            'harvest_transplant', 'harvest_after', 'harvest_duration', 'first_harvest',
                            'growth_stage', 'duration', 'true_leaf', 'leaf_count', 'leaf_length',
                            'leaf_width', 'leaf_serration', 'leaf_height', 'leaves_per_plant',
                            'plant_height', 'stem_length', 'stem_diameter', 'shoot_length',
                            'branch_count', 'node_count', 'regrowth', 'transplant_age',
                            'transplant_leaf', 'morphology', 'seedling_quality')):
        return 'age_morphology'
    return None


def care_group(variable):
    v = folded(variable)
    if any(s in v for s in ('fertili', 'nitrogen', 'nitrate')):
        return 'fertilization'
    if any(s in v for s in ('ipm', 'pest', 'disease', 'mildew', 'sanitation', 'rotation', 'infection')):
        return 'pest_disease'
    if any(s in v for s in ('postharvest', 'post_harvest', 'harvest', 'ratoon_cut', 'weekly_leaf_cut', 'retained_stem_nodes')):
        return 'harvest'
    if any(s in v for s in ('shading', 'shade', 'cover_transition')):
        return 'shading'
    if any(s in v for s in ('rain', 'storm', 'drainage', 'flood', 'low_tunnel', 'freeze_protection', 'wind_protection')):
        return 'rain_wind_protection'
    if any(s in v for s in ('irrigation', 'watering', 'soil_moisture', 'leaf_drying')):
        return 'watering'
    if any(s in v for s in ('sowing', 'planting', 'transplant', 'thinning', 'propagule', 'stem_cutting',
                            'spacing', 'seed_dormancy', 'row_cover', 'seed_treatment')):
        return 'sowing_planting'
    return None


def explicit_stage(stage, variable):
    if stage and stage != 'GENERAL':
        return stage
    v = folded(variable)
    if 'germination' in v or v == 'soil_germination_temperature_reference':
        return 'GERMINATION'
    if any(s in v for s in ('harvest_age', 'harvest_sowing', 'harvest_transplant', 'first_harvest', 'harvest_duration')):
        return 'HARVEST'
    return stage or 'GENERAL'


def system_scope(crop, system):
    """Do not transfer aquatic/hydroponic water-spinach values to upland crops."""
    text = folded(system)
    if crop != 'rau_muong':
        return 'SOURCE_SYSTEM_RETAINED'
    upland = any(s in text for s in ('upland', 'rau muong can', 'moist-soil', 'moistsoil'))
    other = any(s in text for s in ('aquatic', 'hydropon', 'floating', 'waterlogged', 'flooded', 'dwc', 'nft'))
    if other and not upland:
        return 'EXCLUDED_OTHER_PRODUCTION_SYSTEM'
    if other and upland:
        return 'MIXED_SYSTEM_REFERENCE_UPLAND_TRANSFER_UNRESOLVED'
    return 'UPLAND_EXPLICIT' if upland else 'UPLAND_APPLICABILITY_UNRESOLVED'


def role(fact):
    kind = fact.get('knowledge_type')
    if kind == 'EXPERIMENTAL_CONDITION':
        return 'EXPERIMENTAL_CONDITION_NOT_OPTIMUM'
    if kind in {'EXPERIMENTAL_RESPONSE', 'EXPERIMENTAL_OBSERVATION', 'PHYSIOLOGICAL_RESEARCH'}:
        return 'EXPERIMENTAL_RESPONSE_NOT_RECOMMENDATION'
    if kind == 'OBSERVED_ENVIRONMENT':
        return 'OBSERVED_ENVIRONMENT_NOT_OPTIMUM'
    if kind in REFERENCES:
        return 'SOURCE_REFERENCE_NOT_LOCAL_THRESHOLD'
    return 'SOURCE_OBSERVATION_NOT_OPTIMUM'


def practice_scope(definition):
    """Ignore transport IDs, retaining every substantive scope/condition field."""
    metadata = {'crop_id', 'practice_id', 'evidence_id', 'source_version_id', 'release_id',
                'review_status', 'priority', 'stage_id'}
    return {k: v for k, v in definition.items() if k not in metadata and v is not None}


def value_parts(definition, value=None, unit=None):
    """Keep reported lists, relation qualifiers and units; never pool ranges."""
    keys = ('value', 'min', 'max', 'value_min', 'value_max', 'reference_value',
            'source_relation', 'statistic', 'unit', 'value_source_text', 'qualitative')
    result = {k: definition[k] for k in keys if definition.get(k) is not None}
    if value is not None:
        result.setdefault('value', value)
    if unit is not None:
        result.setdefault('unit', unit)
    return result


class CanonicalViews:
    def __init__(self, corpus):
        self.corpus = Path(corpus)
        self.tables = {name: pq.read_table(self.corpus / (name + '.parquet')).to_pylist()
                       for name in ('facts', 'fact_semantic_mappings', 'evidence', 'source_versions',
                                    'sources', 'care_practices', 'growth_stages')}
        self.facts = {r['fact_id']: r for r in self.tables['facts']}
        self.evidence = {r['evidence_id']: r for r in self.tables['evidence']}
        self.versions = {r['source_version_id']: r for r in self.tables['source_versions']}
        self.sources = {r['source_id']: r for r in self.tables['sources']}
        self.mappings = defaultdict(list)
        self.evidence_facts = defaultdict(list)
        self.stages = {r['stage_id']: unpack(r['definition_json']) for r in self.tables['growth_stages']}
        for row in self.tables['fact_semantic_mappings']:
            fact = self.facts[row['fact_id']]
            if any(row[key] != fact[key] for key in ('evidence_id', 'source_version_id', 'crop_id')):
                raise ValueError('Semantic projection source/crop binding changed')
            self.mappings[row['fact_id']].append(row)
        for row in self.tables['facts']:
            self.evidence_facts[row['evidence_id']].append(row)

    def binding(self, row):
        ev = self.evidence[row['evidence_id']]
        version = self.versions[row['source_version_id']]
        if ev['source_version_id'] != version['source_version_id'] or ev['source_id'] != version['source_id']:
            raise ValueError('Canonical source/evidence binding changed')
        source = self.sources[version['source_id']]
        return {'source_id': source['source_id'], 'source_title': source['title'],
                'source_url': (source['canonical_urls'] or [None])[0],
                'source_year': source['publication_year'], 'source_version_id': version['source_version_id'],
                'evidence_id': ev['evidence_id'], 'source_locator_json': ev['locator_json'],
                'source_statement': ev['statement'], 'rights_status': version['rights_status'],
                'runtime_eligible': False}

    def stage(self, fact):
        if fact.get('growth_stage'):
            return fact['growth_stage']
        stages = {r['growth_stage'] for r in self.mappings[fact['fact_id']] if r.get('growth_stage')}
        return next(iter(stages)) if len(stages) == 1 else 'GENERAL'

    def growth(self):
        rows = []
        for fact in self.tables['facts']:
            if fact['crop_id'] not in CROPS or fact['review_status'] in {'REJECTED', 'SUPERSEDED'}:
                continue
            if fact['knowledge_type'] in CARE_KINDS:
                continue
            applicability = system_scope(fact['crop_id'], fact['production_system'])
            if applicability.startswith('EXCLUDED_'):
                continue
            definition = unpack(fact['definition_json'])
            candidates = []
            # Legacy schema contains separate possible/favourable ranges: keep both.
            for item in definition.get('environment_references', []):
                expression = item.get('source_expression') or item
                candidates.append((item.get('source_variable') or expression.get('variable') or item.get('metric'),
                                   value_parts(expression) | value_parts(item), None))
            for item in definition.get('measurements', []):
                candidates.append((item.get('variable'), value_parts(item), None))
            if fact.get('variable') and (fact['value_json'] not in (None, '', 'null')
                                        or not any(v == fact['variable'] for v, _, _ in candidates)):
                candidates.append((fact['variable'], value_parts(definition, unpack_value(fact['value_json']), fact['unit']), None))
            for mapping in self.mappings[fact['fact_id']]:
                if mapping['variable'] == fact.get('variable'):
                    continue
                candidates.append((mapping['variable'], value_parts(unpack(mapping['source_value_json'])), mapping))
            # Age-only legacy facts still have actual ages even without a mapping.
            if not candidates and (fact.get('age_min_days') is not None or fact.get('age_max_days') is not None):
                candidates.append(('harvest_age' if fact['knowledge_type'] == 'HARVEST_WINDOW' else 'growth_stage', {}, None))
            seen = set()
            for variable, values, mapping in candidates:
                group = growth_group(variable)
                if group is None:
                    continue
                stage = mapping.get('growth_stage') if mapping else self.stage(fact)
                stage = explicit_stage(stage or self.stage(fact), variable)
                key = (variable, stage, encoded(values))
                if key in seen:
                    continue
                seen.add(key)
                row = self.binding(fact) | {
                    'crop_id': fact['crop_id'], 'crop_name': CROPS[fact['crop_id']],
                    'growth_stage': stage, 'condition_group': group, 'variable': variable,
                    'reported_value_json': encoded(values),
                    'value_text': definition.get('evidence_statement') or self.evidence[fact['evidence_id']]['statement']
                                  or definition.get('value_source_text') or definition.get('qualitative'),
                    'unit': values.get('unit') or fact['unit'], 'knowledge_type': fact['knowledge_type'],
                    'interpretation': role(fact), 'production_system': fact['production_system'],
                    'system_applicability': applicability, 'cultivar': fact['cultivar'],
                    'age_basis': fact['age_basis'], 'age_min_days': fact['age_min_days'], 'age_max_days': fact['age_max_days'],
                    'age_interpretation': 'CANONICAL_REFERENCE_FIELDS_NOT_AN_INFERRED_STAGE_INTERVAL',
                    'context_json': encoded(definition), 'study_design_json': fact['study_design_json'],
                    'applicability_json': fact['applicability_json'], 'review_status': fact['review_status'],
                    'conflict_note': fact['conflict_note'], 'fact_ids': [fact['fact_id']],
                    'mapping_ids': [mapping['mapping_id']] if mapping else []}
                rows.append(row)
        return coalesce(rows)

    def care(self):
        rows = []
        projections = []
        for fact in self.tables['facts']:
            if fact['crop_id'] not in CROPS or fact['review_status'] in {'REJECTED', 'SUPERSEDED'}:
                continue
            definition = unpack(fact['definition_json'])
            reference_action = fact['knowledge_type'] in REFERENCES and care_group(fact.get('variable'))
            if fact['knowledge_type'] in CARE_KINDS or definition.get('structured_practice') or reference_action:
                projections.append((fact, definition.get('structured_practice') or definition, [fact['fact_id']], None))
        for practice in self.tables['care_practices']:
            facts = [f for f in self.evidence_facts[practice['evidence_id']]
                     if f['crop_id'] == practice['crop_id'] and f['review_status'] not in {'REJECTED', 'SUPERSEDED'}]
            if not facts or practice['crop_id'] not in CROPS or practice['review_status'] in {'REJECTED', 'SUPERSEDED'}:
                continue
            definition = unpack(practice['definition_json'])
            projections.append((practice, definition, [f['fact_id'] for f in facts], practice['practice_id']))
        for source, definition, fact_ids, practice_id in projections:
            fact = self.facts[fact_ids[0]]
            fact_definition = unpack(fact['definition_json'])
            system = definition.get('cultivation_system') or fact['production_system']
            applicability = system_scope(source['crop_id'], system)
            if applicability.startswith('EXCLUDED_'):
                continue
            ev = self.evidence[source['evidence_id']]
            action = (definition.get('recommended_action') or definition.get('action')
                      or definition.get('evidence_statement') or ev['statement'] or definition.get('qualitative'))
            practice_type = definition.get('practice_type') or fact.get('variable') or 'SOURCE_CARE_GUIDANCE'
            rows.append(self.binding(source) | {
                'crop_id': source['crop_id'], 'crop_name': CROPS[source['crop_id']],
                'growth_stage': self.stage(fact),
                'practice_type': practice_type, 'care_group': care_group(practice_type) or 'other_source_care',
                'action': str(action), 'preconditions_json': encoded(definition.get('preconditions')),
                'trigger_conditions_json': encoded(definition.get('trigger_conditions')),
                'restrictions_json': encoded(definition.get('contraindications')),
                'source_limitations_json': encoded({k: definition[k] for k in
                    ('limitations', 'source_limitation', 'source_warning', 'source_meaning', 'source_scope') if definition.get(k)}),
                'canonical_fact_context_json': encoded(fact_definition),
                'timing_json': encoded({k: definition.get(k) for k in ('timing', 'frequency', 'trigger_type')
                                       if definition.get(k) is not None}),
                'source_scope_json': encoded(practice_scope(definition)), 'production_system': system,
                'system_applicability': applicability, 'cultivar': fact['cultivar'],
                'applicability_json': fact['applicability_json'], 'review_status': source['review_status'],
                'conflict_note': fact['conflict_note'], 'fact_ids': fact_ids,
                'practice_ids': [practice_id] if practice_id else [],
                'interpretation': ('SOURCE_CARE_REFERENCE_NOT_EXECUTABLE_RULE' if fact['knowledge_type'] in REFERENCES
                                   else 'SOURCE_CARE_GUIDANCE_NOT_AUTOMATIC_RUNTIME_ACTION')})
        # The fact and its structured projection are the same source assertion.
        # Merge only when all substantive scope, condition and timing fields agree.
        merged = {}
        for row in rows:
            key = encoded({k: v for k, v in row.items()
                           if k not in {'fact_ids', 'practice_ids', 'review_status'}})
            if key not in merged:
                merged[key] = row | {'review_statuses': [row['review_status']]}
            else:
                target = merged[key]
                for field in ('fact_ids', 'practice_ids'):
                    target[field] = sorted(set(target[field]) | set(row[field]))
                target['review_statuses'] = sorted(set(target['review_statuses']) | {row['review_status']})
        for row in merged.values():
            row['review_status'] = ' | '.join(row['review_statuses'])
        return coalesce(list(merged.values()))


def unpack_value(value):
    return json.loads(value) if isinstance(value, str) and value else value


def coalesce(rows):
    """Merge identical query rows only, retaining all supporting canonical IDs."""
    result = {}
    link_keys = {'fact_ids', 'mapping_ids', 'practice_ids'}
    for row in rows:
        key = encoded({k: v for k, v in row.items() if k not in link_keys})
        if key not in result:
            result[key] = row
        else:
            for field in link_keys & row.keys():
                result[key][field] = sorted(set(result[key].get(field, [])) | set(row[field]))
    rows = list(result.values())
    for row in rows:
        row['view_row_id'] = hashlib.sha256(encoded(row).encode()).hexdigest()[:24]
    return sorted(rows, key=lambda r: (list(CROPS).index(r['crop_id']), r['growth_stage'],
                                      r.get('condition_group', r.get('practice_type', '')), r['view_row_id']))


def crop_growth_conditions(corpus):
    return CanonicalViews(corpus).growth()


def crop_care_practices(corpus):
    return CanonicalViews(corpus).care()


def missing_information(growth, care):
    """Twenty concise stage checks, not a variable/system/cultivar cross product.

    Qualitative source references count as existing knowledge. Experimental
    settings do not fill missing guidance. General information is reported as
    general, never copied into stage-specific rows.
    """
    result = []
    for crop in CROPS:
        reference = [r for r in growth if r['crop_id'] == crop
                     and r['interpretation'] == 'SOURCE_REFERENCE_NOT_LOCAL_THRESHOLD']
        groups = sorted({r['condition_group'] for r in reference if r['growth_stage'] == 'GENERAL'})
        stages = []
        for stage in ('GERMINATION', 'SEEDLING', 'LEAF_DEVELOPMENT', 'HARVEST'):
            existing = [r for r in growth if r['crop_id'] == crop and r['growth_stage'] == stage
                        and not r['interpretation'].startswith(('EXPERIMENTAL_', 'OBSERVED_ENVIRONMENT'))]
            present = {r['condition_group'] for r in existing}
            missing = [g for g in GROUPS if g not in present]
            stages.append({'stage': stage, 'missing_stage_specific_groups': missing,
                           'general_reference_groups_available': [g for g in groups if g in missing],
                           'meaning': 'Not represented as a source-supported stage-specific variable in this derived view; general guidance may exist. Not a claim of literature absence.'})
        care_present = {r['care_group'] for r in care if r['crop_id'] == crop}
        result.append({'crop_id': crop, 'crop_name': CROPS[crop], 'stages': stages,
                       'care_types_present': sorted({r['practice_type'] for r in care if r['crop_id'] == crop}),
                       'missing_care_categories': [g for g in CARE_GROUPS if g not in care_present],
                       'decision_timing_gap': 'No new rainfall/hourly irrigation/fertilization trigger is inferred; consult explicit timing/restriction fields.'})
    return result


def cell(value):
    return str(value or '—').replace('|', '\\|').replace('\n', ' ')


def render_values(growth, care, gaps):
    lines = ['# Giá trị sinh trưởng và chăm sóc từ canonical', '',
             'Các bảng Parquet là kết quả view, tái tạo từ canonical; không phải corpus mới hoặc quy tắc runtime.',
             'Mỗi dòng giữ nguồn và hệ canh tác. Không tính trung bình, ghép khoảng số hoặc đổi DAS/DAT/DAC.',
             'Điều kiện thí nghiệm được giữ trong bảng dữ liệu với nhãn riêng, không gọi là khoảng thích hợp.', '',
             'DAS: ngày sau gieo; DAT: ngày sau cấy; DAC: ngày sau cắt. Chưa rõ mốc tuổi thì giữ nguyên.', '']
    for crop, label in CROPS.items():
        lines += [f'## {label}', '', '| Giai đoạn / đại lượng | Giá trị hoặc mô tả nguồn | Phạm vi / nguồn |', '|---|---|---|']
        selected = [r for r in growth if r['crop_id'] == crop and not r['interpretation'].startswith(('EXPERIMENTAL_', 'OBSERVED_ENVIRONMENT'))]
        # Show actual stage anchors before general references, never infer intervals.
        anchors = []
        for stage in ('GERMINATION', 'SEEDLING', 'LEAF_DEVELOPMENT', 'HARVEST', 'REGROWTH'):
            candidates = [r for r in selected if r['growth_stage'] == stage and r['condition_group'] == 'age_morphology']
            candidates.sort(key=lambda r: (r['age_basis'] is None,
                                           r['variable'] not in {'germination_days', 'harvest_age', 'growth_stage'},
                                           bool(r['conflict_note']), len(r['value_text'] or '')))
            if candidates:
                anchors.append(candidates[0])
        # A concise practical reading view; every row remains in the Parquet view.
        for group in GROUPS:
            candidates = [r for r in selected if r['condition_group'] == group]
            candidates.sort(key=lambda r: (r['interpretation'] != 'SOURCE_REFERENCE_NOT_LOCAL_THRESHOLD',
                                           bool(r['conflict_note']), r['growth_stage'] == 'GENERAL', len(r['value_text'] or '')))
            if group == 'age_morphology':
                candidates = anchors + candidates
            used = set()
            for r in candidates:
                text = r['value_text'] or encoded(unpack(r['reported_value_json']))
                identity = (r['evidence_id'], text)
                if identity in used:
                    continue
                used.add(identity)
                # Original prose distinguishes 'within', 'about', event anchors
                # and actual intervals. Do not turn legacy min/max into a stage.
                age = f"; mốc tuổi nguồn: {r['age_basis']}" if r['age_basis'] else ''
                measured = unpack(r['reported_value_json'])
                value = encoded(measured) if measured else 'chưa chuẩn hoá số; đọc nguyên văn'
                lines.append(f"| {cell(STAGES.get(r['growth_stage'], r['growth_stage']))} / {GROUPS[group]} / `{cell(r['variable'])}` | {cell(text)}{cell(age) if age else ''}<br>{cell(value)} | {cell(r['production_system'])}; {cell(r['interpretation'])}; [{cell(r['source_title'])}]({r['source_url'] or ''}); `{r['view_row_id']}` |")
                if len(used) >= (max(len(anchors), 3) if group == 'age_morphology' else 3):
                    break
        lines += ['', '| Chăm sóc | Hành động theo nguồn | Điều kiện / hạn chế |', '|---|---|---|']
        practices = [r for r in care if r['crop_id'] == crop]
        practices.sort(key=lambda r: (list(CARE_GROUPS).index(r['care_group']) if r['care_group'] in CARE_GROUPS else 99,
                                      r['practice_type'], len(r['action'])))
        seen = set()
        for r in practices:
            typ = r['care_group']
            if typ in seen:
                continue
            seen.add(typ)
            limits = ' / '.join(str(unpack(r[k])) for k in ('preconditions_json', 'restrictions_json') if unpack(r[k]))
            lines.append(f"| {cell(CARE_GROUPS.get(typ, typ))} | {cell(r['action'])} — [{cell(r['source_title'])}]({r['source_url'] or ''}) | {cell(limits or r['production_system'])}; `{r['view_row_id']}` |")
        gap = next(g for g in gaps if g['crop_id'] == crop)
        if gap['missing_care_categories']:
            lines += ['', 'Chưa có mục chăm sóc được nhận diện trong view: ' + ', '.join(CARE_GROUPS[g] for g in gap['missing_care_categories']) + '.']
        lines += ['', 'Cần bổ sung thông tin riêng cho giai đoạn (tham khảo chung không được tự gán thành số theo giai đoạn):', '']
        for item in gap['stages']:
            names = ', '.join(GROUPS[g] for g in item['missing_stage_specific_groups'])
            general = ', '.join(GROUPS[g] for g in item['general_reference_groups_available'])
            lines.append(f"- {STAGES[item['stage']]}: {names or 'đã có nhóm thông tin trong view, cần đọc phạm vi từng dòng'}." + (f' Có tham khảo chung về: {general}.' if general else ''))
        lines += ['']
    return '\n'.join(lines)


def export(corpus, out):
    corpus, out = Path(corpus), Path(out)
    before = {p.name: sha(p) for p in corpus.glob('*.parquet')}
    views = CanonicalViews(corpus)
    growth, care = views.growth(), views.care()
    out.mkdir(parents=True, exist_ok=True)
    for name, rows in [('crop_growth_conditions', growth), ('crop_care_practices', care)]:
        if not rows:
            raise ValueError('Empty derived view: ' + name)
        pq.write_table(pa.Table.from_pylist(rows), out / (name + '.parquet'), compression='zstd')
    gaps = missing_information(growth, care)
    (out / 'missing_information.json').write_text(encoded(gaps) + '\n', encoding='utf-8')
    (out / 'CROP_KNOWLEDGE_VALUES.md').write_text(render_values(growth, care, gaps), encoding='utf-8')
    if before != {p.name: sha(p) for p in corpus.glob('*.parquet')}:
        raise ValueError('Read-only synthesis changed the canonical corpus')
    receipt = {'kind': 'REGENERABLE_DERIVED_VIEWS_NOT_CORPUS', 'input_parquet_sha256': before,
               'canonical_manifest_sha256': sha(corpus / 'corpus_manifest.json'),
               'view_code_sha256': sha(__file__), 'rows': {'crop_growth_conditions': len(growth), 'crop_care_practices': len(care)},
               'runtime_mutations': 0, 'soil_runtime_inputs_added': 0,
               'scope': 'Cross-source collection without numeric pooling or automatic applicability transfer',
               'outputs_sha256': {p.name: sha(p) for p in out.iterdir() if p.is_file() and p.name != 'view_receipt.json'}}
    (out / 'view_receipt.json').write_text(encoded(receipt) + '\n', encoding='utf-8')
    print(encoded({'out': str(out), 'rows': receipt['rows'], 'canonical_unchanged': True}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--corpus', type=Path, default=Path('data/agri_rag/canonical'))
    parser.add_argument('--out', type=Path, default=Path('reports/agricultural_canonical/crop_knowledge'))
    args = parser.parse_args()
    export(args.corpus, args.out)


if __name__ == '__main__':
    main()
