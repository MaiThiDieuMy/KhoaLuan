"""Source-bound synthesis regressions: no agronomic imputation or runtime writes."""
import json

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from pipelines.knowledge.crop_knowledge import (
    CanonicalViews, export, growth_group, missing_information, sha,
)


def write_table(root, name, rows):
    # Empty tables only need to be readable; populated tables carry real fields.
    pq.write_table(pa.Table.from_pylist(rows or [{'unused': None}]).slice(0, len(rows)), root / (name + '.parquet'))


def fact(fid, eid, *, crop='cai_xanh', variable='air_temperature', stage='GENERAL',
         system='upland', kind='ENVIRONMENT_REFERENCE', value=None, definition=None):
    return dict(fact_id=fid, evidence_id=eid, source_version_id='v-' + eid, crop_id=crop,
                variable=variable, growth_stage=stage, production_system=system,
                knowledge_type=kind, value_json=json.dumps(value), unit='degC',
                definition_json=json.dumps(definition or {}), cultivar=None, age_basis=None,
                age_min_days=None, age_max_days=None, study_design_json=None,
                applicability_json='{}', review_status='SOURCE_REVIEWED', conflict_note=None)


@pytest.fixture
def corpus(tmp_path):
    root = tmp_path / 'canonical'
    root.mkdir()
    facts = [
        fact('a', 'a', variable='germination_temperature', stage=None, definition={
            'environment_references': [
                {'source_variable': 'germination_temperature', 'source_expression': {
                    'min': 15, 'max': 20, 'unit': 'degC', 'source_relation': 'possible'}},
                {'source_variable': 'germination_temperature', 'source_expression': {
                    'min': 20, 'max': 25, 'unit': 'degC', 'source_relation': 'favourable'}}]}),
        fact('b', 'b', variable='leaf_count', stage='LEAF_DEVELOPMENT',
             kind='GROWTH_OBSERVATION', value=0, system='cultivar-B protected'),
        fact('c', 'c', variable='air_relative_humidity', stage='SEEDLING',
             kind='EXPERIMENTAL_CONDITION', value=[60, 65]),
        fact('d', 'd', variable='air_temperature', value=[18, 22]),
        fact('e', 'e', variable='air_temperature', crop='rau_muong', system='aquatic culture', value=30),
        fact('f', 'f', variable='air_temperature', crop='rau_muong', system='upland', value=25),
        fact('g', 'g', variable=None, kind='CARE_ACTION', definition={'structured_practice': {
            'practice_type': 'RAIN_PROTECTION', 'recommended_action': 'Che mưa theo nguồn',
            'preconditions': ['Có nguy cơ dập lá'], 'contraindications': ['Không có ngưỡng mưa giờ'],
            'trigger_conditions': {'field_observation_required': True}}}),
    ]
    tables = {'facts': facts, 'fact_semantic_mappings': [], 'care_practices': [], 'growth_stages': [],
              'sources': [], 'source_versions': [], 'evidence': []}
    for f in facts:
        eid = f['evidence_id']
        tables['evidence'].append(dict(evidence_id=eid, source_version_id='v-' + eid,
                                       source_id='s-' + eid, locator_json='{"page":1}', statement='Exact source ' + eid))
        tables['source_versions'].append(dict(source_version_id='v-' + eid, source_id='s-' + eid,
                                              rights_status='RESEARCH_ONLY'))
        tables['sources'].append(dict(source_id='s-' + eid, title='Source ' + eid,
                                       canonical_urls=['https://example.test/' + eid], publication_year=2020))
    for name, rows in tables.items():
        write_table(root, name, rows)
    (root / 'corpus_manifest.json').write_text('{}')
    return root


