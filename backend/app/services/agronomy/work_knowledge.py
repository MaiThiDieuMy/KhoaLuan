"""Read-only evidence graph over canonical source/Weather/work snapshots.

This is a data layer, not a prose generator or an alternative RAG corpus.
Source terms, measured facts and unresolved applicability remain separate.
No graph reachability or positive rain total grants work permission.
"""
from copy import deepcopy
from decimal import Decimal
import hashlib

from .reference_rag import digest
from .work_conclusion import _context, _compatible
from .work_decision import build_work_decision

VERSION = 'source-work-evidence-graph-v1'


def validate_relation_catalog(catalog, predicates, predicate_file_sha256):
    """Check provenance and source spans; this is not expert entailment review."""
    if (catalog.get('schema') != 'source_work_relations_v1' or
            catalog.get('serving_enabled') is not False or
            catalog.get('parent_catalog_sha256') != predicate_file_sha256 or
            predicates.get('schema') != 'reviewed-source-weather-predicates-v1'):
        raise ValueError('RELATION_CATALOG_BINDING_CHANGED')
    parents = {r['rule_id']: r for r in predicates['rules']}
    if len(parents) != len(predicates['rules']):
        raise ValueError('DUPLICATE_PARENT_RULE')
    records = {}; parent_ids = set()
    for r in catalog['records']:
        if r['relation_id'] in records or r['parent_rule_id'] in parent_ids:
            raise ValueError('DUPLICATE_RELATION')
        parent = parents.get(r['parent_rule_id'])
        if not parent:
            raise ValueError('RELATION_PARENT_MISSING')
        text = parent['source_statement']
        if (hashlib.sha256(text.encode()).hexdigest() != parent['source_statement_sha256'] or
                r['source_statement_sha256'] != parent['source_statement_sha256'] or
                r.get('action_quote') != text or
                (r.get('effect_quote') is not None and r['effect_quote'] not in text)):
            raise ValueError('RELATION_QUOTATION_CHANGED')
        if (r.get('relation_kind') not in {'CARE_GUIDANCE', 'CONDITIONAL_GUIDANCE'} or
                r.get('condition_operator') not in {'ALL', 'ANY'} or not r.get('conditions') or
                r.get('review', {}).get('status') != 'DEVELOPMENT_REVIEWED' or
                not r['review'].get('reviewer') or not r['review'].get('scope')):
            raise ValueError('RELATION_REVIEW_OR_CONDITION_MISSING')
        seen = set()
        for c in r['conditions']:
            if c['condition_id'] in seen:
                raise ValueError('DUPLICATE_RELATION_CONDITION')
            seen.add(c['condition_id'])
            expected_role = 'PRACTICE_TEXT' if r['relation_kind'] == 'CARE_GUIDANCE' else 'CONDITION_TERM'
            if (c.get('segment_role') != expected_role or
                    type(c.get('start')) is not int or type(c.get('end')) is not int or
                    not 0 <= c['start'] < c['end'] <= len(text) or
                    not c.get('term_quote') or text[c['start']:c['end']] != c['term_quote'] or
                    not c.get('missing_requirement') or c.get('numeric_standard_id') is not None):
                # V1 admits qualitative source terms only. Adding a numeric
                # standard requires a separate reviewed measurement contract.
                raise ValueError('RELATION_CONDITION_SPAN_OR_UNSUPPORTED_NUMERIC_STANDARD')
        records[r['relation_id']] = deepcopy(r); parent_ids.add(r['parent_rule_id'])
    if catalog.get('numeric_standards'):
        raise ValueError('NUMERIC_STANDARDS_REQUIRE_VERSIONED_ADMISSION')
    return records, parents


