"""Resolve follow-up scope from owned, saved turns without reusing old forecasts."""
from __future__ import annotations

import re
import unicodedata
from copy import deepcopy
from datetime import date, datetime, timedelta
from hashlib import sha256
from zoneinfo import ZoneInfo
from app.schemas.chat import ChatRequest, DashboardTimeWindow


CALENDAR_WORK_TERMS = {
    'FERTILIZATION':r'\bbon\b|\btuoi phan\b|\bthuc\s+(?:dau|mot|hai|1|2)\b',
    'WATERING':r'\btuoi\b', 'SPRAYING':r'\bphun\b', 'SOWING':r'\bgieo\b',
    'TRANSPLANTING':r'\bcay cay con\b', 'HARVEST':r'\bthu hoach\b|\bthu rau\b',
    'DRAINAGE':r'\bthoat nuoc\b|\btieu nuoc\b',
}
CALENDAR_SCOPE = ('crop','latitude','longitude','location_label','crop_start_date')


def _calendar_kind(text):
    matches=[kind for kind,pattern in CALENDAR_WORK_TERMS.items() if re.search(pattern,
        re.sub(r'\btuoi phan\b','',text) if kind=='WATERING' else text)]
    return matches[0] if len(matches)==1 else None


def _reported_date(text, report_day, *, harvest=False):
    """Bounded calendar grammar; incomplete years/ranges are left ambiguous.

    This parses date expressions, not agronomic situations. No plant-specific
    thresholds, implicit first application or unrestricted language inference.
    """
    if re.search(r'\d+\s*[–-]\s*\d+\s*ngay',text):return None,'AMBIGUOUS_TIME_RANGE',None
    dates=[];literals=[]
    try:
        for m in re.finditer(r'(?<!\d)(20\d{2})-(\d{1,2})-(\d{1,2})(?!\d)',text):
            dates.append(date(*map(int,m.groups())));literals.append(m[0])
        for m in re.finditer(r'(?<!\d)(\d{1,2})/(\d{1,2})(?:/(20\d{2}))?(?!\d|/)',text):
            if not m[3]:return None,'YEAR_NOT_STATED',m[0]
            dates.append(date(int(m[3]),int(m[2]),int(m[1])));literals.append(m[0])
    except ValueError:return None,'INVALID_CALENDAR_DATE',None
    offsets=[]
    if harvest:
        text=re.sub(r'\b(mot|hai|ba|bon|nam|sau|bay|tam|chin|muoi)(?=\s+ngay\s+nua)',
            lambda m:str({'mot':1,'hai':2,'ba':3,'bon':4,'nam':5,'sau':6,'bay':7,'tam':8,'chin':9,'muoi':10}[m[1]]),text)
        offsets += [(int(m[1]),m[0]) for m in re.finditer(r'(?:con|sau|trong|du kien)\s*(\d+)\s*ngay(?:\s+nua)?(?:\s+la)?\s+(?:den\s+)?thu(?:\s+hoach)?',text)]
        offsets += [(int(m[1]),m[0]) for m in re.finditer(r'thu(?:\s+hoach)?\s+(?:sau|trong)\s*(\d+)\s*ngay',text)]
        for m in re.finditer(r'(?<!\d)(\d+)\s+ngay\s+nua\s+(?:la\s+)?thu(?:\s+hoach)?',text):
            if not any(m[0] in literal for _,literal in offsets):offsets.append((int(m[1]),m[0]))
        offsets += [(delta,m[0]) for pattern,delta in [
            (r'(?:ngay mai\s+thu hoach|thu hoach\s+(?:vao\s+)?ngay mai)',1),
            (r'(?:ngay kia\s+thu hoach|thu hoach\s+(?:vao\s+)?ngay kia)',2)]
            for m in re.finditer(pattern,text)]
    else:
        offsets += [(-int(m[1]),m[0]) for m in re.finditer(r'(?:cach day\s+)?(\d+)\s*ngay\s+truoc',text)]
        offsets += [(delta,word) for word,delta in [('hom qua',-1),('hom kia',-2),('hom nay',0)] if word in text]
    for offset,literal in offsets:
        if abs(offset)>3650:return None,'UNSUPPORTED_TIME_SPAN',literal
        dates.append(report_day+timedelta(days=offset));literals.append(literal)
    if len(dates)!=1:return None,('MULTIPLE_TIME_ANCHORS' if dates else 'NO_SUPPORTED_DATE'),None
    return dates[0],'DATE_RESOLVED',literals[0]


