"""Source-bound Weather/reference arithmetic; no action or serving approval.

General crop references and unspecified statistics stay descriptive. A computed
delta is not a stress threshold, irrigation dose, pesticide rule or soil state.
"""
from copy import deepcopy
from collections import Counter
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import math

from app.services.agronomy.growth_reference import bind_reference_profile

VERSION = 'source-weather-comparison-v1'


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _convert(value, unit, metric):
    if not _number(value):
        raise ValueError('NONFINITE_OR_MISSING_VALUE')
    value = Decimal(str(value))
    if metric == 'AIR_TEMPERATURE':
        if unit in {'K', 'kelvin'}:
            return value - Decimal('273.15')
        if unit in {'°F', 'degF', 'F'}:
            return (value - 32) * 5 / 9
        if unit in {'°C', 'degC', 'C'}:
            return value
    if metric == 'AIR_RH' and unit == '%' and 0 <= value <= 100:
        return value
    raise ValueError('UNSUPPORTED_UNIT_OR_RH_RANGE')


def _time(value):
    if not isinstance(value, str):
        raise ValueError('ISO_TIME_STRING_REQUIRED')
    at = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if at.tzinfo is None or at.utcoffset() is None:
        raise ValueError('TIMEZONE_REQUIRED')
    return at


def native_observations(weather, research, requested_start, requested_end, *, include_dewpoint=False):
    """Reuse saved full-precision point forecasts; no text parsing or resampling.

    RH is an existing derived forecast, admitted only with QC-accepted T/Td at
    the same instant. Preserve the original run and experimental-use metadata.
    """
    left, right = _time(requested_start), _time(requested_end)
    if right <= left:
        raise ValueError('Observation request must be a positive time window')
    result, excluded = [], []
    accepted = {}
    metadata = research.get('forecast_metadata') or {}
    counts = Counter()
    for row in weather.get('values', []):
        try:
            if row.get('target') in {'2t','2d'}:
                counts[(_time(row['valid_time']),row['target'])] += 1
        except (KeyError, TypeError, ValueError):
            pass  # The validation loop records the malformed row.
    for index, row in enumerate(weather.get('values', [])):
        if row.get('target') not in {'2t', '2d'}:
            continue
        try:
            at = _time(row['valid_time'])
            if not left <= at < right:
                continue
            flags = row.get('quality_flags') or {}
            if (type(flags.get('qc')) is not int or flags['qc'] != 0 or not _number(row.get('corrected_value'))
                    or _time(row['interval_start']) != at or _time(row['interval_end']) != at):
                raise ValueError('NATIVE_POINT_QC_VALUE_OR_INTERVAL_INVALID')
            _convert(row['corrected_value'], row.get('unit'), 'AIR_TEMPERATURE')
            key = (at, row['target'])
            if counts[key] > 1:
                raise ValueError('DUPLICATE_NATIVE_POINT')
            if (metadata.get('forecast_sha256') and flags.get('forecast_sha256')
                    and metadata['forecast_sha256'] != flags['forecast_sha256']):
                raise ValueError('DIFFERENT_FORECAST_BINDING')
            accepted[key] = row
            if row['target'] == '2t' or include_dewpoint:
                result.append(dict(observation_id=digest(row),
                    metric='AIR_TEMPERATURE' if row['target']=='2t' else 'DEWPOINT_TEMPERATURE',
                    value=row['corrected_value'], unit=row['unit'], qc=0,
                    valid_time=row['valid_time'], interval_start=row['interval_start'], interval_end=row['interval_end'],
                    statistic='INSTANT', temporal_basis='INSTANT', forecast_run_id=weather.get('forecast_run_id'),
                    measurement_height_m=2,
                    forecast_sha256=metadata.get('forecast_sha256'), source_target=row['target'],
                    quality_flags=deepcopy(row['quality_flags']),
                    agricultural_action_allowed=research.get('agronomic_use_allowed', False)))
        except (KeyError, TypeError, ValueError) as exc:
            excluded.append(dict(row_index=index, target=row.get('target'), reason=str(exc)))
    rh_counts = Counter()
    for row in (research.get('derived') or {}).get('values', []):
        try:
            rh_counts[_time(row['valid_time'])] += 1
        except (KeyError, TypeError, ValueError):
            pass
    for index, row in enumerate((research.get('derived') or {}).get('values', [])):
        try:
            at = _time(row['valid_time'])
            if not left <= at < right:
                continue
            value = row.get('relative_humidity_percent')
            if value is None:
                continue
            if not _number(value) or not 0 <= value <= 100 or not all((at,t) in accepted for t in ('2t','2d')):
                raise ValueError('DERIVED_RH_VALUE_OR_QC_ACCEPTED_T_TD_MISSING')
            if rh_counts[at] > 1:
                raise ValueError('DUPLICATE_DERIVED_RH_POINT')
            result.append(dict(observation_id=digest(row), metric='AIR_RH', value=value, unit='%', qc=0,
                valid_time=row['valid_time'], interval_start=row['valid_time'], interval_end=row['valid_time'],
                statistic='INSTANT', temporal_basis='INSTANT', source_target='saved_derived_relative_humidity',
                measurement_height_m=2,
                derivation_status=row.get('status'), forecast_run_id=weather.get('forecast_run_id'),
                forecast_sha256=metadata.get('forecast_sha256'),
                input_temperature_ids=[digest(accepted[(at,t)]) for t in ('2t','2d')],
                agricultural_action_allowed=research.get('agronomic_use_allowed', False)))
        except (KeyError, TypeError, ValueError) as exc:
            excluded.append(dict(derived_row_index=index, target='AIR_RH', reason=str(exc)))
    return result, excluded


def work_weather_facts(weather, research, requested_start, requested_end, *, include_reference_metadata=False):
    """Native facts for work context, with rain/energy periods unmodified.

    Point wind is not gusts. Integrated net shortwave is not incoming light or
    leaf irradiance. Overlapping rain periods are retained, never prorated.
    The opt-in reference view additionally retains Td, signed STR and verified
    wind provenance. The default legacy projection remains unchanged.
    """
    points, exclusions = native_observations(weather,research,requested_start,requested_end,
        include_dewpoint=include_reference_metadata)
    left,right=_time(requested_start),_time(requested_end)
    facts=[dict(**p,interval_relation='WITHIN_REQUEST',interpretation='NATIVE_POINT_NOT_CONTINUOUS_EXPOSURE') for p in points]
    metadata=research.get('forecast_metadata') or {}
    rows=weather.get('values',[])
    accumulation_targets={'tp','ssr','str'} if include_reference_metadata else {'tp','ssr'}
    accumulation_counts=Counter()
    for row in rows:
        try:
            if row.get('target') in accumulation_targets:
                accumulation_counts[(row['target'],_time(row['interval_start']),_time(row['interval_end']))]+=1
        except (KeyError,TypeError,ValueError):
            pass
    for index,row in enumerate(rows):
        if row.get('target') not in accumulation_targets:continue
        try:
            a,b=(_time(row[k]) for k in ('interval_start','interval_end'))
            if b<=left or a>=right:continue
            if accumulation_counts[(row['target'],a,b)]!=1:
                raise ValueError('DUPLICATE_NATIVE_ACCUMULATION')
            if _time(row['valid_time'])!=b:
                raise ValueError('ACCUMULATION_VALID_TIME_MUST_BE_INTERVAL_END')
            flags=row.get('quality_flags') or {}
            if (type(flags.get('qc')) is not int or flags['qc']!=0 or b<=a or
                    not _number(row.get('corrected_value')) or (row['target']!='str' and row['corrected_value']<0)):
                raise ValueError('INVALID_NATIVE_ACCUMULATION')
            if metadata.get('forecast_sha256') and flags.get('forecast_sha256') and metadata['forecast_sha256']!=flags['forecast_sha256']:
                raise ValueError('DIFFERENT_FORECAST_BINDING')
            target,unit,value=row['target'],row.get('unit'),row['corrected_value']
            if target=='tp':
                if unit=='m':value*=1000;unit='mm'
                if unit!='mm':raise ValueError('UNSUPPORTED_RAIN_UNIT')
                metric,meaning='RAINFALL','NATIVE_PERIOD_TOTAL_NOT_RAIN_INTENSITY_OR_SOIL_STATE'
            else:
                if unit not in {'J m-2','J m**-2','J m^-2','J/m²'}:raise ValueError('UNSUPPORTED_NET_SHORTWAVE_UNIT')
                unit='J/m²';metric,meaning=(('NET_LONGWAVE_RADIATION','SIGNED_NET_LONGWAVE_ENERGY_NOT_SUNLIGHT')
                    if target=='str' else ('NET_SHORTWAVE_RADIATION','NET_ENERGY_NOT_INCOMING_OR_LEAF_IRRADIANCE'))
            facts.append(dict(metric=metric,value=value,unit=unit,statistic='SUM',
                interval_start=row['interval_start'],interval_end=row['interval_end'],valid_time=row['valid_time'],
                interval_relation='WITHIN_REQUEST' if a>=left and b<=right else 'OVERLAPS_REQUEST_NOT_PRORATED',
                forecast_run_id=weather.get('forecast_run_id'),forecast_sha256=metadata.get('forecast_sha256'),
                source_target=target,source_row_sha256=digest(row),interpretation=meaning,quality_flags=deepcopy(flags),
                agricultural_action_allowed=research.get('agronomic_use_allowed',False)))
        except (KeyError,TypeError,ValueError) as exc:
            exclusions.append(dict(row_index=index,target=row.get('target'),reason=str(exc)))
    wind_rows={}
    for row in rows:
        if row.get('target') in {'10u','10v'}:
            wind_rows.setdefault((row.get('valid_time'),row['target']),[]).append(row)
    wind_counts=Counter()
    for row in (research.get('derived') or {}).get('values',[]):
        try:
            if row.get('wind_speed_10m_m_s') is not None:wind_counts[_time(row['valid_time'])]+=1
        except (KeyError,TypeError,ValueError):
            pass
    for index,derived in enumerate((research.get('derived') or {}).get('values',[])):
        try:
            at=_time(derived['valid_time'])
            if not left<=at<right or derived.get('wind_speed_10m_m_s') is None:continue
            if wind_counts[at]!=1:raise ValueError('DUPLICATE_DERIVED_WIND')
            inputs=[];components=[]
            for target in ('10u','10v'):
                # Timestamp spelling may differ (Z versus +00:00).
                matches=[r for (time,t),rs in wind_rows.items() if t==target and _time(time)==at for r in rs]
                if len(matches)!=1:raise ValueError('WIND_COMPONENT_MISSING_OR_DUPLICATE')
                row=matches[0];flags=row.get('quality_flags') or {}
                if (type(flags.get('qc')) is not int or flags['qc']!=0 or not _number(row.get('corrected_value'))
                        or row.get('unit') not in {'m/s','m s-1','m s**-1'}
                        or _time(row['interval_start'])!=at or _time(row['interval_end'])!=at):
                    raise ValueError('INVALID_NATIVE_WIND_COMPONENT')
                if metadata.get('forecast_sha256') and flags.get('forecast_sha256') and metadata['forecast_sha256']!=flags['forecast_sha256']:
                    raise ValueError('DIFFERENT_FORECAST_BINDING')
                inputs.append(digest(row))
                components.append(row['corrected_value'])
            speed=derived['wind_speed_10m_m_s']
            if not _number(speed) or speed<0:raise ValueError('INVALID_DERIVED_WIND_SPEED')
            if include_reference_metadata and not math.isclose(speed,math.hypot(*components),rel_tol=1e-12,abs_tol=1e-12):
                raise ValueError('DERIVED_WIND_DIFFERS_FROM_COMPONENTS')
            facts.append(dict(metric='WIND_SPEED',value=speed,unit='m/s',statistic='INSTANT',
                valid_time=derived['valid_time'],interval_start=derived['valid_time'],interval_end=derived['valid_time'],
                interval_relation='WITHIN_REQUEST',forecast_run_id=weather.get('forecast_run_id'),
                forecast_sha256=metadata.get('forecast_sha256'),input_component_ids=inputs,
                agricultural_action_allowed=research.get('agronomic_use_allowed',False),
                interpretation='WIND_AT_NATIVE_POINT_NOT_GUSTS_OR_PERIOD_AVERAGE'))
            if include_reference_metadata:
                facts[-1].update(qc=0,measurement_height_m=10,
                    quality_basis='RECHECKED_SAME_TIME_NATIVE_U_V_QC_AND_HYPOT',
                    input_component_values=components)
        except (KeyError,TypeError,ValueError) as exc:
            exclusions.append(dict(derived_row_index=index,target='WIND_SPEED',reason=str(exc)))
    for fact in facts:fact['fact_id']=digest(fact)
    return facts,exclusions


