from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import textwrap

import pytest
from scripts.build_studies import panel_zip

ROOT = Path(__file__).resolve().parents[1]


def _isolated(tmp_path: Path, body: str, timeout: int = 110) -> str:
    archive = tmp_path / "panel.zip"
    panel_zip(archive)
    script = (
        textwrap.dedent(
            """
        import sys, types
        sys.path.insert(0, sys.argv[1])
        numba = types.ModuleType('numba')
        numba.njit = numba.jit = lambda *a, **k: a[0] if a and callable(a[0]) else lambda f: f
        numba.prange = range
        sys.modules['numba'] = numba
        """,
        )
        + textwrap.dedent(body)
    )
    result = subprocess.run(
        [sys.executable, "-c", script, str(archive)],
        cwd=ROOT,
        env={
            **os.environ,
            "OMP_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "VECLIB_MAXIMUM_THREADS": "1",
            "BLIS_NUM_THREADS": "1",
        },
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def test_short_frozen_estimators_match_exactly(tmp_path):
    _isolated(
        tmp_path,
        """
        import numpy as np
        from estimators.prony import Prony_Estimator
        from estimators.esprit import ESPRIT_Estimator
        from estimators.koopman import Koopman_Estimator
        import hot233

        t = np.arange(601, dtype=np.float64) * 0.001
        v = np.sin(2 * np.pi * 60 * t) + 0.03 * np.sin(2 * np.pi * 120 * t)
        pairs = (
            ('prony', lambda: Prony_Estimator(n_cycles=0.04, execution_stride=7)),
            ('esprit', lambda: ESPRIT_Estimator(n_cycles=0.04, execution_stride=7)),
            ('koopman', lambda: Koopman_Estimator()),
        )
        for name, factory in pairs:
            reference = factory().estimate(t.copy(), v.copy())
            actual = hot233.estimate(name, factory(), t.copy(), v.copy())
            assert reference.shape == actual.shape == (601,)
            assert np.array_equal(np.isfinite(reference), np.isfinite(actual))
            assert np.array_equal(reference, actual, equal_nan=True), name
        """,
    )


@pytest.mark.skipif(
    os.environ.get("OFB_PANEL_RUN") != "1",
    reason="set OFB_PANEL_RUN=1 for full pinned panel",
)
def test_full_f01_f02_prefix_reuse_matches_pinned_panel(tmp_path):
    _isolated(
        tmp_path,
        """
        import numpy as np
        import runtime
        import hot233

        classes = dict(zip(runtime.MODULES, runtime._load(), strict=True))
        selected = {'prony': 'prony', 'esprit': 'esprit', 'koopman': 'koopman'}
        hot_classes = {name: classes[module][0] for name, module in selected.items()}
        defaults = {name: classes[module][1] for name, module in selected.items()}
        original_cores = {name: getattr(hot233, '_' + name + '_core') for name in selected}
        counts = {name: 0 for name in selected}
        for name in selected:
            core = original_cores[name]
            def counted(*args, _name=name, _core=core):
                counts[_name] += 1
                return _core(*args)
            setattr(hot233, '_' + name + '_core', counted)

        records = []
        hot233.clear_cache()
        for case in ('F01', 'F02'):
            t, voltage, _, _ = runtime.generate(case, 0)
            records.append((t, voltage))
            if case == 'F02':
                assert np.array_equal(records[0][0][:3000], t[:3000])
                assert np.array_equal(records[0][1][:3000], voltage[:3000])
            for name in selected:
                cls = hot_classes[name]
                original = cls(**defaults[name]).estimate(t.copy(), voltage.copy())
                accelerated = hot233.estimate(name, cls(**defaults[name]), t.copy(), voltage.copy())
                assert original.shape == accelerated.shape == (8001,)
                assert np.array_equal(np.isfinite(original), np.isfinite(accelerated)), (case, name, 'mask')
                assert np.array_equal(original, accelerated, equal_nan=True), (case, name, 'values')
            if case == 'F01':
                counts.clear()
                counts.update({name: 0 for name in selected})
            else:
                t, voltage = records[1]
                for name in selected:
                    cls = hot_classes[name]
                    estimator = cls(**defaults[name])
                    dt = float(t[1] - t[0])
                    if name == 'prony':
                        size = max(10, int(round((estimator.n_cycles / estimator.nominal_f) / dt)))
                        stride = estimator.execution_stride
                        first = ((size + stride - 1) // stride) * stride - 1
                        expected = sum(1 for end in range(first, 8001, stride) if end >= 3000)
                    elif name == 'esprit':
                        estimator.dt = dt
                        estimator._update_window_geometry()
                        stride = estimator.execution_stride
                        first = ((estimator.N + stride - 1) // stride) * stride - 1
                        expected = sum(1 for end in range(first, 8001, stride)
                                       if end >= 3000 and abs(voltage[end]) > 1e-4)
                    else:
                        expected = sum(1 for end in range(3000, 8001, 10)
                                       if abs(voltage[end]) > 1e-3)
                    assert counts[name] == expected, (name, counts[name], expected)
                    assert len(hot233._PREFIX_CACHE[name]) == 1
        """,
        timeout=300,
    )