def current_harvest_context(request: ChatRequest, *, reference_time: datetime) -> dict:
    """Resolve a fresh stated harvest plan without rejuvenating field state.

    A fresh date may supersede an older *relative* plan. Conflicting absolute
    dates, or same-clock statements, remain conflicts. Other work dates in the
    question cannot anchor harvest. Returned dates are user plans, not maturity.
    """
    if reference_time.tzinfo is None:raise ValueError('Harvest reference clock must include a timezone')
    day=reference_time.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).date()
    reports=[];question_dates=[];structured_dates=[];issues=[];unresolved=False
    for clause in re.split(r'[,;\n]|\.(?=\s|$)',request.question):
        text=fold(clause).strip()
        if not re.search(r'\bthu hoach\b|\bthu rau\b',text):continue
        # A hypothetical or a request to choose a harvest date is not a plan.
        if re.search(r'\bneu\b|gia su|tai lieu|nguon noi|huong dan|co nen|nen thu',text):
            reports.append(dict(origin='CURRENT_QUESTION',quote=clause.strip(),status='NOT_ASSERTED_HARVEST_PLAN'));continue
        if re.search(r'chua (?:biet|ro)|khong (?:biet|ro|nho)',text):
            unresolved=True
            reports.append(dict(origin='CURRENT_QUESTION',quote=clause.strip(),status='CURRENT_HARVEST_PLAN_UNKNOWN'));continue
        if re.search(r'(?:da|vua)\s+thu hoach|thu hoach\s+hom (?:qua|kia)',text):
            unresolved=True
            reports.append(dict(origin='CURRENT_QUESTION',quote=clause.strip(),status='HARVEST_REPORTED_COMPLETED_NOT_FUTURE_PLAN'));continue
        resolved,status,literal=_reported_date(text,day,harvest=True)
        reports.append(dict(origin='CURRENT_QUESTION',quote=clause.strip(),reported_at=reference_time.isoformat(),
            status=status,literal=literal,date=resolved.isoformat() if resolved else None))
        if resolved:question_dates.append(resolved)
        elif status!='NO_SUPPORTED_DATE':unresolved=True
    field=request.field_observations
    usable=field is not None and field.observed_at<=reference_time
    if usable:
        report_day=field.observed_at.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).date()
        if field.planned_harvest_date is not None:structured_dates.append(field.planned_harvest_date)
        if field.days_to_harvest is not None:structured_dates.append(report_day+timedelta(days=field.days_to_harvest))
        for date_value in sorted(set(structured_dates)):
            reports.append(dict(origin='STRUCTURED_PLAN',reported_at=field.observed_at.isoformat(),date=date_value.isoformat(),
                relative=field.planned_harvest_date is None and field.days_to_harvest is not None))
    elif field is not None:issues.append('OBSERVATION_REPORTED_AFTER_REFERENCE_CLOCK')
    fresh=set(question_dates);stored=set(structured_dates);superseded=[]
    replace_old=(len(fresh)==1 and len(stored)<=1 and usable and field.planned_harvest_date is None
        and field.days_to_harvest is not None and field.observed_at<reference_time
        and field.observed_at.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).date()<day and not unresolved)
    if replace_old:
        candidates=fresh
        if stored!=fresh:superseded=[r for r in reports if r['origin']=='STRUCTURED_PLAN']
    else:candidates=fresh|stored
    status=('UNRESOLVED_CURRENT_HARVEST_EXPRESSION' if unresolved else
        'CONFLICTING_REPORTED_HARVEST_DATES' if len(candidates)>1 else
        'CURRENT_QUESTION_SUPERSEDES_OLDER_RELATIVE_PLAN' if superseded else
        'REPORTED_DATE_AVAILABLE' if candidates else 'MISSING_REPORTED_HARVEST_DATE')
    chosen=next(iter(candidates)) if len(candidates)==1 and not unresolved else None
    if len(candidates)>1:issues.append('CONFLICTING_REPORTED_HARVEST_DATES')
    if unresolved:issues.append('UNRESOLVED_CURRENT_HARVEST_EXPRESSION')
    return dict(version='harvest-report-precedence-v1',reference_time=reference_time.isoformat(),
        selected_date=chosen.isoformat() if chosen else None,status=status,reports=reports,
        superseded_reports=superseded,context_issues=issues,maturity_confirmed=False,
        field_state_rejuvenated=False)


def fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text.casefold()) if not unicodedata.combining(c)).replace("đ", "d")


def without_crop_age(question: str) -> str:
    """Mask reported crop age only; preserve independent future work/time clauses.

    '15 ngày sau gieo' describes the crop, whereas '15 ngày tới' is a forecast
    horizon. Keep the original question unchanged for retrieval and evidence.
    """
    age=r'\d{1,4}(?:\s*[-–]\s*\d{1,4})?'
    units=r'(?:ngày|ngay|tuần|tuan)'
    event=r'(?:gieo|cấy|cay|trồng|trong|cắt|cat)'
    patterns=[rf'\b{age}\s*{units}\s*(?:(?:sau|kể từ|ke tu)\s*(?:khi\s+)?{event}|tuổi|tuoi)\b',
              rf'\b{age}\s*(?:DAS|DAT|DAC)\b',
              rf'\b{event}\s+(?:được|duoc)\s+{age}\s*{units}\b']
    for pattern in patterns:question=re.sub(pattern,' ',question,flags=re.I)
    return question


