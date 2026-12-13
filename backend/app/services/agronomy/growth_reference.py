"""Lossless source profiles for crop/Weather reference development.

Classifies existing normalized records; does not extract new scientific values,
infer a stage, approve a threshold, ask for soil inputs or generate farm advice.
Experimental conditions and measured observations never become optimum ranges.
"""
from __future__ import annotations

from copy import deepcopy
import json
import math
import hashlib
import re

VERSION = 'source-growth-work-profiles-v1'
BINDING_VERSION = 'source-age-reference-binding-v1'
ENVIRONMENT_GROUPS = {'temperature', 'air_humidity', 'water', 'adverse_conditions', 'light_radiation'}
ALL_TASKS = {'WATER', 'RAIN', 'WIND', 'LIGHT', 'HEAT', 'FERTILIZATION', 'PEST', 'SPRAY',
             'HARVEST', 'CARE', 'PLANTING', 'SOWING'}


def _object(value):
    result = json.loads(value) if isinstance(value, str) and value else value or {}
    if result is None:
        return {}
    if not isinstance(result, dict):
        raise ValueError('Expected source metadata object')
    return result


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def is_harvest_reference(row):
    variable = (row.get('variable') or '').casefold()
    return (str(row.get('practice_type') or '').upper() == 'HARVEST'
            or row.get('care_group') == 'harvest'
            or (row.get('condition_group') == 'age_morphology'
                and variable.startswith(('harvest_age', 'regrowth_harvest'))))


def evidence_use(row, tasks):
    """Shared work roles, including age facts that are not practice records."""
    from app.services.agronomy.work_dossier import TASKS, AFTER_EVENTS
    from app.services.agronomy.canonical_reference import CARE_TOPICS
    tasks = set(tasks)
    groups = {**CARE_TOPICS, 'FERTILIZATION': {'fertilization'},
              'SPRAY': {'pest_disease'}, 'PEST': {'pest_disease'}}
    practice, group = row.get('practice_type'), row.get('care_group')
    direct = {t for t in tasks if practice in TASKS.get(t, set()) or group in groups.get(t, set())}
    harvest = is_harvest_reference(row)
    if harvest and 'HARVEST' in tasks:
        direct.add('HARVEST')
    trigger = _object(row.get('trigger_conditions_json'))
    aftercare = sorted(tasks & AFTER_EVENTS.get(trigger.get('event'), set()))
    dependencies = sorted(tasks & {'FERTILIZATION', 'SPRAY', 'PEST'}) if harvest else []
    unit = str(_object(row.get('reported_value_json')).get('unit') or '')
    limited = bool(unit and ('unspecified' in unit.casefold() or 'unknown' in unit.casefold()))
    return dict(role='DIRECT_WORK_REFERENCE' if direct else 'AFTERCARE_REFERENCE' if aftercare
                else 'WORK_DEPENDENCY' if dependencies else 'BACKGROUND_REFERENCE',
                related_tasks=sorted(direct) or aftercare, dependency_for_tasks=dependencies,
                measurement_use='DESCRIPTION_ONLY_BASIS_UNSPECIFIED' if limited else 'KEEP_SOURCE_SCOPE',
                reported_unit=unit or None)


def numeric_layout(reported):
    """Use declared scalar/bounds only. A treatment list is not a range."""
    reported = _object(reported)
    lower = reported.get('value_min', reported.get('min'))
    upper = reported.get('value_max', reported.get('max'))
    if any(_number(reported.get(a)) and _number(reported.get(b)) and reported[a] != reported[b]
           for a, b in [('min', 'value_min'), ('max', 'value_max')]):
        return dict(kind='CONFLICTING_DECLARED_BOUNDS', lower=None, upper=None, point=None)
    if _number(lower) and _number(upper):
        return dict(kind='DECLARED_RANGE' if lower <= upper else 'INVALID_RANGE',
                    lower=lower, upper=upper, point=None)
    if _number(lower) or _number(upper):
        return dict(kind='DECLARED_ONE_SIDED_BOUND', lower=lower if _number(lower) else None,
                    upper=upper if _number(upper) else None, point=None)
    value = reported.get('value')
    return dict(kind='DECLARED_POINT' if _number(value) else 'LIST_NOT_ASSUMED_RANGE'
                if isinstance(value, list) else 'NO_DECLARED_NUMERIC_VALUE',
                lower=None, upper=None, point=value if _number(value) else None)


