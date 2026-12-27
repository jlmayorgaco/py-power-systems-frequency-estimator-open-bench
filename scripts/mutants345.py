"""Break the measured-support-v2 rule on purpose and check that a test notices.

Each mutant is one text replacement in a temporary copy of ``src``. The unit
tests of the policy run on it, without the slow recomputation of tables.
Exit code 1 if a mutant survives or the unchanged copy fails.
"""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
RULE = "openfreqbench/tuning/selection.py"
RUNNER = "openfreqbench/runners/smoke_benchmark.py"
MUTANTS = [
    ("control", RULE, "", ""),
    (
        "hold one sample shorter",
        RULE,
        "last_valid > max_hold",
        "last_valid >= max_hold",
    ),
    (
        "hold one sample longer",
        RULE,
        "last_valid > max_hold",
        "last_valid > max_hold + 1",
    ),
    ("hold never expires", RULE, "max_hold is not None and i", "False and i"),
    (
        "repetition renews the hold",
        RULE,
        "        expired[i] = backed and late\n",
        "        expired[i] = backed and late\n        last_valid = i if support[i] else last_valid\n",
    ),
    ("hold constant doubled", RULE, "MAXIMUM_HOLD_S = 0.25", "MAXIMUM_HOLD_S = 0.5"),
    ("runner ignores the hold", RUNNER, "voltage, max_hold)", "voltage)"),
    (
        "hold in v1 too",
        RUNNER,
        "max_hold: int | None = None",
        "max_hold: int | None = 5",
    ),
    (
        "shortest window",
        RULE,
        "longest = max(longest,",
        "longest = min(longest or 10**9,",
    ),
    ("last window", RULE, "longest = max(longest,", "longest = max(0,"),
    ("window ignored", RUNNER, "max(wu, longest)", "wu"),
    ("configured warm-up ignored", RUNNER, "max(wu, longest)", "longest"),
    ("warm-ups added", RUNNER, "max(wu, longest)", "wu + longest"),
    ("no minimum record", RUNNER, "max(minimum, round(MINIMUM_SCORED_S * fs_hz))", "3"),
    ("hold fixed in samples", RUNNER, "round(MAXIMUM_HOLD_S * fs_hz)", "2500"),
    ("minimum fixed in samples", RUNNER, "round(MINIMUM_SCORED_S * fs_hz)", "1000"),
    (
        "probe from the old start",
        RUNNER,
        "require_response(estimator, voltage, trace, wu)",
        "require_response(estimator, voltage, trace, 1000)",
    ),
    ("minimum off by one", RUNNER, "n_true < wu + minimum", "n_true <= wu + minimum"),
    ("unreadable window accepted", RUNNER, "int(estimator.latency_samples)", "pass"),
    (
        "v2 applied under v1",
        RUNNER,
        "bounded = selection_policy == BOUNDED_POLICY",
        "bounded = measured",
    ),
]


def survives(path: str, old: str, new: str) -> bool:
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / "src"
        shutil.copytree(ROOT / "src", copy)
        target = copy / path
        text = target.read_text(encoding="utf-8")
        if old:
            if text.count(old) != 1:
                raise ValueError(f"{old!r} is not unique in {path}")
            target.write_text(text.replace(old, new), encoding="utf-8")
        command = [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider"]
        command += ["tests/unit/tuning/test_selection_bounded.py"]
        # pyproject.toml puts the repository's src first, ahead of PYTHONPATH.
        command += ["-o", f"pythonpath={copy.as_posix()} ."]
        command += [
            "-k",
            "not saved_tables and not split_grid and not table_has and not posthoc_tables",
        ]
        run = subprocess.run(
            command,
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        if run.returncode not in (0, 1):
            raise RuntimeError(run.stdout + run.stderr)
        return run.returncode == 0


def main() -> int:
    wrong = 0
    for name, path, old, new in MUTANTS:
        alive = survives(path, old, new)
        expected = name == "control"
        wrong += alive != expected
        print(f"{name}: {'passes' if alive else 'detected'}", flush=True)
    print(f"{len(MUTANTS) - 1} mutants, {wrong} unexpected results")
    return int(bool(wrong))


if __name__ == "__main__":
    raise SystemExit(main())
