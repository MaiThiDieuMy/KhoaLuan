"""Causal ERA5 intervals/windows/splits; synthetic data never uses forecasts."""
import json

import numpy as np
import pandas as pd
import pytest

from pipelines.weather import era5_state_dataset as ds


def raw_state_fixture(hours=18):
    records, values = [], []
    for t in range(1, hours + 1):
        for c in range(7):
            if c < 4 and t % 6:
                continue
            records.append([c, t if c < 4 else 0, t,
                            t if c < 4 else t - 1, t, 0, len(records) + 1, 0])
            values.append(np.full(18, (c + 1) * t, dtype=float))
    return np.array(records), np.array(values)


def test_exact_hour_and_grid_mapping():
    with pytest.raises(ValueError, match='exact hour'):
        ds.hour('2024-01-01T00:30:00Z')
    coords = [(a,b) for a in ds.LAT for b in ds.LON][::-1]
    order = ds.grid_order(np.array([a for a,b in coords]), np.array([b for a,b in coords]))
    assert order.tolist() == list(range(17, -1, -1))
    with pytest.raises(ValueError, match='Grid differs'):
        ds.grid_order(np.zeros(18), np.zeros(18))


def test_hourly_sum_units_signed_radiation_and_duplicate_lineage():
    records, values = raw_state_fixture()
    values[records[:,0] == 6] *= -1
    records = np.r_[records, records[:1]]
    values = np.r_[values, values[:1]]
    t, state, qc, lineage, primary, duplicates = ds.canonicalize(records, values)
    assert t.tolist() == [6,12,18]
    assert not qc.any()
    assert state[0,0,0,0] == 6
    assert state[0,4,0,0] == sum(5*h for h in range(1,7)) * 1000
    assert state[1,5,0,0] == sum(6*h for h in range(7,13))
    assert state[0,6,0,0] == -sum(7*h for h in range(1,7))
    assert duplicates == 1 and primary[-1] == 0
    assert records[lineage[0,4],2].tolist() == [1,2,3,4,5,6]


def test_missing_hour_does_not_sum_or_fill_zero():
    records, values = raw_state_fixture()
    keep = ~((records[:,0] == 4) & (records[:,2] == 3))
    t, state, qc, *_ = ds.canonicalize(records[keep], values[keep])
    assert np.isnan(state[0,4]).all()
    assert (qc[0,4] == ds.MISSING_INTERVAL).all()
    assert np.isfinite(state[1:,4]).all()


def test_nonfinite_one_cell_masks_full_required_window():
    records, values = raw_state_fixture(hours=60)
    values[np.flatnonzero((records[:,0] == 4) & (records[:,2] == 3))[0], 0] = np.nan
    t, state, qc, *_ = ds.canonicalize(records, values)
    assert qc[0,4,0,0] == ds.INVALID_VALUE
    assert np.isnan(state[0,4,0,0])
    assert np.isfinite(state[0,4,0,1])
    windows, _ = ds.make_windows(t, qc, 4, 1)
    assert not (windows.x_start_index == 0).any()


def test_conflicting_duplicate_fails_closed():
    records, values = raw_state_fixture()
    records = np.r_[records, records[:1]]
    values = np.r_[values, values[:1] + 1]
    with pytest.raises(ValueError, match='Conflicting decoded duplicate'):
        ds.canonicalize(records, values)


@pytest.mark.parametrize('l', ds.L_VALUES)
@pytest.mark.parametrize('h', ds.H_VALUES)
def test_windows_shapes_horizon_identity_and_no_gap(l,h):
    times = np.arange(ds.hour('2020-01-01'), ds.hour('2020-01-01')+200*6, 6)
    qc = np.zeros((200,7,6,3), dtype=np.uint8)
    windows, reasons = ds.make_windows(times, qc, l, h)
    assert len(windows) == 200-(l-1)-h
    assert len(windows) + sum(r['count'] for r in reasons) == 200
    assert not windows.sample_id.duplicated().any()
    assert (windows.origin_index-windows.x_start_index+1 == l).all()
    assert (windows.y_end_index-windows.y_start_index+1 == h).all()
    assert (windows.target_end_hour-windows.origin_hour == h*6).all()
    qc[100] = ds.MISSING_INTERVAL
    windows, reasons = ds.make_windows(times, qc, l, h)
    assert all(not r.x_start_index <= 100 <= r.y_end_index for r in windows.itertuples())
    assert len(windows) + sum(r['count'] for r in reasons) == 200
    with pytest.raises(ValueError, match='missing ticks'):
        ds.make_windows(np.delete(times,100), np.delete(qc,100,axis=0),l,h)


