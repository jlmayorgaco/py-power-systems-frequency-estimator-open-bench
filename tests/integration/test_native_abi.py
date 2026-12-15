"""Native-library ABI failures are explicit and supported builds load every export."""

import ctypes as ct

import pytest

from openfreqbench.adapters.native import NativeBackend


class _FakeFunction:
    def __init__(self, result):
        self.result = result
        self.argtypes = None
        self.restype = None

    def __call__(self):
        return self.result


def test_missing_library_path_fails(tmp_path):
    with pytest.raises(FileNotFoundError):
        NativeBackend(tmp_path / "missing-native-library")


def test_wrong_abi_version_has_controlled_error(monkeypatch, tmp_path):
    class WrongVersionLibrary:
        ofb_abi_version = _FakeFunction(999)

    monkeypatch.setattr(ct, "CDLL", lambda _path: WrongVersionLibrary())
    library_path = tmp_path / "present.dll"
    library_path.touch()
    with pytest.raises(ValueError, match="Incompatible OpenFreqBench kernel ABI"):
        NativeBackend(library_path)


def test_compiled_library_exports_supported_abi_and_kernels(native):
    assert native._lib.ofb_abi_version() == 1
    assert callable(native._lib.ofb_zero_crossing_v1)
    assert callable(native._lib.ofb_ekf_v1)
