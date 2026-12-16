"""CSV schema, source diagnostics and pull pacing."""

import time
import tracemalloc

import pytest

from openfreqbench.scenarios.adapters.csv_scenario import CSVSample, CSVScenario

MAPPING = {"time": "t", "signal": "Va"}


def test_pull_optional_reference_and_restart(tmp_path):
    path = tmp_path / "trace.csv"
    path.write_text("\ufeffVa,t,f,df\n1,5,60,0\n0,5.001,61,-1\n", encoding="utf-8")
    values = CSVScenario(path, MAPPING, 1000)
    assert list(values) == list(values) == [CSVSample(5, 1), CSVSample(5.001, 0)]
    full = CSVScenario(path, {**MAPPING, "f_true": "f", "rocof_true": "df"})
    assert list(full)[1] == CSVSample(5.001, 0, 61, -1)
    for bad in (None, {}, {"time": "t", "signal": "t"}, {**MAPPING, "wrong": "f"}):
        with pytest.raises(ValueError, match="map"):
            CSVScenario(path, bad)
    for rate in (0, -5, float("nan"), True):
        with pytest.raises(ValueError, match="fs_hz"):
            CSVScenario(path, MAPPING, rate)


@pytest.mark.parametrize(
    ("data", "line", "detail"),
    [
        ("t,u\n", 1, "missing"),
        ("t,t,Va\n", 1, "headers"),
        ("t,Va\n", 2, "no observation"),
        ("t,Va\n1,inf\n", 2, "nonfinite"),
        ("t,Va\n1,broken\n", 2, "numeric"),
        ("t,Va\n1,0\n1,0\n", 3, "increase"),
        ("t,Va\n1,0\n1.2,0\n", 3, "fs_hz"),
        ("t,Va\n1,0,2\n", 2, "columns"),
    ],
)
def test_schema_failures_include_path_and_line(tmp_path, data, line, detail):
    path = tmp_path / "input.csv"
    path.write_text(data, encoding="utf-8")
    with pytest.raises(ValueError, match=rf"input\.csv:{line}:.*{detail}"):
        list(CSVScenario(path, MAPPING, fs_hz=10))


def test_late_error_only_on_demand(tmp_path):
    path = tmp_path / "lazy.csv"
    path.write_text("t,Va\n0,1\n1,broken\n", encoding="utf-8")
    iterator = iter(CSVScenario(path, MAPPING))
    assert next(iterator) == CSVSample(0, 1)
    with pytest.raises(ValueError, match=r"lazy\.csv:3"):
        next(iterator)


def test_consumer_backpressure_is_lossless_and_bounded(tmp_path):
    size = 25000
    path = tmp_path / "large.csv"
    with path.open("w", encoding="utf-8") as stream:
        stream.write("t,Va\n")
        for index in range(size):
            stream.write(f"{index},{-index}\n")
    owned = not tracemalloc.is_tracing()
    if owned:
        tracemalloc.start()
    try:
        start = tracemalloc.get_traced_memory()[0]
        count = 0
        for row in CSVScenario(path, MAPPING):
            assert row.time == count and row.signal == -count
            count += 1
            if count % 1000 == 0:
                time.sleep(0.001)
                assert tracemalloc.get_traced_memory()[0] - start < 1_000_000
        assert count == size
    finally:
        if owned:
            tracemalloc.stop()