def _quantity(row, reported):
    variable = (row.get('variable') or '').casefold()
    unit = str(reported.get('unit') or row.get('unit') or '').casefold()
    group = row.get('condition_group')
    if any(s in variable for s in ('soil', 'substrate', 'medium_moisture', 'field_capacity')):
        return 'SOIL_OR_MEDIUM_OUTSIDE_PRODUCT_INPUTS'
    if group == 'temperature':
        if variable == 'air_temperature':
            return 'AIR_TEMPERATURE'
        if any(s in variable for s in ('increment', 'day_night', 'incubation', 'germination', 'soil')):
            return 'OTHER_OR_UNRESOLVED_TEMPERATURE'
        return 'TEMPERATURE_COMPARTMENT_UNSPECIFIED'
    if group == 'air_humidity':
        explicit_air = 'air rh' in unit or 'airrh' in unit
        uncertain_basis = any(s in unit for s in ('denominator', 'percent_unspecified'))
        if uncertain_basis and not explicit_air:
            return 'PERCENTAGE_BASIS_UNSPECIFIED'
        return 'AIR_RH' if 'air_relative_humidity' in variable else 'HUMIDITY_COMPARTMENT_UNSPECIFIED'
    return {'water': 'WATER_REFERENCE_NOT_IRRIGATION_DOSE', 'adverse_conditions': 'WEATHER_HAZARD_REFERENCE',
            'light_radiation': 'LIGHT_REFERENCE'}.get(group, 'WORK_OR_TIMING_REFERENCE')