def combine_conditions(operator, states):
    """Three-valued condition logic: missing is never false or automatically true."""
    if not states or set(states) - {'TRUE', 'FALSE', 'UNKNOWN'}:
        raise ValueError('INVALID_CONDITION_STATES')
    if operator == 'ALL':
        return 'FALSE' if 'FALSE' in states else 'TRUE' if all(s == 'TRUE' for s in states) else 'UNKNOWN'
    if operator == 'ANY':
        return 'TRUE' if 'TRUE' in states else 'FALSE' if all(s == 'FALSE' for s in states) else 'UNKNOWN'
    raise ValueError('INVALID_CONDITION_OPERATOR')


def build_work_evidence_graph(prepared, plan, native, relations, predicates, predicate_file_sha256):
    """Join existing retrieved evidence, never acquire data or alter a decision.

    Relations are retrieved by typed work/material/crop AND source identity.
    Weather nodes retain full precision/interval/QC/run. Each claim edge names
    its supporting excerpt. Unknown numeric/label conditions are explicit.
    """
    reviewed, parents = validate_relation_catalog(relations, predicates, predicate_file_sha256)
    decision = build_work_decision(prepared, plan)
    if decision.get('source_only_unchanged'):
        return dict(version=VERSION, source_only_unchanged=True, source_control=deepcopy(plan),
                    serving_changed=False, action_authorized=False)
    if digest(native) != plan['native_plan_sha256']:
        raise ValueError('GRAPH_NATIVE_SNAPSHOT_CHANGED')
    facts = {f['fact_id']: f for f in native['native_facts']}
    if len(facts) != len(native['native_facts']):
        raise ValueError('GRAPH_DUPLICATE_WEATHER_FACT')
    for id, f in facts.items():
        if (digest({k: v for k, v in f.items() if k != 'fact_id'}) != id or
                (f.get('forecast_run_id'), f.get('forecast_sha256')) !=
                (native['forecast_run_id'], native['forecast_sha256'])):
            raise ValueError('GRAPH_WEATHER_IDENTITY_CHANGED')
    nodes = {}; edges = {}; rows = []

    def node(kind, value):
        record = dict(kind=kind, value=deepcopy(value))
        id = kind.lower() + ':' + digest(record)
        nodes[id] = dict(node_id=id, **record)
        return id

    def edge(left, kind, right, support=()):
        value = dict(subject=left, relation=kind, object=right, source_anchor_ids=list(support))
        id = digest(value); edges[id] = dict(edge_id=id, **value)

    farm = _context(prepared)
    context = node('FARM_CONTEXT', farm)
    source_nodes = {}
    for id, claim in plan['claims'].items():
        if claim['kind'] != 'SOURCE_CONDITIONAL_REFERENCE':
            continue
        card = claim['source_card']; quote = claim['source_statement']
        if (card['quote'] != quote or digest(quote) != card['quote_sha256'] or
                digest(quote) != claim['source_statement_sha256']):
            raise ValueError('GRAPH_CANONICAL_SOURCE_CHANGED')
        anchor = node('SOURCE_ANCHOR', dict(evidence_id=id, card=card,
            canonical_fact_id=card.get('fact_id'), source_version_id=card.get('document_id'),
            claim_scope={k: claim.get(k) for k in ('crop_id', 'production_system', 'trigger')},
            identity_check='MATCHED_SAVED_CANONICAL_QUOTE_NOT_INDEPENDENT_SOURCE_VALIDATION'))
        source_nodes[id] = anchor
    requested = next(o for o in native['options'] if o['kind'] == 'REQUESTED_WINDOW')
    weather_nodes = {}
    for id in requested['native_fact_ids']:
        if id not in facts:
            raise ValueError('GRAPH_REQUEST_WEATHER_MISSING')
        weather_nodes[id] = node('FORECAST_FACT', facts[id])
    for section in decision['sections']:
        op = section['operation']; work = node('WORK_REQUEST', dict(operation=op,
            candidate_id=next(c['candidate_id'] for c in plan['work_conclusions'] if c['operation_id'] == op['operation_id']),
            requested_start=prepared['context']['requested_start'], requested_end=prepared['context']['requested_end']))
        edge(work, 'HAS_CONTEXT', context)
        for path in section['source_paths']:
            edge(work, path['role'], source_nodes[path['source_id']], [source_nodes[path['source_id']]])
            age = node('PROTOCOL_AGE_BINDING', dict(source_id=path['source_id'],
                role=path['role'], relation=path['age_relation'], trigger=path['trigger'],
                age_start_days=path['age_start_days'], age_end_days=path['age_end_days'],
                conditions=path['conditions'], restrictions=path['restrictions'],
                age_does_not_establish_observed_growth=True))
            edge(work, 'CHECKS_PROTOCOL_AGE', age, [source_nodes[path['source_id']]])
        deps = []
        for dependency in section['decision_changing_dependencies']:
            d = node('UNRESOLVED_DEPENDENCY', dependency); deps.append(d)
            ids = dependency.get('source_ids') or [dependency['source_id']]
            edge(work, 'REQUIRES_INFORMATION', d, [source_nodes[id] for id in ids])
        weather = section['weather']
        applicable = []
        for r in reviewed.values():
            parent = parents[r['parent_rule_id']]
            if (op['work'] not in parent['operations'] or farm.get('crop') not in parent['crops'] or
                    (parent.get('materials') and op.get('material') not in parent['materials'])):
                continue
            # The existing source selector owns primary/independent/constraint
            # roles. A graph must not upgrade an excluded alternative protocol.
            allowed = {p['source_id'] for p in section['source_paths']} | set(section['mandatory_constraint_ids'])
            allowed |= {rule['source_id'] for rule in (weather or {}).get('source_rules', [])}
            bindings = [id for id in allowed if id in source_nodes and
                _compatible(plan['claims'][id], farm) and
                hashlib.sha256(plan['claims'][id]['source_statement'].encode()).hexdigest() == r['source_statement_sha256'] and
                plan['claims'][id]['source_card'].get('source_url') == parent['source_url']]
            for id in sorted(bindings):
                support = [source_nodes[id]]
                relation = node('KNOWLEDGE_RELATION', dict(annotation=r, scope=dict(work=op['work'],
                    material=op.get('material'), crop=farm['crop'], production_system=farm.get('production_system'))))
                edge(work, 'RETRIEVES_RELATION', relation, support)
                edge(relation, 'SUPPORTED_BY', source_nodes[id], support)
                states = []
                for condition in r['conditions']:
                    is_condition = condition['segment_role'] == 'CONDITION_TERM'
                    cn = node('SOURCE_CONDITION' if is_condition else 'SOURCE_PRACTICE_TEXT', condition)
                    edge(relation, 'REQUIRES_CONDITION' if is_condition else 'DESCRIBES_PRACTICE_TEXT', cn, support)
                    states.append('UNKNOWN')
                    gap = node('KNOWLEDGE_GAP', dict(key=condition['missing_requirement'],
                        condition_id=condition['condition_id'], scope='NUMERIC_OR_CONTEXT_BINDING_NOT_ADMITTED'))
                    edge(cn, 'MISSING_INTERPRETATION', gap, support)
                if r.get('effect_quote'):
                    effect = node('SOURCE_EFFECT', dict(text=r['effect_quote'],
                        certainty='SOURCE_DESCRIBED_EFFECT_NOT_OBSERVED_DAMAGE'))
                    edge(relation, 'DESCRIBES_EFFECT', effect, support)
                else:
                    gap = node('KNOWLEDGE_GAP', dict(key='EFFECT_MECHANISM_NOT_SEPARATELY_EXTRACTED',
                        relation_id=r['relation_id'], scope='DO_NOT_INVENT_CAUSAL_EXPLANATION'))
                    edge(relation, 'MISSING_EFFECT_LINK', gap, support)
                action = node('SOURCE_GUIDANCE', dict(text=r['action_quote'], role='CONDITIONAL_REFERENCE_ONLY'))
                edge(relation, 'DESCRIBES_GUIDANCE', action, support)
                state = combine_conditions(r['condition_operator'], states)
                rn = (weather or {}).get('rain', {})
                # Positive accumulation is an observed forecast property. It
                # is NOT a detector for "soon", heavy rain, or soil wetness.
                positive = [p['fact_id'] for p in rn.get('periods', []) if Decimal(p['amount_mm']) > 0]
                for fid in positive:
                    if fid not in weather_nodes:
                        raise ValueError('GRAPH_ASSESSMENT_WEATHER_NOT_IN_REQUEST')
                    edge(relation, 'HAS_FORECAST_CONTEXT_NOT_CONDITION_PROOF', weather_nodes[fid])
                row = dict(operation_id=op['operation_id'], relation_id=r['relation_id'],
                    relation_kind=r['relation_kind'], source_id=id,
                    source_anchor_id=source_nodes[id], condition_state=state,
                    missing_requirements=[c['missing_requirement'] for c in r['conditions']],
                    positive_rain_fact_ids=positive, dependencies=deps,
                    conditional_information_available=True, numeric_classification_available=False,
                    graph_path_is_not_action_permission=True, action_authorized=False)
                rows.append(row); applicable.append(r['relation_id'])
        if not applicable:
            gap = node('KNOWLEDGE_GAP', dict(key='NO_MATCHED_TYPED_RELATION', operation=op))
            edge(work, 'MISSING_RELATION', gap)
        for fid, wn in weather_nodes.items():
            edge(work, 'HAS_FORECAST_CONTEXT', wn)
    if decision['cross_work']['unresolved']:
        gap = node('KNOWLEDGE_GAP', decision['cross_work'])
        edge(context, 'UNRESOLVED_WORK_RELATIONSHIP', gap)
    result = dict(version=VERSION, source_only_unchanged=False, nodes=list(nodes.values()), edges=list(edges.values()),
        relation_checks=rows, parent_plan_sha256=plan['plan_sha256'], native_plan_sha256=digest(native),
        relation_catalog_sha256=digest(relations), source_provenance='SAVED_CANONICAL_WITH_AUTHOR_ANNOTATIONS',
        serving_changed=False, action_authorized=False,
        purpose='QUERYABLE_EVIDENCE_AND_GAPS_NOT_FULL_MULTI_VARIABLE_PLANNER')
    result['graph_sha256'] = digest(result)
    return result


