"""Scaled frequency floor and RMS start study (#341)."""

from __future__ import annotations

import math
from pathlib import Path
import shutil
import subprocess
from typing import Any

import numpy as np
import pytest
from scripts import capture279, kalman341 as study
from scripts.kalman212 import rms_amplitude

from openfreqbench.estimators.registry import EstimatorRegistry


def test_constants_are_the_registered_ones() -> None:
    study.check_protocol()
    cfg = capture279.json.loads(study.PROTOCOL.read_text(encoding="utf8"))
    data = cfg["input"]
    assert (data["fs_hz"], data["samples"]) == (study.FS, study.N)
    assert data["nominal_hz"] == list(study.NOMINALS)
    assert data["blocks_per_stratum"] == study.BLOCKS
    for text, split in (
        (data["draws"], study.CONFIRMATION),
        (data["development"], study.DEVELOPMENT),
        (data["stress_draws"], study.STRESS),
    ):
        assert f"[{split}, stratum, block]" in text
    assert cfg["options"]["filters"] == list(study.FILTERS)
    assert list(cfg["primary"]["arms"]) == list(study.PRIMARY)
    assert list(cfg["stress"]["conditions"]) == list(study.CONDITIONS)
    assert f"default_rng({study.BOOTSTRAP_SEED})" in cfg["statistics"]["paired_values"]
    earlier = {capture279.CONFIRMATION, capture279.DEVELOPMENT}
    assert not earlier & {study.CONFIRMATION, study.DEVELOPMENT, study.STRESS}


def test_protocol_lock_detects_an_edit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    copy = tmp_path / "p.json"
    text = study.PROTOCOL.read_text(encoding="utf8")
    copy.write_text(text.replace("at most 1 %", "at most 2 %"), encoding="utf8")
    monkeypatch.setattr(study, "PROTOCOL", copy)
    with pytest.raises(ValueError, match="protocol changed"):
        study.check_protocol()


def test_draws_fill_the_strata_and_the_offset_range() -> None:
    draws = [study.draw(study.DEVELOPMENT, s, b) for s in range(12) for b in range(9)]
    for i, d in enumerate(draws):
        assert math.floor((d.phase + math.pi) / (math.pi / 2)) == i // 27
        assert math.floor((d.peak - 0.65) / 0.2) == i // 9 % 3
        assert -2 <= d.offset < 2
    assert np.ptp([d.offset for d in draws]) > 3


def test_conditions_are_the_registered_ones() -> None:
    d = study.draw(study.DEVELOPMENT, 5, 0)
    n = np.arange(study.N)
    clean = d.peak * np.sin(d.phase + 2 * np.pi * (60 + d.offset) * n / study.FS)
    noise = d.peak / (100 * math.sqrt(2)) * d.normals
    v = {c: study.signal(d, 60, c) for c in ("tone", *study.CONDITIONS)}
    np.testing.assert_allclose(v["tone"], clean + noise, atol=1e-12)
    np.testing.assert_allclose(v["snr20"], clean + 10 * noise, atol=1e-12)
    np.testing.assert_allclose(v["dc"] - v["tone"], 0.1, atol=1e-12)
    np.testing.assert_allclose((v["sag"] - noise)[1000:], clean[1000:] / 2, atol=1e-12)
    np.testing.assert_allclose(v["sag"][:1000], v["tone"][:1000], atol=1e-12)
    assert not v["onset"][:300].any()
    np.testing.assert_allclose(v["onset"][300:], v["tone"][300:], atol=1e-12)
    third = np.abs(v["harmonic"] - v["tone"]).max() / d.peak
    assert third == pytest.approx(0.1, rel=1e-3)
    assert study.truth_hz(d, 60, "low") == 53 + d.offset / 2
    with pytest.raises(ValueError, match="Unknown condition"):
        study.signal(d, 60, "other")


def test_base_arm_is_the_279_arm_and_rms_differs_only_in_the_first_cycle() -> None:
    d = study.draw(study.DEVELOPMENT, 0, 0)
    v = study.signal(d, 60, "tone")
    rms = rms_amplitude(v, 60)
    hz, valid = study.track("UKF", {**study.TUNED, "initial_hz": 50.0}, v, rms)
    old = capture279.track("UKF", (0.25, 0.01), v, rms, 50.0)
    assert hz.tobytes() == old.hz.tobytes()
    np.testing.assert_array_equal(valid, old.valid)
    est: Any = EstimatorRegistry.build("UKF", study.RMS)
    peaks = np.array([est.update(float(x)).amplitude_pu for x in v[:600]])
    np.testing.assert_allclose(peaks[167:], rms[167:600], rtol=1e-9)