def test_fixed_purge_and_accumulation_label_support_disjoint():
    times = np.arange(ds.hour('2023-12-01'), ds.hour('2025-03-01'), 6)
    qc = np.zeros((len(times),7,6,3), dtype=np.uint8)
    state = np.ones(qc.shape)
    windows, reasons = ds.make_windows(times,qc,28,60)
    norm = {'L28_H60':ds.fit_normalization(state,windows)}
    checks, boundaries = ds.validate_windows(times,state,qc,windows,norm)
    assert all(checks.values())
    assert all(b['gap_hours'] == 6 for b in boundaries)
    assert ds.split_for_origin(ds.hour('2024-01-01')) is None
    assert ds.split_for_origin(ds.hour('2024-01-15T18:00Z')) is None
    assert ds.split_for_origin(ds.hour('2024-01-16')) == 'validation'
    assert ds.split_for_origin(ds.hour('2026-07-01')) is None
    # History is intentionally permitted to overlap, but future labels cannot.
    train = windows[windows.split.eq('train')]
    val = windows[windows.split.eq('validation')]
    assert train.target_end_hour.max() < val.origin_hour.min()


def test_normalization_unique_train_X_only_no_future_statistics():
    times = np.arange(ds.hour('2023-12-01'),ds.hour('2024-03-01'),6)
    qc = np.zeros((len(times),7,6,3), dtype=np.uint8)
    states = np.broadcast_to(np.arange(len(times))[:,None,None,None],qc.shape).astype(float).copy()
    windows,_ = ds.make_windows(times,qc,4,60)
    norm = ds.fit_normalization(states,windows)
    used = np.array(norm['state_indices'])
    assert times[used].max() < ds.hour('2024-01-01')
    assert norm['mean'] == [float(used.mean())]*7
    assert norm['value_count_per_channel'] == len(used)*18
    states[times>=ds.hour('2024-01-01')] = 1e9
    assert ds.fit_normalization(states,windows) == norm
    assert norm['scale'][0] > 0


def test_loader_materializes_exact_X_Y_and_train_scaler(tmp_path):
    times = np.arange(ds.hour('2020-01-01'),ds.hour('2020-02-01'),6)
    states = np.arange(len(times)*7*6*3,dtype=float).reshape(len(times),7,6,3)
    qc = np.zeros_like(states,dtype=np.uint8)
    windows,_ = ds.make_windows(times,qc,8,12)
    np.save(tmp_path/'states.npy',states)
    np.save(tmp_path/'valid_hour.npy',times)
    windows.to_parquet(tmp_path/'windows.parquet',index=False)
    norm=ds.fit_normalization(states,windows)
    (tmp_path/'normalization.json').write_text(json.dumps({'L8_H12':norm}))
    data=ds.StateDataset(tmp_path,8,12,'train')
    x,y=data.batch([0,len(data)-1])
    assert x.shape==(2,8,7,6,3) and y.shape==(2,12,7,6,3)
    assert np.array_equal(x[0],states[:8])
    assert np.array_equal(y[0],states[8:20])
    xn,yn=data.batch([0],normalize=True)
    assert np.allclose(xn[0,0,:,0,0],(states[0,:,0,0]-norm['mean'])/norm['scale'])


def test_sample_identity_cannot_cross_split():
    times=np.arange(ds.hour('2023-12-01'),ds.hour('2025-03-01'),6)
    state=np.ones((len(times),7,6,3))
    qc=np.zeros_like(state,dtype=np.uint8)
    windows,_=ds.make_windows(times,qc,4,1)
    norm={'L4_H1':ds.fit_normalization(state,windows)}
    windows.loc[0,'split']='test'
    with pytest.raises(ValueError,match='validation failed'):
        ds.validate_windows(times,state,qc,windows,norm)