def summarize_work_weather(facts, requested_start, requested_end):
    """Exact-window rain only with contiguous native coverage; no prorating.

    Point ranges are ranges of available samples, never daily extrema or means.
    No conversion of radiation into crop water demand or action thresholds.
    """
    left,right=_time(requested_start),_time(requested_end)
    if right<=left:raise ValueError('Positive summary window required')
    for fact in facts:
        if fact.get('fact_id')!=digest({k:v for k,v in fact.items() if k!='fact_id'}):
            raise ValueError('Weather summary input hash changed')
    if len({(f.get('forecast_run_id'),f.get('forecast_sha256')) for f in facts})>1:
        raise ValueError('Cannot summarize different Weather runs')
    points={}
    for metric in ('AIR_TEMPERATURE','AIR_RH','WIND_SPEED'):
        own=[f for f in facts if f['metric']==metric and f['statistic']=='INSTANT' and
             left<=_time(f['valid_time'])<right]
        values=[_convert(f['value'],f['unit'],metric) if metric!='WIND_SPEED' else Decimal(str(f['value'])) for f in own]
        points[metric]=dict(count=len(own),sample_min=str(min(values)) if values else None,
            sample_max=str(max(values)) if values else None,unit='°C' if metric=='AIR_TEMPERATURE' else '%' if metric=='AIR_RH' else 'm/s',
            meaning='AVAILABLE_NATIVE_SAMPLES_NOT_DAILY_EXTREMA_OR_AVERAGE',fact_ids=[f['fact_id'] for f in own])
    rain=sorted([f for f in facts if f['metric']=='RAINFALL' and f['statistic']=='SUM' and
        _time(f['interval_end'])>left and _time(f['interval_start'])<right],key=lambda f:_time(f['interval_start']))
    cursor=left;complete=True;total=Decimal(0)
    for fact in rain:
        a,b=_time(fact['interval_start']),_time(fact['interval_end'])
        if a!=cursor or b>right or b<=a:complete=False
        cursor=b;total+=Decimal(str(fact['value']))
    complete=complete and cursor==right and bool(rain)
    # When exact calendar edges cut native periods, give each original period;
    # never label a subtotal, covering-period sum or missing data as a day total.
    return dict(points=points,rain=dict(exact_requested_window_complete=complete,
        exact_requested_total_mm=str(total) if complete else None,
        periods=[deepcopy(f) for f in rain],classification=None,intensity=None,
        soil_state_inferred=False),radiation_fact_ids=[f['fact_id'] for f in facts if f['metric']=='NET_SHORTWAVE_RADIATION'],
        no_water_dose_or_agronomic_threshold_inferred=True)


def select_reference_profiles(profiles, crop_context):
    """Finite source-candidate inventory, not a replacement for RAG ranking.

    Return accepted numeric guidance and explicit exclusions, never invent a
    stage-specific threshold from general guidance or experimental settings.
    Final age compatibility is rechecked at each Weather observation.
    """
    selected, excluded = [], []
    for profile in profiles:
        if profile['crop_id'] != crop_context.get('crop'):
            continue
        if profile['source_record'].get('condition_group') not in {'temperature', 'air_humidity'}:
            continue
        reasons = list(profile['numeric_candidate_blockers'])
        if profile['reference_semantics'] not in {'SOURCE_SUITABLE_RANGE', 'SOURCE_PREFERRED_RANGE'}:
            reasons.append('SOURCE_MEANING_NOT_REVIEWED_AS_SUITABLE')
        if reasons:
            excluded.append(dict(profile_id=profile['profile_id'], reasons=sorted(set(reasons))))
        else:
            selected.append(profile)
    return selected, excluded


def compare_reference(profile, observation, crop_context, tasks=()):
    """Deterministic packet with operands, conversion, scope and checked delta.

    Caller must pass the crop age resolved at the observation, not just the age
    at request start. Production callers must verify source/profile provenance;
    this module never accepts a generator-written difference as an operand.
    """
    binding = bind_reference_profile(profile, crop_context, tasks)
    metric = profile['quantity']
    blockers, notes = [], []
    if metric not in {'AIR_TEMPERATURE', 'AIR_RH'} or metric != observation.get('metric'):
        blockers.append('DIFFERENT_OR_UNRESOLVED_QUANTITY')
    if (profile['reference_kind'] != 'SOURCE_GUIDANCE_NOT_STRESS_THRESHOLD'
            or profile['reference_semantics'] not in {'SOURCE_SUITABLE_RANGE', 'SOURCE_PREFERRED_RANGE'}):
        blockers.append('NOT_REVIEWED_GROWTH_GUIDANCE')
    if profile['numeric_candidate_blockers']:
        blockers.extend(profile['numeric_candidate_blockers'])
    if binding['relation'] not in {'CROP_GENERAL_NOT_AGE_SPECIFIC', 'EXPLICIT_STAGE_LABEL_MATCH',
                                   'SOURCE_AGE_WINDOW_CONTAINS_REQUESTED_START'}:
        blockers.append(binding['relation'])
    if binding['relation'] == 'CROP_GENERAL_NOT_AGE_SPECIFIC':
        notes.append('CROP_GENERAL_NOT_AGE_SPECIFIC')
    if binding['relation'] == 'EXPLICIT_STAGE_LABEL_MATCH':
        notes.append('STAGE_LABEL_MATCH_NOT_A_SOURCE_AGE_INTERVAL')
    source = profile['source_record']
    # Only typed system labels support an explicit incompatibility verdict.
    systems = {'upland', 'aquatic', 'hydroponic', 'greenhouse'}
    if (source.get('production_system') in systems and crop_context.get('production_system') in systems
            and source['production_system'] != crop_context['production_system']):
        blockers.append('DIFFERENT_PRODUCTION_SYSTEM')
    elif binding['system_scope'] == 'SOURCE_SYSTEM_REVIEW_REQUIRED':
        notes.append('SOURCE_SYSTEM_REVIEW_REQUIRED')
    if source.get('cultivar'):
        if crop_context.get('variety') and source['cultivar'] != crop_context['variety']:
            blockers.append('DIFFERENT_CULTIVAR')
        elif not crop_context.get('variety'):
            notes.append('SOURCE_CULTIVAR_NOT_CONFIRMED')
    if type(observation.get('qc')) is not int or observation['qc'] != 0:
        blockers.append('WEATHER_QC_NOT_ACCEPTED')
    if observation.get('statistic') != 'INSTANT' or observation.get('temporal_basis') != 'INSTANT':
        blockers.append('VERSION_ONE_ACCEPTS_NATIVE_INSTANTS_ONLY')
    try:
        start, end, valid = (_time(observation[k]) for k in ('interval_start', 'interval_end', 'valid_time'))
        if start > end or not start <= valid <= end:
            blockers.append('INVALID_WEATHER_INTERVAL')
        if observation.get('statistic') == 'INSTANT' and (start != end or start != valid):
            blockers.append('INSTANT_IS_NOT_AN_INTERVAL_SUMMARY')
    except (KeyError, TypeError, ValueError):
        blockers.append('INVALID_OR_NAIVE_WEATHER_TIME')
    unspecified = {None, '', 'UNSPECIFIED'}
    for key in ('statistic', 'temporal_basis'):
        reference_value, weather_value = profile['measurement'].get(key), observation.get(key)
        if reference_value in unspecified or weather_value in unspecified:
            notes.append('REFERENCE_OR_WEATHER_' + key.upper() + '_UNSPECIFIED')
        elif reference_value != weather_value:
            blockers.append('DIFFERENT_' + key.upper())
    reference_height = profile['measurement'].get('measurement_height_m')
    weather_height = observation.get('measurement_height_m')
    if not _number(reference_height) or not _number(weather_height):
        notes.append('REFERENCE_OR_WEATHER_HEIGHT_UNSPECIFIED')
    elif reference_height != weather_height:
        blockers.append('DIFFERENT_MEASUREMENT_HEIGHT')
    operands, result = None, None
    try:
        weather = _convert(observation.get('value'), observation.get('unit'), metric)
        layout = profile['numeric']
        point = layout.get('point')
        low, high = layout.get('lower'), layout.get('upper')
        point = _convert(point, profile['comparison_unit'], metric) if point is not None else None
        low = _convert(low, profile['comparison_unit'], metric) if low is not None else None
        high = _convert(high, profile['comparison_unit'], metric) if high is not None else None
        if (point is None and low is None and high is None) or (low is not None and high is not None and low > high):
            raise ValueError('INVALID_REFERENCE_BOUNDS')
        if point is not None and (low is not None or high is not None):
            raise ValueError('MIXED_REFERENCE_POINT_AND_BOUNDS')
        operands = dict(weather=str(weather), lower=str(low) if low is not None else None,
            upper=str(high) if high is not None else None, point=str(point) if point is not None else None,
            canonical_unit='°C' if metric == 'AIR_TEMPERATURE' else '%')
        if not blockers:
            if point is not None:
                boundary, side = point, 'ABOVE_POINT' if weather > point else 'BELOW_POINT' if weather < point else 'AT_POINT'
            elif high is not None and weather > high:
                boundary, side = high, 'ABOVE_UPPER_BOUND'
            elif low is not None and weather < low:
                boundary, side = low, 'BELOW_LOWER_BOUND'
            elif low is not None and high is not None:
                boundary, side = None, 'WITHIN_CLOSED_RANGE'
            else:
                boundary, side = None, 'MEETS_DECLARED_ONE_SIDED_BOUND'
            result = dict(position=side, selected_boundary=str(boundary) if boundary is not None else None,
                delta=str(weather - boundary) if boundary is not None else None,
                delta_unit='°C' if metric == 'AIR_TEMPERATURE' else 'PERCENTAGE_POINTS',
                operation='weather_minus_selected_source_boundary' if boundary is not None else 'closed_range_or_one_sided_membership')
    except ValueError as exc:
        blockers.append(str(exc))
    packet = dict(version=VERSION, reference_profile_id=profile['profile_id'],
        reference_profile_sha256=digest(profile), source_record_sha256=digest(source),
        observation_sha256=digest(observation), crop_context_sha256=digest(crop_context),
        observation=deepcopy(observation), age_binding=binding,
        status='NOT_COMPARABLE' if blockers else 'DESCRIPTIVE_REFERENCE_ONLY' if notes else 'QUANTITATIVE_COMPATIBLE',
        blockers=sorted(set(blockers)), descriptive_limits=sorted(set(notes)),
        operands=operands, result=result if not blockers else None,
        source=dict(evidence_id=source.get('evidence_id'), source_id=source.get('source_id'),
            source_version_id=source.get('source_version_id'), quote=source['source_statement'],
            url=source.get('source_url'), locator=source.get('source_locator_json')),
        no_inferred_stress_or_dose=True, continuous_exposure_hours=None,
        action_authorized=False, soil_input_required=False, serving_eligible=False)
    packet['packet_sha256'] = digest(packet)
    return packet


