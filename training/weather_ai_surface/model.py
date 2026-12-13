"""Past-only temporal and existing-18-grid features + matched TCN controls.

One fixed architecture: same parameter count for own/neighbor, all history L.
Frozen Phase3 models are untouched. New controls require separate Kaggle fits.
"""
from __future__ import annotations
from dataclasses import dataclass
import hashlib
import json

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from training.weather_ai_phase3 import model as frozen

VERSION='surface18_causal_neighbor_tcn_v1'
CHANNELS=frozen.CHANNELS
LAT=frozen.LAT
LON=frozen.LON


def adjacency():
    """Exact orthogonal .25-degree neighbors, no wrap/padding/regrid/sea labels."""
    result=np.zeros((18,18),dtype=np.float64)
    for y in range(6):
        for x in range(3):
            for dy,dx in [(-1,0),(1,0),(0,-1),(0,1)]:
                yy,xx=y+dy,x+dx
                if 0<=yy<6 and 0<=xx<3:result[y*3+x,yy*3+xx]=1
    return result


def graph_fingerprint():
    return hashlib.sha256(adjacency().astype('<f8').tobytes()).hexdigest()


def neighbor_mean(values):
    a=np.asarray(values)
    if a.shape[-2:]!=(6,3) or not np.isfinite(a).all():raise ValueError('Complete finite 18-grid input required')
    graph=adjacency();weight=graph/graph.sum(axis=1,keepdims=True)
    return (a.reshape(*a.shape[:-2],18)@weight.T).reshape(a.shape)


@dataclass(frozen=True)
class History:
    values: np.ndarray
    valid_hours: np.ndarray
    origin_hour: int
    source: str
    latitude: tuple
    longitude: tuple
    channels: tuple


def history(states,valid_hours,qc,origin_hour,L,*,source='ERA5_final',channels=CHANNELS,latitude=LAT,longitude=LON):
    """X-only adapter: no target statistics or post-origin values are accessed."""
    if L not in [4,8,28] or not isinstance(origin_hour,(int,np.integer)) or origin_hour%6:raise ValueError('L/origin contract')
    if tuple(channels)!=CHANNELS or tuple(latitude)!=tuple(LAT) or tuple(longitude)!=tuple(LON):raise ValueError('Exact channels/grid required')
    if source!='ERA5_final':raise ValueError('Research adapter requires registered ERA5 surface source')
    axis=np.asarray(valid_hours)
    if axis.dtype.kind not in 'iu' or axis.ndim!=1 or np.any(np.diff(axis)<=0):raise ValueError('Unique ordered UTC hour indices required')
    expected=origin_hour-np.arange(L-1,-1,-1,dtype=np.int64)*6
    ix=np.searchsorted(axis,expected)
    if np.any(ix>=len(axis)) or not np.array_equal(axis[ix],expected):raise ValueError('History gap; no interpolation/imputation')
    if np.shape(states)!=(len(axis),7,6,3) or np.shape(qc)!=np.shape(states):raise ValueError('State/QC shape')
    x=np.array(states[ix],dtype=np.float64,copy=True)
    if np.any(qc[ix]) or not np.isfinite(x).all():raise ValueError('Invalid past history QC')
    x.setflags(write=False);expected.setflags(write=False)
    return History(x,expected,int(origin_hour),source,tuple(latitude),tuple(longitude),tuple(channels))


