"""Bounded deterministic local execution for independent paired cases."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from typing import Any

import numpy as np
from threadpoolctl import threadpool_limits

from openfreqbench.application.paired import (
    BlockMethod,
    EventCase,
    Method,
    PairedTrial,
    run_paired,
)
from openfreqbench.application.protocol import EvaluationProtocol
from openfreqbench.application.resume import ResumeIdentity, ResumeLedger

_LIMIT_LOCK = Lock()


def run_paired_parallel(
    source: Callable[[int], EventCase],
    methods: Sequence[Method | BlockMethod],
    seeds: Sequence[int],
    *,
    workers: int,
    protocol: EvaluationProtocol | None = None,
    resume: ResumeLedger | None = None,
    identity_for: (
        Callable[[EventCase, Method | BlockMethod], ResumeIdentity] | None
    ) = None,
) -> Iterator[PairedTrial]:
    """Run complete seed cases on bounded threads and yield in input seed order.

    Factories and estimators are created/reset inside each case worker. A ledger
    can reuse verified predictions; its identity callback must include the
    resolved recipe, protocol, method implementation, seed and input hash.
    """
    methods, seeds = tuple(methods), tuple(seeds)
    if type(workers) is not int or workers < 1:
        raise ValueError("Expected a positive integer worker count")
    if resume is not None and identity_for is None:
        raise ValueError("Resume mode requires an identity callback")
    if len(set(seeds)) != len(seeds):
        raise ValueError("Duplicate seed")
    if not seeds:
        raise ValueError("Expected at least one seed")

    def evaluate(seed: int) -> PairedTrial:
        case = source(seed)
        if case.seed != seed:
            raise ValueError("Source returned a different seed")
        worker_methods: list[Method | BlockMethod] = []
        identities: dict[str, ResumeIdentity] = {}
        for method in methods:
            if resume is None:
                worker_methods.append(method)
                continue
            assert identity_for is not None
            identity = identity_for(case, method)
            if (
                identity.seed != seed
                or identity.method_id != method.name
                or identity.input_sha256 != case.signal_sha256()
                or identity.samples != case.t_s.size
            ):
                raise ValueError("Resume identity does not match case and method")
            identities[method.name] = identity
            cached = resume.inspect(identity)
            if cached.reusable:
                assert cached.frequency_hz is not None and cached.valid is not None

                def cached_compute(
                    _voltage: np.ndarray[Any, Any],
                    _fs: float,
                    _nominal: float,
                    y: np.ndarray[Any, Any] = cached.frequency_hz,
                    mask: np.ndarray[Any, Any] = cached.valid,
                ) -> tuple[np.ndarray[Any, Any], np.ndarray[Any, Any]]:
                    return y, mask

                worker_methods.append(
                    BlockMethod(
                        method.name,
                        (
                            method.backend
                            if isinstance(method, BlockMethod)
                            else "python-sample"
                        ),
                        cached_compute,
                    ),
                )
            else:
                worker_methods.append(method)

        trial = next(
            run_paired(
                lambda _seed: case,
                worker_methods,
                [seed],
                protocol=protocol,
                continue_on_failure=True,
            ),
        )
        if resume is not None:
            for prediction in trial.predictions:
                identity = identities[prediction.method_id]
                if not resume.inspect(identity).reusable:
                    resume.commit(identity, prediction.frequency_hz, prediction.valid)
        return trial

    # At most `workers` cases are submitted at once; consuming each wave in
    # seed order makes output deterministic despite variable completion time.
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="ofb-case") as pool:
        for offset in range(0, len(seeds), workers):
            # Native thread limits affect the process. Restore them before yielding
            # control to the caller, including when a worker fails.
            with _LIMIT_LOCK, threadpool_limits(limits=1):
                results = tuple(pool.map(evaluate, seeds[offset : offset + workers]))
            yield from results
