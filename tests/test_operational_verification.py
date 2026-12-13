from datetime import datetime, timezone
import json

import numpy as np
import pytest

from pipelines.research_completion import sha
from pipelines.weather.operational_verification import LAT, LON, TARGETS, UNITS, eligible, load_references, point_scores, probability_scores, utc


def test_publication_and_flux_interval_are_not_backdated():
    origin = utc('2026-11-27T00:00:00Z')
    publication = utc('2026-11-27T03:00:00Z')
    clock = utc('2026-11-27T07:00:00Z')
    assert eligible(origin, 6, '2t', publication, clock)
    assert not eligible(origin, 6, 'tp', publication, clock)
    assert not eligible(origin, 12, '2t', publication, clock)
    assert not eligible(origin, 6, '2t', utc('2026-11-27T08:00:00Z'), clock)


def test_missing_reference_never_produces_zero_error():
    result = point_scores(np.array([2., 4.]), np.array([np.nan, np.nan]), np.array([True, True]))
    assert result == {'N': 0, 'MAE': None, 'RMSE': None, 'Bias': None}
    result = point_scores(np.array([2., 4.]), np.array([1., 1.]), np.array([True, False]))
    assert result['N'] == 1 and result['Bias'] == 1


def test_missing_probabilities_and_undefined_event_denominators_stay_unknown():
    result = probability_scores(np.array([np.nan, .2]), np.array([1., 0.]))
    assert result['N'] == 1
    assert result['Brier'] == pytest.approx(.04)
    assert result['POD'] is None and result['FAR'] is None and result['CSI'] is None
    result = probability_scores(np.array([np.nan]), np.array([0.]))
    assert result['N'] == 0 and result['Brier'] is None
    with pytest.raises(ValueError, match='outside'):
        probability_scores(np.array([1.2]), np.array([0.]))


def test_reference_prepared_after_audit_clock_is_excluded(tmp_path):
    folder = tmp_path / 'states/2026-11-22/0005'
    folder.mkdir(parents=True)
    packet = folder / 'states.npz'
    np.savez(packet, values=np.ones((4, 7, 6, 3)), valid_hours=np.array([0, 6, 12, 18]), qc=np.zeros((4, 7, 6, 3), np.uint8))
    document = dict(schema='surface_learning_states_v1', day='2026-11-22', expver='0005', targets=TARGETS,
        units=UNITS, latitude=LAT, longitude=LON, states_sha256=sha(packet), prepared_at='2026-12-02T00:00:00Z')
    (folder / 'receipt.json').write_text(json.dumps(document))
    ref, paths, inventory = load_references(tmp_path, utc('2026-12-01T00:00:00Z'))
    assert not ref and not paths
    assert inventory[0]['status'] == 'NOT_AVAILABLE_AT_AUDIT_CLOCK'
    document['units'] = ['C'] * 7
    (folder / 'receipt.json').write_text(json.dumps(document))
    with pytest.raises(ValueError, match='unit contract'):
        load_references(tmp_path, utc('2026-12-03T00:00:00Z'))


def test_naive_clock_is_rejected():
    with pytest.raises(ValueError, match='Timezone'):
        utc('2026-12-02T00:00:00')


def test_input_pairs_preserve_raw_values_qc_exclusions_and_flux_interval(tmp_path):
    from pipelines.weather.operational_verification import input_state_pairs
    receipt=tmp_path/'receipt.json';receipt.write_text('{}')
    values=np.full((8,7,6,3),2.0);qc=np.zeros_like(values,dtype=np.uint8)
    reference=dict(values=np.ones((7,6,3)),qc=np.zeros((7,6,3),dtype=np.uint8),receipt=receipt)
    candidate=dict(values=values,qc=qc,valid_hours=np.arange(0,48,6))
    candidate['qc'][0,4,0,0]=1
    candidate['values'][0,4,0,1]=np.nan
    pairs=input_state_pairs(candidate,reference,index=0,channel=4,packet_id='research',origin='frozen',
        input_sha256='source',reference_edition='0005',primary=True)
    assert len(pairs)==18 and sum(r['common_qc_valid'] for r in pairs)==16
    assert pairs[0]['ifs_input_value']==2 and pairs[0]['ifs_minus_era5'] is None
    assert pairs[1]['ifs_input_value'] is None and pairs[1]['era5_reference_value']==1
    assert pairs[2]['ifs_minus_era5']==1
    assert all(r['interval_start_hour']==-6 and r['interval_end_hour']==0 for r in pairs)
    assert all(r['comparison_role']=='INPUT_SOURCE_DIFFERENCE_NOT_FORECAST_ERROR' for r in pairs)
    assert all(r['reference_receipt_sha256']==sha(receipt) for r in pairs)
