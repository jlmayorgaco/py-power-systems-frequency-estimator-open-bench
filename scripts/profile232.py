"""Profile paired-209 synthetic workloads and verified report replay."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
import csv
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
from tempfile import TemporaryDirectory
import time

if __name__ in ("__main__", "__mp_main__"):
    # Set before importing numerical libraries, including in spawned workers.
    for variable in (
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "OMP_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
    ):
        os.environ[variable] = "1"

import numpy as np
import psutil
from threadpoolctl import threadpool_info, threadpool_limits

from openfreqbench.application.panel_signals import PRIMARY, generate
from openfreqbench.estimators.monophasic.f6_time_frequency.tkeo_backward import (
    TKEOBackwardV1,
)
from openfreqbench.runners import panel

_clock = time.perf_counter


def scalar(v):
    model = TKEOBackwardV1()
    values = [model.update(float(x)) for x in v]
    hz, valid, codes = zip(*values, strict=True)
    return (
        np.asarray(hz),
        np.asarray(valid),
        np.asarray(codes, dtype=np.uint8),
    ), model.snapshot()


def block(v):
    model = TKEOBackwardV1()
    return model.process_block(v), model.snapshot()


def parity(a, b):
    for x, y in zip(a[0], b[0], strict=True):
        if x.dtype != y.dtype:
            raise ValueError("dtype mismatch")
        np.testing.assert_array_equal(x, y)
    if a[1] != b[1]:
        raise ValueError("state mismatch")


def measure(cases, repetitions=5):
    """One warm-up per case, then rotate order to reduce order bias."""
    if repetitions < 1:
        raise ValueError("Expected positive repetitions")
    for fn in cases.values():
        fn()
    rows = []
    keys = list(cases)
    for rep in range(repetitions):
        for name in keys[rep % len(keys) :] + keys[: rep % len(keys)]:
            start = _clock()
            cases[name]()
            elapsed = _clock() - start
            records = (
                60
                if name.startswith("sixty_")
                else 8 if name.startswith("eight_") else 1
            )
            rows.append(
                dict(
                    case=name,
                    repetition=rep,
                    seconds=elapsed,
                    records=records,
                    records_per_second=records / elapsed,
                ),
            )
    return rows


def reuse_inputs():
    inputs = [generate(c, 0) for c in PRIMARY[:8]]
    # Two consumers receive the same immutable-in-practice voltage arrays.
    return [[item[1] for item in inputs] for _ in range(2)]


def reacquire():
    return [[generate(c, 0)[1] for c in PRIMARY[:8]] for _ in range(2)]


def check_reuse():
    for a, b in zip(reuse_inputs(), reacquire(), strict=True):
        for x, y in zip(a, b, strict=True):
            np.testing.assert_array_equal(x, y)
            if x.dtype != y.dtype:
                raise ValueError("dtype mismatch")


def _worker(job):
    case, seed = job
    _, v, _, _ = generate(case, seed)
    return block(v)[0]


def workers_run(workers):
    jobs = [("F34", seed) for seed in range(60)]
    if workers == 1:
        return list(map(_worker, jobs))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(_worker, jobs, chunksize=4))


def check_outputs(a, b):
    for x, y in zip(a, b, strict=True):
        for u, v in zip(x, y, strict=True):
            np.testing.assert_array_equal(u, v)
            if u.dtype != v.dtype:
                raise ValueError("dtype mismatch")


def card():
    return dict(
        platform=platform.platform(),
        processor=platform.processor(),
        logical_cpus=os.cpu_count(),
        cpu_percent=psutil.cpu_percent(),
        python=platform.python_version(),
        numpy=np.__version__,
        libraries=threadpool_info(),
        numpy_build=str(np.__config__.show(mode="dicts")),
        thread_limit=1,
        revision=subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            text=True,
        ).strip(),
    )


def summary(rows):
    result = {}
    for name in dict.fromkeys(r["case"] for r in rows):
        values = [r["seconds"] for r in rows if r["case"] == name]
        result[name] = dict(
            median=statistics.median(values),
            minimum=min(values),
            maximum=max(values),
        )
    return result


def write_rows(path, rows):
    with path.open("w", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


@contextmanager
def timed(stages, name):
    start = _clock()
    try:
        yield
    finally:
        stages[name] = stages.get(name, 0.0) + _clock() - start


def replay(evidence, output):
    """Run the real report pipeline, timing its existing boundaries."""
    from openfreqbench.reports.panel import render_page
    from openfreqbench.reports.panel_figures import render_figures
    from openfreqbench.reports.panel_trace import render_trace
    from openfreqbench.runners import panel_report as report

    stages = {}
    original_records, original_score, original_effects = (
        report.records,
        report.score,
        report.summarize_effects,
    )

    def records(*args, **kwargs):
        it = iter(original_records(*args, **kwargs))
        while True:
            with timed(stages, "verified_input_read_and_reconstruction"):
                try:
                    item = next(it)
                except StopIteration:
                    return
            yield item

    def score(*args, **kwargs):
        with timed(stages, "scoring"):
            return original_score(*args, **kwargs)

    def effects(*args, **kwargs):
        with timed(stages, "confidence_intervals_and_effects"):
            return original_effects(*args, **kwargs)

    report.records, report.score, report.summarize_effects = records, score, effects
    try:
        with timed(stages, "tables_total"):
            result = report._tables(evidence, output)
        stages["table_persistence_and_other_residual"] = stages["tables_total"] - sum(
            stages[k]
            for k in (
                "verified_input_read_and_reconstruction",
                "scoring",
                "confidence_intervals_and_effects",
            )
        )
        with timed(stages, "figure_rendering"):
            render_figures(output)
            render_trace(output)
        with timed(stages, "html_rendering"):
            render_page(output)
        with timed(stages, "inventory"):
            report.write_report_inventory(output)
    finally:
        report.records, report.score, report.summarize_effects = (
            original_records,
            original_score,
            original_effects,
        )
    return stages, result


def profile_methods(repo):
    """One descriptive first call per method on the same F34 record."""
    rows = []
    with TemporaryDirectory(prefix="ofb232-") as tmp, threadpool_limits(limits=1):
        root = Path(tmp).resolve()
        start = _clock()
        specs = panel.source(repo, root)
        panel._init(str(root), specs)
        setup = _clock() - start
        t, v, _, _ = generate("F34", 0)
        for i, (estimator, kwargs) in enumerate(panel._classes):
            start = _clock()
            try:
                y = panel._predict(i, estimator, kwargs, t, v)
                status = (
                    "ok"
                    if y.shape == t.shape and np.isfinite(y).any()
                    else "unavailable"
                )
            except Exception as exc:
                status = type(exc).__name__
            rows.append(
                dict(case=panel.MODULES[i], seconds=_clock() - start, status=status),
            )
    return setup, rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="New output directory",
    )
    parser.add_argument("--repetitions", type=int, default=5)
    parser.add_argument("--workers", type=int, nargs="+", default=[1, 2, 4])
    parser.add_argument(
        "--replay",
        type=Path,
        help="Verified #209 run directory; full one-off report replay",
    )
    parser.add_argument(
        "--paper-repo",
        type=Path,
        help="Pinned P03 checkout for decomposition profiling",
    )
    parser.add_argument("--method-profile", action="store_true")
    parser.add_argument("--replay-only", action="store_true")
    parser.add_argument(
        "--full",
        action="store_true",
        help="Also generate a fresh complete panel; requires --paper-repo",
    )
    args = parser.parse_args()
    if not args.workers or any(w < 1 or w > 16 for w in args.workers):
        parser.error("workers must be in 1..16")
    if args.full and not args.paper_repo:
        parser.error("--full requires --paper-repo")
    args.output.mkdir(parents=True, exist_ok=False)
    stages = {}
    if args.method_profile:
        if not args.paper_repo:
            parser.error("--method-profile requires --paper-repo")
        setup, methods = profile_methods(args.paper_repo)
        write_rows(args.output / "methods.csv", methods)
        (args.output / "methods.json").write_text(
            json.dumps(
                dict(
                    source_setup_seconds=setup,
                    machine=card(),
                    failed_count=sum(r["status"] != "ok" for r in methods),
                ),
                indent=2,
            ),
            encoding="utf8",
        )
        return
    if args.replay_only:
        if not args.replay:
            parser.error("--replay-only requires --replay")
        folder = args.output / "report"
        folder.mkdir()
        start = _clock()
        with threadpool_limits(limits=1):
            stages, result = replay(args.replay, folder)
        stages["full_report_replay"] = _clock() - start
        (args.output / "summary.json").write_text(
            json.dumps(
                dict(
                    machine=card(),
                    stages_seconds=stages,
                    replay_summary=result,
                    peak_parent_working_set_bytes=getattr(
                        psutil.Process().memory_info(),
                        "peak_wset",
                        psutil.Process().memory_info().rss,
                    ),
                    bytes_written=sum(
                        p.stat().st_size for p in folder.rglob("*") if p.is_file()
                    ),
                ),
                indent=2,
            ),
            encoding="utf8",
        )
        return
    with threadpool_limits(limits=1):
        start = _clock()
        _, v, _, _ = generate("F34", 0)
        parity(scalar(v), block(v))
        cold = _clock() - start
        check_reuse()
        rows = measure(
            {
                "one_scalar": lambda: scalar(v),
                "one_block": lambda: block(v),
                "eight_reacquire": reacquire,
                "eight_reuse": reuse_inputs,
            },
            args.repetitions,
        )
        baseline = workers_run(1)
        for w in args.workers:
            check_outputs(baseline, workers_run(w))
        rows += measure(
            {
                f"sixty_tkeo_workers_{w}": lambda w=w: workers_run(w)
                for w in args.workers
            },
            args.repetitions,
        )
        if args.paper_repo:
            with TemporaryDirectory(prefix="ofb232-") as tmp:
                with timed(stages, "source_extraction_and_configuration"):
                    root = Path(tmp).resolve()
                    specs = panel.source(args.paper_repo, root)
                    panel._init(str(root), specs)
                idx = panel.MODULES.index("prony")
                estimator, kwargs = panel._classes[idx]

                def predict(seed):
                    t, voltage, _, _ = generate("F34", seed)
                    return panel._predict(idx, estimator, kwargs, t, voltage)

                with timed(stages, "prony_first_call_including_jit"):
                    predict(0)
                rows += measure(
                    {
                        "sixty_prony_reused_prefix": lambda: [
                            predict(i) for i in range(60)
                        ],
                    },
                    args.repetitions,
                )
        if args.full:
            with timed(stages, "full_panel_generation_including_persistence"):
                panel.run_panel(
                    args.paper_repo,
                    args.output / "panel",
                    args.workers[-1],
                )
            args.replay = args.output / "panel"
        if args.replay:
            folder = args.output / "report"
            folder.mkdir()
            with timed(stages, "full_report_replay"):
                report_stages, result = replay(args.replay, folder)
            stages.update(report_stages)
        write_rows(args.output / "timings.csv", rows)
        info = dict(
            peak_parent_working_set_bytes=getattr(
                psutil.Process().memory_info(),
                "peak_wset",
                psutil.Process().memory_info().rss,
            ),
            machine=card(),
            cold_initial_record_seconds=cold,
            warm=summary(rows),
            stages_seconds=stages,
            failed_count=0,
            bytes_written=sum(
                p.stat().st_size for p in args.output.rglob("*") if p.is_file()
            ),
            replay_summary=result if args.replay else None,
        )
        (args.output / "summary.json").write_text(
            json.dumps(info, indent=2),
            encoding="utf8",
        )


if __name__ == "__main__":
    main()