def question_has_explicit_time(question: str, selected_window: bool = False) -> bool:
    text=fold(question)
    if selected_window:
        # "Khoảng này" refers to the chart selection, not necessarily today.
        text=re.sub(r'\b(?:khoang|khung|moc|gio|ngay|luc)\s+(?:dang xem|nay)\b','',text)
        text=re.sub(r'\b(?:dot\s+)?mua\s+nay\b','',text)
    return bool(re.search(r'\b(?:mai|nay|hom nay|ngay kia|ngay toi|ngay nua|tuan toi|tuan nay|hai tuan)\b|20\d{2}-\d{2}-\d{2}|\b\d{1,2}/\d{1,2}(?:/20\d{2})?\b|\d{1,2}[:h]\d{2}|\d{1,2}\s*(?:h\b|gio\b)|\d+\s*ngay\s*(?:toi|nua|tiep)',text))


def care_intents(question: str) -> list[str]:
    # Accents distinguish watering from crop age. Unaccented age phrases are
    # removed too, so "12 ngay tuoi" cannot change fertilizer intent to water.
    text=fold(re.sub(r'\btuổi\b','',question,flags=re.I))
    text=re.sub(r'\b(?:ngay|do)\s+tuoi\b','',text)
    water_text=re.sub(r'\btuoi\s+phan\b','',text)
    return [kind for kind,pattern in [('WATER',r'\b(?:tuoi|watering|irrigation)\b'),
        ('FERTILIZATION',r'\b(?:bon|phan bon|tuoi\s+phan|fertili\w*)\b')]
        if re.search(pattern,water_text if kind=='WATER' else text)]


def context_reply(request: ChatRequest, previous: dict) -> bool:
    state=(previous.get('execution') or {}).get('care_dialogue') or {}
    if not state.get('pending_fields'):return False
    text=fold(request.question)
    markers=r'toa do|vi do|kinh do|gieo truc tiep|trong cay con|\bcay\b|\bgieo\b|\bdas\b|\bdat\b|lan bon|da bon|chua bon|nhat ky|khong nho|thu hoach|ngay nua|dien tich|\d+\s*m(?:2|²)|nho giot|phun mua|o doa|bang tay|binh tuoi|\btoi o\b|doi (?:ruong|vuon|dia diem)'
    pair=r'^\s*(?:toa do\s*[:=]?\s*)?[-+]?\d+(?:[.,]\d+)?\s*[,;]\s*[-+]?\d+(?:[.,]\d+)?\s*$'
    return bool(re.search(markers,text) or re.match(pair,text) or
        any(getattr(request,k) is not None and previous.get(k) is None for k in
            ('latitude','longitude','planting_method','crop_age_days','age_basis')))


def context_data_reply(request: ChatRequest, previous: dict) -> bool:
    text=fold(request.question)
    return context_reply(request,previous) and '?' not in text and not re.search(
        r'co nen|thi sao|luc nao|may gio|bao nhieu|nhiet do|do am|can lam gi|can chu y',text)


def parse_care_context(question: str) -> dict:
    """Extract explicit existing farm fields, never forecasts or soil inputs."""
    text=fold(question);values={}
    pair=re.search(r'(?:toa do\s*[:=]?\s*|^\s*)([-+]?\d{1,2}(?:\.\d+)?)\s*[,;]\s*([-+]?\d{1,3}(?:\.\d+)?)(?![\d.])',text)
    if pair:
        lat,lon=map(float,pair.groups())
        if -90<=lat<=90 and -180<=lon<=180:values.update(latitude=lat,longitude=lon)
    labelled=re.search(r'vi do\s*[:=]?\s*([-+]?\d+(?:\.\d+)?)\s*[,;]?\s*kinh do\s*[:=]?\s*([-+]?\d+(?:\.\d+)?)',text)
    if labelled:
        lat,lon=map(float,labelled.groups())
        if -90<=lat<=90 and -180<=lon<=180:values.update(latitude=lat,longitude=lon)
    label=re.search(r'(?:tôi ở|toi o|địa điểm(?: là)?|dia diem(?: la)?|vị trí(?: là)?|vi tri(?: la)?)\s+([^;,\n]{2,120})',question,re.I)
    if label and not re.search(r'\d',label[1]):values['location_label']=label[1].strip()
    if re.search(r'\bgieo truc tiep\b|\btrong bang hat\b',text):values['planting_method']='direct_sowing'
    elif re.search(r'\bcay cay con\b|\btrong cay con\b|\btach cay con\b',text):values['planting_method']='transplant'
    elif re.search(r'\bgiam canh\b|\btrong bang (?:canh|hom)\b',text):values['planting_method']='cutting'
    if re.search(r'\btrong can\b',text):values['production_system']='upland'
    age=re.search(r'\b(gieo|cay|cat)\s*(?:truc tiep\s*)?(?:duoc\s*|cach day\s*)?(\d{1,4})\s*ngay\b',text)
    if age and int(age[2])<=3650:
        values.update(crop_age_days=int(age[2]),crop_start_date=None,age_basis={'gieo':'DAS','cay':'DAT','cat':'DAC'}[age[1]])
    return values


