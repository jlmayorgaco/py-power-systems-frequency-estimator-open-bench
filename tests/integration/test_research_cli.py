"""Exercise the researcher workflow through the public CLI and offline verifier."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
import shutil

import numpy as np
import pytest
from typer.testing import CliRunner

from openfreqbench.application import research
from openfreqbench.application.research_types import CASES, METHODS
from openfreqbench.cli.app import app
from openfreqbench.io.research import verify_benchmark


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _reseal_file(folder: Path, name: str) -> None:
    manifest_path = folder / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"][name] = _sha(folder / name)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (folder / "manifest.sha256").write_bytes(
        (_sha(manifest_path) + "\n").encode("ascii"),
    )


@pytest.fixture(scope="module", autouse=True)
def fast_controls():
    """Keep CLI tests fast while exercising real signals, candidates and evidence I/O."""

    def predict(name, times, voltage, fs, nominal, weights):
        values = np.full(times.shape, float(nominal))
        # Model a control losing support on the impulsive condition.
        if name == "EKF_Freq" and np.max(np.abs(voltage)) > 3:
            values[5000:8000] = np.nan
        return {"reason": None}, values

    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(research, "_predict", predict)
        yield


@pytest.fixture(scope="module")
def benchmark_source(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("research")
    runner = CliRunner()
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.chdir(root)
        created = runner.invoke(app, ["new-method", "method.py"])
        assert created.exit_code == 0, created.output
        assert (root / "method.py").is_file()
        result = runner.invoke(
            app,
            ["benchmark", "method.py", "--trials", "1", "-o", "results"],
        )
        assert result.exit_code == 0, result.output
    return root


@pytest.fixture
def benchmark_run(benchmark_source: Path, tmp_path: Path) -> tuple[Path, Path]:
    shutil.copy2(benchmark_source / "method.py", tmp_path / "method.py")
    shutil.copytree(benchmark_source / "results", tmp_path / "results")
    return tmp_path / "method.py", tmp_path / "results"


def test_research_workflow_and_candidate_free_verification(
    benchmark_run: tuple[Path, Path],
) -> None:
    method, folder = benchmark_run
    plan = json.loads((folder / "plan.json").read_text(encoding="utf-8"))
    assert plan["mode"] == "streaming"
    assert plan["method_sha256"] == _sha(method)
    assert plan["trials"] == 1 and plan["seed"] == 41000
    assert plan["scenarios"] == list(CASES) and plan["methods"] == list(METHODS)
    assert len(list((folder / "traces").glob("*.npz"))) == len(CASES)
    scores = _rows(folder / "scores.csv")
    assert len(scores) == (3 + 4) * len(METHODS)
    assert {row["scenario"] for row in scores} == set(CASES)
    assert {row["seed"] for row in scores} == {"41000"}
    summary = _rows(folder / "summary.csv")
    assert len(summary) == (3 + 4) * 2
    assert {row["status"] for row in summary} == {"diagnostic", "withheld"}
    for row in summary:
        assert row["planned"] == "1"
        if row["scenario"] == CASES[-1]:
            assert row["status"] == "withheld" and row["eligible"] == "0"
            assert row["reason"] == "insufficient_three_way_support"
            assert row["delta_mhz"] == ""
        else:
            assert row["status"] == "diagnostic" and row["eligible"] == "1"
    assert len(
        json.loads((folder / "summary.json").read_text(encoding="utf-8")),
    ) == len(summary)
    assert (folder / "index.html").is_file()
    for name in ("voltage", "tracking", "effects"):
        for extension in ("svg", "pdf"):
            assert (folder / "figures" / f"{name}.{extension}").stat().st_size > 0

    marker = method.parent / "candidate-executed"
    method.write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('executed')\n"
        "raise RuntimeError('candidate must not be loaded')\n",
        encoding="utf-8",
    )
    result = CliRunner().invoke(app, ["verify-benchmark", str(folder)])
    assert result.exit_code == 0, result.output
    assert "Verified" in result.output
    assert not marker.exists()


def test_existing_files_are_never_overwritten(benchmark_run: tuple[Path, Path]) -> None:
    method, folder = benchmark_run
    runner = CliRunner()
    original = method.read_bytes()
    assert runner.invoke(app, ["new-method", str(method)]).exit_code != 0
    assert method.read_bytes() == original
    marker = method.parent / "candidate-executed"
    method.write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('executed')\n"
        "def estimate(t_s, v_pu):\n    return v_pu\n",
        encoding="utf-8",
    )
    manifest = (folder / "manifest.json").read_bytes()
    result = runner.invoke(
        app,
        ["benchmark", str(method), "--trials", "1", "-o", str(folder)],
    )
    assert result.exit_code != 0
    assert not marker.exists()
    assert (folder / "manifest.json").read_bytes() == manifest


def test_verifier_rejects_corruption_and_rehashed_wrong_scores(
    benchmark_run: tuple[Path, Path],
) -> None:
    _, folder = benchmark_run
    runner = CliRunner()
    scores = folder / "scores.csv"
    rows = _rows(scores)
    rows[0]["rmse_mhz"] = "123456789.0"
    with scores.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    result = runner.invoke(app, ["verify-benchmark", str(folder)])
    assert result.exit_code != 0
    _reseal_file(folder, "scores.csv")
    result = runner.invoke(app, ["verify-benchmark", str(folder)])
    assert result.exit_code != 0
    with pytest.raises(ValueError, match=r"Rescoring disagrees with scores\.csv"):
        verify_benchmark(folder)


def test_invalid_candidate_produces_withheld_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    method = tmp_path / "invalid.py"
    method.write_text("def estimate(t_s, v_pu):\n    return [1.0]\n", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(
        app,
        ["benchmark", "invalid.py", "--trials", "1", "-o", "failed"],
    )
    assert result.exit_code == 1, result.output
    folder = tmp_path / "failed"
    summary = _rows(folder / "summary.csv")
    assert {row["status"] for row in summary} == {"withheld"}
    assert all(row["delta_mhz"] == "" and row["reason"] for row in summary)
    candidate_rows = [
        row for row in _rows(folder / "scores.csv") if row["method"] == "Candidate"
    ]
    assert candidate_rows and all(
        row["reason"] == "contract error" for row in candidate_rows
    )
    verified = runner.invoke(app, ["verify-benchmark", "failed"])
    assert verified.exit_code == 0, verified.output


def test_verifier_checks_report_and_external_digest(
    benchmark_run: tuple[Path, Path],
) -> None:
    _, folder = benchmark_run
    digest = _sha(folder / "manifest.json")
    verify_benchmark(folder, expected_sha256=digest)
    (folder / "index.html").write_text("unrelated", encoding="utf-8")
    _reseal_file(folder, "index.html")
    with pytest.raises(ValueError, match="retained digest"):
        verify_benchmark(folder, expected_sha256=digest)
    with pytest.raises(ValueError, match="Report HTML"):
        verify_benchmark(folder)


def test_reject_non_array_in_trace(benchmark_run: tuple[Path, Path]) -> None:
    from zipfile import ZipFile

    _, folder = benchmark_run
    path = next((folder / "traces").glob("*.npz"))
    with ZipFile(path) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    files["reasons.npy"] = b"invalid header"
    with ZipFile(path, "w") as archive:
        for name, body in files.items():
            archive.writestr(name, body)
    _reseal_file(folder, path.relative_to(folder).as_posix())
    with pytest.raises(ValueError, match="Invalid trace"):
        verify_benchmark(folder)


def test_extreme_estimate_retains_evidence(tmp_path: Path) -> None:
    method = tmp_path / "huge.py"
    method.write_text(
        "import numpy as np\ndef estimate(t,v): return np.full_like(t,1.7e308)\n",
        encoding="utf-8",
    )
    folder = tmp_path / "result"
    result = CliRunner().invoke(
        app,
        ["benchmark", str(method), "--trials", "1", "-o", str(folder)],
    )
    assert "All effects withheld" in result.output
    _, summary = verify_benchmark(folder)
    assert all(row["status"] == "withheld" for row in summary)
    assert "omitted from this plot only" in (
        folder / "figures" / "tracking.svg"
    ).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "name",
    ["controls.csv", "controls_summary.csv", "pairs.csv", "pairs_summary.csv"],
)
def test_verifier_rescores_diagnostics_after_reseal(benchmark_run, name):
    _, folder = benchmark_run
    path = folder / name
    path.write_bytes(path.read_bytes() + b"\n")
    _reseal_file(folder, name)
    with pytest.raises(ValueError, match="Rescoring disagrees"):
        verify_benchmark(folder)


def test_pairwise_rows_cannot_unblock_primary_effects(benchmark_run):
    _, folder = benchmark_run

    def impulse(name):
        return [row for row in _rows(folder / name) if row["scenario"] == CASES[-1]]

    assert {r["status"] for r in impulse("summary.csv")} == {"withheld"}
    pairs = {r["baseline"]: r for r in impulse("pairs_summary.csv")}
    assert pairs["ZeroCrossing"]["status"] == "diagnostic"
    assert pairs["EKF_Freq"]["status"] == "withheld"
    assert {r["status"] for r in impulse("controls_summary.csv")} == {"withheld"}
    page = (folder / "index.html").read_text(encoding="utf8")
    for name in (
        "controls.csv",
        "pairs.csv",
        "pairs_summary.csv",
        "controls_summary.csv",
    ):
        assert f'href="{name}"' in page


def test_incompatible_package_explains_how_to_recheck(benchmark_run):
    _, folder = benchmark_run
    path = folder / "plan.json"
    plan = json.loads(path.read_bytes())
    plan["package_version"] = "0.1.0"
    path.write_text(json.dumps(plan), encoding="utf8")
    _reseal_file(folder, "plan.json")
    with pytest.raises(
        ValueError,
        match=r"requires OpenFreqBench '0\.1\.0'.+Installed version",
    ):
        verify_benchmark(folder)


def test_legacy_diagnostic_free_archive_verifies(benchmark_run):
    from openfreqbench.io.research import seal, tables
    from openfreqbench.io.trace_store import write_json
    from openfreqbench.reports.research import report_html

    _, folder = benchmark_run
    path = folder / "plan.json"
    plan = json.loads(path.read_bytes())
    del plan["diagnostics"]
    path.unlink()
    write_json(path, plan)
    for name in [
        "controls.csv",
        "pairs.csv",
        "pairs_summary.csv",
        "controls_summary.csv",
        "manifest.json",
        "manifest.sha256",
    ]:
        (folder / name).unlink()
    rows, summary, example, extras = tables(folder, plan, verify=True)
    assert not extras
    (folder / "index.html").write_bytes(
        report_html(plan, rows, summary, example).encode("utf8"),
    )
    digest = seal(folder, plan)
    assert verify_benchmark(folder, expected_sha256=digest)[0] == digest
