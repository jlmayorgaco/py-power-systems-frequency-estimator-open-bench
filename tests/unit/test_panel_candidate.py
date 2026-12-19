from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from openfreqbench.runners import panel_candidate as panel


def test_shared_scores_uses_all_methods_and_window_support():
    ref = np.full(8001, 60.0)
    controls = np.full((16, 8001), 60.01)
    candidate = np.full(8001, 60.02)
    controls[3, 3001:3011] = np.nan
    scores, shared, marginal = panel.shared_scores(ref, controls, candidate)
    assert shared == pytest.approx([4990 / 5000, 0.95])
    assert marginal == pytest.approx([1, 1])
    assert scores[:, 0] == pytest.approx([10, 10])
    assert scores[:, -1] == pytest.approx([20, 20])
    controls[4, 3011] = np.nan
    scores, shared, _ = panel.shared_scores(ref, controls, candidate)
    assert shared[1] < 0.95
    assert np.isnan(scores[1]).all()
    assert np.isfinite(scores[0]).all()


def test_shared_scores_rejects_wrong_dimensions():
    with pytest.raises(ValueError, match="dimensions"):
        panel.shared_scores(np.zeros(8001), np.zeros((15, 8001)), np.zeros(8001))


def test_comparison_uses_saved_observations_and_withholds_duplicates(
    tmp_path,
    monkeypatch,
):
    plan = {"settings": [{"estimator": f"m{i}"} for i in range(16)]}
    monkeypatch.setattr(panel, "read_plan", lambda path: plan)
    monkeypatch.setattr(panel, "read_runtime", lambda path: {})
    monkeypatch.setattr(panel, "PRIMARY", ("F01", "F02"))
    t = np.arange(8001) / panel.FS
    v = np.ones(8001)
    f = np.full(8001, 60.0)
    controls = np.full((16, 8001), 60.01)
    seen = []

    def records(path, case, identity):
        assert identity == panel.fingerprint(plan)
        for b in range(60):
            yield SimpleNamespace(
                block=b,
                time=t,
                voltage=v,
                reference=f,
                predictions=controls,
                failures=[""] * 16,
                trace_sha256=f"trace-{case}-{b}",
                input_sha256=f"{case}-{b}" if b else "duplicate",
            )

    class Candidate:
        mode = "offline"
        sha256 = "abc"

        def predict(self, time, voltage, fs, nominal):
            assert time is t and voltage is v and fs == 10000 and nominal == 60
            seen.append(1)
            if len(seen) == 3:
                raise ArithmeticError("example")
            return f + 0.02

    monkeypatch.setattr(panel, "records", records)
    monkeypatch.setattr(panel, "load_method", lambda path: Candidate())
    output = tmp_path / "result"
    assert panel.compare_candidate(Path("method.py"), tmp_path, output) == 3
    assert len(seen) == 120
    assert (output / "candidate" / "F01.npz").is_file()
    assert "duplicate_input" in (output / "support.csv").read_text()
    assert "ArithmeticError" in (output / "support.csv").read_text()
    assert "Withheld" in (output / "index.html").read_text()
    assert "Candidate" in (output / "scores.csv").read_text()
    monkeypatch.setattr(
        panel,
        "load_method",
        lambda _: pytest.fail("Method executed before output check"),
    )
    with pytest.raises(FileExistsError):
        panel.compare_candidate(Path("method.py"), tmp_path, output)