def resolve_followup(request: ChatRequest, previous: dict | None = None) -> ChatRequest:
    previous = previous or {}
    text = fold(request.question)
    values = {}
    mode=request.weather_mode or previous.get('weather_mode') or 'current'
    values['weather_mode']=mode
    same_weather=(mode==(previous.get('weather_mode') or 'current') and
        (request.weather_run_id is None or request.weather_run_id==previous.get('weather_run_id')))
    values['weather_run_id']=(request.weather_run_id or (previous.get('weather_run_id') if same_weather else None)) if mode in {'ai_retrospective','ai_experimental'} else None
    aliases = {"cai_xanh": ("cai xanh", "cai canh", "cai be"), "xa_lach": ("xa lach",),
               "rau_muong": ("rau muong",), "ngo": ("ngo ri", "rau mui"), "cai_cuc": ("cai cuc", "tan o")}
    crops = [crop for crop, names in aliases.items() if any(name in text for name in names)]
    if len(crops) == 1:
        values["crop"] = crops[0]
    crop = values.get("crop", request.crop) or previous.get("crop")
    same_crop = crop is not None and crop == previous.get("crop")
    followup = bool(re.search(r"^(con\b|neu\b|vay\b|the\b|va\b)|thi sao|nhu vay", text)) or context_reply(request,previous)
    original=(previous.get('execution') or {}).get('input_profile') or {}
    if same_crop and followup:
        for key in ('planting_method','variety','latitude','longitude','location_label'):
            if key in original and getattr(request,key)==original[key] and previous.get(key) is not None:
                values[key]=previous[key]
    explicit_context=parse_care_context(request.question)
    values.update(explicit_context)
    explicit_age = re.search(r"\b(\d{1,4})\s*(?:(das|dat|dac)\b|ngay\s+sau\s+(gieo|cay|trong|cat)\b)", text)
    if explicit_age and int(explicit_age.group(1)) <= 3650:
        values.update(crop_age_days=int(explicit_age.group(1)), crop_start_date=None,
                      age_basis=explicit_age.group(2).upper() if explicit_age.group(2) else {"gieo": "DAS", "cay": "DAT", "trong": "DAT", "cat": "DAC"}[explicit_age.group(3)])
    elif same_crop and followup and 'crop_age_days' not in values:
        original = (previous.get("execution") or {}).get("input_profile", {})
        if original and all(original.get(k) == getattr(request, k) for k in ("crop", "crop_age_days", "age_basis")):
            values.update(crop_age_days=previous.get("crop_age_days"), age_basis=previous.get("age_basis"))
    # Current profile wins. Only omitted values can inherit an owned turn.
    new_label=values.get('location_label',request.location_label)
    changed_label=bool(new_label and previous.get('location_label') and new_label!=previous['location_label'])
    changed_coordinates=any(previous.get(k) is not None and values.get(k,getattr(request,k)) is not None
        and previous[k]!=values.get(k,getattr(request,k)) for k in ('latitude','longitude'))
    changed_site=changed_label or changed_coordinates or bool(re.search(r'doi (?:ruong|vuon|dia diem)|ruong khac|vuon khac',text))
    if changed_site and 'latitude' not in explicit_context:
        for key in ('latitude','longitude'):
            if getattr(request,key) is None:values[key]=None
    partial_coordinates=(request.latitude is None)!=(request.longitude is None)
    if partial_coordinates and 'latitude' not in explicit_context:
        for key in ('latitude','longitude'):
            values[key]=getattr(request,key)
    if changed_site:
        for key in ('crop_age_days','age_basis','planting_method','variety'):
            if key not in explicit_context and getattr(request,key) is None:values[key]=None
    for key in ("crop", "crop_age_days", "age_basis", "latitude", "longitude", "location_label", "production_system", "planting_method", "variety"):
        if changed_site and key in {'latitude','longitude','crop_age_days','age_basis','planting_method','variety'}:continue
        if partial_coordinates and key in {'latitude','longitude'}:continue
        if key not in values and getattr(request, key) is None and previous.get(key) is not None:
            if key not in {"crop_age_days", "age_basis", "planting_method", "variety"} or same_crop:
                values[key] = previous[key]
    explicit_time = question_has_explicit_time(request.question, request.dashboard_window is not None)
    data_reply=context_data_reply(request,previous)
    historical_window=(mode=='ai_retrospective' and request.dashboard_window is not None and not re.search(
        r'hom nay|ngay mai|sang mai|chieu mai|toi mai|ngay kia',text))
    if historical_window:
        values['dashboard_window']=request.dashboard_window
    elif explicit_time and not data_reply:
        values["dashboard_window"] = None
    elif same_weather and same_crop and followup and (request.dashboard_window is None or request.dashboard_window.model_dump(mode="json")
            == ((previous.get("execution") or {}).get("input_profile") or {}).get("dashboard_window")):
        window = previous.get("resolved_time_window") or {}
        if window.get("start") and window.get("end"):
            values["dashboard_window"] = DashboardTimeWindow(start=window["start"], end=window["end"], label=window.get("label"))
    # A short follow-up inherits the subject of the last question, never its
    # forecast values, field observations, citations or execution authority.
    if same_crop and followup and not changed_site:
        old = fold((previous.get("execution") or {}).get("resolved_question") or previous.get("question", ""))
        has_care=bool(care_intents(request.question))
        has_other_topic=bool(re.search(r'nhiet do|do am|anh sang|thu hoach|tai sinh|che nang|tia cay|sau benh',text))
        if data_reply:
            state=(previous.get('execution') or {}).get('care_dialogue') or {}
            subject=' và '.join('tưới' if t=='WATER' else 'bón phân' for t in state.get('intents',[]))
            if subject:
                goal=state.get('goal') or {}
                values['question']=('Theo dự báo cho khoảng đã hỏi, ' if goal.get('forecast') else '')+f'có nên {subject} không'
                if goal.get('amount'):values['question']+='; cần bao nhiêu nước' if 'WATER' in state['intents'] else '; lượng bón bao nhiêu'
                if goal.get('timing'):values['question']+='; nên bố trí lúc nào'
                values['question']+='?'
        elif not has_care and not has_other_topic:
            previous_care=care_intents((previous.get('execution') or {}).get('resolved_question') or previous.get('question',''))
            if previous_care:
                subject=' và '.join('tưới' if t=='WATER' else 'bón phân' for t in previous_care)
            else:
                subject=next((label for word,label in (("thu hoach","thu hoạch"),("tai sinh","chăm sóc tái sinh"),
                    ("che","che chắn"),("tia","tỉa cây"),("sau benh","theo dõi sâu bệnh"),("cham soc","chăm sóc")) if word in old),None)
            if subject:
                values["question"] = f"{request.question} (Tiếp tục câu hỏi về {subject}.)"
    return request.model_copy(update=values)


