"""Fail-closed initial-state adapter and isolated shadow forecast ledger.

No live source is configured or claimed ready. These boundaries accept an
approved source/registry supplied by an operator; they do not manufacture one.
    The opt-in coordinator below is separate from the production scheduler,
    storage tables and model releases.
"""
from __future__ import annotations
from dataclasses import dataclass,asdict
from datetime import datetime,timedelta,timezone
import hashlib
import json
from pathlib import Path
import os
import time
import uuid
from contextlib import contextmanager

import numpy as np
from pipelines.weather import surface_forecast as f


@dataclass(frozen=True)
class InitialStateApproval:
    source:str
    product_version:str
    adapter_version:str
    training_feature_contract_sha256:str
    compatibility_report_sha256:str
    delivery_report_sha256:str
    approved:bool=False

    def validate(self):
        if not all(isinstance(v,str) and v.strip() for v in [self.source,self.product_version,self.adapter_version]):raise ValueError('Source/product/adapter required')
        if not all(f.valid_hash(h) for h in [self.training_feature_contract_sha256,self.compatibility_report_sha256,self.delivery_report_sha256]):raise ValueError('Source compatibility/delivery hashes required')
        if self.source.lower() in {'era5_final','era5','era5t','tigge','gold','mos','future_forecast'}:
            raise ValueError('Retrospective/delayed/forecast source not a verified operational initial state')
        if self.approved is not True:raise ValueError('Initial-state source not approved')


@dataclass(frozen=True)
class InitialState:
    values:np.ndarray
    qc:np.ndarray
    valid_hours:np.ndarray
    available_hours:np.ndarray
    interval_start_hours:np.ndarray
    interval_end_hours:np.ndarray
    origin_hour:int
    runtime_cutoff_hour:float
    source_approval:InitialStateApproval
    payload_sha256:str


