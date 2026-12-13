"""Pure shadow adapters and evidence-bound selection for 15-day forecasts.

No database writes, provider requests or production routing. Forecast rows must
already have source-specific deaccumulation/QC; cumulative NWP is never guessed.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType
from typing import Mapping
import hashlib
import json

import numpy as np

from pipelines.weather.surface_forecast import (
    ForecastCube,Provenance,TARGETS,UNITS,LATITUDE,LONGITUDE,LEADS,SHAPE,
    MISSING,NONFINITE,UPSTREAM_QC,utc,interval,valid_hash,
)

VERSION='surface_engine_shadow_v1'


def _datetime(value,label):
    if isinstance(value,str):value=datetime.fromisoformat(value)
    return utc(value,label)


def _unit_factor(target,unit):
    # Closed source-aware aliases; no W/m² to J/m² or cumulative-to-interval guess.
    alias={'2t':{'K':1},'2d':{'K':1},'10u':{'m s-1':1,'m s**-1':1},'10v':{'m s-1':1,'m s**-1':1},
        'tp':{'mm':1,'mm/6h':1,'kg m-2':1,'kg m**-2':1,'m':1000},
        'ssr':{'J m-2':1,'J m**-2':1,'J m-2/6h':1},'str':{'J m-2':1,'J m**-2':1,'J m-2/6h':1}}
    if unit not in alias[target]:raise ValueError('Unverified target/unit mapping: '+target+'/'+str(unit))
    return alias[target][unit]


def from_rows(rows,*,run_id,issue_time,produced_at,available_at,mode,provenance:Provenance,value_field='value',allow_partial=False):
    """Exact record adapter for normalized RAW/MOS/AI, preserving source rows.

    Missing data can be represented explicitly for shadow fallback; incomplete
    ingestion is never silently called a complete run. Metadata/duplicate errors
    always abort. ``qc !=0`` maps to UPSTREAM_QC while retaining native value.
    """
    issue=utc(issue_time,'issue_time');values=np.full(SHAPE,np.nan);q=np.full(SHAPE,MISSING|NONFINITE,dtype=np.uint16)
    seen=set()
    for row in rows:
        target=row['target'];lead=row['lead_hours']
        if isinstance(lead,bool) or not isinstance(lead,(int,np.integer)) or lead not in LEADS or target not in TARGETS:raise ValueError('Unregistered target/lead')
        lat=row['latitude'];lon=row['longitude']
        if lat not in LATITUDE or lon not in LONGITUDE:raise ValueError('Grid mismatch; no rounding/regridding')
        key=(LEADS.index(lead),TARGETS.index(target),LATITUDE.index(lat),LONGITUDE.index(lon))
        if key in seen:raise ValueError('Duplicate forecast identity (including identical duplicates)')
        seen.add(key)
        if 'issue_time' not in row or _datetime(row['issue_time'],'row issue_time')!=issue:raise ValueError('Mixed or missing issue identity')
        start,end=interval(issue,lead,target)
        if _datetime(row['valid_time'],'valid_time')!=end or _datetime(row['interval_start'],'interval_start')!=start or _datetime(row['interval_end'],'interval_end')!=end:
            raise ValueError('Instant/complete6h interval contract mismatch')
        if row.get('source',provenance.source)!=provenance.source:raise ValueError('Row/provenance source mismatch')
        factor=_unit_factor(target,row['unit'])
        if row.get('cumulative',False):raise ValueError('Cumulative forecast needs existing source-specific deaccumulation adapter first')
        native=row.get(value_field)
        if native is None:value=np.nan
        elif isinstance(native,(bool,str)):raise ValueError('Numerical forecast value required')
        else:value=float(native)*factor
        upstream=row.get('qc',0)
        if isinstance(upstream,bool) or not isinstance(upstream,(int,np.integer)) or upstream<0:raise ValueError('Explicit integer upstream QC required')
        values[key]=value;q[key]=UPSTREAM_QC if upstream else 0
    if not allow_partial and len(seen)!=7560:raise ValueError('Incomplete 60lead/7target/18grid input')
    return ForecastCube.create(run_id=run_id,issue_time=issue,produced_at=produced_at,available_at=available_at,
        mode=mode,values=values,qc=q,provenance=provenance)


def from_ai(values,*,input_contract,**metadata):
    required=dict(targets=list(TARGETS),units=['K','K','m s-1','m s-1','mm/6h','J m-2/6h','J m-2/6h'],
                  latitude=list(LATITUDE),longitude=list(LONGITUDE),leads=list(LEADS))
    if input_contract!=required:raise ValueError('AI output physical channel/unit/grid/lead contract mismatch')
    if not metadata['provenance'].independent_ai:raise ValueError('Independent AI binding required')
    return ForecastCube.create(values=values,**metadata)


@dataclass(frozen=True)
class ValidationEvidence:
    """Only an externally accepted validation policy can bind a model to cells.

    This record validates structure and lineage, not the scientific truth of a
    caller-supplied hash. Trusted caller supplies approved receipts; no auto-sign.
    Historical-test-only evidence is explicitly ineligible for operational use.
    """
    model_version:str
    source:str
    role:str
    dataset_sha256:str
    cohort_sha256:str
    metrics_sha256:str
    policy_receipt_sha256:str
    accepted:bool
    operational_approved:bool=False
    warning_approved:bool=False

    def validate(self):
        if self.role not in {'validation','prospective'}:raise ValueError('Selection evidence cannot be historical test')
        if not self.model_version or not self.source:raise ValueError('Evidence model/source binding required')
        if not all(valid_hash(v) for v in [self.dataset_sha256,self.cohort_sha256,self.metrics_sha256,self.policy_receipt_sha256]):raise ValueError('Selection evidence hashes required')
        if self.operational_approved and (not self.accepted or self.role!='prospective'):raise ValueError('Operational approval requires accepted prospective evidence')
        if self.warning_approved and not self.operational_approved:raise ValueError('Warning approval requires operational evidence')


@dataclass(frozen=True)
class SelectionPolicy:
    policy_id:str
    # Complete 420 entries: target + lead -> ordered model IDs, not score ranking.
    priorities:Mapping[tuple[str,int],tuple[str,...]]
    evidence:Mapping[str,ValidationEvidence]
    purpose:str='shadow'

    def __post_init__(self):
        object.__setattr__(self,'priorities',MappingProxyType({k:tuple(v) for k,v in self.priorities.items()}))
        object.__setattr__(self,'evidence',MappingProxyType(dict(self.evidence)))

    def validate(self):
        if not self.policy_id or self.purpose not in {'shadow','operational','warning'}:raise ValueError('Selection policy identity/purpose')
        if set(self.priorities)!={(t,h) for t in TARGETS for h in LEADS}:raise ValueError('Policy must cover all420 target/lead cells')
        for name,record in self.evidence.items():
            record.validate()
            if name!=record.model_version:raise ValueError('Model evidence key mismatch')
        for order in self.priorities.values():
            if len(order)!=len(set(order)) or any(n not in self.evidence for n in order):raise ValueError('Unknown/duplicate model in policy')


@dataclass(frozen=True)
class SelectedForecast:
    values:np.ndarray
    qc:np.ndarray
    source_index:np.ndarray
    sources:tuple[dict,...]
    issue_time:datetime
    cutoff:datetime
    policy_id:str
    trace:tuple[dict,...]
    status:str
    purpose:str

    def rows(self):
        for li,lead in enumerate(LEADS):
            for ci,target in enumerate(TARGETS):
                start,end=interval(self.issue_time,lead,target)
                for yi,lat in enumerate(LATITUDE):
                    for xi,lon in enumerate(LONGITUDE):
                        i=int(self.source_index[li,ci,yi,xi]);value=self.values[li,ci,yi,xi]
                        yield dict(issue_time=utc(self.issue_time).isoformat(),valid_time=end.isoformat(),lead_hours=lead,target=target,
                            interval_start=start.isoformat(),interval_end=end.isoformat(),latitude=lat,longitude=lon,
                            value=float(value) if np.isfinite(value) else None,unit=UNITS[ci],qc=int(self.qc[li,ci,yi,xi]),
                            source=self.sources[i] if i>=0 else None,policy_id=self.policy_id,purpose=self.purpose)


def select(candidates:Mapping[str,ForecastCube],policy:SelectionPolicy,*,issue_time,cutoff):
    """Deterministic validation-bound fallback; never inspect observations/errors."""
    policy.validate();issue=utc(issue_time,'origin');cutoff=utc(cutoff,'serving cutoff')
    if cutoff<issue:raise ValueError('Cutoff before origin')
    eligible={};trace=[]
    for name,cube in candidates.items():
        cube.validate();ev=policy.evidence.get(name);reason=None
        if name!=cube.provenance.model_version:reason='candidate_key_model_mismatch'
        elif ev is None or not ev.accepted:reason='no_accepted_validation_evidence'
        elif ev.source!=cube.provenance.source:reason='evidence_source_mismatch'
        elif utc(cube.issue_time)!=issue:reason='different_forecast_origin'
        elif cube.available_at is None or utc(cube.available_at)>cutoff:reason='unavailable_at_cutoff'
        elif utc(cube.produced_at)>cutoff:reason='future_production'
        elif policy.purpose!='shadow' and not ev.operational_approved:reason='not_approved_for_operational_selection'
        elif policy.purpose=='warning' and not ev.warning_approved:reason='no_warning_skill_approval'
        elif policy.purpose!='shadow' and cube.provenance.generation_receipt_sha256 is None:reason='generation_receipt_missing'
        elif policy.purpose!='shadow' and cube.mode!='operational':reason='research_forecast_not_operational'
        if reason:trace.append(dict(model=name,status='REJECTED',reason=reason))
        else:eligible[name]=cube;trace.append(dict(model=name,status='ELIGIBLE',reason='accepted lineage/time policy; cell QC still applies'))
    source_names=tuple(sorted(eligible));sources=tuple(dict(model_version=n,run_id=eligible[n].run_id,
        source=eligible[n].provenance.source,source_version=eligible[n].provenance.source_version,
        forecast_sha256=eligible[n].sha256(),policy_receipt_sha256=policy.evidence[n].policy_receipt_sha256,
        available_at=utc(eligible[n].available_at).isoformat()) for n in source_names)
    values=np.full(SHAPE,np.nan);q=np.full(SHAPE,MISSING|NONFINITE,dtype=np.uint16);ix=np.full(SHAPE,-1,dtype=np.int16)
    for li,lead in enumerate(LEADS):
        for ci,target in enumerate(TARGETS):
            for name in policy.priorities[target,lead]:
                if name not in eligible:continue
                c=eligible[name];take=(ix[li,ci]<0)&(c.qc[li,ci]==0)&np.isfinite(c.values[li,ci])
                values[li,ci][take]=c.values[li,ci][take];q[li,ci][take]=0;ix[li,ci][take]=source_names.index(name)
    # Mixed-source T/Td must still pass their joint physical relationship.
    invalid=values[:,1]>values[:,0]
    if invalid.any():
        from pipelines.weather.surface_forecast import DEWPOINT_ABOVE_T
        q[:,1][invalid]|=DEWPOINT_ABOVE_T
        trace.append(dict(model='mixed_selection',status='QC_FLAGGED',reason='cross_source_dewpoint_above_temperature',cells=int(invalid.sum())))
    for a in [values,q,ix]:a.setflags(write=False)
    return SelectedForecast(values,q,ix,sources,issue,cutoff,policy.policy_id,tuple(trace),
        'complete' if np.all(q==0) else 'missing' if np.all(ix<0) else 'partial',policy.purpose)


def correction_control(base:ForecastCube,residual,*,arm:str,model_version:str,correction_sha256:str,produced_at,available_at):
    """M0 / unprojected residual / projected residual / support-only controls.

    Applies supplied frozen residual inference, does not train or select a head.
    Hashes bind source model/control. Original forecasts are never mutated.
    """
    if arm not in {'C0','C1','C2','C3'} or not valid_hash(correction_sha256):raise ValueError('Frozen correction arm/hash required')
    base.validate();values=base.values.copy()
    if arm in {'C1','C2'}:
        r=np.asarray(residual,dtype=float)
        if r.shape!=SHAPE or not np.isfinite(r).all():raise ValueError('Residual shape/finite contract')
        values+=r
    elif residual is not None:raise ValueError('No residual accepted by M0/support-only control')
    if arm in {'C1','C3'}:
        values[:,4:6]=np.maximum(values[:,4:6],0)
        values[:,1]=np.minimum(values[:,1],values[:,0])
    upstream=np.where(base.qc&(MISSING|NONFINITE|UPSTREAM_QC),UPSTREAM_QC,0).astype(np.uint16)
    prov=Provenance(source=base.provenance.source,source_version=base.provenance.source_version,model_version=model_version,
        input_hashes={**dict(base.provenance.input_hashes),'base_forecast':base.sha256(),'frozen_correction':correction_sha256},
        initial_state_source=base.provenance.initial_state_source,independent_ai=base.provenance.independent_ai)
    return ForecastCube.create(run_id=base.run_id+'__'+arm,issue_time=base.issue_time,produced_at=produced_at,
        available_at=available_at,mode=base.mode,values=values,qc=upstream,provenance=prov)
