"""Optional native CPU integration fixture."""

import os
from pathlib import Path
import sys

import pytest

from openfreqbench.adapters.native import NativeBackend


@pytest.fixture(scope="module")
def native():
    override = os.environ.get("OFB_NATIVE_LIBRARY")
    ext = {"win32": ".dll", "darwin": ".dylib"}.get(sys.platform, ".so")
    path = (
        Path(__file__).resolve().parents[2] / "build" / "native" / ("ofb_kernels" + ext)
    )
    if not override and not path.is_file():
        pytest.skip("Optional C++ integration requires python scripts/build_native.py")
    return NativeBackend(Path(override) if override else path)
