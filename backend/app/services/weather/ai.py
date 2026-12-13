"""Accepted AI replay -> normal chat; never treats historical output as current."""
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import threading

from app.core.config import get_settings

_LOCK=threading.RLock()


class AIWeatherUnavailable(ValueError):
    pass


@lru_cache(maxsize=1)
def _engine():
    from pipelines.weather.forecast_engine import ForecastEngine
    return ForecastEngine.accepted()


def engine():
    if not get_settings().weather_ai_research_enabled:
        raise AIWeatherUnavailable('WEATHER_AI_RESEARCH_DISABLED')
    try:
        with _LOCK:return _engine()
    except (OSError,ValueError,KeyError,ImportError) as error:
        raise AIWeatherUnavailable('WEATHER_AI_ARTIFACTS_UNAVAILABLE_OR_INVALID') from error


def catalog():
    selected=engine()
    from pipelines.weather.surface_forecast import LATITUDE,LONGITUDE
    result=selected.catalog()
    return {**result,'grids':[{'latitude':lat,'longitude':lon} for lat in LATITUDE for lon in LONGITUDE],
        'agronomic_use_allowed':False,'current_forecast_available':False}


def current_enabled():
    settings=get_settings()
    return settings.environment=='development' and settings.weather_ai_current_enabled


def current_product(run_id=None):
    if not current_enabled():raise AIWeatherUnavailable('CURRENT_AI_DISABLED_OUTSIDE_ENABLED_DEVELOPMENT')
    from pipelines.weather.surface_current import IssuedForecasts
    try:
        with _LOCK:return IssuedForecasts(get_settings().weather_ai_current_path).latest(run_id=run_id,allow_older=True)
    except (OSError,ValueError,KeyError,ImportError) as error:
        raise AIWeatherUnavailable(str(error) if isinstance(error,(FileNotFoundError,ValueError)) else 'ISSUED_AI_ARTIFACT_UNAVAILABLE') from error


def current_catalog():
    product,receipt=current_product();point=product.point
    from pipelines.weather.surface_forecast import LATITUDE,LONGITUDE
    return dict(mode='shadow',default_mode='ai_experimental',roles={'issued_ifs_experimental':dict(
        last_run=point.run_id,last_issue=point.issue_time.isoformat())},
        grids=[dict(latitude=lat,longitude=lon) for lat in LATITUDE for lon in LONGITUDE],
        available_at=point.available_at.isoformat(),source_approved=False,agronomic_use_allowed=False,
        operational_approval=False,current_forecast_available=True,
        source='Surface_L8_neighbor_M0_frozen_probability',initial_state_source=point.provenance.initial_state_source,
        source_point_sha256=receipt['source_forecast_sha256'],no_external_fallback=True,serving=receipt.get('serving'))


def current_context(run_id,latitude,longitude,start,end):
    if latitude is None or longitude is None or start is None or end is None:
        raise AIWeatherUnavailable('SELECT_AI_GRID_AND_EXPLICIT_WINDOW')
    try:
        product,receipt=current_product(run_id)
        from app.services.weather.surface_shadow import build_shadow_context
        result=build_shadow_context(product.point,latitude=latitude,longitude=longitude,start=start,end=end,
            cutoff=datetime.now(timezone.utc),probability=product)
        result.update(source_approved=False,source_point_sha256=receipt['source_forecast_sha256'],
            no_external_fallback=True,source_scope='EXPERIMENTAL_UNAPPROVED_IFS_INPUT')
        result['forecast_metadata']['point_available_at']=receipt['point_available_at']
        result['forecast_metadata']['input_normalisation']=receipt.get('input_normalisation')
        result['forecast_metadata']['serving']=receipt.get('serving')
        if (receipt.get('serving') or {}).get('status')=='OLDER_FORECAST':
            result['display_context'].limitations.append('Đang dùng bản dự báo gần nhất còn bao phủ thời gian bạn hỏi; mốc phát hành và ngày kết thúc được giữ nguyên.')
        normalisation=receipt.get('input_normalisation') or {}
        if normalisation.get('changed_values'):
            result['display_context'].limitations.append(f"Đầu vào: Td=min(Td,T) tại {normalisation['changed_values']} ô, thay đổi tối đa {normalisation['max_absolute_change_K']:.6f} K; dữ liệu gốc và log điều chỉnh được giữ riêng.")
        result['display_context'].limitations.append('Đầu vào IFS chưa được xác nhận tương thích miền ERA5; không dùng cho cảnh báo hoặc chốt lịch canh tác.')
        return result
    except AIWeatherUnavailable:raise
    except (ValueError,OSError,KeyError) as error:raise AIWeatherUnavailable('AI_WINDOW_GRID_OR_ARTIFACT_INVALID') from error


