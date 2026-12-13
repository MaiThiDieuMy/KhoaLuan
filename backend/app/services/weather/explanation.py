"""Explain supplied forecast values and their real intervals, not crop thresholds.

No provider calls, interpolation, inferred crop risk or new executable actions.
SSR is net accumulated solar energy; hourly shortwave is a different variable.
ECMWF definition/unit conversion: https://codes.ecmwf.int/grib/param-db/176 .
"""
from __future__ import annotations

from datetime import datetime,timedelta,timezone
import math
import re

from app.services.unified_retrieval import fold

LOCAL=timezone(timedelta(hours=7))

# Provider's documented WMO interpretation, not thresholds inferred from SSR.
# https://open-meteo.com/en/docs#weathervariables
WEATHER_WORDS={0:'trời quang',1:'trời ít mây',2:'trời có mây',3:'trời nhiều mây',
    45:'có sương mù',48:'có sương mù đóng băng',51:'có mưa phùn nhẹ',53:'có mưa phùn vừa',55:'có mưa phùn dày',
    56:'có mưa phùn đóng băng nhẹ',57:'có mưa phùn đóng băng dày',61:'có mưa nhẹ',63:'có mưa vừa',65:'có mưa to',
    66:'có mưa đóng băng nhẹ',67:'có mưa đóng băng mạnh',71:'có tuyết rơi nhẹ',73:'có tuyết rơi vừa',75:'có tuyết rơi dày',
    77:'có hạt tuyết',80:'có mưa rào nhẹ',81:'có mưa rào vừa',82:'có mưa rào mạnh',85:'có tuyết rào nhẹ',
    86:'có tuyết rào mạnh',95:'có dông',96:'có dông kèm mưa đá nhỏ',99:'có dông kèm mưa đá lớn'}


def question_metric(question):
    text=fold(question)
    if re.search(r'\bssr\b|buc xa|chi so nang|che nang|nang luc|nang trong|nang (?:sang|chieu|ngay mai)',text):return 'solar'
    if re.search(r'\bmay\b|am u|troi ram|thoi tiet',text):return 'cloud'
    if re.search(r'nhiet do|bao nhieu do|\btemperature\b',text):return 'temperature'
    if re.search(r'do am (?:khong khi|tuong doi)|\brh\b',text):return 'humidity'
    if re.search(r'\bgió\b|\bwind\b',question.casefold()):return 'wind'
    if re.search(r'\bmua\b|\brain\b',text):return 'rain'
    return None


def direct_weather_question(question):
    # Mask the complete crop entity, not the work word: a real mương/rãnh
    # elsewhere in the same question must still select the farm-work route.
    text=re.sub(r'\brau\s+muong\b','rau_muong',fold(question))
    return bool(question_metric(question)) and 'trồng' not in question.casefold() and not re.search(
        r'\btuoi\b|\bbon\b|\bche\b|\bgieo\b|\bphun\b|thoat nuoc|tieu nuoc|\bmuong\b|\branh\b|sau (?:dot )?mua|can chu y|luu y|ke hoach|thu hoach|\bbenh\b|\bthuoc\b|phong tru|thich hop|phu hop|giai doan|chiu duoc|anh huong|sinh truong|phat trien',text)


def _number(value):return isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value)


def _n(value):
    # Keep small positive fluxes visible; do not round them into zero sunshine.
    return (f'{value:.6g}' if value and abs(value)<.01 else f'{value:.2f}'.rstrip('0').rstrip('.')).replace('.',',')


def _span(start,end):
    left,right=start.astimezone(LOCAL),end.astimezone(LOCAL)
    if left==right:return f'{right:%H:%M ngày %d/%m/%Y}'
    if left.date()==right.date():return f'{left:%H:%M}–{right:%H:%M ngày %d/%m/%Y}'
    return f'{left:%H:%M ngày %d/%m}–{right:%H:%M ngày %d/%m/%Y}'