def test_every_registered_cell_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    """Development draws only. The stress conditions use their own split otherwise."""
    monkeypatch.setattr(study, "STRESS", study.DEVELOPMENT)
    rows, inputs = study.one_input((study.DEVELOPMENT, 2, 0, 50))
    assert len(rows) == 6 * len(study.CONDITIONS)
    assert len({r["sha256"] for r in inputs}) == len(study.CONDITIONS)
    assert len(list(study.trials(study.CONFIRMATION, 0))) == 12 + 60
    assert len(list(study.trials(study.CONFIRMATION, 10))) == 12


def row(stratum: int, block: int, **values: Any) -> tuple[Any, study.Row]:
    base = {"captured": "1", "rmse_hz": "0.01", "usable_ms": "50"}
    return (str(stratum), str(block)), {**base, **values}


def test_contrast_counts_both_directions_and_pairs_survivors() -> None:
    lost = {"captured": "0", "rmse_hz": "", "usable_ms": ""}
    left = dict(
        [row(0, 0, rmse_hz="0.012"), row(0, 1), row(1, 0, **lost), row(1, 1)],
    )
    right = dict([row(0, 0), row(0, 1, **lost), row(1, 0), row(1, 1, usable_ms="40")])
    out = study.contrast(left, right)
    assert (out["gained"], out["newly_lost"], out["capture_difference"]) == (1, 1, 0)
    assert out["rmse_mhz_pairs"] == 2
    assert out["rmse_mhz_mean"] == pytest.approx(1)
    assert out["rmse_mhz_max"] == pytest.approx(2)
    assert (out["usable_ms_pairs"], out["usable_ms_mean"]) == (2, 5)
    with pytest.raises(ValueError, match="Unpaired"):
        study.contrast(left, dict([row(0, 0)]))


def test_defaults_are_bit_identical_to_the_previous_revision() -> None:
    """All registered estimators. The measurements job repeats it with longer records."""
    if not shutil.which("git") or not (study.ROOT / ".git").exists():
        pytest.skip("The full-history measurements job runs the identity check")
    known = subprocess.run(
        ["git", "cat-file", "-e", f"{study.BASELINE}^{{commit}}"],
        cwd=study.ROOT,
        capture_output=True,
        check=False,
    )
    if known.returncode:
        pytest.skip("The baseline revision is not in this checkout")
    assert study.identity(samples=600) == 4 * 40


def test_committed_tables_follow_from_the_stored_trials() -> None:
    """``--check`` also repeats a subset of the inputs. The measurements job runs it."""
    if not (study.EVIDENCE / "trials.csv.gz").exists():
        pytest.skip("The container leaves out the evidence tables")
    for name, rows in study.reduce(study.EVIDENCE).items():
        stored = capture279.read_csv(study.EVIDENCE / name)
        assert not capture279.differences(stored, rows, 1e-6)


def test_post_hoc_floors_agree_with_the_registered_arms() -> None:
    folder = study.ROOT / "docs/next/evidencia/kalman341-posterior"
    if not (folder / "floors.csv").exists():
        pytest.skip("The container leaves out the evidence tables")
    lost = {
        (r["nominal"], r["arm"], r["start"]): r["lost"]
        for r in capture279.read_csv(study.EVIDENCE / "pool.csv")
        if (r["group"], r["condition"]) == ("tuned", "tone")
    }
    limits = {("50", 20): "base", ("50", 25): "floor"}
    limits |= {("60", 20): "base", ("60", 30): "floor"}
    compared = 0
    for r in capture279.read_csv(folder / "floors.csv"):
        arm = limits.get((r["post_hoc_nominal"], float(r["post_hoc_floor_hz"])))
        if arm:
            key = (r["post_hoc_nominal"], arm, r["post_hoc_start"])
            assert r["post_hoc_lost"] == lost[key]
            compared += 1
    assert compared == 8