def current_location_context(run_id,latitude,longitude,start,end):
    """Explicit nearest registered cell for an in-domain farm; caches stay exact.

    The strict forecast/cache endpoint still requires an exact grid. Chat keeps
    the requested location and discloses the sampled grid and distance.
    """
    import math
    from pipelines.weather.surface_forecast import LATITUDE,LONGITUDE
    from app.services.weather.context import _haversine_km
    if latitude is None or longitude is None:raise AIWeatherUnavailable('SELECT_AI_GRID_AND_EXPLICIT_WINDOW')
    if not(math.isfinite(latitude) and math.isfinite(longitude) and min(LATITUDE)<=latitude<=max(LATITUDE) and min(LONGITUDE)<=longitude<=max(LONGITUDE)):
        raise AIWeatherUnavailable('AI_LOCATION_OUTSIDE_REGISTERED_DOMAIN')
    lat,lon=min(((a,b) for a in LATITUDE for b in LONGITUDE),key=lambda cell:_haversine_km(latitude,longitude,*cell))
    result=current_context(run_id,lat,lon,start,end)
    distance=_haversine_km(latitude,longitude,lat,lon)
    result['display_context'].distance_km=distance
    result['location_binding']=dict(method='NEAREST_REGISTERED_CELL_NO_INTERPOLATION',requested_latitude=latitude,
        requested_longitude=longitude,grid_latitude=lat,grid_longitude=lon,distance_km=distance)
    if (latitude,longitude)!=(lat,lon):
        result['display_context'].limitations.append(f'Vị trí yêu cầu {latitude:.6f}°B, {longitude:.6f}°Đ: dùng điểm lưới AI {lat:.2f}°B, {lon:.2f}°Đ, cách {distance:.2f} km; không nội suy hoặc coi là số đo ngay tại vườn.')
    return result


def context(run_id,latitude,longitude,start,end):
    if not run_id or latitude is None or longitude is None or start is None or end is None:
        raise AIWeatherUnavailable('SELECT_AI_RUN_GRID_AND_EXPLICIT_WINDOW')
    try:
        selected=engine()
        from app.services.weather.surface_shadow import build_shadow_context
        # One immutable point/probability packet; no separately racing lookup.
        with _LOCK:product=selected.probability(run_id)
        point=product.point;origin=point.issue_time
        if point.mode!='retrospective':raise ValueError('Replay route requires retrospective data')
        if start<origin or end>origin+timedelta(hours=360) or end<=start:
            raise AIWeatherUnavailable('AI_WINDOW_OUTSIDE_SELECTED_RUN')
        return build_shadow_context(point,latitude=latitude,longitude=longitude,start=start,end=end,
            cutoff=datetime.now(timezone.utc),probability=product)
    except AIWeatherUnavailable:raise
    except FileNotFoundError as error:raise AIWeatherUnavailable('AI_RUN_NOT_FOUND') from error
    except ImportError as error:raise AIWeatherUnavailable('AI_RUNTIME_DEPENDENCY_UNAVAILABLE') from error
    except (OSError,ValueError,KeyError,ImportError) as error:
        raise AIWeatherUnavailable('AI_GRID_OR_ARTIFACT_INVALID') from error