def tabular_features(sample:History,*,spatial=True):
    """Lag/mean/min/max/std + neighbor controls on fixed-order, past-only slots.

    Own control keeps neighbor feature slots inactive (zeros in feature space),
    explicitly described by the feature contract; never zero observations.
    """
    x=sample.values;L=len(x)
    own=x[::-1].transpose(2,3,0,1).reshape(18,-1)
    pools=[x.mean(0),x.min(0),x.max(0),x.std(0,ddof=0)]
    roll=np.stack(pools,axis=1).transpose(2,3,1,0).reshape(18,-1)
    n=neighbor_mean(x);neighbor=n[::-1].transpose(2,3,0,1).reshape(18,-1)
    if not spatial:neighbor=np.zeros_like(neighbor)
    result=np.concatenate([own,roll,neighbor],axis=1)
    names=[f'{c}_lag_{k*6}h' for k in range(L) for c in CHANNELS]
    names += [f'{c}_history_{stat}' for stat in ['mean','min','max','std'] for c in CHANNELS]
    names += [f'{c}_neighbor_lag_{k*6}h' for k in range(L) for c in CHANNELS]
    return result,dict(version=VERSION,L=L,feature_names=names,shape=list(result.shape),
        spatial=spatial,inactive_slots='neighbor_lags zero feature slots when own control',
        graph_sha256=graph_fingerprint(),origin_hour=sample.origin_hour,
        latest_information_hour=int(sample.valid_hours[-1]),future_meteorological_features=False,
        normalization='not applied; fit any subsequent scaler on train only')


class SurfaceTCN(frozen.ForecastTCN):
    def __init__(self,architecture,mean,scale):
        if architecture.get('spatial') not in [False,True]:raise ValueError('Explicit spatial control required')
        super().__init__(architecture,mean,scale)
        self.spatial=architecture['spatial']
        graph=adjacency();self.register_buffer('neighbor_weights',torch.tensor(graph/graph.sum(1,keepdims=True),dtype=torch.float32))
        layers=[];inputs=18  # own 7 + neighbor 7 + known calendar 4
        for dilation in architecture['dilations']:
            layers.append(frozen.ResidualBlock(inputs,architecture['width'],architecture['kernel_size'],dilation,architecture['dropout']))
            inputs=architecture['width']
        self.encoder=nn.Sequential(*layers)

    def forward(self,physical,past_calendar,future_context):
        b,l=physical.shape[:2]
        if physical.shape!=(b,self.architecture['L'],7,6,3) or past_calendar.shape!=(b,l,4) or future_context.shape!=(b,60,18,8):raise ValueError('Tensor contract')
        normalized=(physical-self.mean[None,None,:,None,None])/self.scale[None,None,:,None,None]
        own=normalized.reshape(b,l,7,18)
        neighbors=torch.matmul(own,self.neighbor_weights.T) if self.spatial else torch.zeros_like(own)
        features=torch.cat([own,neighbors],dim=2).permute(0,3,2,1).reshape(b*18,14,l)
        cal=past_calendar[:,None].expand(b,18,l,4).reshape(b*18,l,4).transpose(1,2)
        h=self.encoder(torch.cat([features,cal],dim=1))[:,:,-1].reshape(b,18,-1)
        raw=self.decoder(torch.cat([h[:,None].expand(-1,60,-1,-1),future_context],dim=-1))
        pieces=[F.softplus(raw[...,c])*self.scale[c] if c in (4,5) else raw[...,c]*self.scale[c]+self.mean[c] for c in range(7)]
        return torch.stack(pieces,dim=2).reshape(b,60,7,6,3)


def candidates():
    return [dict(trial_id=f'L{L}_'+('neighbor' if spatial else 'own'),L=L,spatial=spatial,width=32,
        dilations=[1,2,4],kernel_size=3,dropout=.1,decoder_width=64,loss='scaled_huber')
        for L in [4,8,28] for spatial in [False,True]]


def feature_contract():
    return dict(version=VERSION,channels=list(CHANNELS),latitude=LAT.tolist(),longitude=LON.tolist(),
        graph_sha256=graph_fingerprint(),neighbors='orthogonal, excludes own cell, row-normalized mean, no wrap',
        time='oldest to origin; 6h; instant first4 and complete previous6h last3',
        output_shape=[60,7,6,3],inactive_control='neighbor feature slots zero after normalization',
        parameter_control='same model shape/parameter count for all L and spatial flags',
        hypothesis='Local contemporary neighborhood states may improve forecasts beyond own-grid history; longer history may or may not help',
        source='existing ERA5 surface only; no upper-air/expanded domain/future forecasts')
