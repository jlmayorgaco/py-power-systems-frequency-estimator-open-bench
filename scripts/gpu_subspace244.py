"""Opt-in fp64 benchmark for chained rank-2 Hankel projections.

This isolates one ESPRIT-sized projection used in rank-two subspace iteration.
It does not implement an estimator or establish estimator parity.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import platform
import time
from typing import Any

import numpy as np
from threadpoolctl import threadpool_limits

ROWS, COLS, RANK = 83, 85, 2
WINDOW = ROWS + COLS - 1

SOURCE = r"""
#pragma OPENCL EXTENSION cl_khr_fp64 : enable
#pragma OPENCL FP_CONTRACT OFF
__kernel void project(__global const double *v, __global const double *b,
                      __global double *c, const int rows, const int cols,
                      const int input_dim, const int output_dim,
                      const int rank, const int batch) {
    const int q = get_global_id(0);
    const int total = batch * output_dim * rank;
    if (q >= total) return;
    const int r = q % rank;
    const int out = (q / rank) % output_dim;
    const int item = q / (output_dim * rank);
    double sum = 0.0;
    for (int j = 0; j < input_dim; ++j) {
        int row = out;
        int col = j;
        if (output_dim == cols) { row = j; col = out; }
        sum += v[item * (rows + cols - 1) + row + col]
             * b[item * input_dim * rank + j * rank + r];
    }
    c[q] = sum;
}
"""


def inputs(batch: int) -> tuple[np.ndarray, np.ndarray]:
    """Return P03 F34 block-0 voltage segments and seeded rank-2 Q probes.

    Each 167-sample segment ends at P03 index 3169 + 10*i inclusive,
    matching the causal window endpoint. Hankel entries are V[i+j].
    """
    if type(batch) is not int or batch < 1 or batch > 128:
        raise ValueError("batch must be an integer from 1 through 128")
    from openfreqbench.application.panel_signals import generate

    _, voltage, _, _ = generate("F34", 0)
    segments = np.stack(
        [voltage[3003 + 10 * i : 3003 + 10 * i + WINDOW] for i in range(batch)],
    ).astype(np.float64, copy=False)
    rng = np.random.default_rng(244)
    q = rng.standard_normal((batch, ROWS, RANK)).astype(np.float64, copy=False)
    if segments.shape != (batch, WINDOW) or q.shape != (batch, ROWS, RANK):
        raise ValueError("unexpected P03 projection input geometry")
    if not np.isfinite(segments).all() or not np.isfinite(q).all():
        raise ValueError("P03 projection inputs must be finite")
    return np.ascontiguousarray(segments), np.ascontiguousarray(q)


def _devices(cl: Any) -> list[Any]:
    try:
        platforms = cl.get_platforms()
    except Exception:
        return []
    devices = []
    for platform_item in platforms:
        try:
            candidates = platform_item.get_devices()
        except Exception:
            continue
        devices.extend(
            device
            for device in candidates
            if device.type & cl.device_type.GPU and device.double_fp_config
        )
    return devices


def run(cl: Any, output: Path, power: str, trials: int = 7) -> dict[str, Any]:
    if type(trials) is not int or trials < 3 or trials % 2 == 0:
        raise ValueError("Expected a first trial and an even number of paired trials")
    output.mkdir(parents=True, exist_ok=False)
    devices = _devices(cl)
    if not devices:
        (output / "unsupported.txt").write_text(
            "No OpenCL GPU with fp64 support, platform unavailable, or PyOpenCL absent.\n",
            encoding="utf-8",
        )
        return {"supported": False}

    device = next((item for item in devices if "Arc" in item.name), devices[0])
    policy = {
        "platform": platform.platform(),
        "processor": platform.processor(),
        "device": device.name,
        "driver": device.driver_version,
        "runtime": device.version,
        "power_scheme": power,
        "precision": "fp64",
        "fast_math": False,
        "operation": "X = H.T @ Q, Y = H @ X, rank 2, projection microbenchmark only",
        "hankel_shape": [ROWS, COLS],
        "rank": RANK,
        "batches": [1, 16, 128],
        "signal": "P03 synthetic F34 block 0, window endpoints 3169 + 10*i inclusive",
        "numpy": np.__version__,
        "pyopencl": cl.VERSION_TEXT,
        "trials": trials,
        "warm_trials": trials - 1,
        "blas_threads": 1,
    }
    (output / "policy.json").write_text(json.dumps(policy, indent=2), encoding="utf-8")
    setup_start = time.perf_counter()
    context = cl.Context([device])
    queue = cl.CommandQueue(
        context,
        properties=cl.command_queue_properties.PROFILING_ENABLE,
    )
    setup_seconds = time.perf_counter() - setup_start
    compile_start = time.perf_counter()
    program = cl.Program(context, SOURCE).build()
    compile_seconds = time.perf_counter() - compile_start
    kernel_x = cl.Kernel(program, "project")
    kernel_y = cl.Kernel(program, "project")

    records = []
    with threadpool_limits(limits=1):
        for batch in policy["batches"]:
            voltage, q = inputs(batch)
            # CPU reference uses explicit f64 matrix products over identical H.
            hankel = np.lib.stride_tricks.sliding_window_view(voltage, COLS, axis=1)
            hankel = np.ascontiguousarray(hankel, dtype=np.float64)
            if hankel.shape != (batch, ROWS, COLS):
                raise ValueError(f"unexpected Hankel geometry: {hankel.shape}")
            expected_x = np.matmul(np.swapaxes(hankel, 1, 2), q)
            expected_y = np.matmul(hankel, expected_x)
            if not np.isfinite(expected_x).all() or not np.isfinite(expected_y).all():
                raise ValueError("CPU reference produced nonfinite projections")

            x_host = np.empty((batch, COLS, RANK), dtype=np.float64)
            y_host = np.empty((batch, ROWS, RANK), dtype=np.float64)
            allocation_start = time.perf_counter()
            v_device = cl.Buffer(context, cl.mem_flags.READ_ONLY, voltage.nbytes)
            q_device = cl.Buffer(context, cl.mem_flags.READ_ONLY, q.nbytes)
            x_device = cl.Buffer(context, cl.mem_flags.READ_WRITE, x_host.nbytes)
            y_device = cl.Buffer(context, cl.mem_flags.WRITE_ONLY, y_host.nbytes)
            allocation_seconds = time.perf_counter() - allocation_start
            rows = []
            for trial in range(trials):
                cpu_first = trial % 2 == 0
                cpu_seconds = None
                if cpu_first:
                    cpu_start = time.perf_counter()
                    cpu_x = np.matmul(np.swapaxes(hankel, 1, 2), q)
                    cpu_y = np.matmul(hankel, cpu_x)
                    cpu_seconds = time.perf_counter() - cpu_start

                gpu_start = time.perf_counter()
                h2d_v = cl.enqueue_copy(queue, v_device, voltage, is_blocking=False)
                h2d_q = cl.enqueue_copy(queue, q_device, q, is_blocking=False)
                event_x = kernel_x(
                    queue,
                    (batch * COLS * RANK,),
                    None,
                    v_device,
                    q_device,
                    x_device,
                    np.int32(ROWS),
                    np.int32(COLS),
                    np.int32(ROWS),
                    np.int32(COLS),
                    np.int32(RANK),
                    np.int32(batch),
                )
                event_y = kernel_y(
                    queue,
                    (batch * ROWS * RANK,),
                    None,
                    v_device,
                    x_device,
                    y_device,
                    np.int32(ROWS),
                    np.int32(COLS),
                    np.int32(COLS),
                    np.int32(ROWS),
                    np.int32(RANK),
                    np.int32(batch),
                )
                d2h_x = cl.enqueue_copy(queue, x_host, x_device, is_blocking=False)
                d2h_y = cl.enqueue_copy(queue, y_host, y_device, is_blocking=False)
                d2h_y.wait()
                gpu_seconds = time.perf_counter() - gpu_start
                if not cpu_first:
                    cpu_start = time.perf_counter()
                    cpu_x = np.matmul(np.swapaxes(hankel, 1, 2), q)
                    cpu_y = np.matmul(hankel, cpu_x)
                    cpu_seconds = time.perf_counter() - cpu_start

                if not all(
                    np.isfinite(value).all() for value in (x_host, y_host, cpu_x, cpu_y)
                ):
                    raise ValueError("nonfinite projection output")
                np.testing.assert_allclose(x_host, cpu_x, rtol=2e-13, atol=2e-13)
                np.testing.assert_allclose(y_host, cpu_y, rtol=2e-13, atol=2e-13)
                rows.append(
                    {
                        "trial": trial,
                        "cpu_first": cpu_first,
                        "cpu_seconds": cpu_seconds,
                        "gpu_end_to_end_seconds": gpu_seconds,
                        "device_allocation_seconds_once": allocation_seconds,
                        "h2d_seconds": sum(
                            (event.profile.end - event.profile.start) * 1e-9
                            for event in (h2d_v, h2d_q)
                        ),
                        "kernel_seconds": sum(
                            (event.profile.end - event.profile.start) * 1e-9
                            for event in (event_x, event_y)
                        ),
                        "d2h_seconds": sum(
                            (event.profile.end - event.profile.start) * 1e-9
                            for event in (d2h_x, d2h_y)
                        ),
                        "transfer_bytes": voltage.nbytes
                        + q.nbytes
                        + x_host.nbytes
                        + y_host.nbytes,
                        "device_buffer_bytes": voltage.nbytes
                        + q.nbytes
                        + x_host.nbytes
                        + y_host.nbytes,
                        "max_abs_error": float(
                            max(
                                np.max(np.abs(x_host - cpu_x)),
                                np.max(np.abs(y_host - cpu_y)),
                            ),
                        ),
                    },
                )
            records.append(
                {
                    "batch": batch,
                    "rows": rows,
                    "median_cpu_seconds": float(
                        np.median([row["cpu_seconds"] for row in rows[1:]]),
                    ),
                    "median_gpu_end_to_end_seconds": float(
                        np.median([row["gpu_end_to_end_seconds"] for row in rows[1:]]),
                    ),
                    "median_kernel_seconds": float(
                        np.median([row["kernel_seconds"] for row in rows[1:]]),
                    ),
                },
            )

    report = {
        "setup_seconds": setup_seconds,
        "compile_seconds": compile_seconds,
        "batches": records,
        "conclusion": "projection-only parity; no full estimator parity is measured",
    }
    (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--power", required=True)
    args = parser.parse_args()
    try:
        import pyopencl as cl
    except ImportError:
        args.output.mkdir(parents=True, exist_ok=False)
        (args.output / "unsupported.txt").write_text(
            "PyOpenCL is unavailable.\n",
            encoding="utf-8",
        )
        raise SystemExit(0) from None
    print(json.dumps(run(cl, args.output, args.power), indent=2))