def explain_forecast(question,weather,hourly):
    """Use typed context as the authority, never a number asserted in a question."""
    metric=question_metric(question)
    direct=direct_weather_question(question)
    overview_query=direct and bool(re.search(r'thoi tiet',fold(question)))
    wanted={metric} if direct and metric else {'rain','temperature'}
    if overview_query:wanted={'rain','temperature','humidity','wind','cloud'}
    if metric:wanted.add(metric)
    left,right=weather.requested_start,weather.requested_end
    clock_query=bool(re.search(r'\b(?:luc|vao|tai)\s*\d{1,2}(?::\d{2}|h\b|\s*gio\b)',fold(question)))
    focus=right if direct and clock_query else None
    facts=[];notes=[]
    def in_window(moment,start,end):
        if focus and start==end:return moment==focus
        return not(left and right) or (left<=moment<=right if start==end else start<right and end>left)
    def add(kind,value,unit,moment,start,end,source,statistic,**extra):
        if not _number(value) or not in_window(moment,start,end):return
        facts.append(dict(metric=kind,value=float(value),unit=unit,valid_time=moment.isoformat(),
            interval_start=start.isoformat(),interval_end=end.isoformat(),source=source,statistic=statistic,**extra))
    if hourly and hourly.status in {'available','partial'}:
        for point in sorted(hourly.points,key=lambda p:p.valid_time):
            fields={'temperature':(point.temperature_c,'°C',point.valid_time,point.valid_time,'INSTANT'),
                'humidity':(point.relative_humidity_percent,'%',point.valid_time,point.valid_time,'INSTANT'),
                'wind':(point.wind_speed_m_s,'m/s',point.valid_time,point.valid_time,'INSTANT'),
                'cloud':(point.cloud_cover_percent,'%',point.valid_time,point.valid_time,'INSTANT'),
                'rain':(point.precipitation_mm,'mm',point.precipitation_interval_start,point.precipitation_interval_end,'SUM'),
                'solar':(point.shortwave_radiation_w_m2,'W/m²',point.radiation_interval_start,point.radiation_interval_end,'MEAN')}
            for name,(value,unit,start,end,statistic) in fields.items():
                if name in wanted and (not _number(value) or value>=0 or name=='temperature'):
                    add(name,value,unit,point.valid_time,start,end,'open_meteo_hourly' if hourly.provider=='open_meteo' else 'synthetic_evaluation_hourly',statistic,
                        variable='incoming_shortwave' if name=='solar' else name)
    # Prefer the actual hourly variable for hourly questions; explicit SSR keeps
    # net energy separate from incoming shortwave even when both are available.
    explicit_ssr=bool(re.search(r'\bssr\b',fold(question)))
    if weather.status in {'available','partial'}:
        for row in sorted(weather.values,key=lambda r:r.valid_time):
            name={'ssr':'solar','2t':'temperature','tp':'rain'}.get(row.target)
            if name not in wanted or not _number(row.corrected_value):continue
            if any(f['metric']==name for f in facts) and not(name=='solar' and explicit_ssr):continue
            value,unit=row.corrected_value,row.unit
            if name=='temperature' and unit=='K':value-=273.15;unit='°C'
            if name=='rain' and unit=='m':value*=1000;unit='mm'
            if name=='rain' and unit in {'kg m**-2','kg m-2'}:unit='mm'
            if name=='solar' and unit in {'J m**-2','J m^-2','J m-2','J/m²'}:unit='J/m²'
            if name=='temperature' and unit not in {'°C','C'}:continue
            if name=='rain' and (unit!='mm' or value<0):continue
            if name=='solar' and (unit!='J/m²' or value<0 or row.interval_end<=row.interval_start):continue
            add(name,value,unit,row.valid_time,row.interval_start,row.interval_end,weather.source or 'weather_context',
                'INSTANT' if name=='temperature' else 'SUM',variable='net_solar' if name=='solar' else name,
                forecast_run_id=weather.forecast_run_id)
    selected=[f for f in facts if f['metric']==metric] if metric and direct and not overview_query else facts
    if metric=='solar' and explicit_ssr and any(f.get('variable')=='net_solar' for f in selected):
        selected=[f for f in selected if f.get('variable')=='net_solar']
    reasons=[];metric_reasons={}
    aggregate=None;summary={}
    # Summarize the actual requested span, rather than presenting its first four
    # hours as the answer to a whole day or fortnight. No overlap apportioning.
    if direct and not focus and len(selected)>1 and (metric=='rain' or overview_query):
        rain_rows=sorted((f for f in selected if f['metric']=='rain'
            and (not left or datetime.fromisoformat(f['interval_start'])>=left)
            and (not right or datetime.fromisoformat(f['interval_end'])<=right)),key=lambda f:f['interval_start'])
        disjoint=all(a['interval_end']<=b['interval_start'] for a,b in zip(rain_rows,rain_rows[1:]))
        pieces=[]
        if rain_rows and disjoint:
            total=sum(f['value'] for f in rain_rows)
            covered=sum((datetime.fromisoformat(f['interval_end'])-datetime.fromisoformat(f['interval_start'])).total_seconds() for f in rain_rows)
            summary['rain']={'total_mm':total,'covered_hours':covered/3600,'requested_hours':(right-left).total_seconds()/3600 if left and right else None,'interval_count':len(rain_rows)}
            span=_span(datetime.fromisoformat(rain_rows[0]['interval_start']),datetime.fromisoformat(rain_rows[-1]['interval_end']))
            pieces.append((f'Dự báo có mưa trong khoảng {span}, tổng {_n(total)} mm.' if total>0 else f'Các khoảng có dữ liệu {_span(datetime.fromisoformat(rain_rows[0]["interval_start"]),datetime.fromisoformat(rain_rows[-1]["interval_end"]))} đều dự báo không mưa (0 mm).'))
            if left and right and covered<(right-left).total_seconds():
                pieces.append(f'Tổng này mới bao phủ {_n(covered/3600)} trên {_n((right-left).total_seconds()/3600)} giờ đang hỏi; phần còn thiếu không được tính là không mưa.')
            peak=max(rain_rows,key=lambda f:f['value'])
            if peak['value']>0:
                reasons.append(f'Khoảng có lượng mưa dự báo lớn nhất trong các khoảng đã có là {_span(datetime.fromisoformat(peak["interval_start"]),datetime.fromisoformat(peak["interval_end"]))}: {_n(peak["value"])} mm trên khoảng này.')
        if overview_query:
            for kind,label in [('temperature','Nhiệt độ'),('humidity','Độ ẩm không khí'),('wind','Tốc độ gió')]:
                values=[f['value'] for f in selected if f['metric']==kind]
                if values:
                    summary[kind]={'min':min(values),'max':max(values),'sample_count':len(values),'unit':next(f['unit'] for f in selected if f['metric']==kind)}
                    pieces.append(f'{label} trong các mốc có dữ liệu dao động {_n(min(values))}–{_n(max(values))} {summary[kind]["unit"]}.')
            times=[datetime.fromisoformat(f['valid_time']) for f in selected]
            if times:pieces.append(f'Các mốc dự báo hiện có từ {_span(min(times),max(times))}.')
            if right and times and max(times)<right:pieces.append('Phần thời gian sau mốc cuối chưa có dữ liệu, nên chưa thể mô tả hết khoảng bạn hỏi.')
        if pieces:aggregate=' '.join(pieces)
    if direct and not focus and len(selected)>1 and metric=='cloud' and not overview_query:
        values=[f['value'] for f in selected]
        aggregate=f'Mây dự báo che phủ {_n(min(values))}–{_n(max(values))}% bầu trời trong các mốc {_span(datetime.fromisoformat(selected[0]["valid_time"]),datetime.fromisoformat(selected[-1]["valid_time"]))}.'
    if direct and not overview_query and not focus and len(selected)>1 and metric in {'temperature','humidity','wind'}:
        values=[f['value'] for f in selected];label={'temperature':'Nhiệt độ không khí','humidity':'Độ ẩm không khí','wind':'Tốc độ gió'}[metric]
        start=datetime.fromisoformat(selected[0]['valid_time']);end=datetime.fromisoformat(selected[-1]['valid_time'])
        aggregate=f'{label} dự báo trong các mốc {_span(start,end)} dao động {_n(min(values))}–{_n(max(values))} {selected[0]["unit"]}.'
        reasons.insert(0,aggregate)
    elif aggregate:reasons.insert(0,aggregate)
    for fact in ([] if aggregate else selected[:4]):
        value,unit=fact['value'],fact['unit']
        start,end=(datetime.fromisoformat(fact[k]) for k in ('interval_start','interval_end'))
        span=_span(start,end);kind=fact['metric'];value_text=f'{_n(value)} {unit}'
        if kind=='solar':
            if fact.get('variable')=='net_solar':
                average=value/(end-start).total_seconds()
                fact['derived_mean_w_m2']=average
                fact['calculation']='net_solar_j_m2 / full_interval_seconds'
                text=f'SSR dự báo là {value_text} trong cả khoảng {span}, tương đương trung bình {_n(average)} W/m². '
                text+='Con số này là năng lượng nắng đến mặt đất trừ phần phản xạ, cộng dồn trên mỗi mét vuông; không phải nhiệt độ hay phần trăm nắng. '
                text+=f'Mốc {end.astimezone(LOCAL):%H:%M} là giờ kết thúc khoảng tính, không phải lượng nắng riêng tại giờ đó.'
                if left and right and not(left<=start and end<=right):
                    text+=' Khoảng này rộng hơn phần giờ đang hỏi; giữ nguyên tổng của cả khoảng, không chia lượng nắng cho phần giao.'
            else:
                text=f'Bức xạ nắng dự báo trung bình trong giờ {span} là {value_text}. '
                text+='Đây là lượng nắng chiếu xuống tính trung bình trong giờ; không phải nhiệt độ hay phần trăm nắng.'
                if explicit_ssr:text+=' Đây là bức xạ chiếu xuống, khác với SSR thuần sau phần phản xạ.'
            if value==0 and start.astimezone(LOCAL).hour in {0,1,2} and end.astimezone(LOCAL).hour in {0,1,2,3}:
                text=f'Khoảng {span} đang là ban đêm nên không có nắng (bức xạ dự báo {value_text}).'
                if fact.get('variable')=='net_solar':
                    text+=f' Đây là tổng của cả khoảng, tương đương {_n(average)} W/m²; mốc {end.astimezone(LOCAL):%H:%M} là giờ kết thúc.'
                text+=' SSR là bức xạ mặt trời, không phải nhiệt độ.'
                if explicit_ssr and fact.get('variable')=='incoming_shortwave':
                    notes.append('Bản tin giờ cung cấp bức xạ chiếu xuống, khác với SSR thuần sau phần phản xạ.')
            elif value==0:text+=' Trong khoảng này, bản tin dự báo bức xạ bằng 0; mức mây và nhiệt độ được đọc riêng từ bản tin.'
            elif end.astimezone(LOCAL).hour in {0,1,2,3}:
                text+=' Đây là mốc giờ đêm; không diễn giải giá trị cộng dồn hoặc giá trị dương ở mốc này thành nắng gắt lúc đó.'
        elif kind=='cloud':text=f'Mây dự báo che phủ {_n(value)}% bầu trời tại {span}.'
        elif kind=='temperature':text=f'Nhiệt độ không khí dự báo tại {span} khoảng {value_text}.'
        elif kind=='humidity':text=f'Độ ẩm không khí dự báo tại {span} là {value_text}; mức 100% là bão hòa hơi nước.'
        elif kind=='wind':text=f'Gió dự báo tại {span} có tốc độ {value_text}, khoảng {_n(value*3.6)} km/h.'
        else:text=(f'Trong khoảng {span}, dự báo không mưa (0 mm).' if value==0 else
            f'Trong khoảng {span}, lượng mưa dự báo {value_text}, tương đương {_n(value)} lít nước trên mỗi mét vuông nếu trải đều.')
        reasons.append(text)
        metric_reasons.setdefault(kind,[]).append(text)
    if metric and not selected:
        label={'solar':'bức xạ nắng/SSR','temperature':'nhiệt độ','humidity':'độ ẩm không khí','wind':'gió','rain':'mưa','cloud':'mây'}[metric]
        current_hourly=bool(hourly and hourly.status in {'available','partial'})
        notes.append(f'Riêng {label} chưa có giá trị dự báo còn mới cho khoảng này.' if weather.status!='stale' or current_hourly else f'Bản tin {label} đã cũ; không trình bày nó như dự báo hiện tại.')
        # A missing variable must not erase valid companion weather data.
        if direct and hourly and hourly.status in {'available','partial'}:
            for point in hourly.points:
                if _number(point.temperature_c) and in_window(point.valid_time,point.valid_time,point.valid_time):
                    add('temperature',point.temperature_c,'°C',point.valid_time,point.valid_time,point.valid_time,hourly.provider,'INSTANT')
                    reasons.append(f'Nhiệt độ không khí vẫn có dự báo: {_n(point.temperature_c)} °C tại {_span(point.valid_time,point.valid_time)}.')
                    break
    # A solar/cloud question needs a picture of the weather, not a physics
    # definition alone. All companions must match the requested clock exactly.
    overview=[]
    if direct and metric in {'solar','cloud'} and hourly and hourly.status in {'available','partial'}:
        point=next((p for p in hourly.points if right and p.valid_time==right),None)
        if point:
            source='open_meteo_hourly' if hourly.provider=='open_meteo' else 'synthetic_evaluation_hourly'
            def companion(kind,value,unit):
                if not any(f['metric']==kind and f['valid_time']==point.valid_time.isoformat() for f in facts):
                    add(kind,value,unit,point.valid_time,point.valid_time,point.valid_time,source,'INSTANT',variable=kind)
            code=point.weather_code
            if type(code) is int and code in WEATHER_WORDS:
                overview.append(f'Dự báo tại {_span(point.valid_time,point.valid_time)} {WEATHER_WORDS[code]}.')
                companion('condition',code,'WMO')
            cloud=point.cloud_cover_percent
            if _number(cloud) and 0<=cloud<=100:
                overview.append('Mây phủ kín bầu trời (100%).' if cloud==100 else f'Mây che phủ {_n(cloud)}% bầu trời.')
                companion('cloud',cloud,'%')
            if _number(point.temperature_c):
                overview.append(f'Nhiệt độ khoảng {_n(point.temperature_c)} °C.')
                companion('temperature',point.temperature_c,'°C')
            humidity=point.relative_humidity_percent
            if _number(humidity) and 0<=humidity<=100:
                overview.append(f'Độ ẩm không khí {_n(humidity)}%.')
                companion('humidity',humidity,'%')
            rain=point.precipitation_mm
            if _number(rain) and rain>=0 and in_window(point.valid_time,point.precipitation_interval_start,point.precipitation_interval_end):
                overview.append(f'Trong giờ {_span(point.precipitation_interval_start,point.precipitation_interval_end)}, '+
                    ('dự báo không mưa (0 mm).' if rain==0 else f'mưa dự báo {_n(rain)} mm, tương đương {_n(rain)} lít trên mỗi mét vuông nếu trải đều.'))
                add('rain',rain,'mm',point.valid_time,point.precipitation_interval_start,point.precipitation_interval_end,source,'SUM',variable='rain')
            if overview and focus is None:
                overview.insert(0,'Riêng mốc cuối khoảng đang hỏi:')
    main=reasons[0] if reasons else notes[0] if notes else None
    if overview:
        night=next((t for t in reasons if 'đang là ban đêm' in t),None)
        main=' '.join((['Lúc này đang là ban đêm nên không có nắng.'] if night else [])+overview)
        details=reasons
    else:details=reasons[1:] if direct and reasons else reasons
    return dict(version='typed-weather-explanation-v3',direct=direct,metric=metric,facts=facts,summary=summary,
        main_answer=main,reasons=details,metric_reasons=metric_reasons,notes=notes,
        forecast_used=bool(facts),soil_inputs_used=False)
