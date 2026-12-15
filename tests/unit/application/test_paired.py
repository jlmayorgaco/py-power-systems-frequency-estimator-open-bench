"""The paired use case is independent of storage, registries and the CLI."""

from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from openfreqbench.application.paired import EventCase, Method, run_paired


def make_case(seed):
    t = np.arange(700) / 1000
    return EventCase("fixture", seed, 1000, 60, 0.1, t, t + seed, np.full(t.shape, 60))


class Probe:
    def reset(self):
        self.times = []
        self.samples = []

    def update(self, voltage, timestamp):
        assert isinstance(voltage, float)
        self.times.append(timestamp)
        self.samples.append(voltage)
        return SimpleNamespace(frequency_hz=61.0, valid=True)


def method(name):
    return Method(name, lambda fs, nominal: Probe())


def test_build_once_per_seed_and_never_pass_reference_or_event():
    cases = []
    probes = []

    def source(seed):
        cases.append(make_case(seed))
        return cases[-1]

    def create(fs, nominal):
        assert (fs, nominal) == (1000, 60)
        probes.append(Probe())
        return probes[-1]

    trials = list(
        run_paired(source, [Method("a", create), Method("b", create)], [2, 3]),
    )
    assert len(cases) == len(trials) == 2
    assert len({id(p) for p in probes}) == 4
    assert trials[0].signal_sha256 != trials[1].signal_sha256
    for i, trial in enumerate(trials):
        for probe in probes[2 * i : 2 * i + 2]:
            np.testing.assert_array_equal(probe.times, trial.case.t_s)
            np.testing.assert_array_equal(probe.samples, trial.case.v_pu)
        for pred in trial.predictions:
            assert [s.expected for s in pred.scores] == [17, 100, 350]
            assert all(s.status == "ok" and s.rmse_hz == 1 for s in pred.scores)
            assert not pred.valid.flags.writeable
            assert not pred.frequency_hz.flags.writeable


def test_reference_change_rescores_identical_input_and_source_cannot_mutate_it():
    case = make_case(4)
    copy = replace(case, reference_hz=None)
    assert copy.signal_sha256() == case.signal_sha256()
    with pytest.raises(ValueError):
        copy.v_pu[0] = 1
    trial = next(run_paired(lambda _: copy, [method("a"), method("b")], [4]))
    assert all(s.status == "no_reference" for p in trial.predictions for s in p.scores)


def test_noise_realizations_share_only_the_validated_grid_and_reference():
    source = make_case(3)
    v = np.ones_like(source.v_pu)
    realization = source.with_voltage(7, v)
    v.fill(123)
    assert realization.seed == 7 and source.seed == 3
    assert (
        realization.t_s is source.t_s
        and realization.reference_hz is source.reference_hz
    )
    assert not realization.v_pu.flags.writeable
    np.testing.assert_array_equal(realization.v_pu, np.ones_like(v))
    assert realization.signal_sha256() != source.signal_sha256()
    with pytest.raises(ValueError, match="same time grid"):
        source.with_voltage(8, v[:-1])
    v[0] = np.nan
    with pytest.raises(ValueError, match="finite"):
        source.with_voltage(8, v)


@pytest.mark.parametrize(
    "bad",
    [
        {"t_s": np.arange(700)},
        {"v_pu": [0]},
        {"event_s": 1},
        {"fs_hz": 0},
        {"nominal_hz": np.nan},
        {"v_pu": np.full(700, np.inf)},
    ],
)
def test_bad_case_rejected(bad):
    with pytest.raises(ValueError):
        replace(make_case(1), **bad)


@pytest.mark.parametrize(
    ("names", "seeds"),
    [
        (["a"], [0]),
        (["a", "a"], [0]),
        (["a", "b"], []),
        (["a", "b"], [0, 0]),
        (["a", "b"], [-1]),
        (["", "b"], [0]),
        (["a", "b"], [True]),
    ],
)
def test_invalid_plan_never_builds_signal(names, seeds):
    with pytest.raises(ValueError):
        list(
            run_paired(
                lambda _: pytest.fail("built signal"),
                [method(n) for n in names],
                seeds,
            ),
        )


def test_mismatched_seed_rejected():
    with pytest.raises(ValueError, match="different seed"):
        list(run_paired(lambda _: make_case(3), [method("a"), method("b")], [2]))


def test_invalid_and_nan_outputs_invalidate_only_affected_windows():
    class Broken(Probe):
        def update(self, voltage, timestamp):
            y = 60 if timestamp != 0.14 else np.nan
            return SimpleNamespace(frequency_hz=y, valid=timestamp != 0.11)

    trial = next(
        run_paired(
            make_case,
            [Method("bad", lambda *_: Broken()), method("control")],
            [3],
        ),
    )
    early, mid, late = trial.predictions[0].scores
    assert (early.status, early.valid, early.rmse_hz) == ("invalid", 16, None)
    assert (mid.status, mid.valid, mid.peak_hz) == ("invalid", 98, None)
    assert (late.status, late.rmse_hz) == ("ok", 0)
    assert all(s.status == "ok" for s in trial.predictions[1].scores)