def care_dialogue(request: ChatRequest, previous: dict | None = None, *, user_question: str | None = None,
                  reference_time: datetime | None = None) -> dict:
    """Owned conversational reports; never copied into FieldObservations.

    Reports retain the user's wording. They are not verified fertilizer history,
    water demand, a calculation parameter or a permission to select an action.
    """
    previous=previous or {};old=(previous.get('execution') or {}).get('care_dialogue') or {}
    raw=user_question if user_question is not None else request.question
    text=fold(raw)
    scope=old.get('context_scope') or {}
    site_changed=bool(re.search(r'doi (?:ruong|vuon|dia diem)|ruong khac|vuon khac',text)) or any(
        scope.get(k) is not None and getattr(request,k) is not None and scope[k]!=getattr(request,k)
        for k in ('latitude','longitude','location_label'))
    same=previous.get('crop')==request.crop and not site_changed
    reports=deepcopy(old.get('reports') or {}) if same else {}
    intents=care_intents(request.question)
    original_request=request.model_copy(update={'question':raw})
    continuing=same and (context_reply(original_request,previous) or bool(re.search(r'^(con\b|neu\b|vay\b|the\b)',text)))
    goal=deepcopy(old.get('goal') or {}) if continuing and intents==old.get('intents') else {}
    goal['amount']=bool(goal.get('amount') or re.search(r'bao nhieu.*(?:lit|nuoc|phan|kg)|may lit|luong tuoi|luong bon',text))
    goal['timing']=bool(goal.get('timing') or re.search(r'may gio|hoan|luc nao|thoi diem|lich (?:tuoi|bon)',text))
    goal['forecast']=bool(goal.get('forecast') or request.dashboard_window or re.search(r'\bmai\b|hom nay|du bao|thoi tiet|may gio',text))
    categories={
        'fertilization_history':r'lan bon|da bon|chua bon|nhat ky (?:phan|bon)|khong nho.*bon',
        'harvest_plan':r'(?:du kien|con|khoang)\s*\d+\s*ngay.*thu|thu (?:hoach )?(?:sau|trong)\s*\d+\s*ngay|chua (?:biet|ro).*thu',
        'irrigation_method':r'nho giot|phun mua|tuoi phun|o doa|binh tuoi|\bbang tay\b|khong (?:biet|ro).*cach tuoi',
        'irrigated_area':r'dien tich|\d+\s*m2\b|\d+\s*m²'}
    for key,pattern in categories.items():
        segment=next((s.strip() for s in re.split(r'[;,\n]',raw) if re.search(pattern,fold(s))),None)
        if segment:
            reports[key]={'text':segment[:800],
                'status':'unknown' if re.search(r'khong nho|khong biet|chua biet|chua ro',fold(segment)) else 'reported',
                'origin':'USER_CONVERSATIONAL_REPORT_NOT_VERIFIED','runtime_eligible':False}
    result={'intents':intents,'goal':goal,'reports':reports,'pending_fields':[],
        'context_scope':{k:getattr(request,k) for k in ('crop','latitude','longitude','location_label')},
        'runtime_eligible':False}
    if reference_time is not None:
        if reference_time.tzinfo is None:raise ValueError('Dialogue report clock must include a timezone')
        scope={k:(getattr(request,k).isoformat() if isinstance(getattr(request,k),date) else getattr(request,k)) for k in CALENDAR_SCOPE}
        cycle_changed=bool(re.search(r'\bvu moi\b|\blua khac\b|\bdot trong moi\b',text))
        explicit_site_change=bool(re.search(r'doi (?:ruong|vuon|dia diem)|ruong khac|vuon khac',text))
        explicit_profile=parse_care_context(raw)
        unresolved_site=explicit_site_change and not any(k in explicit_profile for k in ('latitude','location_label'))
        calendar=deepcopy(old.get('calendar_reports') or []) if same and not cycle_changed else []
        inherited_truncation=bool(calendar and old.get('calendar_reports_truncated') and
            all(r.get('context_scope')==scope for r in calendar))
        calendar=[r for r in calendar if r.get('context_scope')==scope]
        for segment in re.split(r'[;\n]|,(?=\s|\D)|\.(?=\s|$)',raw):
            segment=segment.strip()
            if not segment or not any(re.search(pattern,fold(segment)) for pattern in CALENDAR_WORK_TERMS.values()):continue
            identity=sha256((reference_time.isoformat()+'\n'+segment+'\n'+str(scope)).encode()).hexdigest()[:24]
            calendar.append(dict(report_id=identity,text=segment[:800],reported_at=reference_time.isoformat(),
                context_scope=scope,scope_change_unresolved=unresolved_site,
                origin='OWNED_USER_REPORT_NOT_VERIFIED',runtime_eligible=False))
        result.update(calendar_reports=calendar[-50:],calendar_reports_truncated=len(calendar)>50 or inherited_truncation)
    return result