def verify_comparison(packet, profile, observation, crop_context, tasks=()):
    """Recompute everything from bound inputs before exposing a derived number."""
    if packet != compare_reference(profile, observation, crop_context, tasks):
        raise ValueError('Computed comparison differs from its bound source/Weather inputs')
    return True


def _display(value):
    number = Decimal(str(value))
    rounded = number.quantize(Decimal('.01'), rounding=ROUND_HALF_UP)
    if number and not rounded:
        return '<0,01' if number > 0 else '>-0,01'
    return format(rounded, 'f').rstrip('0').rstrip('.').replace('.', ',') if rounded else '0'


def render_comparison(packet, profile, observation, crop_context, tasks=()):
    """Preview only: checked numbers and source scope, never fabricated advice."""
    from zoneinfo import ZoneInfo
    from app.services.agronomy.canonical_reference import NAMES
    verify_comparison(packet, profile, observation, crop_context, tasks)
    if packet['status'] == 'NOT_COMPARABLE':
        return None
    at = _time(observation['valid_time']).astimezone(ZoneInfo('Asia/Ho_Chi_Minh'))
    op, result = packet['operands'], packet['result']
    metric = 'Nhiệt độ không khí' if profile['quantity'] == 'AIR_TEMPERATURE' else 'Độ ẩm không khí'
    unit = op['canonical_unit']
    reference = (_display(op['point']) if op['point'] is not None else
        _display(op['lower']) + '–' + _display(op['upper']) if op['lower'] is not None and op['upper'] is not None else
        ('từ ' + _display(op['lower'])) if op['lower'] is not None else 'không quá ' + _display(op['upper']))
    text = f"{metric} dự báo lúc {at:%H:%M ngày %d/%m/%Y} là {_display(op['weather'])}{unit}. "
    if result['delta'] is not None:
        delta = Decimal(result['delta'])
        position = 'cao hơn' if delta > 0 else 'thấp hơn' if delta < 0 else 'bằng'
        boundary = 'cận trên' if result['position'] == 'ABOVE_UPPER_BOUND' else 'cận dưới' if result['position'] == 'BELOW_LOWER_BOUND' else 'mốc'
        diff_unit = '°C' if unit == '°C' else ' điểm phần trăm'
        text += f"So với {boundary} {_display(result['selected_boundary'])}{unit} của tham chiếu {reference}{unit}, dự báo {position}"
        text += f" {_display(abs(delta))}{diff_unit}." if delta else '.'
    else:
        text += f"Giá trị này nằm trong phạm vi tham chiếu {reference}{unit}."
    if packet['age_binding']['relation'] == 'CROP_GENERAL_NOT_AGE_SPECIFIC':
        text += f" Nguồn nêu tham chiếu chung cho {NAMES.get(profile['crop_id'], profile['crop_id'])}, chưa riêng cho tuổi cây này."
    if packet['status'] == 'DESCRIPTIVE_REFERENCE_ONLY':
        text += ' Đây là đối chiếu mô tả; chưa dùng để xác định mức stress hoặc lượng tưới/phân/thuốc.'
    return text


INTERPRETATION_VERSION = 'source-weather-interpretation-v1'


def validate_interpretation_catalog(catalog):
    """Admit a reviewed development reference, not arbitrary executable rules."""
    if (catalog.get('schema') != 'weather_interpretation_reference_v1' or
            catalog.get('runtime_enabled') is not False or
            set(catalog.get('reference_tables',{})) != {'rain','heat','wind'} or
            {r['target'] for r in catalog['raw_targets']} != {'2t','2d','10u','10v','tp','ssr','str'}):
        raise ValueError('INTERPRETATION_CATALOG_CONTRACT_CHANGED')
    for kind, bands in catalog['reference_tables'].items():
        if kind not in {'rain', 'heat', 'wind'} or not bands:
            raise ValueError('UNSUPPORTED_REFERENCE_TABLE')
        for band in bands:
            if (band.get('source_id') not in catalog['sources'] or
                    not catalog['sources'][band['source_id']].get('url') or not band.get('label') or
                    not _number(band.get('lower')) or
                    (band.get('upper') is not None and
                     (not _number(band['upper']) or band['upper'] < band['lower']))):
                raise ValueError('INVALID_REFERENCE_BAND_OR_SOURCE')
            if kind == 'rain' and (band.get('period_hours') not in {12,24,48} or
                    band.get('unit') != 'mm' or band.get('lower_inclusive') is not False or
                    band.get('upper_inclusive') != (band['upper'] is not None)):
                raise ValueError('INVALID_RAIN_REFERENCE_SEMANTICS')
            if kind == 'heat' and (band.get('statistic') != 'DAILY_MAX' or band.get('unit') != 'degC' or
                    band.get('lower_inclusive') is not True or band.get('upper_inclusive') is not False):
                raise ValueError('INVALID_HEAT_REFERENCE_SEMANTICS')
            if kind == 'wind' and (band.get('unit')!='m/s' or type(band.get('force')) is not int or
                    band['force']<0 or band.get('upper') is None):
                raise ValueError('INVALID_WIND_REFERENCE_SEMANTICS')
        if kind in {'rain','heat'}:
            groups = {b['period_hours'] for b in bands} if kind == 'rain' else {None}
            for group in groups:
                own=sorted([b for b in bands if kind!='rain' or b['period_hours']==group],key=lambda b:b['lower'])
                if any(a['upper'] != b['lower'] for a,b in zip(own,own[1:])) or own[-1]['upper'] is not None:
                    raise ValueError('REFERENCE_BANDS_GAPPED_OR_OVERLAPPING')
            if kind=='rain' and groups!={12,24,48}:
                raise ValueError('RAIN_REFERENCE_PERIODS_MISSING')
    return True


def _reference_band(value, bands, catalog):
    found=[]
    for band in bands:
        low,high=Decimal(str(band['lower'])),band.get('upper')
        if (value >= low if band.get('lower_inclusive',True) else value > low) and (
                high is None or (value <= Decimal(str(high)) if band.get('upper_inclusive',True)
                                 else value < Decimal(str(high)))):
            found.append(band)
    if len(found)>1:
        raise ValueError('AMBIGUOUS_REFERENCE_MEMBERSHIP')
    return (dict(label=found[0]['label'], rule=deepcopy(found[0]),
                 source=deepcopy(catalog['sources'][found[0]['source_id']]),
                 rule_sha256=digest(found[0])) if found else None)