def initial_state(values,valid_hours,available_hours,qc,interval_start_hours,interval_end_hours,*,origin_time,
                  runtime_cutoff,approval:InitialStateApproval,payload_sha256,channels=f.TARGETS,
                  units=('K','K','m s-1','m s-1','mm/6h','J m-2/6h','J m-2/6h'),latitude=f.LATITUDE,longitude=f.LONGITUDE):
    approval.validate();origin=f.utc(origin_time,'state origin');cutoff=f.utc(runtime_cutoff,'runtime cutoff')
    if origin.hour%6 or origin.minute or origin.second or origin.microsecond or cutoff<origin:raise ValueError('Six-hour origin/cutoff alignment')
    if tuple(channels)!=f.TARGETS or tuple(units)!=('K','K','m s-1','m s-1','mm/6h','J m-2/6h','J m-2/6h') or tuple(latitude)!=f.LATITUDE or tuple(longitude)!=f.LONGITUDE:
        raise ValueError('Training-compatible exact channel/unit/grid contract required')
    if not f.valid_hash(payload_sha256):raise ValueError('Initial-state payload SHA256 required')
    x=np.array(values,dtype=np.float64,copy=True);h=np.asarray(valid_hours)
    if h.dtype.kind not in 'iu' or h.ndim!=1 or len(h) not in [4,8,28]:raise ValueError('L4/8/28 integral UTC hours required')
    L=len(h);shape=(L,7,6,3);expected=int(origin.timestamp()//3600)-np.arange(L-1,-1,-1,dtype=np.int64)*6
    if not np.array_equal(h,expected) or x.shape!=shape:raise ValueError('Complete exact past state history required')
    q=np.array(qc,copy=True);available=np.array(available_hours,dtype=np.float64,copy=True)
    starts=np.array(interval_start_hours,dtype=np.float64,copy=True);ends=np.array(interval_end_hours,dtype=np.float64,copy=True)
    if any(a.shape!=shape for a in [q,available,starts,ends]) or q.dtype.kind not in 'iu':raise ValueError('Per-record QC/availability/interval required')
    if np.any(q) or not np.isfinite(x).all() or not np.isfinite(available).all():raise ValueError('Missing/QC or unknown actual available_at')
    valid=np.broadcast_to(h[:,None,None,None],shape)
    expected_start=valid.copy();expected_start[:,4:]-=6
    if not np.array_equal(starts,expected_start) or not np.array_equal(ends,valid):raise ValueError('Incorrect instant/complete6h intervals')
    cutoff_hour=cutoff.timestamp()/3600
    if np.any(available>cutoff_hour) or np.any(available<valid):raise ValueError('Record not actually available by cutoff or impossible availability before valid time')
    if np.any(x[:,4:6]<0) or np.any(x[:,1]>x[:,0]):raise ValueError('Physical initial-state QC failed')
    # STR signed. No automatic clipping/filling or analysis substitution.
    arrays=[x,q,h.copy(),available,starts,ends]
    for a in arrays:a.setflags(write=False)
    return InitialState(*arrays,int(expected[-1]),cutoff_hour,approval,payload_sha256)


class ShadowLedger:
    """Content-addressed forecast persistence separate from production release DB.

    Caller chooses a new research directory. No overwrite; same run retry must
    be byte-identical. O_EXCL lease prevents concurrent job writes. Atomic hard
    link publication refuses existing targets (Windows and POSIX).
    """
    def __init__(self,directory):
        self.root=Path(directory).resolve()
        if self.root.name in {'weather','artifacts','runtime_releases'}:raise ValueError('Use a dedicated shadow ledger directory')

    @staticmethod
    def _key(run_id):
        if not isinstance(run_id,str) or not run_id:raise ValueError('Run identity required')
        return hashlib.sha256(run_id.encode()).hexdigest()

    def put(self,cube:f.ForecastCube):
        cube.validate()
        if cube.mode!='shadow':raise ValueError('Only shadow forecasts in this isolated ledger')
        self.root.mkdir(parents=True,exist_ok=True);key=self._key(cube.run_id);target=self.root/(key+'.json')
        content=json.dumps(cube.document(),sort_keys=True,separators=(',',':'),allow_nan=False).encode()
        if target.exists():
            if target.read_bytes()!=content:raise ValueError('Immutable run identity conflicts with existing forecast')
            return dict(status='IDEMPOTENT',path=str(target),sha256=hashlib.sha256(content).hexdigest())
        lock=self.root/(key+'.lock')
        with lock.open('x',encoding='utf-8') as stream:stream.write(str(os.getpid()))
        partial=self.root/(key+'.'+str(time.time_ns())+'.partial')
        try:
            with partial.open('xb') as stream:stream.write(content);stream.flush();os.fsync(stream.fileno())
            os.link(partial,target);partial.unlink()
            return dict(status='STORED_SHADOW_ONLY',path=str(target),sha256=hashlib.sha256(content).hexdigest())
        finally:lock.unlink()

    def get(self,run_id):
        target=self.root/(self._key(run_id)+'.json');doc=json.loads(target.read_text(encoding='utf-8'))
        cube=f.ForecastCube.from_document(doc)
        if cube.run_id!=run_id or cube.mode!='shadow':raise ValueError('Ledger identity/mode mismatch')
        return cube

    def monitor(self,run_id,*,at:datetime,max_delivery_age_hours:float):
        if max_delivery_age_hours<0:raise ValueError('Nonnegative monitoring SLA hours required')
        cube=self.get(run_id);now=f.utc(at);available=f.utc(cube.available_at)
        if now<available:raise ValueError('Monitoring before availability')
        age=(now-available).total_seconds()/3600
        return dict(**cube.summary(),delivery_age_hours=age,stale=age>max_delivery_age_hours,
            effective_last_valid_lead_hours=(f.utc(cube.issue_time)+timedelta(hours=360)-now).total_seconds()/3600,
            source=cube.provenance.source,forecast_sha256=cube.sha256(),monitoring_only=True,production_release=False)


def shadow_inference(state:InitialState,predictor,*,model_version,model_registry_sha256,feature_contract_sha256,
                     produced_at,available_at,run_id):
    """Injected predictor; actual model/source compatibility required before run.

    Not a scheduler daemon and never a production promotion. Forecast origin is
    the state timestamp; effective leads shrink by delivery latency explicitly.
    """
    state.source_approval.validate()
    if feature_contract_sha256!=state.source_approval.training_feature_contract_sha256 or not f.valid_hash(model_registry_sha256):raise ValueError('Model/source feature binding mismatch')
    produced=f.utc(produced_at);available=f.utc(available_at)
    if produced.timestamp()/3600<state.runtime_cutoff_hour or available<produced:raise ValueError('Inference publication chronology')
    result=predictor(state.values,state.valid_hours)
    provenance=f.Provenance(source=state.source_approval.source,source_version=state.source_approval.product_version,
        model_version=model_version,input_hashes=dict(initial_state=state.payload_sha256,model_registry=model_registry_sha256,
            feature_contract=feature_contract_sha256,source_compatibility=state.source_approval.compatibility_report_sha256,
            source_delivery=state.source_approval.delivery_report_sha256),independent_ai=True,initial_state_source=state.source_approval.source)
    return f.ForecastCube.create(run_id=run_id,issue_time=datetime.fromtimestamp(state.origin_hour*3600,timezone.utc),produced_at=produced,
        available_at=available,mode='shadow',values=result,provenance=provenance)


def _canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()


def _file_sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(2**20),b''):h.update(block)
    return h.hexdigest()


