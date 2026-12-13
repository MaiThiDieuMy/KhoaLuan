"""Versioned seven-target/60-lead forecast exchange contract.

Research/shadow contract only: importing it never changes production routing.
Values are preserved; invalid physics is flagged, never silently clipped.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
from typing import Mapping
from types import MappingProxyType

import numpy as np

VERSION='surface_forecast_15d_v1'
TARGETS=('2t','2d','10u','10v','tp','ssr','str')
UNITS=('K','K','m s-1','m s-1','mm','J m-2','J m-2')
LATITUDE=(14.75,14.5,14.25,14.,13.75,13.5)
LONGITUDE=(108.75,109.,109.25)
LEADS=tuple(range(6,361,6))
SHAPE=(60,7,6,3)
INSTANT=frozenset(TARGETS[:4])
MISSING=1
NONFINITE=2
NEGATIVE_RAIN=4
NEGATIVE_SSR=8
DEWPOINT_ABOVE_T=16
UPSTREAM_QC=32
ALL_FLAGS=MISSING|NONFINITE|NEGATIVE_RAIN|NEGATIVE_SSR|DEWPOINT_ABOVE_T|UPSTREAM_QC


def utc(value:datetime,label='timestamp')->datetime:
    if not isinstance(value,datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(label+' must be timezone-aware')
    return value.astimezone(timezone.utc)


def interval(issue_time:datetime,lead:int,target:str):
    if lead not in LEADS or target not in TARGETS:raise ValueError('Unsupported lead/target')
    valid=utc(issue_time)+timedelta(hours=lead)
    return (valid,valid) if target in INSTANT else (valid-timedelta(hours=6),valid)


def qc_flags(values):
    a=np.asarray(values)
    if a.shape!=SHAPE:raise ValueError('Required shape [60,7,6,3]')
    q=np.zeros(SHAPE,dtype=np.uint16)
    q[~np.isfinite(a)] |= MISSING|NONFINITE
    q[:,4][a[:,4]<0] |= NEGATIVE_RAIN
    q[:,5][a[:,5]<0] |= NEGATIVE_SSR
    q[:,1][a[:,1]>a[:,0]] |= DEWPOINT_ABOVE_T
    return q


def valid_hash(value):
    return isinstance(value,str) and len(value)==64 and all(c in '0123456789abcdef' for c in value)


@dataclass(frozen=True)
class Provenance:
    source: str
    source_version: str
    model_version: str
    input_hashes: Mapping[str,str]
    generation_receipt_sha256: str | None = None
    initial_state_source: str | None = None
    independent_ai: bool = False

    def __post_init__(self):
        object.__setattr__(self,'input_hashes',MappingProxyType(dict(self.input_hashes)))

    def validate(self):
        for value in [self.source,self.source_version,self.model_version]:
            if not isinstance(value,str) or not value.strip():raise ValueError('Source/version required')
        if not self.input_hashes or not all(isinstance(k,str) and k and valid_hash(v) for k,v in self.input_hashes.items()):
            raise ValueError('Input SHA256 evidence required')
        if self.generation_receipt_sha256 is not None and not valid_hash(self.generation_receipt_sha256):
            raise ValueError('Invalid generation receipt SHA256')
        if self.independent_ai and self.initial_state_source is None:raise ValueError('Independent AI initial state source required')


@dataclass(frozen=True)
class ForecastCube:
    run_id: str
    issue_time: datetime
    produced_at: datetime
    available_at: datetime | None
    mode: str
    values: np.ndarray
    qc: np.ndarray
    provenance: Provenance
    targets: tuple[str,...] = TARGETS
    units: tuple[str,...] = UNITS
    latitude: tuple[float,...] = LATITUDE
    longitude: tuple[float,...] = LONGITUDE
    leads: tuple[int,...] = LEADS

    @classmethod
    def create(cls,*,values,qc=None,**metadata):
        a=np.array(values,dtype=np.float64,copy=True)
        flags=qc_flags(a)
        if qc is not None:
            original=np.asarray(qc)
            if original.shape!=SHAPE or original.dtype.kind not in 'iu' or np.any(original<0) or np.any(original>ALL_FLAGS):
                raise ValueError('QC integer shape/flags')
            flags |= original.astype(np.uint16)
        # Defensive copies stop callers changing a sealed exchange after validation.
        a.setflags(write=False);flags.setflags(write=False)
        cube=cls(values=a,qc=flags,**metadata);cube.validate();return cube

    def validate(self,require_usable=False):
        if not isinstance(self.run_id,str) or not self.run_id.strip():raise ValueError('Run identity required')
        issue=utc(self.issue_time,'issue_time');produced=utc(self.produced_at,'produced_at')
        if issue.hour%6 or issue.minute or issue.second or issue.microsecond:raise ValueError('Issue must align to UTC six-hour origin')
        if produced<issue:raise ValueError('Forecast produced before origin')
        if self.mode not in {'retrospective','shadow','operational'}:raise ValueError('Unknown forecast mode')
        if self.available_at is not None:
            available=utc(self.available_at,'available_at')
            if available<produced:raise ValueError('Forecast available before production')
        elif self.mode in {'shadow','operational'}:raise ValueError('Actual available_at required outside retrospective mode')
        if (tuple(self.targets),tuple(self.units),tuple(self.latitude),tuple(self.longitude),tuple(self.leads)) != (TARGETS,UNITS,LATITUDE,LONGITUDE,LEADS):
            raise ValueError('Exact target/unit/grid/60-lead contract mismatch')
        a=np.asarray(self.values);q=np.asarray(self.qc)
        if a.shape!=SHAPE or a.dtype.kind not in 'fi' or q.shape!=SHAPE or q.dtype.kind not in 'iu':raise ValueError('Value/QC layout')
        if np.any(q<0) or np.any(q>ALL_FLAGS):raise ValueError('Unsupported QC flags')
        required=qc_flags(a)
        if np.any((q&required)!=required):raise ValueError('Invalid values without required QC')
        self.provenance.validate()
        if require_usable and np.any(q):raise ValueError('Forecast contains unavailable/QC-rejected cells')
        return self

    def summary(self):
        self.validate()
        n=int(np.count_nonzero(self.qc))
        return dict(contract=VERSION,run_id=self.run_id,leads=60,horizon_hours=360,targets=list(TARGETS),
            grid_points=18,total_values=7560,usable_values=7560-n,qc_flagged_values=n,
            status='complete' if n==0 else 'partial',mode=self.mode,
            operational_approval=False,warning_skill_approval=False)

    def rows(self):
        self.validate()
        issue=utc(self.issue_time)
        for li,lead in enumerate(LEADS):
            for ci,target in enumerate(TARGETS):
                start,end=interval(issue,lead,target)
                for yi,lat in enumerate(LATITUDE):
                    for xi,lon in enumerate(LONGITUDE):
                        value=float(self.values[li,ci,yi,xi]);flag=int(self.qc[li,ci,yi,xi])
                        yield dict(run_id=self.run_id,issue_time=issue.isoformat(),lead_hours=lead,target=target,
                            valid_time=end.isoformat(),interval_start=start.isoformat(),interval_end=end.isoformat(),
                            latitude=lat,longitude=lon,value=value if np.isfinite(value) else None,unit=UNITS[ci],
                            qc=flag,usable=flag==0,source=self.provenance.source,model_version=self.provenance.model_version)

    def document(self):
        self.validate()
        a=self.values.astype(object);a[~np.isfinite(self.values)]=None
        return dict(contract=VERSION,run_id=self.run_id,issue_time=utc(self.issue_time).isoformat(),
            produced_at=utc(self.produced_at).isoformat(),available_at=utc(self.available_at).isoformat() if self.available_at else None,
            mode=self.mode,targets=list(self.targets),units=list(self.units),latitude=list(self.latitude),longitude=list(self.longitude),
            leads=list(self.leads),values=a.tolist(),qc=self.qc.tolist(),provenance=dict(
                source=self.provenance.source,source_version=self.provenance.source_version,model_version=self.provenance.model_version,
                input_hashes=dict(self.provenance.input_hashes),generation_receipt_sha256=self.provenance.generation_receipt_sha256,
                initial_state_source=self.provenance.initial_state_source,independent_ai=self.provenance.independent_ai))

    @classmethod
    def from_document(cls,doc):
        if doc.get('contract')!=VERSION:raise ValueError('Forecast contract version mismatch')
        a=np.asarray(doc['values'],dtype=np.float64);q=np.asarray(doc['qc'])
        a.setflags(write=False);q.setflags(write=False)
        cube=cls(run_id=doc['run_id'],issue_time=datetime.fromisoformat(doc['issue_time']),
            produced_at=datetime.fromisoformat(doc['produced_at']),available_at=datetime.fromisoformat(doc['available_at']) if doc['available_at'] else None,
            mode=doc['mode'],values=a,qc=q,provenance=Provenance(**doc['provenance']),
            targets=tuple(doc['targets']),units=tuple(doc['units']),latitude=tuple(doc['latitude']),longitude=tuple(doc['longitude']),leads=tuple(doc['leads']))
        cube.validate();return cube

    def sha256(self):
        return hashlib.sha256(json.dumps(self.document(),sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