def build_reference_profiles(growth_rows, care_rows, source_reviews=()):
    """Compile immutable-source annotations for all core work, no retrieval calls."""
    profiles, ids = [], set()
    reviews = {}
    for review in source_reviews:
        if review['profile_id'] in reviews:
            raise ValueError('Duplicate source review identity')
        reviews[review['profile_id']] = review
    for table, rows in [('crop_growth_conditions', growth_rows), ('crop_care_practices', care_rows)]:
        for row in rows:
            if table == 'crop_growth_conditions' and row.get('condition_group') not in ENVIRONMENT_GROUPS and not is_harvest_reference(row):
                continue
            identity = row['view_row_id']
            if identity in ids:
                raise ValueError('Duplicate source view identity')
            ids.add(identity)
            reported = _object(row.get('reported_value_json'))
            context = _object(row.get('context_json'))
            layout = numeric_layout(reported)
            interpretation = row.get('interpretation')
            kind = {'EXPERIMENTAL_CONDITION_NOT_OPTIMUM': 'EXPERIMENT_SETTING',
                    'OBSERVED_ENVIRONMENT_NOT_OPTIMUM': 'OBSERVED_ENVIRONMENT',
                    'SOURCE_REFERENCE_NOT_LOCAL_THRESHOLD': 'SOURCE_GUIDANCE_NOT_STRESS_THRESHOLD',
                    'SOURCE_OBSERVATION_NOT_OPTIMUM': 'SOURCE_OBSERVATION_NOT_OPTIMUM'}.get(interpretation, 'SOURCE_CARE_OR_TIMING')
            quantity = _quantity(row, reported)
            unit = reported.get('unit') or row.get('unit')
            review = reviews.get(identity)
            semantics = 'UNCLASSIFIED_SOURCE_REFERENCE'
            if review:
                bound = hashlib.sha256(json.dumps(row, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
                if bound != review['source_record_sha256'] or not review.get('source_quote') or review['source_quote'] not in row['source_statement']:
                    raise ValueError('Source review binding or quotation changed')
                semantics = review['reference_semantics']
                if semantics not in {'SOURCE_SUITABLE_RANGE', 'CONDITIONAL_RESPONSE_NOT_OPTIMUM'}:
                    raise ValueError('Unsupported source review semantics')
                if semantics == 'SOURCE_SUITABLE_RANGE' and kind != 'SOURCE_GUIDANCE_NOT_STRESS_THRESHOLD':
                    raise ValueError('Review cannot turn a trial or observation into guidance')
                if review.get('declared_range'):
                    lower, upper = (review['declared_range'][k] for k in ('lower', 'upper'))
                    if (not _number(lower) or not _number(upper) or lower > upper
                            or reported.get('value') != [lower, upper]):
                        raise ValueError('Reviewed range differs from original numeric values')
                    layout = dict(kind='REVIEWED_SOURCE_RANGE', lower=lower, upper=upper, point=None)
                if review.get('canonical_unit'):
                    if quantity != 'AIR_RH' or 'air rh' not in str(unit).casefold() or review['canonical_unit'] != '%':
                        raise ValueError('Unsupported reviewed unit normalization')
                    unit = '%'
            reasons = []
            if kind != 'SOURCE_GUIDANCE_NOT_STRESS_THRESHOLD':
                reasons.append('NOT_A_DECLARED_GROWTH_GUIDANCE_REFERENCE')
            if quantity not in {'AIR_TEMPERATURE', 'AIR_RH'}:
                reasons.append('QUANTITY_NOT_AIR_TEMPERATURE_OR_RH')
            if semantics == 'CONDITIONAL_RESPONSE_NOT_OPTIMUM':
                reasons.append('CONDITIONAL_RESPONSE_NOT_A_SUITABLE_GROWTH_RANGE')
            if layout['kind'] not in {'DECLARED_RANGE', 'REVIEWED_SOURCE_RANGE', 'DECLARED_POINT', 'DECLARED_ONE_SIDED_BOUND'}:
                reasons.append(layout['kind'])
            if quantity == 'AIR_TEMPERATURE' and unit not in {'C', 'degC', '°C', 'K', 'degF', 'F', '°F'}:
                reasons.append('TEMPERATURE_UNIT_UNRESOLVED')
            if quantity == 'AIR_RH' and not (unit == '%' or 'air rh' in str(unit).casefold()):
                reasons.append('AIR_RH_UNIT_OR_BASIS_UNRESOLVED')
            measurement = {k: reported.get(k, context.get(k)) for k in ('statistic', 'temporal_basis', 'exposure_duration_hours')}
            missing = [key for key in ('statistic', 'temporal_basis') if measurement[key] in (None, '', 'UNSPECIFIED')]
            age = {k: row.get(k) for k in ('age_basis', 'age_min_days', 'age_max_days')}
            has_age = bool(age['age_basis'] and (_number(age['age_min_days']) or _number(age['age_max_days'])))
            stage = row.get('growth_stage')
            scope = 'SOURCE_REPORTED_AGE_CONTEXT' if has_age else 'SOURCE_STAGE_LABEL_ONLY' if stage and stage != 'GENERAL' else 'CROP_GENERAL_REFERENCE'
            profiles.append(dict(profile_id=identity, profile_version=VERSION, crop_id=row['crop_id'],
                table=table, source_record=deepcopy(row), quantity=quantity, reference_kind=kind,
                numeric=layout, original_reported_value=deepcopy(reported), original_unit=reported.get('unit') or row.get('unit'),
                comparison_unit=unit, reference_semantics=semantics, source_review=deepcopy(review),
                measurement=measurement, missing_measurement_fields=missing,
                scope=scope, age=age, stage_label=stage, work_use=evidence_use(row, ALL_TASKS),
                descriptive_numeric_candidate=not reasons, numeric_candidate_blockers=reasons,
                matched_weather_comparison_performed=False, biological_stage_inferred=False,
                runtime_eligible=False, soil_input_required=False,
                note='Source classification only; neither stage equivalence nor operational threshold approval.'))
    if set(reviews) - ids:
        raise ValueError('Reviewed source identity not found in compiled population')
    return profiles


def reviewed_value_components(profile, review):
    """Read author-reviewed character spans, never guess numbers from a paragraph.

    These are descriptive values, including unresolved temperature compartments.
    They are not new canonical facts, Weather comparisons or approved thresholds.
    """
    source = profile['source_record']
    digest = hashlib.sha256(json.dumps(source, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    if review['profile_id'] != profile['profile_id'] or digest != review['source_record_sha256']:
        raise ValueError('Component review source binding changed')
    if profile['reference_kind'] != 'SOURCE_GUIDANCE_NOT_STRESS_THRESHOLD':
        raise ValueError('Components cannot promote experimental or observed values')
    statement = source['source_statement']
    components, identities = [], set()
    for component in review['components']:
        key, quote = component['key'], component['quote']
        if key in identities or not quote or quote not in statement:
            raise ValueError('Duplicate component or changed source quotation')
        identities.add(key)
        if component['semantics'] not in {'SOURCE_SUITABLE_RANGE', 'SOURCE_PREFERRED_RANGE'}:
            raise ValueError('Unsupported component semantics')
        if component['temporal_basis'] not in {'DAY', 'NIGHT', 'UNSPECIFIED'}:
            raise ValueError('Unsupported component time basis')
        values = []
        spans = []
        for name in ('lower', 'upper'):
            start, end = component[name + '_span']
            if (not isinstance(start, int) or isinstance(start, bool) or not isinstance(end, int)
                    or isinstance(end, bool) or not 0 <= start < end <= len(quote)):
                raise ValueError('Invalid component numeric span')
            token = quote[start:end]
            if not re.fullmatch(r'[-+−]?\d+(?:[.,]\d+)?', token):
                raise ValueError('Component span is not an exact numeric token')
            before = quote[start - 1] if start else ''
            after = quote[end:]
            ocr_unit_follows = (component['unit_lexeme'] == '0C' and after.startswith('0C')
                                and review.get('visual_review_path'))
            if ((before and (before.isdigit() or before in '.,+−'))
                    or (before == '-' and not re.search(r'(?:\d|[°º0o]C)$', quote[:start - 1]))
                    or (after and (after[0].isdigit() or after[0] in '.,') and not ocr_unit_follows)):
                raise ValueError('Component span cuts a source numeric token')
            value = float(token.replace('−', '-').replace(',', '.'))
            if not _number(component[name]) or value != component[name]:
                raise ValueError('Reviewed number differs from source span')
            values.append(value)
            spans.append((start, end))
        if values[0] > values[1] or spans[0][1] > spans[1][0]:
            raise ValueError('Reversed or overlapping source range')
        # OCR 0C/oC is accepted only with an explicit saved visual review.
        unit = component['unit_lexeme']
        if (source.get('condition_group') != 'temperature' or unit not in quote
                or unit not in {'°C', 'ºC', '0C', 'oC'}
                or (unit in {'0C', 'oC'} and not review.get('visual_review_path'))):
            raise ValueError('Unverified component temperature unit')
        components.append(dict(component_id=profile['profile_id'] + ':' + key,
            source_profile_id=profile['profile_id'], source_record_sha256=digest,
            quote=quote, lower=values[0], upper=values[1], unit='degC',
            original_unit_lexeme=unit, numeric_spans=spans,
            temporal_basis=component['temporal_basis'], statistic='UNSPECIFIED',
            semantics=component['semantics'], quantity=profile['quantity'],
            scope=profile['scope'], age=deepcopy(profile['age']),
            source_locator_json=source.get('source_locator_json'),
            review=deepcopy(review), runtime_eligible=False,
            matched_weather_comparison_performed=False))
    return components


def component_reference_profiles(profiles, reviews, quantity_reviews=()):
    """Typed views of reviewed ranges; retain parent scope and time qualifiers.

    A paragraph may contain a broad growth range, preferred range and cultivar
    ranges. Do not silently pick the first number or turn DAY into INSTANT.
    """
    by_id={p['profile_id']:p for p in profiles};result=[]
    quantity_by_id={r['profile_id']:r for r in quantity_reviews}
    if len(quantity_by_id)!=len(quantity_reviews):raise ValueError('Duplicate component quantity review')
    for review in reviews:
        parent=by_id[review['profile_id']]
        for component in reviewed_value_components(parent,review):
            child=deepcopy(parent)
            child.update(profile_id=component['component_id'],
                numeric=dict(kind='REVIEWED_SOURCE_RANGE',lower=component['lower'],upper=component['upper'],point=None),
                comparison_unit='degC',reference_semantics=component['semantics'],
                source_review=deepcopy(review),source_component=deepcopy(component),
                descriptive_numeric_candidate=True,numeric_candidate_blockers=[],
                measurement=dict(parent['measurement'],temporal_basis=component['temporal_basis'],statistic='UNSPECIFIED'))
            quantity_review=quantity_by_id.get(parent['profile_id'])
            if quantity_review:
                if (quantity_review['source_record_sha256']!=component['source_record_sha256']
                        or quantity_review['quantity']!='AIR_TEMPERATURE'
                        or quantity_review['status']!='AUTHOR_AMBIENT_CONTEXT_REVIEW_NOT_EXPLICIT_MEASUREMENT'
                        or not quantity_review.get('visual_review_sha256')):
                    raise ValueError('Component quantity review binding changed')
                child.update(quantity='AIR_TEMPERATURE',quantity_review=deepcopy(quantity_review))
            result.append(child)
    return result


def bind_reference_profile(profile, crop_context, tasks=()):
    """Bind a source's stated scope to the requested start, without inferring stage.

    Caller supplies the existing clock-resolved age. Current age is deliberately
    not substituted for a missing future age. End age is an exclusive boundary,
    not a claim that every age/Weather sample in a multi-day window was checked.
    """
    source, context = profile['source_record'], crop_context
    start, end = context.get('age_at_requested_start'), context.get('age_at_requested_end')
    if any(v is not None and (not _number(v) or v < 0) for v in (start, end)):
        raise ValueError('Invalid requested age')
    if _number(start) and _number(end) and end < start:
        raise ValueError('Requested ages run backwards')
    same_crop = profile['crop_id'] == context.get('crop', context.get('crop_id'))
    source_basis = profile['age']['age_basis']
    query_basis = context.get('age_basis')
    # DAT_TRANSPLANT is the explicit origin already represented as DAT by input.
    aliases = {'DAT_TRANSPLANT': 'DAT'}
    basis_match = (bool(source_basis) and bool(query_basis)
                   and aliases.get(source_basis, source_basis) == aliases.get(query_basis, query_basis))
    source_stage = profile['stage_label']
    stage_match = bool(source_stage and source_stage != 'GENERAL' and source_stage == context.get('growth_stage'))
    lower, upper = (profile['age'][k] for k in ('age_min_days', 'age_max_days'))
    if not same_crop:
        relation = 'DIFFERENT_CROP'
    elif profile['scope'] == 'CROP_GENERAL_REFERENCE':
        relation = 'CROP_GENERAL_NOT_AGE_SPECIFIC'
    elif profile['scope'] == 'SOURCE_STAGE_LABEL_ONLY':
        relation = 'EXPLICIT_STAGE_LABEL_MATCH' if stage_match else 'SOURCE_STAGE_NOT_CONFIRMED'
    elif context.get('prospective_sowing_not_completed'):
        relation = 'CANDIDATE_SOWING_ORIGIN_REQUIRED'
    elif not basis_match:
        relation = 'AGE_ORIGIN_NOT_COMPARABLE'
    elif not _number(start):
        relation = 'REQUESTED_START_AGE_MISSING'
    elif (_number(lower) and lower < 0) or (_number(upper) and upper < 0) or (_number(lower) and _number(upper) and lower > upper):
        relation = 'INVALID_SOURCE_AGE_WINDOW'
    elif _number(lower) and start < lower:
        relation = 'BEFORE_SOURCE_AGE_WINDOW'
    elif _number(upper) and start > upper:
        relation = 'AFTER_SOURCE_AGE_WINDOW'
    else:
        relation = 'SOURCE_AGE_WINDOW_CONTAINS_REQUESTED_START'
    source_system, query_system = source.get('production_system'), context.get('production_system')
    system_match = (bool(source_system) and bool(query_system)
                    and source_system.casefold() == query_system.casefold())
    source_variety = source.get('cultivar')
    variety_match = bool(source_variety and context.get('variety') and source_variety == context['variety'])
    return dict(version=BINDING_VERSION, profile_id=profile['profile_id'], crop_match=same_crop,
        relation=relation, source_age=deepcopy(profile['age']), requested_age_basis=query_basis,
        age_at_requested_start=start, age_at_exclusive_end_boundary=end,
        source_stage_label=source_stage, explicit_stage_label_match=stage_match,
        source_system=source_system, requested_system=query_system,
        system_scope='EXACT_LABEL_MATCH_NOT_LOCAL_VALIDATION' if system_match else 'SOURCE_SYSTEM_REVIEW_REQUIRED',
        cultivar_scope='EXACT_LABEL_MATCH_NOT_LOCAL_VALIDATION' if variety_match else 'CULTIVAR_NOT_VERIFIED',
        work_use=evidence_use(source, tasks), biological_stage_inferred=False,
        entire_window_age_applicability_checked=False, runtime_eligible=False,
        soil_input_required=False, source_record_sha256=hashlib.sha256(
            json.dumps(source, sort_keys=True, ensure_ascii=False).encode()).hexdigest())
