"""Notebook-facing grouped calibration supports pandas and optional Polars."""

import pandas as pd
import pytest

from openfreqbench.profiling.complexity_api import fit_complexity_table


def test_pandas_groups_methods_and_keeps_source() -> None:
    table = pd.DataFrame(
        {
            "method": ["a", "a", "a", "b", "b", "b"],
            "input_size": [10, 20, 30, 10, 20, 30],
            "tte_ns": [15, 25, 35, 40, 60, 80],
            "source": ["measured"] * 6,
        },
    )
    fitted = fit_complexity_table(table, "method")
    assert fitted.method.tolist() == ["a", "b"]
    assert fitted.slope_ns_per_sample.tolist() == pytest.approx([1, 2])
    assert fitted.source.tolist() == ["measured", "measured"]


def test_provenance_cannot_be_mixed_or_implicitly_guessed() -> None:
    data = pd.DataFrame(
        {
            "method": ["a", "a"],
            "input_size": [1, 2],
            "tte_ns": [1, 2],
        },
    )
    with pytest.raises(ValueError, match="source is required"):
        fit_complexity_table(data, "method")
    data["source"] = ["measured", "synthetic"]
    with pytest.raises(ValueError, match="mixes"):
        fit_complexity_table(data, "method")


def test_polars_input_preserves_polars_output_when_installed() -> None:
    pl = pytest.importorskip("polars")
    data = pl.DataFrame(
        {
            "method": ["a", "a", "a"],
            "input_size": [10, 20, 30],
            "tte_ns": [15, 25, 35],
            "source": ["synthetic"] * 3,
        },
    )
    fitted = fit_complexity_table(data, "method")
    assert isinstance(fitted, pl.DataFrame)
    assert fitted["source"].to_list() == ["synthetic"]