def _interpretation_fact(fact):
    """Validate measurement semantics separately from its content-addressed ID."""
    a,b,at=(_time(fact[k]) for k in ('interval_start','interval_end','valid_time'))
    if not _number(fact.get('value')):
        raise ValueError('MISSING_OR_NONFINITE_VALUE')
    qc=fact.get('qc', (fact.get('quality_flags') or {}).get('qc'))
    if type(qc) is not int or qc!=0:
        raise ValueError('WEATHER_QC_NOT_ACCEPTED')
    if 'qc' in (fact.get('quality_flags') or {}) and (
            type(fact['quality_flags']['qc']) is not int or fact['quality_flags']['qc']!=qc):
        raise ValueError('CONFLICTING_WEATHER_QC')
    if fact.get('statistic')=='INSTANT':
        if not a==b==at:raise ValueError('INSTANT_INTERVAL_MISMATCH')
    elif not a<b or at!=b:
        raise ValueError('PERIOD_END_OR_DURATION_MISMATCH')
    return a,b,at,Decimal(str(fact['value']))


def _interpret_rain_period(facts, catalog, left, right):
    own=sorted([f for f in facts if f.get('metric')=='RAINFALL' and
        _time(f['interval_start'])<right and _time(f['interval_end'])>left],
        key=lambda f:_time(f['interval_start']))
    cursor=left;total=Decimal(0);blockers=[]
    for f in own:
        try:
            a,b,_,value=_interpretation_fact(f)
            if f['statistic']!='SUM' or f['unit']!='mm' or value<0:
                raise ValueError('RAIN_UNIT_STATISTIC_OR_NEGATIVE_VALUE')
            if a!=cursor or b>right:
                raise ValueError('RAIN_GAP_OVERLAP_OR_CUT_EDGE')
            cursor=b;total+=value
        except (ValueError,KeyError,TypeError) as exc:
            blockers.append(str(exc))
    if not own or cursor!=right:blockers.append('RAIN_EXACT_WINDOW_INCOMPLETE')
    hours=Decimal(str((right-left).total_seconds()))/3600
    result=dict(start=left.isoformat(),end=right.isoformat(),duration_hours=str(hours),
        fact_ids=[f['fact_id'] for f in own],complete=not blockers,total_mm=str(total) if not blockers else None,
        classification=None,classification_gap=None,blockers=sorted(set(blockers)),
        intensity_inferred=False,dry_hours_inferred=False,soil_state_inferred=False,action_authorized=False)
    if blockers:return result
    bands=[b for b in catalog['reference_tables']['rain'] if Decimal(str(b['period_hours']))==hours]
    if not bands:
        result['classification_gap']='NO_SOURCE_BANDS_FOR_THIS_DURATION'
    elif total==0:
        result['classification']=dict(label='Không mưa',rule=dict(value=0,unit='mm',period_hours=str(hours)),
            source=deepcopy(catalog['sources']['rain_vn']),meaning='ZERO_FORECAST_TOTAL_NOT_OBSERVED_DRYNESS')
    else:
        result['classification']=_reference_band(total,bands,catalog)
    return result


def _covered_rain_segments(facts, catalog, left, right):
    """Keep usable partial totals without presenting them as the whole request."""
    valid=[]
    for f in facts:
        if f.get('metric')!='RAINFALL':continue
        try:
            a,b,_,value=_interpretation_fact(f)
            if a>=left and b<=right and f['statistic']=='SUM' and f['unit']=='mm' and value>=0:
                valid.append(f)
        except (ValueError,TypeError,KeyError):
            pass  # Requested-window blockers still retain the invalid data gap.
    valid.sort(key=lambda f:_time(f['interval_start']))
    if any(_time(a['interval_end'])>_time(b['interval_start']) for a,b in zip(valid,valid[1:])):
        return []  # Do not select one of multiple overlapping projections.
    groups=[]
    for f in valid:
        if not groups or _time(groups[-1][-1]['interval_end'])!=_time(f['interval_start']):groups.append([])
        groups[-1].append(f)
    result=[]
    for group in groups:
        p=_interpret_rain_period(group,catalog,_time(group[0]['interval_start']),_time(group[-1]['interval_end']))
        p['role']='AVAILABLE_CONTIGUOUS_FORECAST_TOTAL_NOT_WHOLE_REQUEST'
        result.append(p)
    return result


def interpret_weather_window(facts, catalog, requested_start, requested_end):
    """Source-backed descriptions only; no inference of crop stress or permission.

    Explicit daily maxima/10-minute means can be matched to the relevant table.
    Sparse instants never become either statistic. Contiguous native totals may
    form exact 12/24/48-hour subwindows; overlapping windows are never summed.
    """
    from datetime import timedelta
    from zoneinfo import ZoneInfo
    validate_interpretation_catalog(catalog)
    left,right=_time(requested_start),_time(requested_end)
    if right<=left:raise ValueError('POSITIVE_INTERPRETATION_WINDOW_REQUIRED')
    if any(f.get('fact_id')!=digest({k:v for k,v in f.items() if k!='fact_id'}) for f in facts):
        raise ValueError('INTERPRETATION_FACT_ID_CHANGED')
    if len({f['fact_id'] for f in facts})!=len(facts):raise ValueError('DUPLICATE_INTERPRETATION_FACT')
    bindings={(f.get('forecast_run_id'),f.get('forecast_sha256')) for f in facts}
    if len(bindings)>1 or any(not a or not b for a,b in bindings):
        raise ValueError('INTERPRETATION_FORECAST_BINDING_MISSING_OR_MIXED')
    descriptions=[];exclusions=[]
    for f in facts:
        metric=f.get('metric')
        try:
            a,b,at,value=_interpretation_fact(f)
            if (f['statistic']=='INSTANT' and not left<=at<right) or (
                    f['statistic']!='INSTANT' and not (a>=left and b<=right)):
                continue
            row=dict(fact_id=f['fact_id'],metric=metric,start=f['interval_start'],end=f['interval_end'],
                statistic=f['statistic'],value=str(value),unit=f['unit'],classification=None,
                classification_gap=None,source_ids=[],mean_flux_w_m2=None,action_authorized=False)
            if metric in {'AIR_TEMPERATURE','DEWPOINT_TEMPERATURE'}:
                row.update(value=str(_convert(f['value'],f['unit'],'AIR_TEMPERATURE')),unit='°C')
                row['source_ids']=['heat_vn'] if metric=='AIR_TEMPERATURE' else ['fao56']
                if f.get('measurement_height_m')!=2:raise ValueError('TEMPERATURE_HEIGHT_NOT_2M')
                if metric=='DEWPOINT_TEMPERATURE':
                    if f['statistic']!='INSTANT':raise ValueError('UNSUPPORTED_DEWPOINT_STATISTIC')
                    row['classification_gap']='DEWPOINT_REQUIRES_PAIRED_T_FOR_RH_NOT_STANDALONE_DRY_LABEL'
                elif f['statistic']=='DAILY_MAX':
                    al,bl=a.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')),b.astimezone(ZoneInfo('Asia/Ho_Chi_Minh'))
                    if (f.get('temporal_basis')!='LOCAL_CALENDAR_DAY' or b-a!=timedelta(days=1) or
                            any((al.hour,al.minute,al.second,al.microsecond,bl.hour,bl.minute,bl.second,bl.microsecond))):
                        raise ValueError('DAILY_MAX_PERIOD_NOT_CONFIRMED')
                    row['classification']=_reference_band(Decimal(row['value']),catalog['reference_tables']['heat'],catalog)
                    if row['classification'] is None:row['classification_gap']='BELOW_HEAT_TABLE_NOT_CROP_SUITABILITY'
                elif f['statistic']=='INSTANT':
                    row['classification_gap']='NATIVE_INSTANT_NOT_DAILY_MAX_OR_CROP_REFERENCE'
                else:raise ValueError('UNSUPPORTED_TEMPERATURE_STATISTIC')
            elif metric=='AIR_RH':
                row.update(value=str(_convert(f['value'],f['unit'],'AIR_RH')),source_ids=['fao56'],
                    classification_gap='NO_UNIVERSAL_CROP_RH_LABEL_IN_REFERENCE_CATALOG')
                if f['statistic']!='INSTANT':raise ValueError('UNSUPPORTED_RH_STATISTIC')
            elif metric=='WIND_SPEED':
                if f['unit']!='m/s' or value<0:raise ValueError('WIND_UNIT_OR_NEGATIVE_SPEED')
                row['source_ids']=['wind_vn','wind_mean']
                if (f['statistic']=='MEAN' and f.get('temporal_basis')=='MEAN_10_MIN' and
                        (b-a).total_seconds()==600 and f.get('measurement_height_m')==10):
                    row['classification']=_reference_band(value,catalog['reference_tables']['wind'],catalog)
                    if row['classification'] is None:row['classification_gap']='PUBLISHED_ROUNDING_GAP_OR_OUTSIDE_ADMITTED_WIND_TABLE'
                else:row['classification_gap']='WIND_NOT_CONFIRMED_10M_10MIN_MEAN_NOT_PRODUCT_LIMIT'
            elif metric in {'NET_SHORTWAVE_RADIATION','NET_LONGWAVE_RADIATION'}:
                if f['statistic']!='SUM' or f['unit'] not in {'J/m²','J/m2','J m-2','J m**-2','J m^-2'}:
                    raise ValueError('RADIATION_UNIT_OR_STATISTIC_MISMATCH')
                if metric=='NET_SHORTWAVE_RADIATION' and value<0:raise ValueError('NEGATIVE_NET_SHORTWAVE_NOT_ADMITTED')
                row.update(mean_flux_w_m2=str(value/Decimal(str((b-a).total_seconds()))),
                    source_ids=['radiation_ecmwf','radiation_ifs'],
                    classification_gap='NO_CROP_LOW_HIGH_OR_PEAK_SUN_STANDARD_FOR_NET_ENERGY',
                    interpretation='PERIOD_MEAN_NET_FLUX_NOT_PEAK_OR_INCOMING_RADIATION')
            elif metric=='RAINFALL':
                continue  # Rain uses exact, contiguous window checks below.
            else:raise ValueError('METRIC_NOT_ADMITTED_FOR_INTERPRETATION')
            row['sources']={id:deepcopy(catalog['sources'][id]) for id in row['source_ids']}
            descriptions.append(row)
        except (ValueError,KeyError,TypeError) as exc:
            exclusions.append(dict(fact_id=f['fact_id'],metric=metric,reason=str(exc)))
    # Retain cut-edge periods as evidence of incomplete requested coverage.
    requested=_interpret_rain_period(facts,catalog,left,right)
    windows=[]
    starts=sorted({_time(f['interval_start']) for f in facts if f.get('metric')=='RAINFALL' and
        left<=_time(f['interval_start'])<right})
    for start in starts:
        for hours in (12,24,48):
            end=start+timedelta(hours=hours)
            if end<=right and (start!=left or end!=right):
                p=_interpret_rain_period(facts,catalog,start,end)
                if p['complete']:
                    p['role']='EXACT_NATIVE_SUBWINDOW_NOT_CALENDAR_DAY_OR_DISJOINT_SUM'
                    windows.append(p)
    result=dict(version=INTERPRETATION_VERSION,catalog_sha256=digest(catalog),
        input_facts_sha256=digest(facts),requested_start=requested_start,requested_end=requested_end,
        descriptions=descriptions,requested_rain=requested,reference_rain_windows=windows,exclusions=exclusions,
        covered_rain_segments=_covered_rain_segments(facts,catalog,left,right),
        no_inferred_stress_or_water_dose_or_work_permission=True,action_authorized=False,serving_changed=False)
    result['packet_sha256']=digest(result)
    return result


