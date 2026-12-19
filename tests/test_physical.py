from dataclasses import replace

import numpy as np
import pytest

from openfreqbench.io.physical import (
    Domain,
    PhysicalMetadata,
    PhysicalRecord,
    ReferenceKind,
    comparison_kind,
    load_record,
    save_record,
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
