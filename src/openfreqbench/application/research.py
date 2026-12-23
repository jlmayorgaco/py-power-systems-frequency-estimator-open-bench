"""Fixed research-v1 plan and paired trial execution. Never supply targets to a method."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterator
from concurrent.futures import Future, ProcessPoolExecutor
from itertools import product
import re
from typing import Any

import numpy as np
from threadpoolctl import threadpool_limits

from openfreqbench import __version__
from openfreqbench.adapters.research_method import ResearchMethod
from openfreqbench.application.identity import array_id, digest
from openfreqbench.application.matrix import DEFAULT_WEIGHTS, _predict
from openfreqbench.application.research_types import (
    CASES,
    EVENT_S,
    FS_HZ,
    METHODS,
    NOMINAL_HZ,
    PROFILE,
    SAMPLES,
    Array,
    Trial,
)
from openfreqbench.estimators.registry import EstimatorRegistry
from openfreqbench.scenarios.matrix import build_case

Row = dict[str, Any]


def _parameters() -> Row:
    return {
        CASES[0]: dict(
            phase_jump_deg=45.0,
            sag_pu=0.75,
            dc_pu=0.15,
            dc_tau_s=0.03,
            noise_std_pu=0.005,
            rocof_hz_s=-2.0,
            ramp_duration_s=1.0,
            final_hz=58.0,
        ),
        CASES[1]: dict(noise_std_pu=0.01),
        CASES[2]: dict(noise_std_pu=0.05),
        CASES[3]: dict(noise_std_pu_per_second=0.1, initial_std_pu=0.0),
        CASES[4]: dict(
            impulse_probability=0.05,
            distribution="signed exponential",
            mean_abs_pu=5.0,
        ),
    }


def _check_parameters(scenario: str, seed: int, schema: Row) -> None:
    p = _parameters()[scenario]
    actual = schema
    if scenario == CASES[0]:
        actual = schema["parameters"]
        p.pop("final_hz")
        expected = {**p, "event_s": EVENT_S, "mode": "ramp"}
        expected["phase_jump_rad"] = np.deg2rad(expected.pop("phase_jump_deg"))
    elif scenario in CASES[1:3]:
        expected = {"noise_sigma": p["noise_std_pu"]}
    elif scenario == CASES[3]:
        expected = {
            "noise_sigma_start": p["initial_std_pu"],
            "noise_sigma_end": p["initial_std_pu"]
            + SAMPLES / FS_HZ * p["noise_std_pu_per_second"],
        }
    else:
        expected = {
            "impulse_prob": p["impulse_probability"],
            "impulse_sigma": p["mean_abs_pu"],
        }
    if schema["seed"] != seed or any(actual.get(k) != v for k, v in expected.items()):
        raise ValueError("Signal parameters differ from the fixed research profile")


def plan_experiment(mode: str, method_sha256: str, seed: int, trials: int) -> Row:
    """Resolve parameters before running the first trial. No user source paths in evidence."""
    if (
        mode not in ("streaming", "offline")
        or not isinstance(method_sha256, str)
        or not re.fullmatch("[0-9a-f]{64}", method_sha256)
    ):
        raise ValueError("Invalid research method identity")
    if type(trials) is not int or not 1 <= trials <= 1000:
        raise ValueError("Expected 1 to 1000 trials per condition")
    if type(seed) is not int or not 0 <= seed <= 2**32 - trials:
        raise ValueError("Every trial seed must fit in an unsigned 32-bit integer")
    return dict(
        profile=PROFILE,
        diagnostics={
            "schema": "research-diagnostics-v1",
            "negative_controls": ["nominal_hz", "frozen_candidate"],
            "freeze_sample": int(EVENT_S * FS_HZ) - 1,
            "pairwise": "separate candidate-control intersections",
        },
        package_version=__version__,
        mode=mode,
        method_sha256=method_sha256,
        methods=list(METHODS),
        scenarios=list(CASES),
        seed=seed,
        trials=trials,
        fs_hz=FS_HZ,
        nominal_hz=NOMINAL_HZ,
        samples=SAMPLES,
        voltage_unit="pu",
        frequency_unit="Hz",
        time_unit="s",
        observation="phase A",
        controls={
            name: {**EstimatorRegistry.get(name).default_config(), "fs": FS_HZ}
            for name in METHODS[1:]
        },
        event_s=EVENT_S,
        voltage_base="unit sinusoidal peak",
        parameters=_parameters(),
        windows_s={
            "1cy": [EVENT_S, EVENT_S + 1 / NOMINAL_HZ],
            "100ms": [0.5, 0.6],
            "150-500ms": [0.65, 1.0],
            "steady": [0.5, 2.0],
        },
        coverage_min=0.95,
        bootstrap_seed=40918,
        resamples=10000,
        confidence=0.95,
        min_trials_for_interval=60,
        timing="Latest available output per sample for streaming methods. Full record for offline methods.",
    )


def schedule(plan: Row) -> Iterator[tuple[str, int]]:
    return product(CASES, range(plan["seed"], plan["seed"] + plan["trials"]))


def observations(scenario: str, seed: int) -> tuple[Array, Array, Array, str]:
    """Validate the fixed sample grid and phase derivative independently of the estimators."""
    if scenario not in CASES:
        raise ValueError("Unsupported research scenario")
    case = build_case(scenario, seed)
    _check_parameters(scenario, seed, case.schema)
    t, voltage, reference = case.t, case.v[:, 0], case.f_true
    if (
        case.state.fs_hz != FS_HZ
        or case.state.f_nom_hz != NOMINAL_HZ
        or not np.array_equal(t, np.arange(SAMPLES) / FS_HZ)
        or not np.isfinite(voltage).all()
        or case.schema["voltage_unit"] != "pu"
    ):
        raise ValueError("Research profile requires a two-second 10 kHz voltage record")
    truth = np.full_like(t, float(NOMINAL_HZ))
    if scenario == CASES[0]:
        # The phase jump produces a distributional impulse. This target is
        # explicitly the regular derivative, right-continuous at both edges.
        truth -= 2 * np.clip(t - EVENT_S, 0.0, 1.0)
    if not np.allclose(reference, truth, atol=1e-12, rtol=0):
        raise ValueError("Unexpected analytical frequency reference")
    return (
        t,
        voltage,
        reference,
        digest([array_id(t), array_id(voltage), FS_HZ, NOMINAL_HZ]),
    )


def _trial(method: ResearchMethod, scenario: str, seed: int) -> Trial:
    time, voltage, reference, signal_id = observations(scenario, seed)
    outputs = np.full((len(METHODS), SAMPLES), np.nan)
    reasons: list[str | None] = [None] * len(METHODS)
    # Compute the controls before entering candidate code. A trial can fail
    # independently of the other trials. Never include arbitrary exception text.
    for index in (1, 2, 0):
        try:
            if index:
                row, prediction = _predict(
                    METHODS[index],
                    time,
                    voltage,
                    FS_HZ,
                    NOMINAL_HZ,
                    DEFAULT_WEIGHTS,
                )
                reasons[index] = row["reason"]
            else:
                prediction = method.predict(time, voltage, FS_HZ, NOMINAL_HZ)
            outputs[index] = np.where(np.isfinite(prediction), prediction, np.nan)
            if not np.isfinite(outputs[index]).any():
                reasons[index] = "no valid estimates"
        except (Exception, SystemExit) as error:
            reasons[index] = (
                "contract error"
                if isinstance(error, TypeError | ValueError)
                else "execution error"
            )
    return Trial(
        scenario,
        seed,
        signal_id,
        time,
        voltage,
        reference,
        outputs,
        tuple(reasons),
    )


def _worker(method: ResearchMethod, scenario: str, seed: int) -> Trial:
    with threadpool_limits(limits=1):
        return _trial(method, scenario, seed)


def execute(plan: Row, method: ResearchMethod, workers: int) -> Iterator[Trial]:
    """Bound in-flight waveform arrays. Worker count does not affect persisted ordering."""
    if type(workers) is not int or not 1 <= workers <= 16:
        raise ValueError("Use 1 to 16 workers")
    if plan != plan_experiment(
        method.mode,
        method.sha256,
        plan["seed"],
        plan["trials"],
    ):
        raise ValueError("The method or protocol changed before execution")
    if workers == 1:
        with threadpool_limits(limits=1):
            for scenario, seed in schedule(plan):
                yield _trial(method, scenario, seed)
        return
    pending: deque[Future[Trial]] = deque()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for scenario, seed in schedule(plan):
            pending.append(pool.submit(_worker, method, scenario, seed))
            if len(pending) >= 2 * workers:
                yield pending.popleft().result()
        while pending:
            yield pending.popleft().result()
