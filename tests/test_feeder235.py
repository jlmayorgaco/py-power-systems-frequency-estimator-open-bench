from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from scripts import feeder235 as f


def test_verified_fixture_and_tampering(tmp_path):
    p = tmp_path / f.MASTER
    p.parent.mkdir(parents=True)
    p.write_bytes(b"fixture")
    case = {"files": {f.MASTER: sha256(b"fixture").hexdigest()}}
    assert len(f.verify_source(tmp_path, case)) == 64
    p.write_bytes(b"changed")
    with pytest.raises(ValueError, match="digest"):
        f.verify_source(tmp_path, case)
    with pytest.raises(ValueError, match="unsafe"):
        f.verify_source(tmp_path, {"files": {"../outside": "0" * 64}})


def test_sequence_and_taps():
    a = np.exp(2j * np.pi / 3)
    np.testing.assert_allclose(
        f.sequences(np.array([1, a * a, a])),
        [0, 1, 0],
        atol=1e-14,
    )
    assert f.tap_value(1.025, 0.9, 1.1, 32) == 1.025
    for value in (float("nan"), 1.2, 1.001):
        with pytest.raises(ValueError):
            f.tap_value(value, 0.9, 1.1, 32)
    with pytest.raises(ValueError):
        f.sequences(np.ones(2))
    for minimum, maximum in ((1, 1), (1.1, 0.9), (float("nan"), 1.1)):
        with pytest.raises(ValueError):
            f.tap_value(1, minimum, maximum, 32)


def test_absent_phase_and_archive_mismatch(tmp_path):
    state = {"buses": {"671": {"phases": {}}}}
    with pytest.raises(ValueError, match="phase"):
        f.check_archive([state, state], {})
    with pytest.raises(ValueError, match="three phases"):
        f.derived(tmp_path, [state, state], {"bus": "671"}, "0" * 64)


def test_unavailable_engine(monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "dss", None)
    with pytest.raises(RuntimeError, match="opendss"):
        f.engine()


def test_nonconvergence(monkeypatch, tmp_path):
    master = tmp_path / f.MASTER
    master.parent.mkdir(parents=True)
    master.write_bytes(b"x")
    case = {
        "files": {f.MASTER: sha256(b"x").hexdigest()},
        "transformer": "reg1",
        "winding": 2,
    }
    tr = SimpleNamespace(MinTap=0.9, MaxTap=1.1, NumTaps=32)
    circ = SimpleNamespace(
        Transformers=tr,
        Solution=SimpleNamespace(Solve=lambda: None, Converged=False),
    )
    ctx = SimpleNamespace(Text=SimpleNamespace(Command=""), ActiveCircuit=circ)
    monkeypatch.setattr(f, "engine", lambda: SimpleNamespace(NewContext=lambda: ctx))
    with pytest.raises(RuntimeError, match="converge"):
        f.solve(tmp_path, case, 1, 1)


def test_optional_verified_feeder(tmp_path):
    source = Path("artifacts/ieee13-verified/source")
    if not source.is_dir():
        pytest.skip("Local verified feeder unavailable")
    import importlib.util
    import subprocess
    import sys

    if importlib.util.find_spec("dss") is None:
        pytest.skip("OpenDSS unavailable")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "scripts.feeder235",
            "--source",
            str(source),
            "--output",
            str(tmp_path / "export"),
            "--carrier",
        ],
        check=True,
    )
    from openfreqbench.io.physical import Domain, load_record

    assert load_record(tmp_path / "export/pre/671.npz").metadata.domain == Domain.PHASOR
    assert (
        load_record(tmp_path / "export/derived-carrier.npz").metadata.domain
        == Domain.RECONSTRUCTED
    )
