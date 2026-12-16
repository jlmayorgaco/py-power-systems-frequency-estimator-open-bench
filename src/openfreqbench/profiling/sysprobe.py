"""Small machine card without host names, usernames, paths or arbitrary environment values."""

from __future__ import annotations

from datetime import datetime, timezone
import os
import platform
from typing import Any

import numpy as np
import psutil
from threadpoolctl import threadpool_info


def blas_info() -> dict[str, Any]:
    """Return loaded BLAS runtimes and explicitly configured numeric thread limits."""
    env = {}
    for name in (
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "OMP_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
    ):
        value = os.getenv(name, "")
        if value.isascii() and value.isdigit() and len(value) <= 8:
            env[name] = int(value)
    pools = [item for item in threadpool_info() if item.get("user_api") == "blas"]
    vendors = sorted({str(p["internal_api"]) for p in pools if p.get("internal_api")})
    if not vendors and platform.system() == "Darwin":
        config = getattr(np.__config__, "CONFIG", {})
        if (
            "accelerate"
            in str(config.get("Build Dependencies", {}).get("blas", {})).lower()
        ):
            vendors = ["accelerate"]
    return {
        "vendor": ", ".join(vendors) or "unknown",
        "threads_env": env,
        "pool_threads": [
            p["num_threads"] for p in pools if isinstance(p.get("num_threads"), int)
        ],
        "note": None if vendors else "No loaded BLAS provider identified",
    }


def machine_profile() -> dict[str, Any]:
    """Record local CPU execution only. GPU probing is outside this CPU runner."""
    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "timezone": datetime.now().astimezone().tzname() or "unknown",
        "os": platform.system(),
        "kernel": platform.release(),
        "cpu": {
            "model": platform.processor() or platform.machine(),
            "logical": psutil.cpu_count(),
            "physical": psutil.cpu_count(logical=False),
        },
        "ram_bytes": int(psutil.virtual_memory().total),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "blas": blas_info(),
    }
