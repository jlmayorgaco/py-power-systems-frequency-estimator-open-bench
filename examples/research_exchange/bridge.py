"""Trusted local offline CSV bridge. Generate a pinned copy with make_bridge.py."""

import csv
import hashlib
from itertools import pairwise
import math
from pathlib import Path
import re
import subprocess
import tempfile

CONFIG = None  # Replaced by make_bridge.py in the private generated copy.
VERSION = "ofb-exchange-v1"
NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


def finite_number(value):
    if not NUMBER.fullmatch(value):
        raise ValueError("Invalid numeric field")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("Nonfinite numeric field")
    return result


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def read_output(path, times, input_sha256):
    """Validate one aligned row per sample and return values and a frame ledger."""
    values, ledger = [], []
    with open(path, newline="", encoding="utf-8") as stream:
        reader = csv.reader(stream, strict=True)
        if next(reader, None) != [VERSION, input_sha256]:
            raise ValueError("Exchange version or input identity mismatch")
        if next(reader, None) != ["time_s", "frequency_hz", "valid"]:
            raise ValueError("Invalid output header")
        for i, row in enumerate(reader):
            if i >= len(times) or len(row) != 3:
                raise ValueError("Invalid output shape")
            t, frequency, valid = row
            timestamp = finite_number(t)
            if timestamp != float(times[i]) or (i and timestamp <= float(times[i - 1])):
                raise ValueError(
                    "Output timestamps must match the increasing input grid",
                )
            if valid == "0" and frequency == "":
                values.append(float("nan"))
                ledger.append((i, "declared_invalid"))
            elif valid == "1":
                values.append(finite_number(frequency))
            else:
                raise ValueError("Invalid frequency or validity")
    if len(values) != len(times):
        raise ValueError("Missing output rows")
    return values, ledger


def run(t_s, v_pu):
    """Return aligned Hz values and rejected frame indices with reasons."""
    if CONFIG is None:
        raise ValueError("Generate a pinned bridge first")
    times, voltage = list(map(float, t_s)), list(map(float, v_pu))
    if len(times) < 2 or len(times) != len(voltage):
        raise ValueError("Expected matching vectors with at least two samples")
    if not all(map(math.isfinite, times + voltage)) or times[0] != 0:
        raise ValueError("Expected finite observations on a zero-origin grid")
    dt = times[1]
    if (
        dt <= 0
        or any(b <= a for a, b in pairwise(times))
        or any(abs(t - i * dt) > 1e-12 for i, t in enumerate(times))
    ):
        raise ValueError("Expected uniform sample times")
    exe = Path(CONFIG["executable"])
    if digest(exe) != CONFIG["executable_sha256"]:
        raise ValueError("Executable identity changed")
    args = [str(exe)]
    if CONFIG["kind"] != "native":
        algorithm = Path(CONFIG["algorithm"])
        if digest(algorithm) != CONFIG["algorithm_sha256"]:
            raise ValueError("Algorithm identity changed")
        args += ["-I"] if CONFIG["kind"] == "python" else ["--startup-file=no"]
        args.append(str(algorithm))
    with tempfile.TemporaryDirectory(prefix="ofb-exchange-") as directory:
        inp, out = Path(directory) / "input.csv", Path(directory) / "output.csv"
        with inp.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["time_s", "voltage_pu"])
            writer.writerows(zip(times, voltage))
        input_hash = digest(inp)
        subprocess.run(
            [*args, str(inp), str(out)],
            shell=False,
            check=True,
            timeout=CONFIG["timeout_s"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if digest(inp) != input_hash:
            raise ValueError("Input file changed during execution")
        return read_output(out, times, input_hash)


def estimate(t_s, v_pu):
    """OpenFreqBench offline entry point."""
    import numpy as np

    values, _ledger = run(t_s, v_pu)
    return np.asarray(values, dtype=float)
