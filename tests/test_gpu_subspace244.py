"""Shape and geometry checks for the optional #244 GPU experiment."""

import numpy as np
from scripts.gpu_subspace244 import RANK, ROWS, WINDOW, inputs, run

from openfreqbench.application.panel_signals import generate


def test_p03_hankel_projection_inputs_have_expected_geometry():
    voltage, q = inputs(1)
    assert voltage.shape == (1, WINDOW)
    assert q.shape == (1, ROWS, RANK)
    assert voltage.dtype == q.dtype == np.float64
    assert voltage.flags.c_contiguous and q.flags.c_contiguous
    assert np.isfinite(voltage).all() and np.isfinite(q).all()
    _, p03, _, _ = generate("F34", 0)
    np.testing.assert_array_equal(voltage[0], p03[3003:3170])


def test_missing_opencl_platform_cannot_report_a_timing(tmp_path):
    class NoDriver:
        @staticmethod
        def get_platforms():
            raise RuntimeError("no driver")

    root = tmp_path / "unsupported"
    assert run(NoDriver(), root, "unavailable") == {"supported": False}
    assert (root / "unsupported.txt").is_file()
    assert not (root / "report.json").exists()
