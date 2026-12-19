"""Single opt-in GPU candidate for #244. Compare ordered f64 reductions including transfers."""

import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
from scripts.accel244 import fixtures, portable, run_batch

SOURCE = """
#pragma OPENCL EXTENSION cl_khr_fp64 : enable
#pragma OPENCL FP_CONTRACT OFF
__kernel void terms(__global const double *x, __global const double *y, __global double *z){
 size_t i=get_global_id(0);
 double d=x[i]-y[i];
 z[i]=d*d;
}
"""


def bench(cl, output, power):
    output.mkdir(parents=True, exist_ok=False)
    start = perf_counter()
    cards = [
        d
        for p in cl.get_platforms()
        for d in p.get_devices()
        if d.type & cl.device_type.GPU and d.double_fp_config
    ]
    if not cards:
        (output / "unsupported.txt").write_text(
            "No GPU with OpenCL f64 support. Use CPU.",
        )
        return
    d = cards[0]
    policy = dict(
        device=d.name,
        driver=d.driver_version,
        runtime=d.version,
        power=power,
        batches=[1, 8, 32, 128],
        samples=8001,
        seed=244,
        warm_pairs=7,
        candidate="terms-only",
        precision="f64",
        atol=0,
        rtol=0,
        pyopencl=cl.VERSION_TEXT,
        numpy=np.__version__,
    )
    (output / "policy.json").write_text(json.dumps(policy, indent=2), encoding="utf8")
    ctx = cl.Context([d])
    queue = cl.CommandQueue(
        ctx,
        properties=cl.command_queue_properties.PROFILING_ENABLE,
    )
    setup = perf_counter() - start
    start = perf_counter()
    kernel = cl.Program(ctx, SOURCE).build().terms
    build = perf_counter() - start
    rows = []
    for count in policy["batches"]:
        data = fixtures(count)
        y, t, valid, age = data
        size = y.nbytes
        a, b = (cl.Buffer(ctx, cl.mem_flags.READ_ONLY, size) for _ in range(2))
        c = cl.Buffer(ctx, cl.mem_flags.WRITE_ONLY, size)
        for trial in range(policy["warm_pairs"] + 1):

            def cpu(data=data):
                begin = perf_counter()
                result = run_batch(data, portable, 1)
                return result, perf_counter() - begin

            if trial % 2 == 0:
                expected, baseline = cpu()
            begin = perf_counter()
            out = np.empty_like(y)
            events = [
                cl.enqueue_copy(queue, a, y, is_blocking=False),
                cl.enqueue_copy(queue, b, t, is_blocking=False),
                kernel(queue, (y.size,), None, a, b, c),
                cl.enqueue_copy(queue, out, c, is_blocking=False),
            ]
            events[-1].wait()
            sync = perf_counter() - begin
            # Use the exact same host reduction and window order as the CPU.
            iterator = iter(out)
            result = run_batch(
                data,
                lambda _a, _b, dest, it=iterator: np.copyto(dest, next(it)),
                1,
            )
            wall = perf_counter() - begin
            if trial % 2:
                expected, baseline = cpu()
            np.testing.assert_array_equal(out, (y - t) ** 2)
            np.testing.assert_array_equal(result, expected)
            durations = [(e.profile.end - e.profile.start) * 1e-9 for e in events]
            rows.append(
                dict(
                    batch=count,
                    trial=trial,
                    cpu=baseline,
                    wall=wall,
                    dispatch_to_sync=sync,
                    h2d=sum(durations[:2]),
                    kernel=durations[2],
                    d2h=durations[3],
                    bytes_device=3 * size,
                    max_error=0,
                    p99_error=0,
                    missing=int((~valid).sum()),
                    max_age=int(age[valid].max()),
                ),
            )
    (output / "report.json").write_text(
        json.dumps(dict(setup=setup, build=build, rows=rows), indent=2),
    )
    for count in policy["batches"]:
        print(
            count,
            [
                float(
                    np.median(
                        [s[key] for s in rows if s["batch"] == count and s["trial"]],
                    ),
                )
                for key in ("cpu", "wall")
            ],
        )


if __name__ == "__main__":
    import pyopencl as cl

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--power", required=True)
    args = parser.parse_args()
    bench(cl, args.output, args.power)