def verify_weather_interpretation(packet, facts, catalog, requested_start, requested_end):
    if packet!=interpret_weather_window(facts,catalog,requested_start,requested_end):
        raise ValueError('INTERPRETATION_DIFFERS_FROM_SOURCE_AND_WEATHER')
    return True


def work_environment_relations(facts, interpretation, references, works, spray_materials=()):
    """Evidence operands for joint advice; a non-trigger is never permission.

    Only already interpreted/QC-accepted points are paired. Rain stays at its
    native duration. Beaufort is a numerical analogy, never an instantaneous
    forecast relabelled as sustained wind. Source snapshots are checked by the
    evaluator before this pure compiler is invoked.
    """
    import re
    from decimal import ROUND_HALF_UP
    if references.get('version') != 'weather-work-relations-v1':
        raise ValueError('WORK_ENVIRONMENT_REFERENCE_VERSION')
    sources={s['id']:s for s in references['sources']}
    rule=references['spray_evaporation']
    quote=' '.join(a['quote'] for a in sources[rule['source_id']]['anchors'])
    limits=re.search(r'less than (\d+) per cent.*above (\d+)°C',quote)
    if (not limits or rule['logic']!='AND_SAME_INSTANT' or
            [Decimal(limits[1]),Decimal(limits[2])] !=
            [Decimal(str(rule['rh_below_percent'])),Decimal(str(rule['temperature_above_c']))]):
        raise ValueError('WORK_ENVIRONMENT_LIMIT_DIFFERS_FROM_SOURCE')
    analogy=references['wind_analogy']
    quotes=' '.join(a['quote'] for a in sources[analogy['source_id']]['anchors'])
    if analogy['scope']!='NUMERICAL_MAGNITUDE_ONLY_NOT_SUSTAINED_BEAUFORT_CLASS':
        raise ValueError('WORK_ENVIRONMENT_WIND_SCOPE')
    for band in analogy['bands']:
        if 'METERS/SEC '+str(band['lower'])+'-'+str(band['upper']) not in quotes:
            raise ValueError('WORK_ENVIRONMENT_WIND_BOUND_DIFFERS_FROM_SOURCE')
    points={};accepted=interpretation['descriptions']
    for d in accepted:
        if d['statistic']=='INSTANT':
            # Derived RH uses +00:00 while native T uses Z. Compare instants,
            # not timestamp spelling; never join different observations.
            slot=points.setdefault(_time(d['start']),{})
            if d['metric'] in slot:raise ValueError('AMBIGUOUS_WORK_ENVIRONMENT_POINT')
            slot[d['metric']]=d
    pairs=[];wind=[]
    for at,metrics in sorted(points.items()):
        if {'AIR_TEMPERATURE','AIR_RH'} <= set(metrics):
            t,h=metrics['AIR_TEMPERATURE'],metrics['AIR_RH']
            pairs.append(dict(at=at.isoformat(),temperature_c=t['value'],rh_percent=h['value'],
                fact_ids=[t['fact_id'],h['fact_id']],
                hot_dry_trigger=(Decimal(t['value'])>Decimal(str(rule['temperature_above_c']))
                    and Decimal(h['value'])<Decimal(str(rule['rh_below_percent'])))))
        if 'WIND_SPEED' in metrics:
            d=metrics['WIND_SPEED'];speed=Decimal(d['value'])
            rounded=speed.quantize(Decimal('.1'),rounding=ROUND_HALF_UP)
            band=next((b for b in analogy['bands'] if Decimal(str(b['lower']))<=rounded<=Decimal(str(b['upper']))),None)
            wind.append(dict(at=at.isoformat(),fact_id=d['fact_id'],m_s=str(speed),km_h=str(speed*Decimal('3.6')),
                numerical_reference_code=band['code'] if band else None,
                formal_wind_class=None,product_limit_checked=False))
    left,right=map(_time,[interpretation['requested_start'],interpretation['requested_end']])
    rain=[]
    for f in facts:
        if f['metric']!='RAINFALL':continue
        a,b,at,value=_interpretation_fact(f)
        if f['unit']!='mm' or f['statistic']!='SUM' or value<0:
            raise ValueError('WORK_ENVIRONMENT_RAIN_MEASUREMENT')
        if not left<=a<b<=right:continue
        rain.append(dict(start=f['interval_start'],end=f['interval_end'],fact_id=f['fact_id'],
            mm=str(value),litres_per_m2=str(value),duration_hours=str(Decimal(str((b-a).total_seconds()))/3600),
            intensity_class=None,dry_hour=None,soil_water_received=None))
    radiation=[dict(fact_id=d['fact_id'],metric=d['metric'],start=d['start'],end=d['end'],
        mean_net_w_m2=d['mean_flux_w_m2'],sunshine_class=None)
        for d in accepted if d['metric'] in {'NET_SHORTWAVE_RADIATION','NET_LONGWAVE_RADIATION'}]
    result=dict(version=references['version'],reference_sha256=digest(references),
        source_ids=sorted(sources),works=sorted(works),spray_materials=sorted(spray_materials),
        pesticide_rule_applicable='pesticide' in spray_materials,paired_temperature_rh=pairs,
        spray_hot_dry_status=('PRESENT_AT_SAMPLED_POINTS' if any(p['hot_dry_trigger'] for p in pairs)
            else 'ABSENT_AT_SAMPLED_POINTS' if pairs else 'NOT_OBSERVED'),
        spray_rule=deepcopy(rule),wind_magnitude_analogies=wind,native_rain_periods=rain,
        radiation=radiation,all_conditions_for_spray_checked=False,
        irrigation_dose_established=False,action_authorized=False)
    result['packet_sha256']=digest(result)
    return result


def normalize_stage_environment_profile(profile):
    """Validate reviewed value spans and normalize units, without inferring stage."""
    result=deepcopy(profile);source=result['source'];quote=source['quote']
    from .lifecycle import STAGE_NAMES
    if result['stage'] not in STAGE_NAMES or result['scope'] not in {'STAGE_ENVIRONMENT_REFERENCE','PROTOCOL_GENERAL_INHERITED','CROP_GENERAL_LINKED_TO_STAGE'}:
        raise ValueError('INVALID_STAGE_REFERENCE_SCOPE')
    if result['scope']=='PROTOCOL_GENERAL_INHERITED' and not result.get('required_stage_fact_id'):
        raise ValueError('STAGE_REFERENCE_PROTOCOL_ID_REQUIRED')
    if result['scope']=='CROP_GENERAL_LINKED_TO_STAGE' and (
            not result.get('required_stage_fact_id') or not result.get('stage_link')):
        raise ValueError('STAGE_REFERENCE_CROSS_SOURCE_REVIEW_REQUIRED')
    if hashlib.sha256(quote.encode()).hexdigest()!=source['quote_sha256']:
        raise ValueError('STAGE_REFERENCE_QUOTE_CHANGED')
    value_quote=result['value_quote']
    if value_quote not in quote:raise ValueError('STAGE_REFERENCE_VALUE_OUTSIDE_QUOTE')
    import re
    lo,hi=map(Decimal,[result['source_lower'],result['source_upper']])
    if not lo.is_finite() or not hi.is_finite() or lo>hi:raise ValueError('INVALID_STAGE_REFERENCE_RANGE')
    unit=result['source_unit'];metric=result['metric']
    suffix={'percent':r'\s*%','degC':r'\s*°C','degF':r'\s*°F'}.get(unit)
    # Some source PDFs print a unit after each bound, or extract the visually
    # checked degree glyph as "oC". Preserve the source; allow only its reviewed
    # lexeme, never replace arbitrary numbers or infer missing units.
    lexeme=result.get('source_unit_lexeme')
    if lexeme:
        allowed={'degC':{'°C','ºC','˚C','oC','0C'},'degF':{'°F','ºF','˚F'},'percent':{'%'}}
        if (lexeme not in allowed.get(unit,set()) or not result.get('unit_visual_review')):
            raise ValueError('STAGE_REFERENCE_UNIT_REVIEW_REQUIRED')
        suffix=r'\s*'+re.escape(lexeme)
    pattern=re.escape(result['source_lower'])+(r'(?:'+suffix+r')?' if suffix else '')+r'\s*(?:-|–|to)\s*'+re.escape(result['source_upper'])
    if suffix is None or not re.search(pattern+suffix,value_quote):raise ValueError('STAGE_REFERENCE_BOUND_DIFFERS_FROM_QUOTE')
    if metric=='AIR_RH':
        if unit!='percent' or not 0<=lo<=hi<=100:raise ValueError('STAGE_REFERENCE_HUMIDITY_QUANTITY')
    elif metric=='AIR_TEMPERATURE':
        if unit=='degF':lo,hi=((v-32)*Decimal(5)/9 for v in (lo,hi))
        elif unit!='degC':raise ValueError('STAGE_REFERENCE_TEMPERATURE_UNIT')
    else:raise ValueError('UNSUPPORTED_STAGE_ENVIRONMENT_QUANTITY')
    result.update(lower=str(lo),upper=str(hi),normalized_unit='percent' if metric=='AIR_RH' else 'degC',
        meaning='DESCRIPTIVE_SOURCE_POSITION_NOT_STRESS_OR_WORK_PERMISSION')
    return result