def _bound_file(root,record):
    name=record['path']
    if not isinstance(name,str) or '\\' in name or ':' in name or any(p in {'','.','..'} for p in name.split('/')):
        raise ValueError('Unsafe registry artifact path')
    path=(root/name).resolve()
    if not path.is_relative_to(root) or not path.is_file() or not f.valid_hash(record['sha256']) or _file_sha(path)!=record['sha256']:
        raise ValueError('Registry artifact hash/path mismatch')
    return path


@dataclass(frozen=True)
class ShadowRegistration:
    """Loaded only against a SHA supplied by the trusted caller, never discovery.

    Receipt hashes bind an operator-reviewed shadow acceptance; they are not an
    independent scientific signature or permission to promote to production.
    Loading JSON never imports model code or deserializes pickle.
    """
    model_version:str
    history_steps:int
    feature_contract_sha256:str
    source_approval:InitialStateApproval
    artifacts:tuple
    registry_sha256:str
    acceptance_sha256:str

    @classmethod
    def load(cls,path,*,expected_sha256):
        path=Path(path).resolve()
        if not f.valid_hash(expected_sha256) or _file_sha(path)!=expected_sha256:raise ValueError('Trusted registry SHA mismatch')
        doc=json.loads(path.read_text(encoding='utf-8'))
        if doc.get('schema')!='surface_shadow_registry_v1' or doc.get('scope')!='shadow' or doc.get('production_approval') is not False:
            raise ValueError('Explicit shadow-only registry required')
        if not isinstance(doc.get('model_version'),str) or not doc['model_version'].strip() or type(doc.get('history_steps')) is not int or doc['history_steps'] not in (4,8,28):
            raise ValueError('Model version and L4/8/28 required')
        feature=doc['feature_contract_sha256']
        if not f.valid_hash(feature):raise ValueError('Feature contract SHA required')
        approval=InitialStateApproval(**doc['source_approval']);approval.validate()
        if approval.training_feature_contract_sha256!=feature:raise ValueError('Source/model feature mismatch')
        root=path.parent
        if not isinstance(doc.get('artifacts'),dict) or not doc['artifacts']:raise ValueError('Model artifacts required')
        artifacts=tuple((name,str(_bound_file(root,record)),record['sha256']) for name,record in sorted(doc['artifacts'].items()))
        acceptance=_bound_file(root,doc['acceptance'])
        receipt=json.loads(acceptance.read_text(encoding='utf-8'))
        expected=dict(status='SHADOW_MODEL_ACCEPTED',scope='shadow',production_approval=False,
            model_version=doc['model_version'],history_steps=doc['history_steps'],feature_contract_sha256=feature,
            artifact_hashes={name:h for name,_,h in artifacts},source_approval_sha256=hashlib.sha256(_canonical(asdict(approval))).hexdigest())
        if any(receipt.get(k)!=v for k,v in expected.items()) or not isinstance(receipt.get('reviewer'),str) or not receipt['reviewer'].strip():
            raise ValueError('Shadow acceptance receipt binding mismatch')
        if receipt.get('selection_role') not in {'development','validation','prospective'}:
            raise ValueError('Historical test cannot approve model selection')
        if not f.valid_hash(receipt.get('evidence_sha256')):raise ValueError('Acceptance evidence hash required')
        return cls(doc['model_version'],doc['history_steps'],feature,approval,artifacts,expected_sha256,doc['acceptance']['sha256'])


