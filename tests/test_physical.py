from dataclasses import replace

import numpy as np
import pytest

from openfreqbench.io.physical import (
    Domain,
    PhysicalMetadata,
    PhysicalRecord,
    ReferenceKind,
    comparison_kind,
    frequency_report,
    load_record,
    save_record,
    score_frequency,
    validate,
)


def fixture(domain):
    measured = domain == Domain.MEASUREMENT
    phasor = domain in (Domain.PHASOR, Domain.PMU)
    channels = (
        ("A", "B", "C") if domain in (Domain.ABC, Domain.RECONSTRUCTED) else ("A",)
    )
    meta = PhysicalMetadata(
        domain=domain,
        unit="pu",
        phase_convention="cosine_abc",
        magnitude="rms" if phasor or measured else "instantaneous",
        pu_base=120.0,
        source_revision="fixture-v1",
        source_sha256="a" * 64,
        bus_id="bus-1",
        channels=channels,
        clock="seconds_from_start",
        nominal_hz=60.0,
        event_times_s=(0.002,),
        solver_step_s=None,
        output_cadence_s=0.001,
        resampling="none",
        uncertainty="exact fixture",
        origin="measured" if measured else "synthetic",
        reference_kind=ReferenceKind.ANALYTICAL,
        reference_source="analytic-v1",
        transformations=(
            ("phasor reconstruction",) if domain == Domain.RECONSTRUCTED else ()
        ),
    )
    t = np.arange(5, dtype=float) * 0.001
    values = np.ones((5, len(channels)), dtype=complex if phasor else float)
    return PhysicalRecord(
        meta,
        t,
        values,
        np.full(5, 60.0),
        np.ones(5, dtype=bool),
        t.copy(),
    )


@pytest.mark.parametrize("domain", list(Domain))
def test_roundtrip(domain, tmp_path):
    rec = fixture(domain)
    path = tmp_path / "record.npz"
    assert len(save_record(path, rec)) == 64
    loaded = load_record(path)
    assert loaded.metadata == rec.metadata
    np.testing.assert_array_equal(loaded.values, rec.values)
    assert comparison_kind(loaded) == "target_error"


def test_reject_shift_duplicate_and_circular_reference():
    r = fixture(Domain.ABC)
    with pytest.raises(ValueError):
        validate(replace(r, reference_time=r.time + 0.001))
    with pytest.raises(ValueError):
        validate(replace(r, time=np.array([0.0, 0.001, 0.001, 0.003, 0.004])))
    m = replace(
        r.metadata,
        reference_kind=ReferenceKind.INDEPENDENT,
        reference_from_estimated_phase=True,
    )
    with pytest.raises(ValueError):
        validate(replace(r, metadata=m))
    proxy = replace(m, reference_kind=ReferenceKind.PROXY)
    assert comparison_kind(replace(r, metadata=proxy)) == "agreement"


def test_reject_mixed_origin_and_missing_reference():
    r = fixture(Domain.ABC)
    with pytest.raises(ValueError):
        validate(replace(r, metadata=replace(r.metadata, origin="measured")))
    with pytest.raises(ValueError):
        validate(replace(r, reference=None))
    m = replace(r.metadata, reference_kind=ReferenceKind.ABSENT, reference_source=None)
    assert (
        comparison_kind(replace(r, metadata=m, reference=None, reference_time=None))
        == "none"
    )


def test_digest_detects_tamper(tmp_path):
    p = tmp_path / "r.npz"
    save_record(p, fixture(Domain.ANALYTICAL))
    with np.load(p) as f:
        arrays = {k: f[k] for k in f.files}
    arrays["values"][0, 0] += 1
    np.savez(p, **arrays)
    with pytest.raises(ValueError, match="digest"):
        load_record(p)


