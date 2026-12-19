import numpy as np
import pytest
from scripts import stream233 as stream


def test_resume_binds_case_backend_and_workers(tmp_path):
    payload = dict(identity="machine", backend="native", workers=2, case=3)
    record = dict(payload=payload, sha256=stream.hash_bytes(stream.encode(payload)))
    path = tmp_path / "native-2-003.json"
    path.write_bytes(stream.encode(record))
    args = (str(tmp_path), "unused", "native", 2, 3, "machine")
    assert stream.job(args)["resumed"]
    for backend, workers, case in (
        ("python", 2, 3),
        ("native", 4, 3),
        ("native", 2, 4),
    ):
        target = tmp_path / f"{backend}-{workers}-{case:03}.json"
        target.write_bytes(path.read_bytes())
        with pytest.raises(ValueError, match="Invalid resume"):
            stream.job((str(tmp_path), "unused", backend, workers, case, "machine"))


def test_reference_cache_rejects_corruption(tmp_path):
    path = tmp_path / "reference.npz"
    stream.prepare_reference(path, 0)
    stream.prepare_reference(path, 0)
    with np.load(path, allow_pickle=False) as cache:
        arrays = {key: cache[key] for key in cache.files}
    arrays["hz"][0] += 1
    np.savez(path, **arrays)
    with pytest.raises(ValueError, match="Invalid reference cache"):
        stream.prepare_reference(path, 0)