@dataclass(frozen=True)
class ShadowSchedule:
    enabled:bool=False
    delivery_delay_minutes:int=0
    max_delivery_age_hours:float=0

    def origin(self,at):
        if type(self.enabled) is not bool or type(self.delivery_delay_minutes) is not int or not 0<=self.delivery_delay_minutes<360:
            raise ValueError('Explicit enable and delay in [0,360) minutes required')
        if not np.isfinite(self.max_delivery_age_hours) or self.max_delivery_age_hours<0:raise ValueError('Finite nonnegative monitoring age required')
        ready=f.utc(at)-timedelta(minutes=self.delivery_delay_minutes)
        return ready.replace(hour=(ready.hour//6)*6,minute=0,second=0,microsecond=0)


class ShadowCoordinator:
    """One opt-in scheduler tick; no daemon, network, DB or production changes.

    The host scheduler calls cycle. Source reader and native model loader are
    injected trusted implementations, not strings loaded from a registry. No
    genuine source/registry is supplied by this module. Failed attempts preserve
    sanitized events; a stored forecast is recovered without repeating inference.
    Locks are never stolen on age alone. Abrupt-process stale leases require
    operator liveness verification before removal; ordinary failures release only
    this coordinator's own lease. Recovery cannot create an operational approval.
    """
    def __init__(self,directory,ledger:ShadowLedger):
        self.root=Path(directory).resolve();self.ledger=ledger
        if self.root==ledger.root or self.root.is_relative_to(ledger.root) or ledger.root.is_relative_to(self.root):
            raise ValueError('Separate coordinator and forecast ledger directories required')

    @contextmanager
    def _lease(self,key):
        self.root.mkdir(parents=True,exist_ok=True)
        path=self.root/(key+'.lock')
        with path.open('x',encoding='utf-8') as stream:
            stream.write(json.dumps(dict(pid=os.getpid(),created_at=datetime.now(timezone.utc).isoformat())))
        try:yield
        finally:path.unlink()

    def _event(self,key,status,**details):
        # O_EXCL prevents overwrite, including retries. No provider error text,
        # credentials, source values or arbitrary exception repr are logged.
        event=self.root/(key+'.event.'+uuid.uuid4().hex+'.json')
        with event.open('x',encoding='utf-8') as stream:
            json.dump(dict(status=status,recorded_at_utc=datetime.now(timezone.utc).isoformat(),**details),stream,allow_nan=False)

    def _publish(self,path,record):
        content=_canonical(record)
        if path.exists():
            if path.read_bytes()!=content:raise ValueError('Immutable cycle receipt conflict')
            return
        partial=path.with_suffix('.'+uuid.uuid4().hex+'.partial')
        with partial.open('xb') as stream:stream.write(content);stream.flush();os.fsync(stream.fileno())
        os.link(partial,path);partial.unlink()

    def cycle(self,*,at,schedule:ShadowSchedule,registry_path,registry_sha256,source_reader,model_loader,clock=None):
        cutoff=f.utc(at);origin=schedule.origin(cutoff)
        if not schedule.enabled:return dict(status='DISABLED_NO_ACTION',production_release=False)
        registration=ShadowRegistration.load(registry_path,expected_sha256=registry_sha256)
        run_id='surface-shadow:'+str(int(origin.timestamp()//3600))+':'+registration.registry_sha256
        key=ShadowLedger._key(run_id);receipt_path=self.root/(key+'.receipt.json')
        clock=clock or (lambda:datetime.now(timezone.utc))
        with self._lease(key):
            self._event(key,'STARTED',run_id=run_id,cutoff=cutoff.isoformat(),registry_sha256=registry_sha256)
            try:
                target=self.ledger.root/(key+'.json')
                if target.exists():
                    cube=self.ledger.get(run_id)
                    cube.validate(require_usable=True)
                    if cube.issue_time!=origin or cube.provenance.model_version!=registration.model_version or cube.provenance.input_hashes.get('model_registry')!=registry_sha256:
                        raise ValueError('Recovery forecast binding mismatch')
                    if cube.provenance.source!=registration.source_approval.source or cube.provenance.input_hashes.get('feature_contract')!=registration.feature_contract_sha256:
                        raise ValueError('Recovery source/feature binding mismatch')
                    status='IDEMPOTENT' if receipt_path.exists() else 'RECOVERED_STORED_FORECAST'
                else:
                    if receipt_path.exists():raise ValueError('Missing forecast for completed receipt')
                    started=time.perf_counter()
                    supplied=source_reader(origin,cutoff,registration.history_steps)
                    if not isinstance(supplied,InitialState) or supplied.source_approval!=registration.source_approval:
                        raise ValueError('Unregistered initial-state source')
                    # Validate again: a directly constructed dataclass is not an
                    # accepted escape hatch around intervals/QC/availability.
                    state=initial_state(supplied.values,supplied.valid_hours,supplied.available_hours,supplied.qc,
                        supplied.interval_start_hours,supplied.interval_end_hours,origin_time=origin,runtime_cutoff=cutoff,
                        approval=supplied.source_approval,payload_sha256=supplied.payload_sha256)
                    if len(state.valid_hours)!=registration.history_steps:raise ValueError('Registered history length mismatch')
                    self._event(key,'STATE_VALIDATED',payload_sha256=state.payload_sha256,seconds=time.perf_counter()-started)
                    started=time.perf_counter()
                    predictor=model_loader(registration)
                    # Recheck after loader invocation, before any prediction.
                    ShadowRegistration.load(registry_path,expected_sha256=registry_sha256)
                    self._event(key,'MODEL_LOADED',seconds=time.perf_counter()-started)
                    started=time.perf_counter()
                    result=predictor(state.values,state.valid_hours)
                    ShadowRegistration.load(registry_path,expected_sha256=registry_sha256)
                    self._event(key,'PREDICTED',seconds=time.perf_counter()-started)
                    produced=f.utc(clock());available=f.utc(clock())
                    cube=shadow_inference(state,lambda *_:result,model_version=registration.model_version,
                        model_registry_sha256=registry_sha256,feature_contract_sha256=registration.feature_contract_sha256,
                        produced_at=produced,available_at=available,run_id=run_id)
                    cube.validate(require_usable=True)
                    self.ledger.put(cube);status='STORED_SHADOW_ONLY'
                    self._event(key,'FORECAST_STORED',forecast_sha256=cube.sha256())
                record=dict(status='COMPLETE_SHADOW_ONLY',run_id=run_id,origin=origin.isoformat(),model_version=registration.model_version,
                    registry_sha256=registry_sha256,acceptance_sha256=registration.acceptance_sha256,forecast_sha256=cube.sha256(),
                    produced_at=f.utc(cube.produced_at).isoformat(),available_at=f.utc(cube.available_at).isoformat(),production_release=False)
                self._publish(receipt_path,record)
                now=f.utc(clock())
                monitoring=self.ledger.monitor(run_id,at=now,max_delivery_age_hours=schedule.max_delivery_age_hours)
                self._event(key,'COMPLETE',outcome=status,forecast_sha256=cube.sha256(),monitor_at=now.isoformat(),stale=monitoring['stale'])
                return dict(status=status,receipt=record,monitoring=monitoring,production_release=False)
            except Exception as exc:
                self._event(key,'FAILED',error_type=type(exc).__name__,run_id=run_id)
                raise
