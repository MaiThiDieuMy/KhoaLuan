"""Read-only research bridge to the existing RAG and deterministic Decision Engine.

Dependencies are injected; no new knowledge store, LLM, thresholds or production
database is created. Experimental forecasts never become actionable evidence.
"""
from dataclasses import asdict,is_dataclass
from contextlib import contextmanager


@contextmanager
def published_readonly_dependencies():
    """Opt-in reader of the existing V2 release; never creates a collection."""
    from sqlalchemy.orm import Session
    from app.core.database import engine
    from app.core.config import get_settings
    from app.services.agro_rag_v2.retrieval import V2KnowledgeRetriever
    from app.services.agronomy.decision import AgronomicDecisionEngine
    settings=get_settings()
    with engine.connect() as connection:
        # PostgreSQL transaction-level read-only. SQLite is used by isolated
        # tests only; refuse other DBs rather than infer a safe write policy.
        if connection.dialect.name!='postgresql':raise ValueError('Published research connector requires PostgreSQL read-only transaction')
        transaction=connection.begin()
        try:
            connection.exec_driver_sql('SET TRANSACTION READ ONLY')
            with Session(bind=connection) as session:
                yield V2KnowledgeRetriever(settings=settings),AgronomicDecisionEngine(session,settings.rag_v2_release_id,mode='reference')
        finally:transaction.rollback()


def research_advice(request,context,*,retriever=None,decision_engine=None):
    if context['agronomic_use_allowed'] or context['decision_context'].values:
        raise ValueError('Frozen research weather must remain non-actionable')
    references=[];retrieval_status='NOT_AVAILABLE_NOT_CONNECTED';failure=None
    # Reuse the real scoped retriever with explicit research weather topics.
    # Forecast numbers are context, never a new source of agronomic thresholds.
    weather=context.get('display_context')
    weather_values=weather.values if hasattr(weather,'values') and not isinstance(weather,dict) else (weather or {}).get('values',[])
    targets=sorted({row.target if hasattr(row,'target') else row['target'] for row in weather_values})
    query=request.question+'\nHistorical research weather variables: '+', '.join(targets)+'. Temperature dewpoint humidity wind radiation rain; not approved for actions.'
    observations=research_observations(context)
    for metric in sorted({r.metric for r in observations}):
        group=[r for r in observations if r.metric==metric]
        query+='\n'+metric+': '+str(round(min(r.value for r in group),3))+'..'+str(round(max(r.value for r in group),3))+' '+group[0].unit+' (historical point range,not a crop threshold).'
    if retriever is not None:
        try:
            # Reuse KnowledgeRetriever/V2KnowledgeRetriever.search; no text is
            # treated as an agronomic threshold or automatic treatment order.
            from app.services.agro_rag_v2.retrieval import V2KnowledgeRetriever
            if isinstance(retriever,V2KnowledgeRetriever):
                found=retriever.search(query,crop_id=request.crop,production_system=request.production_system,age_basis=request.age_basis,age_days=request.crop_age_days)
            else:found=retriever.search(request.question,request.crop)
            references=[asdict(row) if is_dataclass(row) else dict(row) for row in found]
            retrieval_status='REFERENCES_RETURNED' if references else 'NO_MATCHING_APPROVED_REFERENCES'
        except Exception as exc:
            retrieval_status='NOT_AVAILABLE_RETRIEVAL_FAILED';failure=type(exc).__name__
    decision_status='NOT_AVAILABLE_NOT_CONNECTED';trace={}
    if decision_engine is not None:
        try:
            result=decision_engine.evaluate(request,context['decision_context'],None,research_observations=observations)
            decision_status=result.get('status','NOT_AVAILABLE')
            trace={k:result[k] for k in ['reasoning_trace','limitations','growth_stage','knowledge_references','weather_comparisons','water_assessment'] if k in result}
        except Exception as exc:decision_status='NOT_AVAILABLE_'+type(exc).__name__
    return dict(mode=context['mode'],status='RESEARCH_REFERENCES_ONLY_WEATHER_NOT_APPROVED',
        retrieval_status=retrieval_status,retrieval_failure_type=failure,references=references,
        weather_context_provenance=context.get('forecast_metadata',{}),weather_targets=targets,
        research_observation_counts={metric:sum(r.metric==metric for r in observations) for metric in sorted({r.metric for r in observations})},
        dependency_mode='LIVE_POSTGRES_QDRANT' if retriever is not None and decision_engine is not None else 'NOT_CONNECTED',
        decision_engine_status=decision_status,decision_trace=trace,selected_care_actions=[],rain_warnings=[],
        irrigation_amount=None,agronomic_use_allowed=False,production_switch=False,
        missing_operational_evidence=['verified initial-state delivery/available_at','feature/domain compatibility','prospective/station confirmation','full-chain runtime','final agricultural evaluation'],
        soil_input_required=False)


