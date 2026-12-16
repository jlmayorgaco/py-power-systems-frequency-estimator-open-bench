"""Synthetic integrity checks independent of the candidate implementation."""

import pytest
from scripts.audit_hybrid import METHODS, OFFSETS, audit


def _record(noise, seed, offset):
    truth = 60 + offset
    return {
        "design_snr_db": noise,
        "offset_hz": offset,
        "true_frequency_hz": truth,
        "represented_time_s": 0.74995,
        "seed": seed,
        "methods": {
            m: {
                "valid": True,
                "frequency_hz": truth + err,
                "corrected_frequency_hz": truth + err,
            }
            for m, err in zip(METHODS, [0.5, -0.25, 0.5], strict=True)
        },
        "blend": {
            "valid": True,
            "frequency_hz": truth + 0.125,
            "weights": dict(zip(METHODS, [0.25, 0.5, 0.25], strict=True)),
        },
    }


def _fixture():
    bands = [10, 20, 30]
    return {
        "status": "completed",
        "calibration_records": [
            _record(snr, 951001 + i * 1000 + j, OFFSETS[j % 4])
            for i, snr in enumerate(bands)
            for j in range(32)
        ],
        "holdout_records": {
            str(snr): [
                _record(snr, 961001 + i * 1000 + j, OFFSETS[j % 4]) for j in range(32)
            ]
            for i, snr in enumerate(bands)
        },
        "summaries": {str(snr): {"gain_vs_best_raw": 0.5} for snr in bands},
    }


def test_paired_audit_recomputes_best_and_interval():
    result = audit(_fixture())
    assert result["passes"]
    assert result["bands"]["10"]["best"] == "SRF_PLL"
    assert result["bands"]["20"]["paired_percentile_95"] == [0.5, 0.5]


def test_duplicate_seed_and_invented_frequency_are_rejected():
    study = _fixture()
    row = study["holdout_records"]["10"][0]
    row["seed"] = 951001
    with pytest.raises(ValueError, match="seed"):
        audit(study)
    row["seed"] = 961001
    row["blend"]["frequency_hz"] = row["true_frequency_hz"]
    with pytest.raises(ValueError, match="Blend"):
        audit(study)
    study = _fixture()
    study["summaries"]["10"]["gain_vs_best_raw"] = 0.99999
    with pytest.raises(ValueError, match="gain"):
        audit(study)
