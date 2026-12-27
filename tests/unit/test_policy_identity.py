"""Every opt-in policy must enter the artifact identity and the reports (#346).

``ofb run`` is the path with an artifact identity. ``ofb smoke`` writes reports
without one, which the expected failure at the end records.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

import pytest
from typer.testing import CliRunner
import yaml

from openfreqbench.cli.app import app
from openfreqbench.cli.commands import smoke
from openfreqbench.core.config_models import BenchmarkConfig
from openfreqbench.core.registry import EstimatorRegistry, ScenarioRegistry
from openfreqbench.estimators.common.types import TuningParam, TuningSpec
from openfreqbench.io.artifact_store import ArtifactStore
from openfreqbench.metrics.frequency import MetricConfig
from openfreqbench.runners.smoke_benchmark import SmokeBenchmarkRunner

SRC = Path(__file__).resolve().parents[2] / "src" / "openfreqbench"
SCENARIO = "G1_E1_1_Pure_60Hz"

# (estimator, key, non-default value, default value)
ESTIMATOR_POLICIES = [
    ("IpDFT", "interpolation_policy", "hann-v1", "legacy-v1"),
    ("IpDFT", "validity_policy", "in-band-v1", "legacy-v1"),
    (
        "FFTPeak",
        "interpolation_policy",
        "hann-three-point-v1",
        "parabolic-magnitude-v1",
    ),
    ("FFTPeak", "validity_policy", "in-band-v1", "legacy-v1"),
    ("RDFT", "validity_policy", "in-band-v1", "legacy-v1"),
    ("RDFT", "window_policy", "nominal-cycles-v1", "legacy-v1"),
    ("WLS", "criterion_policy", "real-ls-v1", "periodogram-v1"),
    ("WLS", "validity_policy", "in-band-v1", "legacy-v1"),
    ("SOGI_FLL", "adaptation_policy", "normalized-v1", "legacy-v1"),
    ("DSOGI_FLL", "adaptation_policy", "normalized-v1", "legacy-v1"),
    ("RLS", "startup_policy", "measured-v1", "padded-v1"),
    ("RLS", "covariance_policy", "joseph-v1", "legacy-v1"),
    ("ZeroCrossing", "validity_policy", "measured-v1", "legacy-v1"),
    ("ZeroCrossing", "validity_policy", "fresh-v1", "legacy-v1"),
    ("Hilbert_IF", "robust_policy", "median5", "legacy"),
]
IDS = [f"{name}-{key}-{value}" for name, key, value, _ in ESTIMATOR_POLICIES]


def test_the_table_lists_every_policy_in_the_source() -> None:
    """A new policy key or versioned value must be added to the table above.

    ``selection_policy`` belongs to the recipe's benchmark block and is tested
    separately. ``output-freshness-v1`` is not listed: it is the schema of a
    separate collector (``adapters.freshness``), no recipe can select it and no
    runner writes it to an artifact.
    """
    folders = ("estimators", "tuning", "core", "runners", "application", "cli")
    text = "\n".join(
        path.read_text(encoding="utf-8")
        for folder in folders
        for path in (SRC / folder).rglob("*.py")
    )
    keys = set(re.findall(r"""get\(\s*["'](\w+_policy)["']""", text))
    keys |= set(re.findall(r"^\s*(\w+_policy): Literal", text, re.MULTILINE))
    assert keys == {key for _, key, _, _ in ESTIMATOR_POLICIES} | {"selection_policy"}

    models = "\n".join(
        path.read_text(encoding="utf-8")
        for folder in ("estimators", "tuning")
        for path in (SRC / folder).rglob("*.py")
    )
    values = set(re.findall(r"""["']([a-z0-9]+(?:-[a-z0-9]+)*-v\d+)["']""", models))
    listed = {v for row in ESTIMATOR_POLICIES for v in row[2:] if "-v" in v}
    other = {"measured-support-v1", "tuning-protocol-v1"}
    assert values == listed | other


def _run(tmp_path: Path, name: str, params: dict[str, Any]) -> dict[str, Any]:
    """Run ``ofb run`` once and return what it identified and wrote."""
    tmp_path.mkdir()
    config = {
        "benchmark": {"name": "policy", "n_runs": 1, "seed_start": 0},
        "scenarios": [{"id": SCENARIO, "params": {"T_s": 0.3}}],
        "estimators": [{"id": name, "params": params}],
        "metrics": {"fs_hz": 10_000, "f_nom": 60},
    }
    recipe = tmp_path / "recipe.yaml"
    recipe.write_text(yaml.safe_dump(config), encoding="utf-8")
    identities = []
    save = ArtifactStore.save_json

    def spy(self: ArtifactStore, identity: Any, *args: Any, **kwargs: Any) -> Path:
        identities.append(identity)
        return save(self, identity, *args, **kwargs)

    out = tmp_path / "out"
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(ArtifactStore, "save_json", spy)
        result = CliRunner().invoke(app, ["run", str(recipe), "-o", str(out)])
    assert result.exit_code == 0, result.output
    (report,) = out.glob("*/*/*_report.json")
    checkpoint = json.loads((out / ".ofb_checkpoint.json").read_text("utf-8"))
    return {
        "cache_key": identities[0].cache_key,
        "config_hash": checkpoint["config_hash"],
        "params": json.loads(report.read_text("utf-8"))["method_params"],
    }


@pytest.fixture(scope="module")
def default_runs(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    root = tmp_path_factory.mktemp("defaults")
    names = dict.fromkeys(row[0] for row in ESTIMATOR_POLICIES)
    return {name: _run(root / name, name, {}) for name in names}


@pytest.mark.parametrize(
    ("name", "key", "value", "default"),
    ESTIMATOR_POLICIES,
    ids=IDS,
)
def test_run_identity_and_report_carry_the_policy(
    tmp_path: Path,
    default_runs: dict[str, Any],
    name: str,
    key: str,
    value: str,
    default: str,
) -> None:
    base = default_runs[name]
    opted = _run(tmp_path / "run", name, {key: value})
    assert opted["cache_key"] != base["cache_key"]
    assert opted["config_hash"] != base["config_hash"]
    assert opted["params"][key] == value
    assert base["params"].get(key, default) == default


def test_default_run_identity_is_unchanged(default_runs: dict[str, Any]) -> None:
    """Keys computed with main at 91e2018; 44136fa3 is the hash of an empty block."""
    scenario = "f19f3cb4"
    for name, run in default_runs.items():
        assert run["cache_key"] == f"v1__{SCENARIO}__{scenario}__{name}__44136fa3__0"


def _smoke(
    name: str,
    params: dict[str, Any],
    selection: str = "legacy-v1",
) -> tuple[dict[str, Any], dict[str, Any], Any]:
    """One smoke pair with a one-point grid, so tuning replaces ``best_params``."""
    cfg = BenchmarkConfig.model_validate(
        {
            "benchmark": {"name": "policy", "selection_policy": selection},
            "scenarios": [{"id": SCENARIO, "params": {"T_s": 0.6}}],
            "estimators": [{"id": name, "params": params}],
        },
    )
    cls = EstimatorRegistry.get(name)
    grid = TuningSpec(
        params=[TuningParam(name="fs", default=10_000.0, type="float", values=[1e4])],
    )
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(cls, "tuning_spec", classmethod(lambda _: grid))
        result = SmokeBenchmarkRunner(
            n_runs=1,
            n_tune_eval=1,
            cfg=MetricConfig(fs_hz=10_000.0),
            selection_policy=selection,
        ).run(cfg.scenarios, cfg.estimators, ScenarioRegistry, EstimatorRegistry)
    report = smoke._build_pair_report(result.pairs[0], 1, 0, "ts")
    summary = smoke._build_summary(result, cfg, "ts")["pairs"][0]
    return report, summary, result


@pytest.mark.parametrize(
    ("name", "key", "value", "default"),
    ESTIMATOR_POLICIES,
    ids=IDS,
)
def test_smoke_reports_carry_the_policy(
    name: str,
    key: str,
    value: str,
    default: str,
) -> None:
    report, summary, _ = _smoke(name, {key: value})
    assert key not in report["tuning"]["best_params"]
    assert report["estimator_policies"] == {key: value}
    assert summary["estimator_policies"] == {key: value}


def test_default_smoke_reports_keep_their_fields() -> None:
    report, summary, _ = _smoke("IpDFT", {})
    assert "estimator_policies" not in report
    assert "estimator_policies" not in summary


def test_smoke_figures_use_the_configured_policy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip("matplotlib")
    params = {"interpolation_policy": "hann-v1"}
    _, _, result = _smoke("IpDFT", params)
    built = []
    build = EstimatorRegistry.build

    def spy(name: str, config: Any = None) -> Any:
        built.append(config)
        return build(name, config)

    monkeypatch.setattr(smoke.EstimatorRegistry, "build", spy)
    cfg = BenchmarkConfig.model_validate(
        {
            "scenarios": [{"id": SCENARIO, "params": {"T_s": 0.6}}],
            "estimators": [{"id": "IpDFT", "params": params}],
        },
    )
    metrics = MetricConfig(fs_hz=10_000.0)
    smoke._generate_smoke_plots(cfg, result, metrics, tmp_path, "ts")
    assert built == [{"interpolation_policy": "hann-v1", "fs": 1e4}]


def test_selection_policy_enters_the_smoke_reports() -> None:
    report, summary, _ = _smoke("ZeroCrossing", {}, "measured-support-v1")
    assert report["tuning"]["selection_policy"] == "measured-support-v1"
    assert summary["tune_selection_policy"] == "measured-support-v1"


@pytest.mark.xfail(
    strict=True,
    reason="#346 gap: ofb smoke writes no artifact identity for any configuration",
)
def test_smoke_reports_carry_an_artifact_identity() -> None:
    report, _, _ = _smoke("ZeroCrossing", {}, "measured-support-v1")
    assert any("identity" in key or "hash" in key for key in report)