def research_observations(context):
    """Typed AI diagnostics for reference-only evaluation, never MOS relabelling.

    Net SSR/STR are not incoming shortwave; no invented daily extrema or ET0.
    The existing production observation adapter and routing remain unchanged.
    """
    from datetime import datetime
    from app.services.agronomy.decision import ForecastObservation
    weather=context.get('display_context');rows=weather.values if hasattr(weather,'values') and not isinstance(weather,dict) else (weather or {}).get('values',[])
    mapping={'2t':('AIR_TEMPERATURE','°C','INSTANT',2.),'2d':('DEW_POINT_TEMPERATURE','°C','INSTANT',2.),
        '10u':('WIND_U','m/s','INSTANT',10.),'10v':('WIND_V','m/s','INSTANT',10.),
        'tp':('RAINFALL','mm','SUM',None),'ssr':('NET_SHORTWAVE_RADIATION','J/m²','SUM',None),'str':('NET_LONGWAVE_RADIATION','J/m²','SUM',None)}
    result=[]
    quality='EXPERIMENTAL_IFS_INPUT' if context.get('mode')=='shadow' else 'EXPERIMENTAL_HISTORICAL'
    for item in rows:
        row=item.model_dump() if hasattr(item,'model_dump') else item
        metric,unit,statistic,height=mapping[row['target']];value=row['corrected_value']-(273.15 if row['target'] in {'2t','2d'} else 0)
        parse=lambda v:datetime.fromisoformat(v.replace('Z','+00:00')) if isinstance(v,str) else v
        result.append(ForecastObservation(metric,value,unit,statistic,'SIX_HOUR_INTERVAL' if statistic=='SUM' else 'SIX_HOUR_STEP',
            parse(row['interval_start']),parse(row['interval_end']),'Independent_AI_MOS',height,quality))
    for row in context.get('derived',{}).get('values',[]):
        instant=datetime.fromisoformat(row['valid_time'])
        for key,metric,unit,height in [('relative_humidity_percent','RELATIVE_HUMIDITY','%',2.),('wind_speed_10m_m_s','WIND_SPEED','m/s',10.)]:
            if row[key] is not None:result.append(ForecastObservation(metric,row[key],unit,'INSTANT','SIX_HOUR_STEP',instant,instant,'Independent_AI_MOS',height,quality))
    return result


def knowledge_scope(decision_engine):
    """Existing source-verified release records; no synthetic ages or stages."""
    from app.services.agronomy.knowledge import load_knowledge
    from app.services.agro_rag_v2.retrieval import SUPPORTED_CROP_IDS
    result=[]
    for crop in sorted(SUPPORTED_CROP_IDS):
        knowledge=load_knowledge(decision_engine.session,decision_engine.release_id,'reference',crop_id=crop,production_system='upland')
        stages=[dict(stage_code=r.stage_code,age_basis=r.age_basis,age_min_days=r.age_min_days,age_max_days=r.age_max_days,
                     evidence_id=r.evidence_id,source_version_id=r.source_version_id,review_status=r.review_status)
                for r in knowledge['stages']]
        result.append(dict(crop=crop,production_system='upland',stages=stages,records=knowledge['records'],
            missing_stage_knowledge=not bool(stages),agronomic_validation=False))
    return dict(release_id=decision_engine.release_id,mode='SOURCE_VERIFIED_REFERENCE',crops=result)
