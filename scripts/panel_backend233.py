"""Opt-in C++ implementation of the two P03 convolution filters.

Keep the frozen source, reference signal and output clocks intact. Only the
child executing a full block installs this adapter. There is no native fallback.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from scripts import native233, profile232_production as profiler
from web.panel import coefficients233

from openfreqbench.application.panel_protocol import MODULES, file_sha
from openfreqbench.runners import panel


def identity(library):
    return {
        "name": "paired-filters-233-v1",
        "library_sha256": file_sha(Path(library)),
        "adapter_sources": {
            Path(f).name: file_sha(Path(f))
            for f in (__file__, native233.__file__, coefficients233.__file__)
        },
        "methods": ["ipdft", "tft"],
    }


def initialize(folder, specs, library, expected):
    """Bind one trusted library and independent coefficients per worker."""
    if identity(library) != expected:
        raise ValueError("Changed filter backend")
    lib = native233.Native233(Path(library))
    original = panel._predict
    config = {}

    def predict(index, estimator, kwargs, t, v):
        name = MODULES[index]
        if name not in ("ipdft", "tft"):
            return original(index, estimator, kwargs, t, v)
        if (
            len(t) != len(v)
            or len(v) not in (6001, 8001)
            or not np.allclose(np.diff(t), 0.0001, rtol=0, atol=1e-12)
        ):
            raise ValueError("P03 kernels require the original 10 kHz sample grid")
        code, weights = config[name]
        return lib(code, v, weights)

    panel._predict = predict
    profiler.initialize(folder, specs)
    for name in expected["methods"]:
        cls, kw = panel._classes[MODULES.index(name)]
        config[name] = coefficients233.parameters(name, cls(**kw))
