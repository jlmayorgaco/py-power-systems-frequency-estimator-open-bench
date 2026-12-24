import math

import numpy as np
import pytest
from scripts.prony275 import PronyWorkspace, solve_frame


def historical_core(buffer, dt, L, order):
    """Readable NumPy transcription of the pinned P03 core for parity checks."""
    x = np.asarray(buffer, dtype=np.float64)
    cols = len(x) - L + 1
    H = np.empty((L, cols), dtype=np.float64)
    for i in range(L):
        H[i, :] = x[i : i + cols]
    if not np.isfinite(H).all():
        return np.nan, 0.0
    U, s, _ = np.linalg.svd(H, full_matrices=False)
    if not len(s) or s[0] <= 0:
        return np.nan, 0.0
    p_eff = int(np.count_nonzero(s > 1e-6 * s[0]))
    p_use = max(2, min(order, p_eff))
    U_trunc = U[:, :p_use]
    Z, _, _, _ = np.linalg.lstsq(
        np.ascontiguousarray(U_trunc[:-1]),
        np.ascontiguousarray(U_trunc[1:]),
        rcond=1e-6,
    )
    roots = np.linalg.eigvals(Z.astype(np.complex128))
    best_amp, best_f = -1.0, np.nan
    for root in roots:
        radius = abs(root)
        if radius < 0.5 or radius > 1.5:
            continue
        phase = math.atan2(root.imag, root.real)
        if phase <= 0:
            continue
        hz = phase / (2 * np.pi * dt)
        if 10 <= hz <= 120 and radius > best_amp:
            best_amp, best_f = radius, hz
    return float(best_f), float(best_amp)


def signals():
    fs = 10000
    t = np.arange(333) / fs
    yield np.cos(2 * np.pi * 60.25 * t + 0.3)
    yield np.cos(2 * np.pi * 59.75 * t) + 0.2 * np.cos(2 * np.pi * 83 * t + 0.2)
    yield np.zeros(333)


@pytest.mark.parametrize("x", list(signals()))
def test_svd_workspace_matches_historical_core(x):
    expected = historical_core(x, 1 / 10000, 166, 4)
    actual = PronyWorkspace(333, 166, 4).solve(x, 1 / 10000)
    np.testing.assert_allclose(actual, expected, rtol=1e-12, atol=1e-12, equal_nan=True)


@pytest.mark.parametrize(
    "components",
    [(60,), (10,), (120,), (60, 83), (60, 92), (60, 105)],
)
def test_scipy_svd_selects_the_eligible_root_of_largest_radius(monkeypatch, components):
    """Inspect actual roots. Ties and band-edge rounding depend on LAPACK."""
    from scipy import linalg

    roots = []
    original = linalg.eigvals

    def capture(matrix):
        result = original(matrix)
        roots.extend(result)
        return result

    monkeypatch.setattr(linalg, "eigvals", capture)
    t = np.arange(333) / 10000
    x = sum(np.cos(2 * np.pi * hz * t) for hz in components)
    hz, radius = PronyWorkspace(333, 166, 4, "scipy-svd").solve(x, 1e-4)
    # The real, undamped input has one complex conjugate pair per tone.
    assert len(roots) == 2 * len(components)
    positive = [
        (math.atan2(r.imag, r.real) / (2 * math.pi * 1e-4), abs(r))
        for r in roots
        if r.imag > 0
    ]
    np.testing.assert_allclose(
        sorted(f for f, _ in positive),
        components,
        rtol=0,
        atol=1e-8,
    )
    np.testing.assert_allclose([r for _, r in positive], 1.0, rtol=0, atol=1e-10)
    eligible = [(f, r) for f, r in positive if 10 <= f <= 120]
    if eligible:
        expected = max(eligible, key=lambda pole: pole[1])
        assert (hz, radius) == expected
    else:
        assert components in ((10,), (120,))
        assert np.isnan(hz) and radius == -1.0


def test_gram_eigh_matches_single_tone_but_exposes_close_radius_tie():
    t = np.arange(333) / 10000
    tone = np.cos(2 * np.pi * 60.25 * t + 0.3)
    expected = historical_core(tone, 1 / 10000, 166, 4)
    actual = PronyWorkspace(333, 166, 4, "gram-eigh").solve(tone, 1 / 10000)
    np.testing.assert_allclose(actual, expected, rtol=1e-8, atol=1e-8, equal_nan=True)

    mixed = np.cos(2 * np.pi * 59.75 * t) + 0.2 * np.cos(2 * np.pi * 83 * t + 0.2)
    svd = historical_core(mixed, 1 / 10000, 166, 4)
    gram = PronyWorkspace(333, 166, 4, "gram-eigh").solve(mixed, 1 / 10000)
    # Both results must remain valid poles; close-radius selection can differ
    # by BLAS/LAPACK, so cross-factorization identity is not a portable contract.
    assert np.isfinite(svd[0]) and np.isfinite(gram[0])
    assert min(abs(svd[0] - 59.75), abs(svd[0] - 83)) < 0.1
    assert min(abs(gram[0] - 59.75), abs(gram[0] - 83)) < 0.1


def test_gram_eigh_underflow_is_reported_as_missing():
    t = np.arange(333) / 10000
    tiny = 1e-190 * np.cos(2 * np.pi * 60 * t)
    svd_frequency, _ = PronyWorkspace(333, 166, 4).solve(tiny, 1 / 10000)
    gram_frequency, gram_amplitude = PronyWorkspace(333, 166, 4, "gram-eigh").solve(
        tiny,
        1 / 10000,
    )
    assert np.isfinite(svd_frequency)
    assert np.isnan(gram_frequency) and gram_amplitude == 0.0


def test_nonfinite_window_returns_missing_and_does_not_retain_previous_output():
    workspace = PronyWorkspace(333, 166, 4)
    tone = next(signals())
    assert np.isfinite(workspace.solve(tone, 1 / 10000)[0])
    tone[100] = np.nan
    frequency, amplitude = workspace.solve(tone, 1 / 10000)
    assert np.isnan(frequency)
    assert amplitude == 0.0


def test_invalid_dimensions_and_time_step_are_diagnostic_errors():
    with pytest.raises(ValueError, match="workspace dimensions"):
        solve_frame(
            np.ones(332),
            1 / 10000,
            166,
            4,
            workspace=PronyWorkspace(333, 166, 4),
        )
    with pytest.raises(ValueError, match="unmasked real"):
        PronyWorkspace(333, 166, 4).solve(
            np.ma.masked_array(np.ones(333), mask=True),
            1 / 10000,
        )
    with pytest.raises(ValueError, match="unmasked real"):
        PronyWorkspace(333, 166, 4).solve(np.ones(333, dtype=np.complex128), 1 / 10000)
    with pytest.raises(ValueError, match="positive"):
        solve_frame(np.ones(333), 0.0, 166, 4)
    with pytest.raises(ValueError, match="workspace dimensions"):
        solve_frame(
            np.ones(333),
            1 / 10000,
            166,
            4,
            workspace=PronyWorkspace(333, 165, 4),
        )
