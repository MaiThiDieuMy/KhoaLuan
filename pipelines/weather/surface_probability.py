"""Seven-target quantile and rainfall probability exchange, no model fitting.

Incomplete forecasts remain unavailable. Three quantiles/optimization seeds are
never promoted into a full distribution or a heavy-rain warning approval.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Mapping
from types import MappingProxyType

import numpy as np
from pipelines.weather.surface_forecast import ForecastCube,SHAPE,TARGETS,valid_hash

VERSION='surface_probability_15d_v1'
ALPHAS=(.1,.5,.9)
THRESHOLDS=(.1,1.,5.,10.)


@dataclass(frozen=True)
class Calibration:
    method:str
    role:str
    source_model_version:str
    fit_cohort_sha256:str
    parameters_sha256:str
    evaluation_sha256:str|None=None
    status:str='EXPERIMENTAL'

    def validate(self):
        if self.method not in {'identity','platt','isotonic','quantile_conformal','empirical','other_frozen'}:raise ValueError('Unknown calibration method')
        if self.role not in {'train','calibration_fit','validation'}:raise ValueError('Calibration must not fit historical test')
        if not self.source_model_version or not valid_hash(self.fit_cohort_sha256) or not valid_hash(self.parameters_sha256):raise ValueError('Calibration model/cohort/parameter binding')
        if self.evaluation_sha256 is not None and not valid_hash(self.evaluation_sha256):raise ValueError('Invalid calibration evaluation hash')
        if self.status not in {'EXPERIMENTAL','NOT_AVAILABLE','VERIFIED_PARAMETERS_ONLY'}:raise ValueError('Unsupported calibration claim')


@dataclass(frozen=True)
class ProbabilityForecast:
    point:ForecastCube
    quantiles:np.ndarray                  # [60,7,6,3,3]; NaN = unavailable
    rain_occurrence:np.ndarray            # [60,6,3], P(Y>0), not P(Y>=.1)
    rain_exceedance:np.ndarray            # [60,6,3,4], P(Y>=q)
    conditional_positive_mean:np.ndarray # [60,6,3], E[Y|Y>0], mm/6h
    calibration:Mapping[str,Calibration]
    model_version:str
    raw_prediction_sha256:str
    uncertainty_flags:tuple[str,...]=('EXPERIMENTAL','NO_OPERATIONAL_WARNING_APPROVAL')

    @classmethod
    def create(cls,*,point,quantiles=None,rain_occurrence=None,rain_exceedance=None,conditional_positive_mean=None,
               calibration=None,model_version,raw_prediction_sha256,uncertainty_flags=('EXPERIMENTAL','NO_OPERATIONAL_WARNING_APPROVAL')):
        arrays=[]
        for value,shape in [(quantiles,(*SHAPE,3)),(rain_occurrence,(60,6,3)),(rain_exceedance,(60,6,3,4)),(conditional_positive_mean,(60,6,3))]:
            x=np.full(shape,np.nan) if value is None else np.array(value,dtype=np.float64,copy=True)
            if x.shape!=shape:raise ValueError('Probability/quantile tensor shape')
            x.setflags(write=False);arrays.append(x)
        result=cls(point,*arrays,MappingProxyType(dict(calibration or {})),model_version,raw_prediction_sha256,tuple(uncertainty_flags))
        result.validate();return result

    def validate(self):
        self.point.validate()
        if not self.model_version or not valid_hash(self.raw_prediction_sha256):raise ValueError('Probability model/raw prediction lineage')
        expected=[(*SHAPE,3),(60,6,3),(60,6,3,4),(60,6,3)]
        for a,shape in zip([self.quantiles,self.rain_occurrence,self.rain_exceedance,self.conditional_positive_mean],expected):
            if np.shape(a)!=shape or np.isinf(a).any():raise ValueError('Probability tensor shape/infinity')
        q=self.quantiles;complete=np.isfinite(q).all(axis=-1);partial=np.isfinite(q).any(axis=-1)&~complete
        if partial.any():raise ValueError('A quantile triplet must be complete or entirely unavailable')
        if np.any(np.diff(q,axis=-1)[complete]<0):raise ValueError('Crossing P10/P50/P90; no hidden sorting/projection')
        for c in [4,5]:
            if np.any(q[:,c][np.isfinite(q[:,c])]<0):raise ValueError('Nonnegative tp/SSR quantile support')
        for a in [self.rain_occurrence,self.rain_exceedance]:
            finite=a[np.isfinite(a)]
            if np.any((finite<0)|(finite>1)):raise ValueError('Probability outside [0,1]')
        p=self.rain_exceedance;whole=np.isfinite(p).all(-1)
        if np.any(np.isfinite(p).any(-1)&~whole) and 'PARTIAL_RAIN_ABSTENTION' not in self.uncertainty_flags:
            raise ValueError('Partial exceedances need explicit PARTIAL_RAIN_ABSTENTION flag')
        for j in range(4):
            for k in range(j+1,4):
                valid=np.isfinite(p[...,j])&np.isfinite(p[...,k])
                if np.any(p[...,j][valid]<p[...,k][valid]):raise ValueError('Incoherent exceedance probabilities; preserve raw bank separately')
        for j in range(4):
            joint=np.isfinite(p[...,j])&np.isfinite(self.rain_occurrence)
            if np.any(p[...,j][joint]>self.rain_occurrence[joint]):raise ValueError('P(Y>=.1) or higher threshold exceeds P(Y>0)')
        mu=self.conditional_positive_mean;finite=mu[np.isfinite(mu)]
        if np.any(finite<=0):raise ValueError('Positive conditional mean must be >0')
        # Every present product needs its own frozen calibration provenance.
        needed={f'quantile:{t}' for c,t in enumerate(TARGETS) if np.isfinite(q[:,c]).any()}
        if np.isfinite(self.rain_occurrence).any():needed.add('rain_occurrence_gt0')
        if np.isfinite(p).any():needed.add('rain_exceedance')
        if np.isfinite(mu).any():needed.add('rain_positive_mean')
        if needed-set(self.calibration):raise ValueError('Missing per-product calibration metadata')
        for name,record in self.calibration.items():record.validate()
        if 'NO_OPERATIONAL_WARNING_APPROVAL' not in self.uncertainty_flags:raise ValueError('Experimental products must disclose no warning approval')
        return self

    def summary(self):
        self.validate()
        q=np.isfinite(self.quantiles).all(-1)
        return dict(contract=VERSION,model_version=self.model_version,quantile_alphas=list(ALPHAS),rain_thresholds_mm_6h=list(THRESHOLDS),
            quantile_target_cells_available={t:int(q[:,c].sum()) for c,t in enumerate(TARGETS)},
            complete_all_seven_target_quantiles=bool(q.all()),rain_occurrence_definition='P(Y>0)',
            rain_occurrence_cells=int(np.isfinite(self.rain_occurrence).sum()),
            rain_exceedance_cells=int(np.isfinite(self.rain_exceedance).all(-1).sum()),
            rain_exceedance_available_by_threshold={str(q):int(np.isfinite(self.rain_exceedance[...,j]).sum()) for j,q in enumerate(THRESHOLDS)},
            conditional_mean_cells=int(np.isfinite(self.conditional_positive_mean).sum()),
            full_distribution_CRPS='NOT_AVAILABLE: finite quantiles and exceedances do not define complete CDF',
            uncertainty_flags=list(self.uncertainty_flags),warning_approval=False,operational_approval=False)