def dialogue_work_context(request: ChatRequest, state: dict, *, reference_time: datetime) -> dict:
    """Offline bridge from owned report excerpts to a work-calendar packet.

    Calendar-only observations are consumed by the work-date resolver, never
    passed into the serving Engine as soil/morphology or verified authority.
    The caller must obtain state through the existing conversation ownership
    check. Every retained date has its original quote, report clock and scope.
    """
    from app.schemas.chat import FieldObservations, FarmWorkEvent
    if reference_time.tzinfo is None:raise ValueError('Calendar reference clock must include a timezone')
    scope={k:(getattr(request,k).isoformat() if isinstance(getattr(request,k),date) else getattr(request,k)) for k in CALENDAR_SCOPE}
    decisions=[];events={};harvest_dates=[];unknown=set();absent=set();clarifications=[]
    for report in state.get('calendar_reports') or []:
        item=dict(report_id=report.get('report_id'),text=report.get('text',''),reported_at=report.get('reported_at'),
            context_scope=deepcopy(report.get('context_scope')),status=None)
        text=fold(item['text']);kind=_calendar_kind(text);item['work_type']=kind
        if not report.get('report_id'):item['status']='MISSING_REPORT_IDENTITY'
        elif report.get('scope_change_unresolved'):item['status']='NEW_SITE_NOT_BOUND'
        elif not request.crop or report.get('context_scope')!=scope:
            item['status']='SCOPE_MISMATCH'
        elif report.get('origin')!='OWNED_USER_REPORT_NOT_VERIFIED':item['status']='UNSUPPORTED_REPORT_ORIGIN'
        else:
            try:
                clock=datetime.fromisoformat(report.get('reported_at') or '')
                if clock.tzinfo is None or clock>reference_time:raise ValueError()
            except (ValueError,TypeError):item['status']='MISSING_OR_FUTURE_REPORT_CLOCK'
        if item['status'] is not None:
            decisions.append(item);continue
        if kind is None:item['status']='MULTIPLE_OR_UNSUPPORTED_WORK_TYPES'
        elif re.search(r'(?:khong|chua) nho|khong biet|chua (?:biet|ro)|khong ro',text):
            item['status']='ACKNOWLEDGED_UNKNOWN';unknown.add(kind)
            events={k:v for k,v in events.items() if v.work_type!=kind}
            if kind=='HARVEST':harvest_dates=[]
        elif re.search(r'\bneu\b|gia su|tai lieu|nguon noi|huong dan noi|hinh nhu|co le|\?',text):
            item['status']='NOT_AN_ASSERTED_REPORT'
        elif kind!='HARVEST' and re.search(r'\bchua\b|\bkhong\b|du kien|du dinh|\bse\b|co nen',text):
            item['status']='NEGATED_OR_PLANNED_WORK_NOT_COMPLETED'
            if kind=='FERTILIZATION' and re.search(r'chua tung bon|chua bon (?:thuc\s*)?(?:lan\s*)?(?:dau|nao)|chua thuc (?:lan )?dau',text):
                absent.add('FIRST_TOPDRESS_DATE')
                events={k:v for k,v in events.items() if v.work_type!='FERTILIZATION' or v.fertilizer_phase!='topdress_1'}
        elif kind=='HARVEST' and re.search(r'\bda\b|\bvua\b|hom qua|hom kia',text):
            item['status']='HISTORICAL_HARVEST_NOT_A_FUTURE_PLAN'
        else:
            resolved,status,literal=_reported_date(text,clock.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).date(),harvest=kind=='HARVEST')
            item.update(status=status,temporal_literal=literal,resolved_date=resolved.isoformat() if resolved else None)
            if resolved:
                if kind!='HARVEST' and resolved>clock.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).date():
                    item['status']='WORK_DATE_AFTER_REPORT'
                elif kind=='HARVEST':harvest_dates.append(resolved);unknown.discard(kind)
                else:
                    phase=('topdress_1' if re.search(r'(?:thuc|lan)\s*(?:dau|mot|1)\b|lan\s+bon\s+dau',text) else
                           'topdress_2' if re.search(r'(?:thuc|lan)\s*(?:hai|2)\b',text) else None) if kind=='FERTILIZATION' else None
                    event=FarmWorkEvent(event_id='report-'+report['report_id'],work_type=kind,
                        occurred_on=resolved,fertilizer_phase=phase)
                    events[event.event_id]=event;unknown.discard(kind)
                    if phase=='topdress_1':absent.discard('FIRST_TOPDRESS_DATE')
            elif kind in {'FERTILIZATION','HARVEST'}:
                label='ngày bón đã nhắc' if kind=='FERTILIZATION' else 'ngày thu dự kiến'
                question=(f'Ngày {literal} bạn nói thuộc năm nào?' if status=='YEAR_NOT_STATED' else
                    f'Bạn xác nhận lại một {label}, hoặc nói rõ đó là khoảng ngày?' if status in {'MULTIPLE_TIME_ANCHORS','AMBIGUOUS_TIME_RANGE'} else
                    f'Bạn cho biết rõ {label} theo ngày/tháng/năm hoặc số ngày tính từ lúc báo?')
                clarifications.append(dict(work_type=kind,status=status,question=question))
        decisions.append(item)
    # Structured date inputs retain their own report clock. Do not copy unrelated
    # field flags into this calendar-only view or rejuvenate an old observation.
    supplied=request.field_observations
    if supplied and supplied.observed_at>reference_time:
        decisions.append(dict(status='STRUCTURED_REPORT_AFTER_REFERENCE_CLOCK',reported_at=supplied.observed_at.isoformat()))
    if supplied and supplied.observed_at<=reference_time:
        day=supplied.observed_at.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).date()
        for event in supplied.work_history:
            if event.occurred_on<=day:events[event.event_id]=event
        if supplied.planned_harvest_date:harvest_dates.append(supplied.planned_harvest_date)
        if supplied.days_to_harvest is not None:harvest_dates.append(day+timedelta(days=supplied.days_to_harvest))
    if 'FERTILIZATION' in unknown:
        events={k:v for k,v in events.items() if v.work_type!='FERTILIZATION'}
    if 'FIRST_TOPDRESS_DATE' in absent:
        if any(e.work_type=='FERTILIZATION' and e.fertilizer_phase=='topdress_1' for e in events.values()):
            decisions.append(dict(status='CONFLICTING_STRUCTURED_AND_DIALOGUE_FIRST_PHASE'))
        events={k:v for k,v in events.items() if v.work_type!='FERTILIZATION' or v.fertilizer_phase!='topdress_1'}
    if 'HARVEST' in unknown:harvest_dates=[]
    unique_harvest=set(harvest_dates)
    if len(unique_harvest)>1:
        decisions.append(dict(status='CONFLICTING_REPORTED_HARVEST_DATES',dates=sorted(d.isoformat() for d in unique_harvest)))
        clarifications.append(dict(work_type='HARVEST',status='CONFLICTING_REPORTED_HARVEST_DATES',
            question='Bạn đã nêu các ngày thu khác nhau; ngày thu dự kiến nào đang được áp dụng?'))
    first_dates={e.occurred_on for e in events.values() if e.work_type=='FERTILIZATION' and e.fertilizer_phase=='topdress_1'}
    if len(first_dates)>1:
        decisions.append(dict(status='CONFLICTING_FIRST_TOPDRESS_DATES',dates=sorted(d.isoformat() for d in first_dates)))
        clarifications.append(dict(work_type='FERTILIZATION',status='CONFLICTING_FIRST_TOPDRESS_DATES',
            question='Bạn đã nêu các ngày thúc đầu khác nhau; ngày nào là đúng?'))
    if state.get('reports') and not state.get('calendar_reports'):
        decisions.append(dict(status='LEGACY_REPORT_HAS_NO_BOUND_CLOCK_OR_SCOPE'))
    if len(events)>100:
        decisions.append(dict(status='CALENDAR_EVENT_BUDGET_EXCEEDED',event_count=len(events)))
        events={}  # Do not choose arbitrary dates to satisfy the transport limit.
    observations=FieldObservations(observed_at=reference_time,work_history=list(events.values()),
        planned_harvest_date=next(iter(unique_harvest)) if len(unique_harvest)==1 else None,
        fertilization_history_known=supplied.fertilization_history_known if supplied and supplied.observed_at<=reference_time else None)
    return dict(version='owned_dialogue_calendar_v1',calendar_observations=observations,
        trace=dict(reference_time=reference_time.isoformat(),reports=decisions,acknowledged_unknown=sorted(unknown),
            acknowledged_absent_anchors=sorted(absent),clarifications=clarifications,
            active_event_ids=sorted(events),
            calendar_reports_truncated=bool(state.get('calendar_reports_truncated')),
            origin='USER_REPORTED_CALENDAR_NOT_EXPERT_VERIFIED',runtime_eligible=False,action_authorized=False))


