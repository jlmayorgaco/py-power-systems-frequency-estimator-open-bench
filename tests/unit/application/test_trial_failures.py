"""Failure accounting keeps successful paired measurements and original errors."""

from types import SimpleNamespace

import numpy as np
import pytest

from openfreqbench.application.paired import (
    BlockMethod,
    EventCase,
    Method,
    PairedTrial,
    run_paired,
)


def _case(seed: int) -> EventCase:
    time = np.arange(700) / 1000
    return EventCase(
        "failure-fixture",
        seed,
        1000,
        60,
        0.1,
        time,
        time,
        np.full(700, 60.0),
    )


class Estimator:
    def reset(self):
        self.index = 0

    def update(self, voltage, timestamp):
        self.index += 1
        return SimpleNamespace(frequency_hz=60.0, valid=True)


def test_restored_trial_counts_predictions():
    methods = [Method(name, lambda *_: Estimator()) for name in ("A", "B")]
    trial = next(run_paired(_case, methods, [1]))
    restored = PairedTrial(trial.case, trial.signal_sha256, trial.predictions)
    assert restored.expected == restored.attempted == restored.succeeded == 2


def test_continue_mode_retains_successes_and_counts_attempts():
    bad_creations = 0

    class FailsMidRecord(Estimator):
        def update(self, voltage, timestamp):
            self.index += 1
            if bad_creations == 2 and self.index == 351:
                raise RuntimeError("injected mid-record failure")
            return SimpleNamespace(frequency_hz=60.0, valid=True)

    def create_bad(*_):
        nonlocal bad_creations
        bad_creations += 1
        return FailsMidRecord()

    trials = list(
        run_paired(
            _case,
            [
                Method("control", lambda *_: Estimator()),
                Method("candidate", create_bad),
            ],
            [1, 2, 3],
            continue_on_failure=True,
        ),
    )
    assert sum(trial.expected for trial in trials) == 6
    assert sum(trial.attempted for trial in trials) == 6
    assert sum(trial.succeeded for trial in trials) == 5
    assert sum(len(trial.failures) for trial in trials) == 1
    assert sum(len(trial.predictions) == 2 for trial in trials) == 2
    failure = trials[1].failures[0]
    assert (failure.seed, failure.method_id, failure.kind, failure.error_type) == (
        2,
        "candidate",
        "exception",
        "RuntimeError",
    )
    assert "injected mid-record failure" in failure.diagnostic
    assert all(pred.method_id != "candidate" for pred in trials[1].predictions)


def test_strict_mode_propagates_original_error_and_interrupt_is_never_absorbed():
    original = RuntimeError("original")

    class Broken(Estimator):
        def update(self, voltage, timestamp):
            raise original

    with pytest.raises(RuntimeError) as caught:
        next(
            run_paired(
                _case,
                [
                    Method("bad", lambda *_: Broken()),
                    Method("ok", lambda *_: Estimator()),
                ],
                [1],
            ),
        )
    assert caught.value is original

    class Interrupted(Estimator):
        def update(self, voltage, timestamp):
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        next(
            run_paired(
                _case,
                [
                    Method("bad", lambda *_: Interrupted()),
                    Method("ok", lambda *_: Estimator()),
                ],
                [1],
                continue_on_failure=True,
            ),
        )


def test_factory_configuration_error_propagates_in_continue_mode():
    error = ValueError("invalid estimator configuration")
    with pytest.raises(ValueError) as caught:
        next(
            run_paired(
                _case,
                [
                    Method("bad", lambda *_: (_ for _ in ()).throw(error)),
                    Method("ok", lambda *_: Estimator()),
                ],
                [1],
                continue_on_failure=True,
            ),
        )
    assert caught.value is error


def test_no_start_gap_and_truncated_outputs_are_distinguished():
    class NoStart(Estimator):
        def update(self, voltage, timestamp):
            raise RuntimeError("failed on first sample")

    class Gap(Estimator):
        def update(self, voltage, timestamp):
            if timestamp == 0.1:
                return None
            return SimpleNamespace(frequency_hz=60.0, valid=True)

    trial = next(
        run_paired(
            _case,
            [
                Method("no-start", lambda *_: NoStart()),
                Method("gap", lambda *_: Gap()),
            ],
            [5],
            continue_on_failure=True,
        ),
    )
    assert [failure.kind for failure in trial.failures] == ["no_start", "gap"]
    assert trial.succeeded == 0

    truncated = BlockMethod(
        "short",
        "test",
        lambda *_: (np.ones(699), np.ones(699, dtype=bool)),
    )
    trial = next(
        run_paired(
            _case,
            [truncated, Method("control", lambda *_: Estimator())],
            [5],
            continue_on_failure=True,
        ),
    )
    assert trial.failures[0].kind == "truncated"
    assert trial.succeeded == 1