@pytest.mark.parametrize(
    ("dtype", "value", "target", "expected"),
    [
        (np.int8, 80, 60, 20),
        (np.int8, 120, -120, 240),
        (np.float16, 1000, 60, 940),
        (np.float32, 1e25, 0, 1e25),
        (np.float64, 1e308, 0, 1e308),
        (np.float64, 60, 60, 0),
    ],
)
def test_rmse_does_not_wrap_before_averaging(dtype, value, target, expected):
    r = replace(fixture(Domain.ABC), reference=np.full(5, target, dtype=dtype))
    result = score_frequency(
        r,
        r.time,
        np.full(5, value, dtype=dtype),
        comparison="target_error",
    )
    assert result["n"] == 5
    assert result["rmse_hz"] == pytest.approx(expected)


def test_nonrepresentable_difference_fails_explicitly():
    r = replace(fixture(Domain.ABC), reference=np.full(5, -1e308))
    with pytest.raises(ValueError, match="float64"):
        score_frequency(r, r.time, np.full(5, 1e308), comparison="target_error")


def test_provenance_round_trip_and_joint_mask(tmp_path):
    import json

    r = replace(
        fixture(Domain.RECONSTRUCTED),
        valid=np.array([False, True, True, True, True]),
    )
    save_record(tmp_path / "record.npz", r)
    r = load_record(tmp_path / "record.npz")
    y = np.array([0, 63, 56, np.nan, 0])
    mask = np.array([True, True, True, True, False])
    report = frequency_report(
        r,
        r.time,
        y,
        comparison="target_error",
        valid=mask,
        simulator_elapsed_s=0.7,
        estimator_elapsed_s=0.03,
    )
    saved = json.loads(json.dumps(report, allow_nan=False))
    assert saved["input"]["transformations"] == ["phasor reconstruction"]
    assert saved["input"]["domain"] == "reconstructed"
    assert saved["simulator_elapsed_s"] == 0.7
    assert saved["estimator_elapsed_s"] == 0.03
    assert saved["expected"] == 5 and saved["score"]["n"] == 2
    assert saved["score"]["rmse_hz"] == pytest.approx(np.sqrt(12.5))
    with pytest.raises(ValueError, match="unsupported"):
        frequency_report(r, r.time, y, comparison="accuracy")
    with pytest.raises(ValueError, match="mask"):
        score_frequency(
            r,
            r.time,
            y,
            comparison="target_error",
            valid=np.ma.array(mask),
        )
    with pytest.raises(ValueError, match="mask"):
        validate(replace(r, reference=np.ma.array(r.reference)))


@pytest.mark.parametrize("elapsed", [-1, True, np.nan, np.inf, 10**400, -(10**400)])
def test_physical_report_rejects_invalid_wall_time(elapsed):
    r = fixture(Domain.ABC)
    with pytest.raises(ValueError, match="Elapsed"):
        frequency_report(
            r,
            r.time,
            r.reference,
            comparison="target_error",
            simulator_elapsed_s=elapsed,
        )


@pytest.mark.parametrize("source", ["  ", "A" * 64, "a" * 64 + " "])
def test_independent_reference_requires_distinct_source(source):
    r = fixture(Domain.ABC)
    meta = replace(
        r.metadata,
        reference_kind=ReferenceKind.INDEPENDENT,
        reference_source=source,
    )
    with pytest.raises(ValueError):
        comparison_kind(replace(r, metadata=meta))


def test_fractions_of_one_tick_do_not_round_to_a_valid_clock():
    r = fixture(Domain.ABC)
    axis = np.arange(5) * 1e-8
    with pytest.raises(ValueError, match="cadence"):
        validate(replace(r, time=axis, reference_time=axis))


def test_lossy_integer_cast_cannot_turn_error_into_zero():
    r = replace(fixture(Domain.ABC), reference=np.full(5, 2**53))
    with pytest.raises(ValueError, match="exact"):
        score_frequency(r, r.time, np.full(5, 2**53 + 1), comparison="target_error")


def test_report_encodes_numpy_metadata_as_native_scalars():
    r = fixture(Domain.ABC)
    r = replace(r, metadata=replace(r.metadata, nominal_hz=np.float32(60.0)))
    result = frequency_report(r, r.time, r.reference, comparison="target_error")
    assert type(result["input"]["nominal_hz"]) is float
    assert result["estimator_elapsed_s"] is None
