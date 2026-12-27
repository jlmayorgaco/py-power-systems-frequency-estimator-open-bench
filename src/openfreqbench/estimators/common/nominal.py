"""Opt-in nominal frequency shared by the estimators (#340).

``nominal_hz`` is read from the configuration. It is absent from most
``default_config()`` dictionaries, and leaving it out keeps the published outputs.
Each estimator replaces its class default ``NOMINAL_FREQ_HZ`` with the value
returned here, so the key acts wherever that estimator used the default:

* starting frequency, feed-forward term, startup mask and one-cycle windows of
  the PLL, FLL, EPLL and ANF loops
* starting frequency of RLS, RLS_VFF, TKEO_DESA2 and the zero-crossing methods,
  with the startup mask of the last ones
* centre of the Hilbert_IF filter, whose half-width stays at 40 Hz
* centre bin of Goertzel
* value delivered when a method has no estimate, which some methods mark valid

It does not move the validity band, clamps, windows given in samples, loop gains
or tuning grids. SOGI_PLL and RDFT read the key themselves and also accept values
outside 40 to 80 Hz. An output equal to the nominal may be an answer without a
measurement. The key can hurt: EPLL started at 50 Hz often ends at its 40 Hz clamp
on a 50 Hz tone. See docs/next/NOMINAL340.md for the evidence and limits.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from openfreqbench.estimators.common.types import EstimatorSpec


def nominal_frequency(config: Mapping[str, Any], spec: EstimatorSpec) -> float:
    """Return ``nominal_hz`` in Hz, or the default of ``spec`` when it is absent."""
    nominal = float(config.get("nominal_hz", spec.nominal_freq_hz))
    low, high = spec.min_valid_freq_hz, spec.max_valid_freq_hz
    if not low <= nominal <= high:
        raise ValueError(f"{spec.name} needs nominal_hz between {low} and {high} Hz")
    return nominal
