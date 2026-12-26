"""Adversarial checks for the research-v1 G3_E13 availability audit."""

from dataclasses import replace
import math
from pathlib import Path

import numpy as np
import pytest
from scripts import impulse323 as study

from openfreqbench.adapters.research_method import load_method
from openfreqbench.application.research import observations
from openfreqbench.application.research_types import FS_HZ, METHODS, SAMPLES, Trial
from openfreqbench.estimators.registry import EstimatorRegistry
from openfreqbench.metrics.research import score_trial

CANDIDATE = Path(__file__).resolve().parents[1] / "examples" / "raekf_candidate.py"
SCENARIO = "G3_E13_Impulsive_Outliers"


def trial():
    time, voltage, reference, digest = observations(SCENARIO, 41_000)
    return Trial(
        SCENARIO,
        41_000,
        digest,
        time,
        voltage,
        reference,
        np.tile(reference, (3, 1)),
        (None, None, None),
    )


def block_rows(first=41_000):
    row = study.trial_summary(trial())
    return [
        dict(row, seed=k, signal_sha256=f"{k:064x}") for k in range(first, first + 60)
    ]


def test_candidate_matches_registered_defaults_with_new_state_each_time():
    candidate = load_method(CANDIDATE)
    assert candidate.mode == "streaming"
    assert candidate.sha256 == study.METHOD
    t = np.arange(1000) / 10_000
    v = np.sin(2 * np.pi * 60 * t)
    v[[0, 370, 702]] += [8, -13, 10]
    model = EstimatorRegistry.build(
        "RAEKF",
        config=EstimatorRegistry.get("RAEKF").default_config(),
    )
    readings = [model.update(float(x), float(s)) for x, s in zip(v, t, strict=True)]
    expected = np.array([r.frequency_hz if r.valid else np.nan for r in readings])
    assert np.isnan(expected[:333]).all() and np.isfinite(expected[333:]).any()
    for _ in range(2):
        np.testing.assert_array_equal(candidate.predict(t, v, FS_HZ, 60), expected)
    with pytest.raises(ValueError):
        candidate.predict(t, v, FS_HZ, 50)
    with pytest.raises(ValueError):
        candidate.predict(t / 2, v, 20_000, 60)


@pytest.mark.parametrize(
    ("value", "category"),
    [
        (math.nextafter(40.0, -math.inf), "below_40"),
        (math.nextafter(80.0, math.inf), "above_80"),
        (math.inf, "nonfinite"),
        (-math.inf, "nonfinite"),
        (math.nan, "nonfinite"),
    ],
)
def test_outside_values_cannot_be_accepted(value, category):
    assert study.classify(value, False) == category
    with pytest.raises(ValueError):
        study.classify(value, True)


def test_band_is_closed_and_an_in_band_abstention_is_retained():
    for hz in (40, 60, 80):
        assert study.classify(hz, True) == "valid"
        assert study.classify(hz, False) == "other_invalid"


def test_replay_checks_causal_prefix_validity_and_values():
    record = trial()
    assert METHODS == ("Candidate", "ZeroCrossing", "EKF_Freq")
    ekf = EstimatorRegistry.build("EKF_Freq", config={"fs": 10_000.0})
    y = record.predictions[2]
    for i, (v, t) in enumerate(zip(record.voltage, record.time, strict=True)):
        out = ekf.update(float(v), float(t))
        y[i] = out.frequency_hz if out.valid else np.nan
    counts = study.replay(record)
    assert sum(counts.values()) == 15_000
    assert counts["valid"] == np.isfinite(y[5000:]).sum()
    # Independent scalar Joseph-form recursion, seed 41000, samples [5000, 20000).
    assert counts == {"valid": 11_881, "below_40": 2_853, "above_80": 266}
    # A mismatched mask before the score window matters for the replay too.
    y[0] = 60
    with pytest.raises(ValueError, match="replay"):
        study.replay(record)
    y[0] = np.nan
    index = 5000 + np.flatnonzero(np.isfinite(y[5000:]))[0]
    y[index] = np.nextafter(y[index], np.inf)
    with pytest.raises(ValueError, match="replay"):
        study.replay(record)


