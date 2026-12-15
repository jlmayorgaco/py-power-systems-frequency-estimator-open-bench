"""Optional EKF-only comparison. Requires PyOpenCL and an FP64 OpenCL GPU."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
from time import perf_counter_ns

import numpy as np

from openfreqbench.adapters.native import NativeBackend
from openfreqbench.core.seed_schedule import SeedSchedule
from openfreqbench.estimators.monophasic.f1_kalman.ekf_freq import EKFFreqEstimator
from openfreqbench.scenarios.g4.ibr_fault_v1 import IbrFaultV1


def compare(cl, context, queue, kernel, native, runs):
    voltage = np.stack(
        [
            IbrFaultV1(duration_s=1.6, seed=s).build().state.v[:, 0]
            for s in SeedSchedule(42, runs).seeds()
        ],
    )
    # Adjacent lanes access the same sample of consecutive seeds.
    v = np.empty_like(voltage.T, order="C")
    y = np.empty_like(v)
    mask = np.empty(v.shape, dtype=np.uint8)
    vi, yo, mo = (
        cl.Buffer(context, cl.mem_flags.READ_WRITE, a.nbytes) for a in (v, y, mask)
    )
    params = EKFFreqEstimator.default_config()
    fs = np.float64(10000.0)
    q, r = np.float64(params["q_omega"]), np.float64(params["r"])
    timings = {"cpu_ms": [], "gpu_ms": [], "device_ms": []}

    def gpu():
        np.copyto(v, voltage.T)
        cl.enqueue_copy(queue, vi, v, is_blocking=False)
        event = kernel(queue, (runs,), None, vi, yo, mo, np.uint32(len(v)), fs, q, r)
        cl.enqueue_copy(queue, y, yo, is_blocking=False)
        cl.enqueue_copy(queue, mask, mo, is_blocking=True)
        return y.T.copy(), mask.T.astype(bool, order="C"), event

    compute = native("EKF_Freq").compute
    max_error = 0.0
    with ThreadPoolExecutor(max_workers=4) as pool:
        for i in range(-1, 9):
            for engine in ("cpu_ms", "gpu_ms") if i % 2 else ("gpu_ms", "cpu_ms"):
                start = perf_counter_ns()
                if engine == "cpu_ms":
                    ref = list(pool.map(lambda row: compute(row, fs, 60.0), voltage))
                else:
                    values, valid, event = gpu()
                elapsed = (perf_counter_ns() - start) / 1e6
                if i >= 0:
                    timings[engine].append(elapsed)
            if i >= 0:
                timings["device_ms"].append(
                    (event.profile.end - event.profile.start) / 1e6,
                )
            for j, (hz, flags) in enumerate(ref):
                if not np.array_equal(flags, valid[j]):
                    raise ValueError(f"Mask mismatch at trial {j}")
                error = float(np.max(np.abs(hz - values[j])))
                if not error <= 1e-8:
                    raise ValueError(f"Frequency mismatch at trial {j}: {error}")
                max_error = max(max_error, error)
            del ref, values, valid
    return {
        "runs": runs,
        "max_error_hz": max_error,
        "mask_mismatches": 0,
        "median": {k: median(times) for k, times in timings.items()},
        "times": timings,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    import pyopencl as cl

    devices = [
        d
        for p in cl.get_platforms()
        for d in p.get_devices(cl.device_type.GPU)
        if d.double_fp_config and "cl_khr_fp64" in d.extensions.split()
    ]
    if not devices:
        parser.error("A double-precision OpenCL GPU is required")
    device = devices[0]
    ctx = cl.Context([device])
    queue = cl.CommandQueue(
        ctx,
        properties=cl.command_queue_properties.PROFILING_ENABLE,
    )
    source = Path(__file__).parent / "probes" / "ekf_fp64.cl"
    program = cl.Program(ctx, source.read_text(encoding="utf-8")).build()
    kernel = program.ekf
    native = NativeBackend(args.library)
    results = []
    for runs in (8, 128, 512):
        row = compare(cl, ctx, queue, kernel, native, runs)
        print(runs, row["median"], row["max_error_hz"], flush=True)
        results.append(row)
    report = {
        "device": device.name,
        "driver": device.driver_version,
        "runtime": device.version,
        "pyopencl": cl.VERSION_TEXT,
        "numpy": np.__version__,
        "cpu_workers": 4,
        "library_sha256": sha256(native.path.read_bytes()).hexdigest(),
        "kernel_sha256": sha256(source.read_bytes()).hexdigest(),
        "estimator": "EKF_Freq",
        "master_seed": 42,
        "samples": 16000,
        "results": results,
    }
    if args.output:
        with args.output.open("x", encoding="utf-8") as f:
            f.write(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