def answer_sections(sections,research,question=None):
    """Add literal forecast diagnostics, never an agronomic threshold/action."""
    sections={**sections,'notes':list(sections['notes']),'reasons':list(sections['reasons'])}
    if research.get('error'):
        lead='Dự báo cho khoảng thời gian này đang được cập nhật. Bạn có thể hỏi tiếp về kỹ thuật chăm sóc cây; hệ thống sẽ bổ sung thông tin thời tiết khi có dữ liệu.'
        if 'OUTSIDE_REGISTERED_DOMAIN' in research['error']:lead='Vị trí này nằm ngoài khu vực dự báo hiện có. Hãy chọn vị trí trong khu vực được hỗ trợ để xem thời tiết.'
        elif 'SELECT_AI_GRID' in research['error']:lead='Chọn vị trí vườn và khoảng ngày cần xem để nhận thông tin thời tiết phù hợp.'
        if research.get('mode')=='retrospective':lead='Chưa có dữ liệu cho bản dự báo đã chọn. Hãy chọn bản khác hoặc đổi khoảng thời gian cần xem.'
        sections['main_answer']=lead+'\n\n'+sections['main_answer']
        return sections
    elif research.get('mode')=='shadow':
        weather=research['display_context']
        issue=research.get('forecast_metadata',{}).get('issue_time')
        issue=issue.isoformat() if isinstance(issue,datetime) else issue
        issued=datetime.fromisoformat(issue).astimezone(timezone(timedelta(hours=7)))
        lead=f'Dự báo phát hành lúc {issued:%H:%M ngày %d/%m/%Y} (giờ Việt Nam).'
        serving=research.get('forecast_metadata',{}).get('serving') or {}
        if serving.get('status')=='OLDER_FORECAST':
            end=datetime.fromisoformat(serving['valid_until']).astimezone(timezone(timedelta(hours=7)))
            lead+=f' Đang dùng bản gần nhất còn hiệu lực, dự báo đến {end:%H:%M ngày %d/%m/%Y}; các ngày sau mốc này chưa có dữ liệu.'
        location=research.get('location_binding') or {}
        if location.get('distance_km',0)>0:
            lead+=f"\nDùng điểm lưới AI {location['grid_latitude']:.2f}°B, {location['grid_longitude']:.2f}°Đ, cách vị trí vườn {location['distance_km']:.2f} km; không nội suy thành số đo tại vườn."
        diagnostics=[]
        for target,label,unit,offset in [('2t','Nhiệt độ không khí','°C',273.15),('2d','Điểm sương','°C',273.15),
            ('10u','Gió thành phần đông–tây','m/s',0),('10v','Gió thành phần bắc–nam','m/s',0),
            ('tp','Mưa trong từng khoảng 6 giờ','mm/6h',0),('ssr','Năng lượng sóng ngắn thuần trong từng khoảng 6 giờ','J/m²/6h',0),
            ('str','Năng lượng sóng dài thuần trong từng khoảng 6 giờ','J/m²/6h',0)]:
            values=[v.corrected_value-offset for v in weather.values if v.target==target]
            if values:diagnostics.append(f'{label} tại các mốc trong khoảng hỏi: {min(values):.2f}–{max(values):.2f} {unit}.')
        derived=research.get('derived',{}).get('values',[])
        for key,label,unit in [('relative_humidity_percent','RH suy từ T/Td','%'),('wind_speed_10m_m_s','Tốc độ gió 10 m suy từ u/v','m/s')]:
            values=[r[key] for r in derived if r.get(key) is not None]
            if values:diagnostics.append(f'{label}: {min(values):.2f}–{max(values):.2f} {unit}.')
        sections['reasons']=diagnostics+sections['reasons']
        rain=research.get('derived',{}).get('rain_total_mm')
        if rain is not None:sections['reasons'].insert(0,f'Tổng mưa AI trong các khoảng 6 giờ đầy đủ của cửa sổ hỏi: {rain:.2f} mm. Không suy ra lượng tưới.')
        sections['notes'].extend(['Dự báo có thể sai lệch; đối chiếu tình hình thực tế trước khi thực hiện chăm sóc cây.',
            'Ước tính mưa lớn còn hạn chế; chưa dùng để phát cảnh báo tự động.'])
        if any('giao một phần' in note for note in weather.limitations):sections['notes'].append('Lượng mưa giữ theo từng khoảng 6 giờ; không chia đều cho một phần khoảng thời gian.')
        sections['weather_attribution']=['Surface L8_neighbor/M0; trạng thái khởi tạo IFS; tham số xác suất đã khóa']
        sections['main_answer']=lead+'\n\n'+sections['main_answer']
        if question:
            import re
            from app.services.unified_retrieval import fold
            from app.services.weather.explanation import direct_weather_question,question_metric
            text=fold(question)
            special='dewpoint' if 'diem suong' in text else 'longwave' if re.search(r'\bstr\b|song dai',text) else None
            metric=special or question_metric(question)
            probability=bool(re.search(r'xac suat|probability',text)) and 'mua' in text
            evap=bool(re.search(r'\bet[0c]\b',text))
            direct=direct_weather_question(question) or bool(special and not re.search(r'tuoi|bon|cham soc|canh tac',text))
            if direct or probability or evap:
                prefixes={'temperature':'Nhiệt độ không khí','dewpoint':'Điểm sương','wind':'Tốc độ gió 10 m','humidity':'RH suy','rain':'Mưa trong từng khoảng','solar':'Năng lượng sóng ngắn','longwave':'Năng lượng sóng dài'}
                wanted={metric}
                for name,pattern in [('temperature','nhiet do'),('dewpoint','diem suong'),('humidity',r'do am khong khi|do am tuong doi|\brh\b'),('rain',r'\bmua\b'),('longwave',r'\bstr\b|song dai')]:
                    if re.search(pattern,text):wanted.add(name)
                if 'gió' in question.casefold() or re.search(r'\bwind\b',text):wanted.add('wind')
                facts=[s for s in diagnostics if any(s.startswith(prefixes.get(name,'__UNAVAILABLE__')) for name in wanted)]
                if metric=='cloud' and not re.search(r'\bmay\b|am u|troi ram',text):facts=diagnostics
                if evap:
                    facts=['Chưa tính được nhu cầu nước của cây từ dữ liệu hiện có. Bạn vẫn có thể xem nhiệt độ, độ ẩm, gió và lượng mưa để tham khảo; hệ thống không tự suy ra lượng nước cần tưới.']
                elif probability:
                    match=re.search(r'(?<![\d.,])(10|5|1|0[.,]1)\s*mm',text)
                    threshold=float(match[1].replace(',','.')) if match else None
                    axis=[.1,1,5,10];index=axis.index(threshold) if threshold in axis else None
                    label=f'P(mưa ≥{threshold:g} mm/6h)' if threshold is not None else 'P(mưa >0 mm/6h)'
                    available=[];count=0
                    for row in research.get('uncertainty',{}).get('values',[]):
                        valid=datetime.fromisoformat(row['valid_time'].replace('Z','+00:00'))
                        if not(valid>weather.requested_start and valid-timedelta(hours=6)<weather.requested_end):continue
                        count+=1
                        value=row['rain_occurrence_gt0'] if threshold is None else row['rain_exceedance'][index] if index is not None else None
                        if value is not None:available.append(value)
                    if available:
                        facts=[f'{label}: {100*min(available):.2f}–{100*max(available):.2f}% tại {len(available)}/{count} khoảng 6 giờ giao cửa sổ hỏi. Đây không phải xác suất gộp cho cả ngày; các khoảng còn thiếu giữ unavailable.']
                    else:facts=[f'Chưa có ước tính xác suất cho mức mưa này trong khoảng bạn hỏi ({label}). Điều này không có nghĩa là không thể xảy ra mưa; bạn vẫn có thể tham khảo lượng mưa dự báo.']
                    facts+=['Ước tính xác suất còn sai lệch, đặc biệt với mưa lớn; không dùng để khẳng định chắc chắn hoặc phát cảnh báo tự động.']
                if not facts:facts=['Chưa có đại lượng được nghiệm thu đúng với chỉ số đang hỏi; không suy hoặc điền số thay thế.']
                sections.update(main_answer=lead+'\n\n'+'\n'.join(facts),reasons=facts,steps=[],presentation='weather_values',
                    sources=[],canonical_claim_ids=[],research_context_ids=[],conditional_references=[],source_review_notes=[])
        return sections
    else:
        weather=research['display_context']
        lead='Đây là dự báo cũ cho khoảng thời gian bạn đã chọn, không phải dự báo cho hôm nay.'
        temperatures=[v.corrected_value-273.15 for v in weather.values if v.target=='2t']
        if temperatures:sections['reasons'].insert(0,f'Nhiệt độ không khí dự báo trong các mốc hợp lệ đã chọn: {min(temperatures):.2f}–{max(temperatures):.2f} °C. Đây là dự báo cũ, không phải khoảng nhiệt độ thích hợp cho cây.')
        derived=research.get('derived',{})
        if derived.get('rain_total_mm') is not None:
            sections['reasons'].insert(0,f'Tổng mưa AI trên các khoảng 6 giờ đầy đủ đã chọn: {derived["rain_total_mm"]:.2f} mm. Không suy lượng tưới từ tổng này.')
        else:sections['notes'].append('Chưa có tổng mưa AI cho đủ khoảng đã chọn; không điền những khoảng thiếu hoặc chia tỷ lệ mưa.')
        sections['notes'].extend(weather.limitations)
    sections['main_answer']=lead+'\nKhông dùng dự báo cũ này để chốt lịch tưới/bón hiện tại.\n\n'+sections['main_answer']
    return sections