def validate_stage_environment_links(profiles, records):
    """Bind declared general-reference joins to exact reviewed stage evidence.

    Matching crop names alone never makes a general range stage-specific.
    This validates provenance and scope; it does not confirm the field stage.
    """
    indexed={r['fact_id']:r for r in records}
    for profile in profiles:
        link=profile.get('stage_link')
        if link is None:continue
        record=indexed.get(profile.get('required_stage_fact_id'))
        if record is None:raise ValueError('STAGE_LINK_FACT_NOT_FOUND')
        if record.get('record_kind') not in {'PHENOLOGY_OBSERVATION','MANAGEMENT_MILESTONE'}:
            raise ValueError('STAGE_LINK_RECORD_NOT_STAGE_OBSERVATION')
        if (link.get('fact_id')!=record['fact_id'] or link.get('crop')!=profile['crop']
                or record['crop_id']!=profile['crop'] or record.get('production_system')!=profile['production_system']
                or link.get('production_goal')!=profile['production_goal']):
            raise ValueError('STAGE_LINK_SCOPE_MISMATCH')
        if (link.get('source_version_id')!=record['source_version_id']
                or link.get('evidence_id')!=record['evidence_id']
                or link.get('quote_sha256')!=hashlib.sha256(record['source_excerpt'].encode()).hexdigest()):
            raise ValueError('STAGE_LINK_EVIDENCE_CHANGED')
        observations=list(record['fact_payload'].get('lifecycle_observations',[]))
        # The canonical loader may expose its reviewed observation separately.
        # Accept that same provenance, without converting care dates to stages.
        observation=record.get('observation')
        if (not observations and isinstance(observation,dict)
                and record.get('record_kind') in {'PHENOLOGY_OBSERVATION','MANAGEMENT_MILESTONE'}
                and observation.get('stage_interval') is False):
            observations=[observation]
        if not any(o.get('stage_estimate_code')==profile['stage'] for o in observations):
            raise ValueError('STAGE_LINK_STAGE_NOT_SUPPORTED')
        mode=link.get('relation')
        if mode=='SAME_DOCUMENT_GENERAL_REFERENCE':
            if (profile['scope']!='PROTOCOL_GENERAL_INHERITED'
                    or profile['source']['document_sha256']!=record['source_version_id'].removeprefix('version-')):
                raise ValueError('STAGE_LINK_DOCUMENT_MISMATCH')
        elif mode=='CROSS_SOURCE_GENERAL_REFERENCE':
            if profile['scope']!='CROP_GENERAL_LINKED_TO_STAGE' or not link.get('rationale'):
                raise ValueError('STAGE_LINK_CROSS_SOURCE_REVIEW_REQUIRED')
        else:raise ValueError('STAGE_LINK_RELATION_NOT_SUPPORTED')
    return True


def select_stage_environment_references(request, stage, stage_end, profiles):
    """Use a reported stage condition or the same source observation at both ends.

    A source observation is an estimate, never a complete biological interval.
    General protocol values need their own source-stage identity. Unknown crop
    stage is not replaced by whichever profile is available in the catalog.
    """
    raw=(request.growth_stage or '').strip().upper()
    reported={'LEAF_DEVELOPMENT':'VEGETATIVE_GROWTH'}.get(raw,raw) or None
    a,b=stage or {},stage_end or {};mode=None;code=None
    conflict=any(s.get('status') in {'OBSERVATION_CONFLICT','TRANSITION'} for s in (a,b))
    common=set(a.get('fact_ids',[])) & set(b.get('fact_ids',[]))
    if not conflict:
        if reported:code=reported;mode='REPORTED_STAGE_CONDITIONAL'
        elif (a.get('status')==b.get('status')=='RESOLVED' and a.get('stage_code')==b.get('stage_code') and common):
            code=a['stage_code'];mode='SOURCE_STAGE_REFERENCE_NOT_FIELD_CONFIRMATION'
    selected=[];excluded=[]
    for profile in profiles:
        reason=None
        if profile['crop']!=request.crop:reason='CROP'
        elif profile['production_system']!=request.production_system:reason='PRODUCTION_SYSTEM'
        elif profile['production_goal']!=request.production_goal:reason='PRODUCTION_GOAL'
        elif conflict:reason='STAGE_CONFLICT'
        elif code is None:reason='NO_SUPPORTED_STAGE_FOR_WHOLE_WINDOW'
        elif profile['stage']!=code:reason='STAGE'
        elif profile.get('required_stage_fact_id') and profile['required_stage_fact_id'] not in common:
            reason='STAGE_LINK_NOT_APPLICABLE' if profile['scope']=='CROP_GENERAL_LINKED_TO_STAGE' else 'DIFFERENT_SOURCE_PROTOCOL'
        if reason:excluded.append(dict(profile_id=profile['id'],reason=reason))
        else:selected.append(dict(profile=profile,binding=mode,stage_code=code,stage_fact_ids=sorted(common)))
    # Never pick the most convenient range when two eligible reviewed sources
    # disagree. Preserve both conflicts and the existing general fallback.
    conflicts={metric for metric in {x['profile']['metric'] for x in selected}
        if len({(x['profile']['lower'],x['profile']['upper']) for x in selected if x['profile']['metric']==metric})>1}
    excluded.extend(dict(profile_id=x['profile']['id'],reason='CONFLICTING_STAGE_REFERENCES') for x in selected if x['profile']['metric'] in conflicts)
    selected=[x for x in selected if x['profile']['metric'] not in conflicts]
    return dict(selected=selected,excluded=excluded,stage_code=code,binding=mode,
        actual_stage_confirmed=False,stage_interval_established=False)


def hourly_work_environment_relations(weather, references, works, material):
    """Adapt checked hourly observations to the shared joint-condition evaluator.

    The caller verifies the hourly packet. Keep each variable at its actual
    instant; do not join daily T maxima to daily RH minima. Incoming radiation
    and hourly gusts are deliberately not relabelled as net radiation or mean
    application-height wind.
    """
    descriptions=[]
    left,right=map(_time,[weather['requested_start'],weather['requested_end']])
    for point in weather['checked_hourly']['point_samples']:
        if not left<=_time(point['valid_time'])<right:continue
        for field,metric in [('temperature_c','AIR_TEMPERATURE'),('rh_percent','AIR_RH'),('wind_m_s','WIND_SPEED')]:
            value=point.get(field)
            if value is None:continue
            if not _number(value):raise ValueError('INVALID_HOURLY_RELATION_VALUE')
            if field=='rh_percent' and not 0<=value<=100:raise ValueError('INVALID_HOURLY_RELATION_RH')
            if field=='wind_m_s' and value<0:raise ValueError('INVALID_HOURLY_RELATION_WIND')
            item=dict(metric=metric,start=point['valid_time'],end=point['valid_time'],
                statistic='INSTANT',value=str(value))
            item['fact_id']=digest(dict(weather_packet_sha256=weather['packet_sha256'],**item))
            descriptions.append(item)
    interpretation=dict(descriptions=descriptions,requested_start=weather['requested_start'],requested_end=weather['requested_end'])
    return work_environment_relations([],interpretation,references,set(works),[material] if 'SPRAY' in works else [])


def crop_environment_meaning(comparison):
    """Plain relative meaning of an already scoped source comparison.

    Hotter/colder and more/less humid are explicitly relative to this source
    range. They are not meteorological heat severity, drought or crop damage.
    No thresholds beyond the reviewed range are introduced.
    """
    metric=comparison['reference']['metric']
    if metric not in {'AIR_TEMPERATURE','AIR_RH'}:
        raise ValueError('UNSUPPORTED_CROP_ENVIRONMENT_MEANING')
    lo,hi,mn,mx=(Decimal(str(comparison[k])) for k in ('lower','upper','sample_min','sample_max'))
    if not all(v.is_finite() for v in (lo,hi,mn,mx)) or lo>hi or mn>mx:
        raise ValueError('INVALID_CROP_ENVIRONMENT_RANGE')
    above,below=mx>hi,mn<lo
    if metric=='AIR_TEMPERATURE':
        text=('có lúc trời nóng hơn và có lúc lạnh hơn khoảng nhiệt độ phù hợp trong tài liệu' if above and below else
              'có lúc trời nóng hơn khoảng nhiệt độ phù hợp trong tài liệu' if above else
              'có lúc trời lạnh hơn khoảng nhiệt độ phù hợp trong tài liệu' if below else
              'nhiệt độ tại các mốc dự báo nằm trong khoảng phù hợp trong tài liệu')
    else:
        text=('có lúc không khí ẩm hơn và có lúc khô hơn khoảng độ ẩm phù hợp trong tài liệu' if above and below else
              'có lúc không khí ẩm hơn khoảng độ ẩm phù hợp trong tài liệu' if above else
              'có lúc không khí khô hơn khoảng độ ẩm phù hợp trong tài liệu' if below else
              'độ ẩm không khí tại các mốc dự báo nằm trong khoảng phù hợp trong tài liệu')
    return dict(metric=metric,position='BOTH_SIDES' if above and below else 'ABOVE' if above else 'BELOW' if below else 'WITHIN',
        text=text,comparison_sha256=digest(comparison),reference_url=comparison['reference']['url'],
        reference_scope=comparison['reference'].get('scope'),source_bound_relative_description=True,
        meteorological_severity=None,crop_damage_inferred=False,water_dose=None)