def test_cross_source_partial_stages_preserve_separate_ranges(corpus):
    rows = CanonicalViews(corpus).growth()
    germ = [r for r in rows if r['variable'] == 'germination_temperature']
    assert len(germ) == 2
    assert {r['growth_stage'] for r in germ} == {'GERMINATION'}
    assert {json.loads(r['reported_value_json'])['source_relation'] for r in germ} == {'possible', 'favourable'}
    assert all(json.loads(r['reported_value_json'])['max'] != 25 or
               json.loads(r['reported_value_json'])['min'] == 20 for r in germ)
    leaf = next(r for r in rows if r['variable'] == 'leaf_count')
    assert json.loads(leaf['reported_value_json'])['value'] == 0
    assert leaf['source_id'] != germ[0]['source_id']
    assert leaf['production_system'] == 'cultivar-B protected'


def test_experimental_rh_does_not_fill_guidance_and_general_is_not_broadcast(corpus):
    views = CanonicalViews(corpus)
    growth = views.growth()
    rh = next(r for r in growth if r['variable'] == 'air_relative_humidity')
    assert rh['interpretation'] == 'EXPERIMENTAL_CONDITION_NOT_OPTIMUM'
    gap = missing_information(growth, views.care())[0]['stages'][1]
    assert 'air_humidity' in gap['missing_stage_specific_groups']
    assert 'temperature' in gap['missing_stage_specific_groups']
    assert 'temperature' in gap['general_reference_groups_available']
    assert not any(r['variable'] == 'air_temperature' and r['growth_stage'] == 'SEEDLING' for r in growth)


def test_upland_scope_and_independent_care_conditions(corpus):
    views = CanonicalViews(corpus)
    growth = views.growth()
    water_spinach = [r for r in growth if r['crop_id'] == 'rau_muong']
    assert len(water_spinach) == 1 and water_spinach[0]['production_system'] == 'upland'
    assert all('g' not in r['fact_ids'] for r in growth)
    care = views.care()
    assert len(care) == 1 and care[0]['action'] == 'Che mưa theo nguồn'
    assert json.loads(care[0]['restrictions_json']) == ['Không có ngưỡng mưa giờ']
    assert json.loads(care[0]['trigger_conditions_json']) == {'field_observation_required': True}
    assert not care[0]['runtime_eligible']


def test_export_is_repeatable_and_canonical_remains_unchanged(corpus, tmp_path):
    before = {p.name: sha(p) for p in corpus.iterdir()}
    out = tmp_path / 'view'
    export(corpus, out)
    first = pq.read_table(out / 'crop_growth_conditions.parquet').to_pylist()
    export(corpus, out)
    assert first == pq.read_table(out / 'crop_growth_conditions.parquet').to_pylist()
    assert before == {p.name: sha(p) for p in corpus.iterdir()}
    assert json.loads((out / 'view_receipt.json').read_text())['soil_runtime_inputs_added'] == 0


def test_reject_semantic_mapping_pointing_to_wrong_source(corpus):
    mapping = dict(fact_id='a', evidence_id='b', source_version_id='v-b', crop_id='cai_xanh',
                   variable='germination_temperature', growth_stage='GERMINATION')
    write_table(corpus, 'fact_semantic_mappings', [mapping])
    with pytest.raises(ValueError, match='binding changed'):
        CanonicalViews(corpus)


def test_seedling_morphology_is_not_dli():
    assert growth_group('seedling_quality_leaf_criterion_reference') == 'age_morphology'
    assert growth_group('dli') == 'light_radiation'


def test_agronomic_care_reference_is_included_without_becoming_an_executable_action(corpus):
    facts=pq.read_table(corpus/'facts.parquet').to_pylist()
    facts[1].update(knowledge_type='AGRONOMIC_REFERENCE',variable='taproot_transplant_caution_reference')
    write_table(corpus,'facts',facts)
    rows=CanonicalViews(corpus).care()
    reference=next(r for r in rows if 'b' in r['fact_ids'])
    assert reference['care_group']=='sowing_planting'
    assert reference['action']=='Exact source b'
    assert reference['interpretation']=='SOURCE_CARE_REFERENCE_NOT_EXECUTABLE_RULE'
    assert json.loads(reference['trigger_conditions_json']) is None
