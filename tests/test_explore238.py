import base64
from hashlib import sha256
import json

import numpy as np
import pytest
from scripts.explore238 import trace


def test_trace_preserves_gaps_and_checks_identity(tmp_path):
    path = tmp_path / "r-00.npz"
    y = np.ones(8000)
    y[1] = np.nan
    np.savez(
        path,
        scenario="r",
        block=0,
        identity="runner",
        methods=json.dumps([dict(name="m", status="ok")]),
        input_id="synthetic",
        voltage=np.ones(8000),
        reference=np.ones(8000),
        hz=y[None, :],
    )
    path.with_suffix(".sha256").write_text(sha256(path.read_bytes()).hexdigest())
    view = trace(path, "runner", "r", ["m"])
    np.testing.assert_array_equal(
        np.frombuffer(base64.b64decode(view["samples"][2]), dtype="<f8"),
        y,
    )
    with pytest.raises(ValueError):
        trace(path, "runner", "r", ["other"])
    with pytest.raises(ValueError):
        trace(path, "wrong", "r", ["m"])
    path.write_bytes(b"not an npz")
    with pytest.raises(ValueError):
        trace(path, "runner", "r", ["m"])