def care_context_questions(request: ChatRequest, state: dict) -> tuple[list[str], str | None]:
    """Ask at most three context items; acknowledged unknowns are not re-asked."""
    intents=state.get('intents') or [];goal=state.get('goal') or {}
    if not intents or not any(goal.values()):return [],None
    required={}
    if goal.get('forecast') and (request.latitude is None or request.longitude is None):
        required['location']='Vị trí canh tác để lấy dự báo cho đúng địa điểm.'
    if request.crop_age_days is None or request.age_basis is None:
        required['crop_age']=(f'Bạn đã nhập {request.crop_age_days} ngày; cần biết mốc tính từ gieo, cấy hay lần cắt trước.'
            if request.crop_age_days is not None else 'Tuổi cây và mốc tính từ gieo, cấy hay lần cắt trước.')
    if request.planting_method is None:required['planting_method']='Cách trồng: gieo trực tiếp, cấy cây con hay trồng bằng cành.'
    reports=state.get('reports') or {}
    for key,label in ([('irrigation_method','Cách tưới đang dùng.'),('irrigated_area','Diện tích được tưới.')] if 'WATER' in intents and goal.get('amount') else [])+(
        [('fertilization_history','Lần bón trước: thời điểm, loại phân và lượng đã dùng nếu có nhật ký.'),
         ('harvest_plan','Ngày thu hoạch dự kiến để đối chiếu quy trình bón.')] if 'FERTILIZATION' in intents else []):
        status=(reports.get(key) or {}).get('status')
        if status!='reported':required[key]=label+(' Bạn cho biết chưa xác định được thông tin này.' if status=='unknown' else '')
    state['pending_fields']=[key for key in required if (reports.get(key) or {}).get('status')!='unknown']
    prompts={'location':'Bạn chọn vị trí trên bản đồ hoặc gửi tọa độ vĩ độ, kinh độ',
        'crop_age':'cây bao nhiêu ngày sau gieo, sau cấy hoặc sau cắt',
        'planting_method':'bạn gieo trực tiếp, cấy cây con hay trồng bằng cành',
        'irrigation_method':'bạn tưới bằng cách nào',
        'irrigated_area':'diện tích được tưới là bao nhiêu (kèm đơn vị)',
        'fertilization_history':'lần bón trước là khi nào, dùng phân gì và lượng bao nhiêu (không nhớ thì nói rõ)',
        'harvest_plan':'bạn dự kiến còn bao nhiêu ngày nữa thu hoạch'}
    if request.crop_age_days is not None and request.age_basis is None:
        prompts['crop_age']=f'{request.crop_age_days} ngày bạn đã nhập là tính từ gieo, cấy hay lần cắt trước'
    pending=state['pending_fields'][:3]
    if request.crop_age_days is not None and request.age_basis is None:
        # The age-origin answer also clarifies sowing versus transplanting.
        # Keep both pending fields in state, but do not ask the same thing twice.
        pending=[key for key in state['pending_fields'] if key!='planting_method'][:3]
    return list(required.values()),('; '.join(prompts[k] for k in pending)+'?' if pending else None)
