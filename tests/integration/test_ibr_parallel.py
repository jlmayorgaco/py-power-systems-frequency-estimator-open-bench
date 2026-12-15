"""Prove CPU scheduling preserves Q1 paired results and input isolation."""

import csv
from dataclasses import replace
import json
from pathlib import Path
import runpy
import sys

import numpy as np
import pytest

from openfreqbench.runners.ibr_parallel import run_native_ibr
from openfreqbench.runners.paired import run_registered_pairs
from openfreqbench.scenarios.g4.ibr_fault_v1 import IbrFaultV1


@pytest.mark.parametrize("workers", [1, 2, 8])
@pytest.mark.parametrize(
    "params",
    [
        {"duration_s": 1.6},
        {"mode": "step", "post_hz": 59.0, "rocof_hz_s": None, "duration_s": 0.55},
        {"fs_hz": 4800, "duration_s": 1.1, "noise_std_pu": 0.0},
    ],
)
def test_exact_parity_even_with_partial_waves_and_truncated_windows(
    native,
    workers,
    params,
):
    scenario = IbrFaultV1(**params)
    regular = run_registered_pairs(
        scenario,
        ["ZeroCrossing", "EKF_Freq"],
        master_seed=7,
        n_runs=5,
        method_factory=native,
    )
    parallel = list(
        run_native_ibr(scenario, native, master_seed=7, n_runs=5, workers=workers),
    )
    assert len(parallel) == 5
    assert scenario.seed == 42
    for x, y in zip(regular, parallel, strict=True):
        assert x.case.seed == y.case.seed
        assert x.signal_sha256 == y.signal_sha256 == y.case.signal_sha256()
        for name in ["t_s", "v_pu", "reference_hz"]:
            actual = getattr(y.case, name)
            assert not actual.flags.writeable
            np.testing.assert_array_equal(getattr(x.case, name), actual)
        for a, b in zip(x.predictions, y.predictions, strict=True):
            assert a.method_id == b.method_id and a.backend == b.backend
            assert a.scores == b.scores
            np.testing.assert_array_equal(a.frequency_hz, b.frequency_hz)
            np.testing.assert_array_equal(a.valid, b.valid)
            assert not b.frequency_hz.flags.writeable and not b.valid.flags.writeable
    assert not np.shares_memory(parallel[0].case.v_pu, parallel[-1].case.v_pu)


@pytest.mark.parametrize("workers", [False, -1, 0, 1.5])
def test_bad_worker_count_needs_no_compiler(workers):
    with pytest.raises(ValueError, match="worker"):
        next(
            run_native_ibr(
                IbrFaultV1(),
                None,
                master_seed=1,
                n_runs=1,
                workers=workers,
            ),
        )


def test_noise_model_and_errors(native):
    scenario = IbrFaultV1()
    assert scenario.noiseless().state.schema["parameters"]["noise_std_pu"] == 0
    for kwargs in [{"nominal_hz": 50}, {"noise_std_pu": -1}]:
        with pytest.raises(ValueError):
            list(
                run_native_ibr(
                    replace(scenario, **kwargs),
                    native,
                    master_seed=1,
                    n_runs=3,
                    workers=2,
                ),
            )

    class Other(IbrFaultV1):
        pass

    with pytest.raises(ValueError, match="additive"):
        next(run_native_ibr(Other(), native, master_seed=1, n_runs=1, workers=1))


def test_parallel_example_writes_identical_csv(native, monkeypatch, tmp_path):
    example = runpy.run_path(
        str(Path(__file__).resolve().parents[2] / "examples/paired_ibr.py"),
    )
    for name, more in [("one", []), ("wave", ["--workers", "4"])]:
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "paired_ibr",
                "--library",
                str(native.path),
                "--bundle",
                str(tmp_path / name),
                *more,
            ],
        )
        example["main"]()
    folder = tmp_path / "wave"
    assert json.loads((folder / "manifest.json").read_text())["workers_requested"] == 4
    assert (folder / "windows.csv").read_bytes() == (
        tmp_path / "one" / "windows.csv"
    ).read_bytes()
    with (folder / "windows.csv").open() as f:
        assert len(list(csv.DictReader(f))) == 18
