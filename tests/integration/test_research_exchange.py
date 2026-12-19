"""Exercise the private bridge and independent crossing controls."""

import hashlib
import importlib.util
import math
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "research_exchange"


def module(path):
    spec = importlib.util.spec_from_file_location("private_bridge", path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def generate(tmp, kind, executable, algorithm=None):
    output = tmp / (kind + "_bridge.py")
    command = [
        sys.executable,
        str(EXAMPLE / "make_bridge.py"),
        "--kind",
        kind,
        "--executable",
        executable,
        "--output",
        str(output),
    ]
    if algorithm:
        command += ["--algorithm", str(EXAMPLE / algorithm)]
    subprocess.run(command, check=True)
    return output, command


def signal():
    t = [i / 10000 for i in range(2000)]
    v = [0.15 + math.sin(2 * math.pi * (60 * x + 2 * x * x)) for x in t]
    return t, v


def test_python_bridge_and_guards(tmp_path):
    path, command = generate(tmp_path, "python", sys.executable, "control.py")
    bridge = module(path)
    t, v = signal()
    values, ledger = bridge.run(t, v)
    assert (97 * 10, "declared_invalid") in ledger
    assert math.isnan(values[970]) and math.isfinite(values[-1])
    assert all(math.isnan(values[i]) for i, _ in ledger)
    assert bridge.estimate(t, v).shape == (len(t),)
    assert subprocess.run(command, capture_output=True).returncode != 0
    with pytest.raises(ValueError, match="uniform"):
        bridge.run([*t[:10], 1], v[:11])
    bridge.CONFIG["algorithm_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="Algorithm identity"):
        bridge.run(t, v)
    bridge.CONFIG["executable_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="Executable identity"):
        bridge.run(t, v)


@pytest.mark.parametrize("profile", ["ramp", "research"])
def test_julia_matches_python(tmp_path, profile):
    julia = shutil.which("julia")
    if not julia:
        pytest.skip("Julia unavailable")
    julia = subprocess.check_output(
        [
            julia,
            "--startup-file=no",
            "-e",
            "print(joinpath(Sys.BINDIR, Base.julia_exename()))",
        ],
        text=True,
    ).strip()
    p, _ = generate(tmp_path, "python", sys.executable, "control.py")
    j, _ = generate(tmp_path, "julia", julia, "control.jl")
    if profile == "research":
        from openfreqbench.application.research import observations

        t, v, truth, _ = observations("G5_E20_SNR_Sweep", 41000)
    else:
        t, v = signal()
        truth = [60 + 4 * x for x in t]
    a, la = module(p).run(t, v)
    b, lb = module(j).run(t, v)
    assert la == lb
    pairs = [(x, y) for x, y in zip(a, b) if math.isfinite(x)]
    assert pairs and max(abs(x - y) for x, y in pairs) < 1e-8

    # Canonical evidence at the declared six-decimal Hz precision.
    def evidence(values):
        text = "\n".join(
            "invalid" if not math.isfinite(x) else f"{x:.6f}" for x in values
        )
        return hashlib.sha256(text.encode()).hexdigest()

    assert evidence(a) == evidence(b)

    def rmse(values):
        errors = [(x - f) ** 2 for x, f in zip(values, truth) if math.isfinite(x)]
        return math.sqrt(sum(errors) / len(errors))

    assert abs(rmse(a) - rmse(b)) < 1e-8


def test_output_rejections(tmp_path):
    bridge = module(EXAMPLE / "bridge.py")
    output = tmp_path / "out.csv"
    output.write_text(
        "ofb-exchange-v1,abc\ntime_s,frequency_hz,valid\n0,NaN,1\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError):
        bridge.read_output(output, [0], "abc")
    output.write_text(
        "ofb-exchange-v1,abc\ntime_s,frequency_hz,valid\n0,0,1\n",
        encoding="utf-8",
    )
    values, ledger = bridge.read_output(output, [0], "abc")
    assert values == [0] and ledger == []
    with pytest.raises(ValueError):
        bridge.read_output(output, [0, 1], "abc")


def test_stale_output_rejected_for_different_voltage(tmp_path):
    bridge = module(EXAMPLE / "bridge.py")
    t, v = signal()

    def write_input(path, voltage):
        import csv

        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["time_s", "voltage_pu"])
            writer.writerows(zip(t, voltage))

    first, second, output = (
        tmp_path / "first.csv",
        tmp_path / "second.csv",
        tmp_path / "out.csv",
    )
    write_input(first, v)
    write_input(second, [x + 0.1 for x in v])
    subprocess.run(
        [sys.executable, str(EXAMPLE / "control.py"), str(first), str(output)],
        check=True,
    )
    bridge.read_output(output, t, bridge.digest(first))
    with pytest.raises(ValueError, match="input identity"):
        bridge.read_output(output, t, bridge.digest(second))


@pytest.mark.parametrize(
    "field",
    ["6_0.0", "\uff16\uff10.\uff10", "60\n.0", "nan", "1e999"],
)
def test_numeric_grammar(tmp_path, field):
    import csv

    bridge = module(EXAMPLE / "bridge.py")
    output = tmp_path / "out.csv"
    with output.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow([bridge.VERSION, "abc"])
        writer.writerow(["time_s", "frequency_hz", "valid"])
        writer.writerow(["0", field, "1"])
    with pytest.raises(ValueError):
        bridge.read_output(output, [0], "abc")


def test_duplicate_times_rejected(tmp_path):
    bridge = module(EXAMPLE / "bridge.py")
    output = tmp_path / "out.csv"
    output.write_text(
        "ofb-exchange-v1,abc\ntime_s,frequency_hz,valid\n0,60,1\n0,60,1\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="increasing"):
        bridge.read_output(output, [0, 0], "abc")


@pytest.mark.parametrize(
    "code,exception",
    [
        ("import time; time.sleep(10)", subprocess.TimeoutExpired),
        ("raise SystemExit(2)", subprocess.CalledProcessError),
    ],
)
def test_failed_process_cleans_temporary_files(tmp_path, monkeypatch, code, exception):
    import tempfile

    algorithm = tmp_path / "fail.py"
    algorithm.write_text(code, encoding="utf-8")
    output = tmp_path / "bridge.py"
    subprocess.run(
        [
            sys.executable,
            str(EXAMPLE / "make_bridge.py"),
            "--kind",
            "python",
            "--executable",
            sys.executable,
            "--algorithm",
            str(algorithm),
            "--timeout",
            "0.2",
            "--output",
            str(output),
        ],
        check=True,
    )
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    with pytest.raises(exception):
        module(output).run([0, 0.01], [0, 1])
    assert list(scratch.iterdir()) == []
