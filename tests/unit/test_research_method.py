"""Tests for the trusted researcher estimator boundary."""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pytest

from openfreqbench.adapters.research_method import load_method


def write_method(folder: Path, source: str) -> Path:
    folder.mkdir(exist_ok=True)
    path = folder / "method.py"
    path.write_text(source, encoding="utf-8")
    return path


def observations() -> tuple[np.ndarray, np.ndarray]:
    return np.arange(5, dtype=float) / 10, np.arange(5, dtype=float)


def test_offline_snapshot_identity_and_mutation(tmp_path: Path) -> None:
    path = write_method(
        tmp_path,
        """
import numpy as np
counter = 0
def estimate(t_s, v_pu):
    global counter
    counter += 1
    t_s[:] = -1
    v_pu[:] = counter
    return v_pu, np.array([True, False, True, True, True])
""",
    )
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    method = load_method(path)
    assert method.mode == "offline"
    assert method.sha256 == digest
    path.write_text("raise RuntimeError('changed')", encoding="utf-8")
    times, voltage = observations()
    for _ in range(2):
        result = method.predict(times, voltage, 10, 60)
        np.testing.assert_equal(result, [1, np.nan, 1, 1, 1])
        result[:] = 42
    np.testing.assert_equal(times, np.arange(5) / 10)
    np.testing.assert_equal(voltage, np.arange(5))


def test_streaming_fresh_state_missing_and_zero(tmp_path: Path) -> None:
    path = write_method(
        tmp_path,
        """
from dataclasses import dataclass
counter = 0
@dataclass
class Estimator:
    count: int = 0
    def update(self, v_pu, t_s):
        global counter
        counter += 1
        self.count += 1
        if self.count == 1:
            return None
        if self.count == 2:
            return 0
        return counter
def create(fs_hz, nominal_hz):
    assert fs_hz == 10 and nominal_hz == 60
    return Estimator()
""",
    )
    method = load_method(path)
    assert method.mode == "streaming"
    for _ in range(2):
        np.testing.assert_equal(
            method.predict(*observations(), 10, 60),
            [np.nan, 0, 3, 4, 5],
        )


def test_same_filename_distinct_sources(tmp_path: Path) -> None:
    first = load_method(
        write_method(tmp_path / "a", "def estimate(t, v): return v + 1"),
    )
    second = load_method(
        write_method(tmp_path / "b", "def estimate(t, v): return v + 2"),
    )
    assert first.sha256 != second.sha256
    np.testing.assert_equal(first.predict(*observations(), 10, 60), np.arange(5) + 1)
    np.testing.assert_equal(second.predict(*observations(), 10, 60), np.arange(5) + 2)


@pytest.mark.parametrize(
    "source",
    [
        "x = 1",
        "estimate = None",
        "def estimate(t, v): return v\ndef create(fs, nominal): pass",
    ],
)
def test_reject_entry_points(tmp_path: Path, source: str) -> None:
    with pytest.raises(ValueError, match="exactly one"):
        load_method(write_method(tmp_path, source))


@pytest.mark.parametrize(
    "expression",
    [
        "1.0",
        "None",
        "[1, 2]",
        "v.astype(complex)",
        "v.astype(bool)",
        "(v, [1, 1, 1, 1, 1])",
        "(v, [True])",
    ],
)
def test_reject_offline_output(tmp_path: Path, expression: str) -> None:
    method = load_method(
        write_method(tmp_path, f"def estimate(t, v):\n    return {expression}"),
    )
    with pytest.raises(ValueError):
        method.predict(*observations(), 10, 60)


@pytest.mark.parametrize("expression", ["True", "[60]", "1j", "'60'", "object()"])
def test_reject_streaming_output(tmp_path: Path, expression: str) -> None:
    method = load_method(
        write_method(
            tmp_path,
            f"class E:\n    def update(self, v, t): return {expression}\n"
            "def create(fs, nominal): return E()",
        ),
    )
    with pytest.raises(ValueError, match="real Hz scalar"):
        method.predict(*observations(), 10, 60)


def test_bad_factory_and_exceptions_propagate(tmp_path: Path) -> None:
    method = load_method(write_method(tmp_path, "def create(fs, nominal): return None"))
    with pytest.raises(ValueError, match="callable update"):
        method.predict(*observations(), 10, 60)
    method = load_method(
        write_method(
            tmp_path,
            "def estimate(t, v):\n    raise RuntimeError('failure')",
        ),
    )
    with pytest.raises(RuntimeError, match="failure"):
        method.predict(*observations(), 10, 60)


def test_input_validation(tmp_path: Path) -> None:
    method = load_method(write_method(tmp_path, "def estimate(t, v): return v"))
    t, v = observations()
    for times, voltage, fs, nominal in [
        (t, v, 0, 60),
        (t, v, 10, float("nan")),
        (t + 1, v, 10, 60),
        (t, v[:-1], 10, 60),
        (t, np.full(5, np.inf), 10, 60),
        (t, v.astype(complex), 10, 60),
        (t, v.reshape(1, 5), 10, 60),
    ]:
        with pytest.raises(ValueError):
            method.predict(times, voltage, fs, nominal)
    with pytest.raises(ValueError, match="local Python"):
        load_method(tmp_path / "missing.py")


def test_standalone_example() -> None:
    path = Path(__file__).resolve().parents[2] / "examples" / "research_estimator.py"
    method = load_method(path)
    t = np.arange(2000, dtype=float) / 10000
    v = np.sin(2 * np.pi * 60 * t + 0.1)
    result = method.predict(t, v, 10000, 60)
    assert np.isnan(result[:100]).all()
    np.testing.assert_allclose(result[np.isfinite(result)], 60, atol=0.01)
    np.testing.assert_equal(result, method.predict(t, v, 10000, 60))


@pytest.mark.parametrize(
    "result",
    [
        "np.ma.array(t,mask=True)",
        "v, np.ma.array(np.ones_like(t,dtype=bool),mask=True)",
        "v, [np.ma.array(True,mask=True) for _ in t]",
        "[True]+[60.]*(len(t)-1)",
        "[np.array(True)]+[60.]*(len(t)-1)",
    ],
)
def test_never_drop_a_validity_mask(tmp_path: Path, result: str) -> None:
    program = f"import numpy as np\ndef estimate(t,v): return {result}\n"
    method = load_method(write_method(tmp_path, program))
    with pytest.raises(ValueError):
        method.predict(*observations(), 10, 60)


def test_masked_stream_and_numpy_policy(tmp_path: Path) -> None:
    before = np.geterr()
    method = load_method(
        write_method(
            tmp_path,
            """import numpy as np
np.seterr(all='raise')
class Tracker:
    def update(self,v,t):
        return np.ma.masked
def create(fs,nominal):
    return Tracker()
""",
        ),
    )
    assert np.geterr() == before
    with pytest.raises(ValueError):
        method.predict(*observations(), 10, 60)
    assert np.geterr() == before


def test_installed_starter_tracks_non_nominal_and_expires(tmp_path: Path) -> None:
    from importlib.resources import files

    template = files("openfreqbench") / "cli" / "templates" / "research_method.py.jinja"
    method = load_method(write_method(tmp_path, template.read_text(encoding="utf-8")))
    t = np.arange(4000) / 10000
    v = np.where(t < 0.3, np.sin(2 * np.pi * 57 * t), 0.0)
    estimates = method.predict(t, v, 10000, 60)
    np.testing.assert_allclose(estimates[1000:2900], 57.0, rtol=0, atol=0.001)
    assert np.isnan(estimates[-500:]).all()
