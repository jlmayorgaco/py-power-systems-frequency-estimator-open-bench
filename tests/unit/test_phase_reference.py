"""Independent analytic controls for the local reference protocol."""

from dataclasses import replace
import math

import pytest

from openfreqbench.application.reference import (
    PhaseSample,
    RecordKind,
    ReferenceProtocol,
    ReferenceSample,
    score_reference,
)

PROTOCOL = ReferenceProtocol(
    nominal_hz=50,
    report_rate_hz=50,
    reference_rate_hz=50,
    kind=RecordKind.SIMULATED,
    phase_source="phase-A",
    reference_source="analytic-frequency",
    time_base="trigger-1",
    uncertainty_mhz=0.0,
)
STEP_NS = 20_000_000
TOLERANCE_MHZ = 1e-9


@pytest.mark.parametrize(
    ("nominal", "fps", "ref_rate", "offset_ns"),
    [(50, 50, 25, 3_000_000), (60, 60, 120, 0), (60, 30, 50, 1_000_000)],
)
@pytest.mark.parametrize("ramp", [-2.0, 0.0, 2.0])
def test_wrapped_phase_against_analytic_frequency(
    nominal: int,
    fps: int,
    ref_rate: int,
    offset_ns: int,
    ramp: float,
) -> None:
    protocol = replace(
        PROTOCOL,
        nominal_hz=nominal,
        report_rate_hz=fps,
        reference_rate_hz=ref_rate,
    )
    epoch = 1_700_000_000_000_000_001
    phase = []
    for i in range(fps + 1):
        t = i / fps
        angle = 179 + 360 * (0.25 * t + ramp * t**2 / 2)
        phase.append(PhaseSample(epoch + round(t * 1e9), (angle + 180) % 360 - 180))
    assert any(p.angle_deg < 0 for p in phase)
    # Independent clock, analytic frequency, no differencing the phase fixture.
    reference = [
        ReferenceSample(
            epoch + offset_ns + round(i * 1e9 / ref_rate),
            nominal + 0.25 + ramp * (offset_ns / 1e9 + i / ref_rate),
        )
        for i in range(ref_rate + 1)
    ]
    summary = score_reference(phase, reference, protocol)
    assert summary["pairs"] == fps - 4
    assert summary["interpolated_pairs"] == (0 if ref_rate == 2 * fps else fps - 4)
    for name, age in (("increment", 500 / fps), ("slope5", 2500 / fps)):
        method = summary["methods"][name]
        assert method["count"] == summary["pairs"]
        assert method["measurement_age_ms"] == pytest.approx(age)
        assert method["rms_mhz"] < TOLERANCE_MHZ


def test_step_distinguishes_the_two_methods_and_reference_is_scoring_only() -> None:
    phase = [
        PhaseSample(i * STEP_NS, angle)
        for i, angle in enumerate([0, 0, 0, 7.2, 7.2, 7.2])
    ]
    reference = [ReferenceSample(i * STEP_NS, 50.0) for i in range(6)]
    original = score_reference(phase, reference, PROTOCOL)
    shifted = score_reference(
        phase,
        [replace(r, frequency_hz=50.01) for r in reference],
        PROTOCOL,
    )
    original_methods = original.pop("methods")
    shifted_methods = shifted.pop("methods")
    assert original == shifted
    for name, bias in (("increment", 1000), ("slope5", 300)):
        assert original_methods[name]["bias_mhz"] == pytest.approx(bias)
        assert shifted_methods[name]["bias_mhz"] == pytest.approx(bias - 10)


def test_nonuniform_signed_errors_on_exact_midpoints() -> None:
    phase = [PhaseSample(i * STEP_NS, 0) for i in range(8)]
    reference = [
        ReferenceSample(50_000_000 + i * STEP_NS, hz)
        for i, hz in enumerate([49.999, 50.002, 49.996])
    ]
    summary = score_reference(phase, reference, PROTOCOL)
    assert summary["pairs"] == 3 and summary["interpolated_pairs"] == 0
    for method in summary["methods"].values():
        # +1, -2 and +4 mHz. The absolute P95 is 90% of the way from 2 to 4.
        assert method["bias_mhz"] == pytest.approx(1)
        assert method["mae_mhz"] == pytest.approx(7 / 3)
        assert method["rms_mhz"] == pytest.approx(math.sqrt(7))
        assert method["p95_abs_mhz"] == pytest.approx(3.8)


def test_disjoint_exclusions_account_for_every_physical_midpoint() -> None:
    phase = [PhaseSample(i * STEP_NS, 0) for i in range(20) if i != 6]
    reference = [ReferenceSample(i * STEP_NS, 50) for i in range(3, 17) if i != 12]
    summary = score_reference(phase, reference, PROTOCOL)
    assert summary["missing_frames"] == summary["missing_reference_frames"] == 1
    assert summary["boundary_midpoints"] == 4
    assert summary["phase_gap_excluded_midpoints"] == 6
    assert summary["outside_reference_midpoints"] == 2
    assert summary["reference_gap_excluded_midpoints"] == 2
    assert summary["pairs"] == summary["interpolated_pairs"] == 5


@pytest.mark.parametrize("source", ["phase", "reference"])
@pytest.mark.parametrize("stamp", [0, STEP_NS, 2 * STEP_NS + 1, -1])
def test_reject_invalid_timing_in_either_stream(source: str, stamp: int) -> None:
    phase = [PhaseSample(i * STEP_NS, 0) for i in range(8)]
    reference = [ReferenceSample(i * STEP_NS, 50) for i in range(8)]
    if source == "phase":
        phase[2] = PhaseSample(stamp, 0)
    else:
        reference[2] = ReferenceSample(stamp, 50)
    with pytest.raises(ValueError, match=f"{source.title()} row 4"):
        score_reference(phase, reference, PROTOCOL)


@pytest.mark.parametrize("indices", [(0, 1), (2, 4), (3, 4)])
def test_no_extrapolation_or_interpolation_across_missing_reports(
    indices: tuple[int, int],
) -> None:
    phase = [PhaseSample(i * STEP_NS, 0) for i in range(6)]
    reference = [ReferenceSample(i * STEP_NS, 50) for i in indices]
    with pytest.raises(ValueError, match="No common midpoint"):
        score_reference(phase, reference, PROTOCOL)


def test_reject_ambiguous_phase_and_short_support() -> None:
    phase = [PhaseSample(i * STEP_NS, 0) for i in range(5)]
    reference = [ReferenceSample(i * STEP_NS, 50) for i in range(6)]
    with pytest.raises(ValueError, match="six phase reports"):
        score_reference(phase, reference, PROTOCOL)
    phase.append(PhaseSample(5 * STEP_NS, 180))
    with pytest.raises(ValueError, match="half-turn"):
        score_reference(phase, reference, PROTOCOL)
    with pytest.raises(ValueError, match="Identical numeric"):
        score_reference(
            [PhaseSample(p.time_ns, 50) for p in phase],
            reference,
            PROTOCOL,
        )