def hourly_sky_descriptions(weather, catalog):
    """Decode reviewed sky codes and rank radiation within this exact window.

    Clear sky is valid at night too. GHI is not direct normal irradiance;
    neither a positive value nor the largest value supplies a severity band.
    """
    from zoneinfo import ZoneInfo
    book=catalog.get('sky_codebook')
    if not book:return None
    source=book['source'];quote=source['quote']
    if hashlib.sha256(quote.encode()).hexdigest()!=source['quote_sha256']:
        raise ValueError('SKY_CODEBOOK_QUOTE_CHANGED')
    if (book['measurement']!='INSTANT_PROVIDER_CODE_NOT_SOLAR_INTENSITY'
            or book['solar_severity_threshold'] is not None
            or not book['no_night_sun_from_clear_sky']):
        raise ValueError('SKY_CODEBOOK_MEASUREMENT_CHANGED')
    labels={}
    for row in book['codes']:
        code=row['code']
        if (type(code) is not int or code in labels or
                str(code)+' '+row['source_label'] not in quote.splitlines()):
            raise ValueError('SKY_CODE_NOT_IN_REVIEWED_SOURCE')
        labels[code]=row['label_vi']
    left,right=map(_time,[weather['requested_start'],weather['requested_end']])
    points=weather['checked_hourly'].get('point_samples',[])
    samples=[];seen=set()
    for p in points:
        at=_time(p['valid_time'])
        if not left<=at<right:continue
        if at in seen:raise ValueError('SKY_DUPLICATE_POINT')
        seen.add(at);code=p.get('weather_code')
        if type(code) is not int or code not in labels:continue
        samples.append(dict(at=p['valid_time'],code=code,label=labels[code]))
    positive=[]
    for p in weather['checked_hourly'].get('intervals',[]):
        a,b=map(_time,[p['start'],p['end']]);value=p.get('incoming_shortwave_mean_w_m2')
        if (left<=a<b<=right and (b-a).total_seconds()==3600
                and _number(value) and value>0):positive.append(p)
    peak=max(positive,key=lambda p:p['incoming_shortwave_mean_w_m2']) if positive else None
    text=[];zone=ZoneInfo('Asia/Ho_Chi_Minh')
    if peak and (right-left).total_seconds()<=48*3600:
        a,b=(_time(peak[k]).astimezone(zone) for k in ('start','end'))
        fmt='%H:%M' if a.date()==b.date() and (right-left).total_seconds()<=86400 else '%H:%M %d/%m'
        text.append('Bức xạ mặt trời mạnh nhất trong các giờ có dữ liệu ở '+
            a.strftime(fmt)+'–'+b.strftime(fmt)+' ('+_display(peak['incoming_shortwave_mean_w_m2'])+' W/m² trung bình giờ).')
        endpoint=next((s for s in samples if _time(s['at'])==_time(peak['end'])),None)
        if endpoint:text.append('Tại '+b.strftime(fmt)+', dự báo '+endpoint['label']+'.')
    elif samples and not positive:
        sample=samples[-1];at=_time(sample['at']).astimezone(zone)
        text.append('Tại '+at.strftime('%H:%M %d/%m')+', dự báo '+sample['label']+'.')
    physical_meaning=None
    relation=catalog.get('radiation_effect')
    if relation:
        reviewed=relation['source']
        if hashlib.sha256(reviewed['quote'].encode()).hexdigest()!=reviewed['quote_sha256']:
            raise ValueError('SOLAR_EFFECT_QUOTE_CHANGED')
        if (relation['measurement']!='PRECEDING_HOUR_MEAN_GLOBAL_INCOMING_SHORTWAVE'
                or relation['relation']!='SOLAR_ENERGY_AFFECTS_LEAF_TEMPERATURE'
                or relation['solar_severity_threshold'] is not None
                or relation['leaf_temperature_calculated'] is not False
                or relation['action_authorized'] is not False):
            raise ValueError('SOLAR_EFFECT_SCOPE_CHANGED')
        if peak and (right-left).total_seconds()<=48*3600:
            physical_meaning=dict(text=relation['text_vi'],source=deepcopy(reviewed),
                relation_sha256=digest(relation),radiation_interval=deepcopy(peak),
                leaf_temperature_calculated=False,action_authorized=False)
    result=dict(source=deepcopy(source),codebook_sha256=digest(book),samples=samples,
        decoded_sample_count=len(samples),total_sample_count=len(seen),radiation_peak=deepcopy(peak),
        radiation_meaning='WITHIN_WINDOW_RELATIVE_MAXIMUM_NOT_ABSOLUTE_SOLAR_SEVERITY',
        solar_severity=None,inferred_from_temperature=False,action_authorized=False,
        physical_meaning=physical_meaning,
        text=' '.join(text) or None)
    result['packet_sha256']=digest(result)
    return result


def hourly_magnitude_descriptions(weather, catalog):
    """Explain sampled T/wind with the existing sourced numerical tables.

    These are point-value comparisons, never a declared daily maximum,
    sustained Beaufort force, leaf temperature or permission to perform work.
    No universal mild/hot band is invented below the first heat threshold.
    """
    validate_interpretation_catalog(catalog)
    if digest({k:v for k,v in weather.items() if k!='packet_sha256'})!=weather['packet_sha256']:
        raise ValueError('MAGNITUDE_WEATHER_CHANGED')
    left,right=map(_time,[weather['requested_start'],weather['requested_end']])
    if right<=left:raise ValueError('MAGNITUDE_WINDOW_ORDER')
    points=[];seen=set()
    for p in weather['checked_hourly']['point_samples']:
        at=_time(p['valid_time'])
        if not left<=at<right:continue
        if at in seen:raise ValueError('MAGNITUDE_DUPLICATE_POINT')
        seen.add(at);points.append(p)
    result=dict(temperature=None,wind=None,action_authorized=False,
                formal_daily_heat_class=None,formal_mean_wind_class=None,
                measurement='INSTANT_SAMPLES_NOT_DAILY_MAX_OR_SUSTAINED_WIND')
    for key in ('temperature_c','wind_m_s'):
        selected=[p for p in points if p.get(key) is not None]
        if any(not _number(p[key]) or key=='wind_m_s' and p[key]<0 for p in selected):
            raise ValueError('MAGNITUDE_INVALID_VALUE:'+key)
        if not selected:continue
        values=[Decimal(str(p[key])) for p in selected];lo,hi=min(values),max(values)
        record=dict(min=str(lo),max=str(hi),sample_count=len(values),
                    peak_at=[p['valid_time'] for p in selected if Decimal(str(p[key]))==hi])
        if key=='temperature_c':
            bands=catalog['reference_tables']['heat'];floor=min(Decimal(str(b['lower'])) for b in bands)
            band=_reference_band(hi,bands,catalog)
            record.update(source=deepcopy(catalog['sources']['heat_vn']),
                          source_id='heat_vn',numerical_band=band,below_first_threshold=hi<floor)
            if band:
                label=band['label'].lower()
                text='Mốc nhiệt cao nhất đạt '+_display(hi)+'°C, nằm trong khoảng trị số của mức “'+label+'”. Đây là mức tại mốc dự báo, chưa phải phân loại nắng nóng cho cả ngày.'
            else:
                text='Chưa có mốc nhiệt dự báo nào chạm '+_display(floor)+'°C — mức bắt đầu nắng nóng khí tượng.'
            record['text']=text+' [Nguồn mức nắng nóng]('+record['source']['url']+').'
            result['temperature']=record
        else:
            bands=catalog['reference_tables']['wind']
            rounded=[v.quantize(Decimal('.1'),rounding=ROUND_HALF_UP) for v in values]
            matched=[next((b for b in bands if Decimal(str(b['lower']))<=v<=Decimal(str(b['upper']))),None) for v in rounded]
            codes=sorted({b['force'] for b in matched if b})
            labels={b['force']:b['label'].lower() for b in bands}
            record.update(source=deepcopy(catalog['sources']['wind_vn']),source_id='wind_vn',
                numerical_codes=codes,unclassified_sample_count=sum(b is None for b in matched),
                rounding='ROUND_HALF_UP_0.1_MS')
            if codes:
                description=labels[codes[0]]+(' đến '+labels[codes[-1]] if len(codes)>1 else '')
                text='Về tốc độ, gió tương đương '+description
                if record['unclassified_sample_count']:text+=' ở phần mốc nằm trong bảng; có mốc vượt phạm vi bảng đã nạp'
                record['text']=text+'; gió giật xét riêng. [Nguồn mô tả gió]('+record['source']['url']+').'
            else:record['text']=None
            result['wind']=record
    result['packet_sha256']=digest(result)
    return result


