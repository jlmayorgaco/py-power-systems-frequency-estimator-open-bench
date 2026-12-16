"""Bounded CPU batches for IBR trials with independent measurement noise."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import NDArray

from openfreqbench.application.paired import (
    EventCase,
    MeasureBlock,
    PairedTrial,
    resolve_windows,
    score_prediction,
)
from openfreqbench.application.protocol import EvaluationProtocol
from openfreqbench.core.seed_schedule import SeedSchedule
from openfreqbench.scenarios.g4.ibr_fault_v1 import IbrFaultV1

if TYPE_CHECKING:
    from openfreqbench.adapters.native import NativeBackend


def run_native_ibr(
    scenario: IbrFaultV1,
    backend: "NativeBackend",
    *,
    master_seed: int,
    n_runs: int,
    workers: int,
    protocol: EvaluationProtocol | None = None,
    measure: MeasureBlock | None = None,
    method_names: tuple[str, ...] = ("ZeroCrossing", "EKF_Freq"),
) -> Iterator[PairedTrial]:
    """Yield the two native Q1 predictions in seed order, with no cross-run cache.

    The exact scenario type matters: only this model varies additively with seed.
    The native adapter borrows read-only voltage and returns private output arrays.
    """
    if type(scenario) is not IbrFaultV1:
        raise ValueError("Only the IbrFaultV1 additive noise model is supported")
    if type(workers) is not int or workers < 1:
        raise ValueError("Expected a positive integer worker count")
    seeds = SeedSchedule(master_seed, n_runs).seeds()
    if len(set(seeds)) != len(seeds):
        raise ValueError("Duplicate seed")
    if len(method_names) != 2 or set(method_names) != {"ZeroCrossing", "EKF_Freq"}:
        raise ValueError("Expected the IBR comparison pair")
    methods = tuple(backend(name) for name in method_names)
    state = scenario.noiseless().state
    sigma = scenario.noise_std_pu
    base = EventCase(
        scenario.scenario_id,
        state.seed,
        state.fs_hz,
        state.f_nom_hz,
        state.schema["event_s"],
        state.t,
        state.v[:, 0],
        state.f_true,
    )
    # Copyable SHA-256 prefix of the same little-endian time bytes as signal_sha256().
    prefix = hashlib.sha256(base.t_s.data)
    spans = resolve_windows(base) if protocol is None else protocol.resolve(base)

    def simulate(
        seed: int,
    ) -> tuple[
        EventCase,
        str,
        tuple[tuple[NDArray[np.float64], NDArray[np.bool_]], ...],
    ]:
        v = np.random.default_rng(seed).normal(0.0, sigma, base.t_s.size)
        v += base.v_pu
        case = base.with_voltage(seed, v)
        digest = prefix.copy()
        digest.update(case.v_pu.data)
        blocks = []
        for method in methods:
            if measure is None:
                result = method.compute(case.v_pu, case.fs_hz, case.nominal_hz)
            else:
                with measure(method.name, seed):
                    result = method.compute(case.v_pu, case.fs_hz, case.nominal_hz)
            blocks.append(result)
        outputs = tuple(blocks)
        return case, digest.hexdigest(), outputs

    count = min(workers, n_runs, os.cpu_count() or 1)
    capacity = 2 * count
    with ThreadPoolExecutor(max_workers=count, thread_name_prefix="ofb-ibr") as pool:
        for start in range(0, n_runs, capacity):
            # Finish each bounded wave before scoring to reduce Python lock contention.
            wave = seeds[start : start + capacity]
            results = (
                list(pool.map(simulate, wave))
                if count > 1
                else list(map(simulate, wave))
            )
            for case, digest, outputs in results:
                predictions = tuple(
                    score_prediction(
                        case,
                        m.name,
                        m.backend,
                        output[0],
                        output[1],
                        spans=spans,
                    )
                    for m, output in zip(methods, outputs, strict=True)
                )
                yield PairedTrial(case, digest, predictions)
            del results
