"""Bounded parallel cases retain sequential scientific identity and ordering."""

from dataclasses import asdict
from pathlib import Path
import threading
import time

import numpy as np
import pytest

from openfreqbench.application.paired import BlockMethod, EventCase, Method
from openfreqbench.application.parallel import run_paired_parallel
from openfreqbench.application.protocol import EvaluationProtocol
from openfreqbench.application.resume import ResumeLedger, make_identity


def case(seed: int) -> EventCase:
    time_s = np.arange(700) / 1000
    return EventCase(
        "parallel-fixture",
        seed,
        1000,
        60,
        0.1,
        time_s,
        time_s + seed,
        np.full(700, 60.0),
    )


class Constant:
    def reset(self):
        pass

    def update(self, voltage, timestamp):
        return type("Reading", (), {"frequency_hz": 60.25, "valid": True})()


def _methods():
    scalar = Method("scalar", lambda *_: Constant())
    block = BlockMethod(
        "block",
        "test-backend",
        lambda voltage, _fs, _nominal: (
            np.full(voltage.shape, 60.25),
            np.ones(voltage.shape, dtype=bool),
        ),
    )
    return [scalar, block]


def test_four_seeds_two_workers_match_sequential_identities_in_order():
    methods = _methods()
    sequential = list(run_paired_parallel(case, methods, [10, 11, 12, 13], workers=1))
    parallel = list(run_paired_parallel(case, methods, [10, 11, 12, 13], workers=2))
    assert [trial.case.seed for trial in parallel] == [10, 11, 12, 13]
    for left, right in zip(sequential, parallel, strict=True):
        assert (left.signal_sha256, [p.method_id for p in left.predictions]) == (
            right.signal_sha256,
            [p.method_id for p in right.predictions],
        )
        for a, b in zip(left.predictions, right.predictions, strict=True):
            np.testing.assert_array_equal(a.frequency_hz, b.frequency_hz)
            np.testing.assert_array_equal(a.valid, b.valid)
            assert a.scores == b.scores


def test_zero_workers_is_rejected():
    with pytest.raises(ValueError, match="positive integer"):
        list(run_paired_parallel(case, _methods(), [1], workers=0))


def test_method_failure_keeps_identity_and_independent_cases():
    class FailsForSeedTwo(Constant):
        def update(self, voltage, timestamp):
            if timestamp == 0 and voltage == 2:
                raise RuntimeError("seed-specific failure")
            return super().update(voltage, timestamp)

    trials = list(
        run_paired_parallel(
            case,
            [
                Method("fragile", lambda *_: FailsForSeedTwo()),
                Method("good", lambda *_: Constant()),
            ],
            [1, 2, 3, 4],
            workers=2,
        ),
    )
    assert [trial.case.seed for trial in trials] == [1, 2, 3, 4]
    failed = trials[1]
    assert [prediction.method_id for prediction in failed.predictions] == ["good"]
    assert [
        (item.seed, item.method_id, item.error_type) for item in failed.failures
    ] == [
        (2, "fragile", "RuntimeError"),
    ]
    assert all(len(trial.predictions) == 2 for i, trial in enumerate(trials) if i != 1)


def test_resume_ledger_skips_verified_method_seed_and_runs_only_pending(tmp_path):
    methods = _methods()
    protocol = EvaluationProtocol.event(60)
    recipe = {"id": "resume-parallel"}
    specs = {
        method.name: {
            "name": method.name,
            "backend": getattr(method, "backend", "python-sample"),
        }
        for method in methods
    }

    def identity_for(item, method):
        return make_identity(
            recipe,
            asdict(protocol),
            method.name,
            specs[method.name],
            item.seed,
            item.signal_sha256(),
            item.t_s.size,
        )

    ledger = ResumeLedger(Path(tmp_path) / "checkpoints")
    original = list(
        run_paired_parallel(
            case,
            methods,
            [20, 21, 22],
            workers=2,
            protocol=protocol,
            resume=ledger,
            identity_for=identity_for,
        ),
    )
    pending_identity = identity_for(case(21), methods[0])
    data_path, marker_path = ledger._paths(pending_identity)
    data_path.unlink()
    marker_path.unlink()

    scalar_calls = 0
    block_calls = 0

    class Counted(Constant):
        def update(self, voltage, timestamp):
            nonlocal scalar_calls
            scalar_calls += 1
            return super().update(voltage, timestamp)

    def compute(voltage, _fs, _nominal):
        nonlocal block_calls
        block_calls += 1
        return np.full(voltage.shape, 60.25), np.ones(voltage.shape, dtype=bool)

    resumed_methods = [
        Method("scalar", lambda *_: Counted()),
        BlockMethod("block", "test-backend", compute),
    ]
    resumed = list(
        run_paired_parallel(
            case,
            resumed_methods,
            [20, 21, 22],
            workers=2,
            protocol=protocol,
            resume=ledger,
            identity_for=identity_for,
        ),
    )
    assert scalar_calls == case(21).t_s.size
    assert block_calls == 0
    for old, new in zip(original, resumed, strict=True):
        assert [p.method_id for p in old.predictions] == [
            p.method_id for p in new.predictions
        ]
        for a, b in zip(old.predictions, new.predictions, strict=True):
            np.testing.assert_array_equal(a.frequency_hz, b.frequency_hz)
            assert a.scores == b.scores


def test_resume_identity_with_wrong_signal_is_rejected(tmp_path):
    ledger = ResumeLedger(Path(tmp_path) / "checkpoints")
    protocol = EvaluationProtocol.event(60)

    def wrong_identity(item, method):
        return make_identity(
            {"recipe": "wrong"},
            asdict(protocol),
            method.name,
            {"method": method.name},
            item.seed,
            "incorrect-signal-hash",
            item.t_s.size,
        )

    with pytest.raises(ValueError, match="identity does not match"):
        list(
            run_paired_parallel(
                case,
                _methods(),
                [30],
                workers=1,
                protocol=protocol,
                resume=ledger,
                identity_for=wrong_identity,
            ),
        )


def test_inflight_cases_never_exceed_worker_limit():
    lock = threading.Lock()
    active = 0
    peak = 0

    def source(seed):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.01)
        result = case(seed)
        with lock:
            active -= 1
        return result

    list(run_paired_parallel(source, _methods(), list(range(8)), workers=2))
    assert peak == 2


def test_thread_limits_are_restored_before_yielding():
    from threadpoolctl import threadpool_info

    before = {pool["filepath"]: pool["num_threads"] for pool in threadpool_info()}
    iterator = run_paired_parallel(case, _methods(), [4, 5, 6], workers=2)
    next(iterator)
    after = {pool["filepath"]: pool["num_threads"] for pool in threadpool_info()}
    assert {path: after[path] for path in before} == before
    iterator.close()