def verify_work_evidence_graph(graph, prepared, plan, native, relations, predicates, predicate_file_sha256):
    """Recompute against immutable parents, rather than accept a resealed graph."""
    expected = build_work_evidence_graph(prepared, plan, native, relations, predicates, predicate_file_sha256)
    if graph != expected:
        raise ValueError('GRAPH_DIFFERS_FROM_SOURCE_PARENTS')
    return True


def query_work_evidence(graph, operation_id):
    """One-hop work relations and their complete supported paths/gaps, no prose."""
    if graph.get('source_only_unchanged'):
        return dict(source_only_unchanged=True, paths=[])
    if digest({k: v for k, v in graph.items() if k != 'graph_sha256'}) != graph['graph_sha256']:
        raise ValueError('GRAPH_HASH_CHANGED')
    nodes = {n['node_id']: n for n in graph['nodes']}
    work_ids = [id for id, n in nodes.items() if n['kind'] == 'WORK_REQUEST' and
                n['value']['operation']['operation_id'] == operation_id]
    if len(work_ids) != 1:
        raise ValueError('GRAPH_WORK_NOT_UNIQUE')
    pending = list(work_ids); visited = set(); selected_edges = []
    while pending:
        id = pending.pop()
        if id in visited:
            continue
        visited.add(id)
        for e in graph['edges']:
            if e['subject'] == id:
                selected_edges.append(e); pending.append(e['object'])
                pending.extend(e['source_anchor_ids'])
    return dict(operation_id=operation_id, nodes=[nodes[id] for id in sorted(visited)],
                edges=selected_edges, action_authorized=False)
