"""The machine card excludes unrelated local secrets and tracks unset RNGs."""

import json
import logging

import pytest

from openfreqbench.profiling import sysprobe
from openfreqbench.profiling.run_manifest import git_state, rng_seeds, write_run_json


@pytest.mark.parametrize("vendor", ["mkl", "openblas", "accelerate"])
def test_blas_runtime_and_environment_are_whitelisted(monkeypatch, vendor):
    monkeypatch.setattr(
        sysprobe,
        "threadpool_info",
        lambda: [
            {
                "user_api": "blas",
                "internal_api": vendor,
                "num_threads": 3,
                "filepath": "/private/operators",
            },
        ],
    )
    monkeypatch.setenv("MKL_NUM_THREADS", "3")
    monkeypatch.setenv("OMP_NUM_THREADS", "not-a-number")
    monkeypatch.setenv("SECRET_VALUE", "local-canary")
    result = sysprobe.machine_profile()
    assert (
        result["blas"]["vendor"] == vendor
        and result["blas"]["threads_env"]["MKL_NUM_THREADS"] == 3
    )
    assert "local-canary" not in json.dumps(
        result,
    ) and "/private/operators" not in json.dumps(result)
    assert "OMP_NUM_THREADS" not in result["blas"]["threads_env"]
    assert result["timestamp_utc"].endswith("+00:00") and result["ram_bytes"] > 0


def test_unknown_provider_and_seeds(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(sysprobe, "threadpool_info", list)
    monkeypatch.setattr(sysprobe.platform, "system", lambda: "other")
    assert sysprobe.blas_info()["vendor"] == "unknown"
    with caplog.at_level(logging.WARNING):
        empty = rng_seeds()
    assert list(empty.values()) == [None, None, None] and len(caplog.records) == 3
    data = {
        "git": git_state(tmp_path),
        "seeds": rng_seeds(random=1, numpy=2, project=3),
    }
    assert data["git"] is None and list(data["seeds"].values()) == [1, 2, 3]
    target = tmp_path / "out" / "run.json"
    write_run_json(target, data)
    assert json.loads(target.read_text()) == data
    with pytest.raises(FileExistsError):
        write_run_json(target, data)
    with pytest.raises(ValueError):
        rng_seeds(random=-1)