def coupled_weather_frames(facts, catalog, requested_start, requested_end):
    """Synchronized atmospheric context, not crop water demand or work permission.

    FAO56 Eq11/14 derive instantaneous VPD from co-located T/Tdew. Net
    shortwave + signed net longwave yield net surface energy for exactly the
    same period. Period quantities remain separate from endpoint observations.
    No sparse maxima/minima, soil state, crop stress or irrigation dose inferred.
    """
    import math
    validate_interpretation_catalog(catalog)
    sources=catalog['sources']
    if 'fao56' not in sources:raise ValueError('COUPLED_FAO_SOURCE_MISSING')
    left,right=_time(requested_start),_time(requested_end)
    if left>=right:raise ValueError('INVALID_COUPLED_WINDOW')
    groups={};rejections=[];seen=set()
    for fact in facts:
        fid=fact['fact_id']
        if fid in seen:raise ValueError('DUPLICATE_COUPLED_FACT')
        seen.add(fid)
        if digest({k:v for k,v in fact.items() if k!='fact_id'})!=fid:
            raise ValueError('COUPLED_FACT_IDENTITY_CHANGED')
        try:
            at,start,end=(_time(fact[k]) for k in ('valid_time','interval_start','interval_end'))
            qc=fact.get('qc',fact.get('quality_flags',{}).get('qc'))
            if type(qc) is not int or qc!=0:raise ValueError('QC_NOT_ACCEPTED')
            inside=(left<=at<=right if fact.get('statistic')=='SUM' else left<=at<right)
            if not inside:continue
            if start>end or end!=at:raise ValueError('INVALID_ENDPOINT_INTERVAL')
            if not fact.get('forecast_run_id') or not fact.get('forecast_sha256'):
                raise ValueError('FORECAST_IDENTITY_MISSING')
            key=(fact['forecast_run_id'],fact['forecast_sha256'],at)
        except (ValueError,KeyError,TypeError) as exc:
            rejections.append(dict(fact_id=fid,reason=str(exc)))
            continue
        group=groups.setdefault(key,{})
        metric=fact['metric']
        # Never keep an arbitrary first value after a duplicate was rejected.
        if metric in group:raise ValueError('AMBIGUOUS_METRIC_AT_ENDPOINT')
        group[metric]=fact
    frames=[]
    for (run,snapshot,at),group in sorted(groups.items(),key=lambda item:item[0]):
        gaps=[];vpd=None;net=None
        t,td=group.get('AIR_TEMPERATURE'),group.get('DEWPOINT_TEMPERATURE')
        if t and td:
            try:
                for f in (t,td):
                    if f['statistic']!='INSTANT' or f.get('temporal_basis')!='INSTANT' or not (
                            _time(f['interval_start'])==_time(f['interval_end'])==at):
                        raise ValueError('T_TD_NOT_MATCHED_INSTANTS')
                    if f.get('measurement_height_m')!=2:raise ValueError('T_TD_NOT_SAME_2M_HEIGHT')
                tc=float(_convert(t['value'],t['unit'],'AIR_TEMPERATURE'))
                dc=float(_convert(td['value'],td['unit'],'AIR_TEMPERATURE'))
                if not all(math.isfinite(x) for x in (tc,dc)) or min(tc,dc)<=-237.3 or dc>tc:
                    raise ValueError('T_TD_INCONSISTENT_NO_CLIPPING')
                es=lambda x:0.6108*math.exp(17.27*x/(x+237.3))
                saturation,actual=es(tc),es(dc)
                vpd=dict(value_kpa=saturation-actual,saturation_kpa=saturation,actual_kpa=actual,
                    temperature_c=tc,dewpoint_c=dc,input_fact_ids=[t['fact_id'],td['fact_id']],
                    statistic='INSTANT',source_id='fao56',equations=['11','14'],
                    meaning='ATMOSPHERIC_VAPOUR_PRESSURE_DEFICIT_NOT_SOIL_OR_CROP_WATER_DEFICIT')
            except (ValueError,OverflowError) as exc:gaps.append(str(exc))
        else:gaps.append('SAME_TIME_T_AND_TD_REQUIRED')
        sw,lw=group.get('NET_SHORTWAVE_RADIATION'),group.get('NET_LONGWAVE_RADIATION')
        if sw and lw:
            try:
                if any(f['statistic']!='SUM' or f['unit']!='J/m²' for f in (sw,lw)):
                    raise ValueError('RADIATION_REQUIRES_NATIVE_NET_ENERGY')
                starts=[_time(f['interval_start']) for f in (sw,lw)]
                ends=[_time(f['interval_end']) for f in (sw,lw)]
                if starts[0]!=starts[1] or ends[0]!=ends[1] or starts[0]>=ends[0]:
                    raise ValueError('RADIATION_INTERVAL_MISMATCH')
                seconds=(ends[0]-starts[0]).total_seconds()
                a,b=float(sw['value']),float(lw['value'])
                if not all(math.isfinite(x) for x in (a,b)):raise ValueError('INVALID_RADIATION_VALUE')
                net=dict(energy_j_m2=a+b,mean_flux_w_m2=(a+b)/seconds,
                    start=sw['interval_start'],end=sw['interval_end'],duration_seconds=seconds,
                    fully_within_request=starts[0]>=left and ends[0]<=right,
                    input_fact_ids=[sw['fact_id'],lw['fact_id']],
                    meaning='PERIOD_NET_SURFACE_RADIATION_NOT_INCOMING_PEAK_OR_LEAF_EXPOSURE')
            except ValueError as exc:gaps.append(str(exc))
        else:gaps.append('SAME_PERIOD_SSR_AND_STR_REQUIRED')
        frames.append(dict(valid_time=at.isoformat(),forecast_run_id=run,forecast_sha256=snapshot,
            endpoint_facts={metric:dict(fact_id=f['fact_id'],value=f['value'],unit=f['unit'])
                for metric,f in group.items() if f.get('statistic')=='INSTANT'},
            period_fact_ids={metric:f['fact_id'] for metric,f in group.items() if f.get('statistic')=='SUM'},
            vpd=vpd,net_radiation=net,gaps=gaps,
            alignment='SAME_ENDPOINT_AND_RUN_PERIOD_VALUES_EXPLICITLY_SEPARATE',
            action_authorized=False,soil_state_inferred=False,et0_available=False))
    result=dict(version='coupled-weather-context-v1',requested_start=requested_start,requested_end=requested_end,
        input_facts_sha256=digest(facts),catalog_sha256=digest(catalog),frames=frames,rejections=rejections,
        sources=deepcopy(sources),serving_changed=False,action_authorized=False)
    result['packet_sha256']=digest(result)
    return result


def verify_coupled_weather(packet,facts,catalog,requested_start,requested_end):
    if packet!=coupled_weather_frames(facts,catalog,requested_start,requested_end):
        raise ValueError('COUPLED_WEATHER_DIFFERS_FROM_BOUND_INPUTS')
    return True


def hourly_rain_outlook(weather,catalog):
    """Reuse exact-window rain verification for a checked hourly outlook.

    qc=0 records validation of admitted values/times, not provider confidence
    or zero forecast error. Missing intervals stay missing. Only the maximum
    complete 24-hour amount is described, not 15-day intensity or flooding.
    """
    if (_time(weather['requested_end'])-_time(weather['requested_start'])).total_seconds()<=48*3600:
        return None
    binding=weather.get('provider_payload_sha256') or weather['packet_sha256']
    facts=[]
    for point in weather['checked_hourly']['intervals']:
        fact=dict(metric='RAINFALL',unit='mm',statistic='SUM',interval_start=point['start'],
            interval_end=point['end'],valid_time=point['end'],value=point['rain_mm'],qc=0,
            forecast_run_id='checked-hourly:'+binding,forecast_sha256=binding,
            qc_scope='SOURCE_GATE_VALUE_AND_INTERVAL_VALIDATION_NOT_FORECAST_SKILL')
        fact['fact_id']=digest(fact);facts.append(fact)
    interpretation=interpret_weather_window(facts,catalog,weather['requested_start'],weather['requested_end'])
    result=summarize_outlook_rain(interpretation,facts,catalog)
    if result:
        result['exact_requested_rain_coverage']=interpretation['requested_rain']['complete']
        result['hourly_fact_derivation']='ADMITTED_NATIVE_ONE_HOUR_SUMS_NO_DISAGGREGATION'
        result['summary_sha256']=digest({k:v for k,v in result.items() if k!='summary_sha256'})
    return result


def summarize_outlook_rain(packet,facts,catalog):
    """Describe the largest complete native24h total, never infer flooding.

    Use the already admitted source table, with overlapping windows explicitly
    treated as a search for a maximum, not independent days or additive rain.
    """
    verify_weather_interpretation(packet,facts,catalog,packet['requested_start'],packet['requested_end'])
    if (_time(packet['requested_end'])-_time(packet['requested_start'])).total_seconds()<=48*3600:
        return None
    windows=[w for w in packet['reference_rain_windows'] if w['complete'] and not w['blockers']
        and Decimal(w['duration_hours'])==24 and w['classification'] is not None]
    if not windows:return None
    peak=max(windows,key=lambda w:Decimal(w['total_mm']))
    from zoneinfo import ZoneInfo
    zone=ZoneInfo('Asia/Ho_Chi_Minh')
    left,right=(_time(peak[k]).astimezone(zone).strftime('%H:%M %d/%m') for k in ('start','end'))
    classification=peak['classification']
    text=('Trong các khung 24 giờ đã có dự báo, lượng mưa cao nhất là '+_display(peak['total_mm'])+
        ' mm ('+left+'–'+right+'), thuộc mức “'+classification['label'].lower()+'” theo '+
        '[QCVN 84:2024/BTNMT]('+classification['source']['url']+').')
    result=dict(version='source-outlook-rain-summary-v1',text=text,peak_window=deepcopy(peak),
        windows_checked=len(windows),overlapping_windows_not_independent_days=True,
        parent_interpretation_sha256=packet['packet_sha256'],catalog_sha256=digest(catalog),
        flood_inferred=False,sowing_permission=False,source=deepcopy(classification['source']))
    result['summary_sha256']=digest(result)
    return result


def explain_rain_amount(window, catalog, *, source_url=None):
    """Explain the actual amount band before the link, never hourly intensity."""
    hours=Decimal(window['duration_hours']);value=Decimal(window['total_mm'])
    if not window['complete'] or window['blockers'] or not window['classification']:
        raise ValueError('RAIN_EXPLANATION_REQUIRES_COMPLETE_CLASSIFIED_WINDOW')
    rules=[r for r in catalog['reference_tables']['rain'] if Decimal(r['period_hours'])==hours]
    rule=window['classification']['rule']
    if rule not in rules:raise ValueError('RAIN_EXPLANATION_SOURCE_RULE_CHANGED')
    low,high=rule.get('lower'),rule.get('upper')
    if ((low is not None and (value<Decimal(str(low)) or value==Decimal(str(low)) and not rule['lower_inclusive']))
            or (high is not None and (value>Decimal(str(high)) or value==Decimal(str(high)) and not rule['upper_inclusive']))):
        raise ValueError('RAIN_EXPLANATION_AMOUNT_OUTSIDE_SOURCE_BAND')
    label=rule['label'];period=_display(hours)+' giờ'
    if label=='Mưa':
        moderate=next(r for r in rules if r['label']=='Mưa vừa')
        heavy=next(r for r in rules if r['label']=='Mưa to')
        text=('Lượng này cao hơn bậc mưa nhỏ, nhưng chưa tới mưa vừa (trên '+_display(moderate['lower'])+
            ' mm/'+period+') hoặc mưa to (trên '+_display(heavy['lower'])+' mm/'+period+').')
    elif label=='Mưa nhỏ':text='Đây là lượng mưa nhỏ theo bảng phân cấp cho '+period+'.'
    elif label=='Không mưa':text='Tổng mưa của đúng khung này bằng 0 mm.'
    else:text='Đây là mức '+label.lower()+' theo tổng lượng của '+period+'.'
    return text+' [Nguồn phân cấp mưa]('+(source_url or window['classification']['source']['url'])+').'
