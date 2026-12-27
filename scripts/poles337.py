"""Audit pole radii on four prespecified Prony updates of every primary record."""

from __future__ import annotations

import argparse
import ctypes as ct
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np
from scripts.build338 import FLAGS
from scripts.build_lab import ROOT
from scripts.report233 import write_csv

from openfreqbench.application.panel_protocol import file_sha
from openfreqbench.application.panel_signals import BLOCKS, PRIMARY, generate

UPDATES = (339, 3019, 3029, 7999)
WRAPPER = """
#include "subspace337.cpp"
OFB_EXPORT double radius337(const double* samples, double* radius) {
    unsigned char reason = 0;
    return ofb337::prony(samples, reason, radius);
}
"""


def compile_probe(compiler, folder):
    wrapper = folder / "probe.cpp"
    wrapper.write_text(WRAPPER, encoding="utf8")
    out = folder / ("probe.dll" if sys.platform == "win32" else "probe.so")
    subprocess.run(
        [
            str(compiler),
            *(["c++"] if compiler.stem == "zig" else []),
            *([] if sys.platform == "win32" else ["-fPIC"]),
            *FLAGS,
            "-shared",
            "-I",
            str(ROOT / "native"),
            str(wrapper),
            "-o",
            str(out),
        ],
        check=True,
    )
    return out


def svd_pole(v):
    h = np.lib.stride_tricks.sliding_window_view(v, 168).copy()
    u, s, _ = np.linalg.svd(h, full_matrices=False)
    p = int(np.clip(np.count_nonzero(s > 1e-6 * s[0]), 2, 4))
    coeff = np.linalg.lstsq(u[:-1, :p], u[1:, :p], rcond=1e-6)[0]
    roots = np.linalg.eigvals(coeff.astype(np.complex128))
    poles = [(abs(z), np.angle(z) / (2 * np.pi * 1e-4)) for z in roots]
    return max(
        ((r, f) for r, f in poles if 0.5 <= r <= 1.5 and 10 <= f <= 120),
        key=lambda x: x[0],
        default=(-1.0, np.nan),
    )


def audit(binary, output):
    probe = ct.CDLL(str(binary)).radius337
    probe.argtypes = [ct.c_void_p, ct.POINTER(ct.c_double)]
    probe.restype = ct.c_double
    rows = []
    for b in range(BLOCKS):
        for case in PRIMARY:
            x = generate(case, b)[1]
            for end in UPDATES:
                voltage = np.ascontiguousarray(x[end - 332 : end + 1], dtype=np.float64)
                amp, hz = svd_pole(voltage)
                radius = ct.c_double()
                f = probe(voltage.ctypes.data, ct.byref(radius))
                if not np.isclose(
                    f,
                    hz,
                    atol=1e-8,
                    rtol=1e-10,
                    equal_nan=True,
                ) or not np.isclose(
                    radius.value,
                    amp,
                    atol=1e-8,
                    rtol=1e-10,
                ):
                    raise ValueError(
                        f"Pole mismatch {case}-{b:02}[{end}] {f} {hz} {radius.value} {amp}",
                    )
                rows.append(
                    dict(
                        case=case,
                        block=b,
                        end=end,
                        reference_hz=hz,
                        estimate_hz=f,
                        reference_radius=amp,
                        radius=radius.value,
                        delta_radius=abs(radius.value - amp),
                    ),
                )
        print(f"Audited {b+1} / {BLOCKS} blocks", flush=True)
    write_csv(output, rows)
    print(
        json.dumps(
            dict(
                updates=len(rows),
                max_radius_delta=max(r["delta_radius"] for r in rows),
                sha256=file_sha(output),
            ),
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--probe", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.probe:
        audit(args.probe, args.output)
    else:
        # A subprocess releases the loaded library before Windows cleanup.
        with TemporaryDirectory() as directory:
            lib = compile_probe(args.compiler, Path(directory))
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "scripts.poles337",
                    *sys.argv[1:],
                    "--probe",
                    str(lib),
                ],
                check=True,
            )
