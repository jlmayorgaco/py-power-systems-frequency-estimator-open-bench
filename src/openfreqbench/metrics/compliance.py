"""
openfreqbench/metrics/compliance.py

IEEE C37.118.1-2011 and IEC 60255-118-1 compliance checkers.

Steady-state limits (Table 3, IEEE C37.118.1-2011, M- and P-class)
────────────────────────────────────────────────────────────────────
  FE_MAX        ≤ 5 mHz
  RFE_MAX       ≤ 0.1 Hz/s
  TVE_MAX       ≤ 1 %

Dynamic limits (under frequency ramp / step events)
────────────────────────────────────────────────────
  FE_MAX_DYN    ≤ 10 mHz
  RFE_MAX_DYN   ≤ 2.3 Hz/s  (M-class ramp test)
  TVE_MAX_DYN   ≤ 1 %

All functions accept array-like inputs and return scalars or dicts.
"""

from __future__ import annotations

from typing import Any

import numpy as np

# ── Standard limits ──────────────────────────────────────────────────────────
FE_LIMIT_SS_MHZ: float = 5.0  # steady-state FE limit (mHz)
FE_LIMIT_DYN_MHZ: float = 10.0  # dynamic FE limit (mHz)
RFE_LIMIT_SS_HZS: float = 0.1  # steady-state RFE limit (Hz/s)
RFE_LIMIT_DYN_HZS: float = 2.3  # dynamic RFE limit (Hz/s)
TVE_LIMIT_PCT: float = 1.0  # TVE limit (%) — same for SS and dynamic


def _to_1d(x: Any) -> np.ndarray[Any, Any]:
    return np.asarray(x, dtype=float).reshape(-1)


def _finite_1d(x: Any) -> np.ndarray[Any, Any]:
    a = _to_1d(x)
    return np.asarray(a[np.isfinite(a)])


# ── FE compliance ─────────────────────────────────────────────────────────────


def fe_compliance_rate(errors_hz: Any, limit_mhz: float = FE_LIMIT_SS_MHZ) -> float:
    """Fraction of samples where |FE| ≤ *limit_mhz* (mHz).

    Returns ``nan`` if the input contains no finite values.
    """
    e = _finite_1d(errors_hz)
    if e.size == 0:
        return float("nan")
    return float(np.mean(np.abs(e) * 1000.0 <= limit_mhz))


def fe_is_compliant(errors_hz: Any, limit_mhz: float = FE_LIMIT_SS_MHZ) -> bool:
    """Return ``True`` if every finite sample satisfies |FE| ≤ *limit_mhz* (mHz)."""
    e = _finite_1d(errors_hz)
    if e.size == 0:
        return False
    return bool(np.all(np.abs(e) * 1000.0 <= limit_mhz))


# ── RFE compliance ────────────────────────────────────────────────────────────


def rfe_compliance_rate(
    rocof_err_hzs: Any,
    limit_hzs: float = RFE_LIMIT_SS_HZS,
) -> float:
    """Fraction of samples where |RFE| ≤ *limit_hzs* (Hz/s)."""
    e = _finite_1d(rocof_err_hzs)
    if e.size == 0:
        return float("nan")
    return float(np.mean(np.abs(e) <= limit_hzs))


def rfe_is_compliant(rocof_err_hzs: Any, limit_hzs: float = RFE_LIMIT_SS_HZS) -> bool:
    """Return ``True`` if every finite sample satisfies |RFE| ≤ *limit_hzs* (Hz/s)."""
    e = _finite_1d(rocof_err_hzs)
    if e.size == 0:
        return False
    return bool(np.all(np.abs(e) <= limit_hzs))


# ── TVE compliance ────────────────────────────────────────────────────────────


def tve_compliance_rate(tve_pct_array: Any, limit_pct: float = TVE_LIMIT_PCT) -> float:
    """Fraction of samples where TVE ≤ *limit_pct* (%)."""
    t = _finite_1d(tve_pct_array)
    if t.size == 0:
        return float("nan")
    return float(np.mean(t <= limit_pct))


def tve_is_compliant(tve_pct_array: Any, limit_pct: float = TVE_LIMIT_PCT) -> bool:
    """Return ``True`` if every finite sample satisfies TVE ≤ *limit_pct* (%)."""
    t = _finite_1d(tve_pct_array)
    if t.size == 0:
        return False
    return bool(np.all(t <= limit_pct))


# ── Aggregate compliance check ────────────────────────────────────────────────


def check_ieee_c37118_compliance(
    fe_max_mhz: float,
    rfe_max_hzs: float,
    tve_max_pct: float | None = None,
    *,
    dynamic: bool = False,
) -> dict[str, Any]:
    """Return a compliance summary dict against IEEE C37.118.1 limits.

    Args:
        fe_max_mhz:  Maximum |FE| value in mHz (from ``FE_MAX_MHZ`` metric).
        rfe_max_hzs: Maximum |RFE| value in Hz/s (from ``RFE_MAX_ABS_HZS`` metric).
        tve_max_pct: Maximum TVE in % (from ``TVE_MAX_PCT`` metric).
                     Pass ``None`` to skip TVE check.
        dynamic:     If ``True``, use dynamic limits (step/ramp events);
                     otherwise use steady-state limits.

    Returns:
        Dict with keys ``fe``, ``rfe``, ``tve`` (optional), and ``overall``.
        Each sub-dict has ``value``, ``limit``, ``passed``, and ``units``.
    """
    fe_lim = FE_LIMIT_DYN_MHZ if dynamic else FE_LIMIT_SS_MHZ
    rfe_lim = RFE_LIMIT_DYN_HZS if dynamic else RFE_LIMIT_SS_HZS
    tve_lim = TVE_LIMIT_PCT  # same for SS and dynamic

    def _check(val: float, lim: float) -> dict[str, Any]:
        finite_val = val if (val is not None and np.isfinite(val)) else None
        return {
            "value": finite_val,
            "limit": lim,
            "passed": bool(finite_val is not None and finite_val <= lim),
        }

    fe_result = _check(fe_max_mhz, fe_lim)
    fe_result["units"] = "mHz"

    rfe_result = _check(rfe_max_hzs, rfe_lim)
    rfe_result["units"] = "Hz/s"

    result: dict[str, Any] = {"fe": fe_result, "rfe": rfe_result}

    if tve_max_pct is not None:
        tve_result = _check(tve_max_pct, tve_lim)
        tve_result["units"] = "%"
        result["tve"] = tve_result
        all_passed = (
            fe_result["passed"] and rfe_result["passed"] and tve_result["passed"]
        )
    else:
        all_passed = fe_result["passed"] and rfe_result["passed"]

    result["overall"] = {
        "passed": all_passed,
        "mode": "dynamic" if dynamic else "steady_state",
        "standard": "IEEE C37.118.1-2011",
    }
    return result