def test_conditioning_cannot_turn_into_a_paired_accuracy_claim():
    record = trial()
    y = record.predictions
    y[:, 4999] = 1e8
    y[0, 5000] += 3
    y[2, -1] -= 4
    y[0, -1] = y[1, 5001] = y[2, 5000] = np.nan
    record.reference[5002] = np.nan
    before = y.copy()
    r = study.trial_summary(record)
    assert r["expected"] == 15_000
    assert r["common"] == 14_996
    assert r["RAEKF"] == r["EKF_Freq"] == 14_998
    assert r["RAEKF_conditional_rmse_hz"] == pytest.approx(3 / math.sqrt(14_998))
    assert r["EKF_Freq_conditional_rmse_hz"] == pytest.approx(4 / math.sqrt(14_998))
    assert all(row["rmse_mhz"] == 0 for row in score_trial(record))
    np.testing.assert_array_equal(record.predictions, before)


@pytest.mark.parametrize("index", [0, 1, 2])
def test_failure_overrides_finite_predictions(index):
    reasons = [None, None, None]
    reasons[index] = "execution error"
    failed = replace(trial(), reasons=tuple(reasons))
    row = study.trial_summary(failed)
    assert row["common"] == 0
    assert row["failures"][index] == "execution error"
    for i, name in ((0, "RAEKF"), (2, "EKF_Freq")):
        assert row[name] == (0 if index == i else 15_000)
        assert (row[name + "_conditional_rmse_hz"] is None) == (index == i)


def test_wrong_scenario_layout_clock_or_mask_cannot_be_scored():
    record = trial()
    for malformed in (
        replace(record, scenario="G1_E2_Gaussian_Noise"),
        replace(record, predictions=record.predictions.T),
        replace(record, predictions=np.ma.array(record.predictions, mask=True)),
        replace(record, time=record.time + 1 / FS_HZ),
        replace(record, reasons=(None, None)),
    ):
        with pytest.raises(ValueError):
            study.trial_summary(malformed)


def test_every_trial_must_reach_95_percent_on_all_three_arms():
    rows = block_rows()
    # Only ZeroCrossing has gaps. Both marginal counts remain perfect.
    rows[-1]["common"] = 14_250
    assert study.summarize(rows)["eligible"] == 60
    rows[-1]["common"] -= 1
    result = study.summarize(rows)
    assert result["eligible"] == 59 and result["accuracy_contrast"] == "withheld"
    assert result["available_delta"] == 0
    assert tuple(result["ci95"]) == (0, 0)


def test_abstentions_keep_planned_denominator_and_paired_interval():
    rows = block_rows(8_123_700)
    for i, row in enumerate(rows):
        # First 20 paired effects are +1 and the other 40 are -1.
        k, name = (2, "EKF_Freq") if i < 20 else (0, "RAEKF")
        row[name] = row["common"] = 0
        row[name + "_conditional_rmse_hz"] = None
        row["failures"] = tuple(
            "no valid estimates" if j == k else None for j in range(3)
        )
    report = study.summarize(rows)
    assert report["expected"] == 900_000
    assert report["eligible"] == 0 and report["accuracy_contrast"] == "withheld"
    assert report["RAEKF"]["trials_with_any_estimate"] == 20
    assert report["EKF_Freq"]["valid"] == 600_000
    assert report["available_delta"] == pytest.approx(-1 / 3)
    # The 0.025 and 0.975 quantiles for the number of +1 draws are 13 and 27.
    assert report["ci95"] == pytest.approx(((2 * 13 - 60) / 60, (2 * 27 - 60) / 60))


