"""Offline acquisition checks for the pinned PMU source."""

import hashlib
import io
from pathlib import Path

import pytest
from scripts import fetch_pmu_record as pmu


def _pin(monkeypatch: pytest.MonkeyPatch, data: bytes) -> None:
    monkeypatch.setattr(pmu, "SIZE_BYTES", len(data))
    monkeypatch.setattr(pmu, "SHA256", hashlib.sha256(data).hexdigest())
    monkeypatch.setattr(
        pmu,
        "MD5",
        hashlib.md5(data, usedforsecurity=False).hexdigest(),
    )


def test_download_verifies_and_preserves_existing_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = b"pinned source bytes"
    _pin(monkeypatch, data)
    calls = []

    def open_url(*args: object, **kwargs: object) -> io.BytesIO:
        calls.append(args)
        return io.BytesIO(data)

    monkeypatch.setattr(pmu, "urlopen", open_url)
    path = tmp_path / "pmu.csv"
    pmu.fetch_record(path)
    assert path.read_bytes() == data
    pmu.fetch_record(path)
    assert len(calls) == 1
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="size"):
        pmu.fetch_record(path)
    assert path.read_bytes() == b"changed"
    assert len(calls) == 1


def test_corrupt_download_does_not_create_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _pin(monkeypatch, b"good")
    monkeypatch.setattr(pmu, "urlopen", lambda *args, **kwargs: io.BytesIO(b"evil"))
    path = tmp_path / "pmu.csv"
    with pytest.raises(ValueError, match="SHA-256"):
        pmu.fetch_record(path)
    assert not path.exists()


def test_published_md5_is_checked(monkeypatch: pytest.MonkeyPatch) -> None:
    _pin(monkeypatch, b"good")
    monkeypatch.setattr(pmu, "MD5", "0" * 32)
    with pytest.raises(ValueError, match="MD5"):
        pmu.verify_bytes(b"good")