def test_only_the_prescribed_splits_with_distinct_inputs_qualify():
    assert study.SEEDS == (41_000, 8_123_700)
    rows = block_rows()
    for change in (
        {"seed": 41_001},
        {"seed": 8_123_700},
        {"signal_sha256": rows[1]["signal_sha256"]},
        {"expected": SAMPLES},
        {"common": -1},
        {"EKF_Freq": 14_999},
        {"RAEKF": 15_001},
    ):
        with pytest.raises(ValueError):
            study.summarize([rows[0] | change, *rows[1:]])
    with pytest.raises(ValueError):
        study.summarize(rows[:-1])


@pytest.mark.parametrize(
    ("tamper", "message"),
    [
        ("mode", "candidate or split"),
        ("source", "candidate or split"),
        ("control", "controls changed"),
        ("mask", "controls changed"),
        ("identity", "Repeated observation"),
        ("manifest", "Manifest changed"),
    ],
)
def test_audit_rejects_mixed_studies_and_control_drift(monkeypatch, tamper, message):
    old, repeat, fresh = Path("old"), Path("repeat"), Path("fresh")
    digests = {old: study.ARCHIVE, repeat: "a" * 64, fresh: "b" * 64}
    first = {old: 41_000, repeat: 41_000, fresh: 8_123_700}
    base = trial()

    def verify(folder, *, expected_sha256):
        assert expected_sha256 == digests[folder]
        return expected_sha256, []

    def plan(path):
        return dict(
            seed=first[path.parent],
            trials=60,
            mode="offline" if tamper == "mode" else "streaming",
            method_sha256="0" * 64 if tamper == "source" else study.METHOD,
        )

    def observation(path, case, seed):
        folder = path.parent.parent
        assert case == SCENARIO and path.name == f"{case}-{seed}.npz"
        index = 41_000 if folder == fresh and tamper == "identity" else seed
        y = base.predictions.copy()
        if folder == old:
            # The candidate is allowed to change. The controls must match even before scoring.
            y[0] += 1
            if tamper == "control":
                y[1, 0] += 1
            if tamper == "mask":
                y[2, -1] = np.nan
        return replace(base, seed=seed, signal_sha256=f"{index:064x}", predictions=y)

    monkeypatch.setattr(study, "verify_benchmark", verify)
    monkeypatch.setattr(study, "_json", plan)
    monkeypatch.setattr(study, "_trial", observation)
    monkeypatch.setattr(study, "replay", lambda _: {"valid": 15_000})
    monkeypatch.setattr(
        study,
        "file_hash",
        lambda path: "c" * 64 if tamper == "manifest" else digests[path.parent],
    )
    with pytest.raises(ValueError, match=message):
        study.audit(old, [(repeat, digests[repeat]), (fresh, digests[fresh])])


def test_stored_evidence_recomputes_and_plot_keeps_missing_trial():
    import json
    import xml.etree.ElementTree as ET

    root = Path(__file__).resolve().parents[1] / "docs/next/evidencia"
    evidence = json.loads((root / "impulse323.json").read_text(encoding="utf-8"))
    assert evidence["archive_sha256"] == study.ARCHIVE
    hashes = []
    for seed in study.SEEDS:
        group = evidence[str(seed)]
        hashes.extend(r["signal_sha256"] for r in group["trials"])
        rebuilt = study.summarize(group["trials"])
        assert rebuilt["ci95"] == pytest.approx(group["summary"]["ci95"])
        assert rebuilt["accuracy_contrast"] == "withheld"
        assert rebuilt["eligible"] == 0
        assert rebuilt["available_delta"] == pytest.approx(
            group["summary"]["available_delta"],
        )
    assert len(set(hashes)) == 120
    svg = study.coverage_svg(evidence)
    assert svg == (root / "impulse323.svg").read_text(encoding="utf-8")
    plot = ET.fromstring(svg)
    assert len(plot.findall(".//{*}circle")) == 120
    assert len(plot.findall(".//{*}circle[@cy='385.00']")) == 1
