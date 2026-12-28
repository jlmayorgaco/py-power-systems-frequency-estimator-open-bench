"""Check policy validation, run resume provenance and smoke artifact identity."""

from __future__ import annotations

import ast
import inspect
import json
from pathlib import Path
import re
from typing import Any

import pytest
from typer.testing import CliRunner
import yaml

from openfreqbench.application.identity import digest
from openfreqbench.application.matrix import plan_matrix
from openfreqbench.cli.app import app
from openfreqbench.cli.commands import smoke
from openfreqbench.core.config_models import BenchmarkConfig
from openfreqbench.core.registry import EstimatorRegistry, ScenarioRegistry
from openfreqbench.estimators.common.types import TuningParam, TuningSpec
from openfreqbench.io.artifact_store import ArtifactStore
from openfreqbench.metrics.frequency import MetricConfig
from openfreqbench.runners.policy_defaults import ESTIMATOR_POLICY_DEFAULTS
from openfreqbench.runners.smoke_benchmark import SmokeBenchmarkRunner

SRC = Path(__file__).resolve().parents[2] / "src" / "openfreqbench"
SCENARIO = "G1_E1_1_Pure_60Hz"

# (estimator, key, non-default value, default value)
ESTIMATOR_POLICIES = [
    ("EPLL", "capture_policy", "scaled-amplitude-v1", "legacy-v1"),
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
    ("Adaptive_EKF", "floor_policy", "nominal-scaled-v1", "legacy-v1"),
    ("Adaptive_EKF", "amplitude_policy", "rms-start-v1", "legacy-v1"),
    ("CKF", "floor_policy", "nominal-scaled-v1", "legacy-v1"),
    ("CKF", "amplitude_policy", "rms-start-v1", "legacy-v1"),
    ("EKF_Freq", "floor_policy", "nominal-scaled-v1", "legacy-v1"),
    ("EKF_Freq", "amplitude_policy", "rms-start-v1", "legacy-v1"),
    ("RAEKF", "floor_policy", "nominal-scaled-v1", "legacy-v1"),
    ("RAEKF", "amplitude_policy", "rms-start-v1", "legacy-v1"),
    ("UKF", "floor_policy", "nominal-scaled-v1", "legacy-v1"),
    ("UKF", "amplitude_policy", "rms-start-v1", "legacy-v1"),
]
IDS = [f"{name}-{key}-{value}" for name, key, value, _ in ESTIMATOR_POLICIES]


def _policy_reads(tree: ast.AST, constants: dict, helpers: dict) -> dict:
    """``{key: (defaults, values)}`` for the ``*_policy`` settings ``tree`` uses.

    A key is read with ``.get``, ``.setdefault``, a subscript, ``in``, or a
    module-level helper.
    A value is a literal or string constant compared with the read, or with a
    name it was assigned to. It does not follow other forms, such as a lookup
    table.
    """
    reads: dict[str, tuple[set, set]] = {}
    named: dict[str, str] = {}

    def entry(key: str) -> tuple[set, set]:
        return reads.setdefault(key, (set(), set()))

    def text(node: ast.AST) -> str | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        return constants.get(node.id) if isinstance(node, ast.Name) else None

    def name_of(node: ast.AST) -> str | None:
        return getattr(node, "attr", None) or getattr(node, "id", None)

    def key_of(node: ast.AST) -> str | None:
        if isinstance(node, ast.Subscript):
            key = text(node.slice)
        elif isinstance(node, ast.Call) and name_of(node.func) in helpers:
            for key, (defaults, values) in helpers[name_of(node.func)].items():
                entry(key)[0].update(defaults)
                entry(key)[1].update(values)
            return key
        elif isinstance(node, ast.Call) and name_of(node.func) == "str" and node.args:
            return key_of(node.args[0])
        elif (
            isinstance(node, ast.Call)
            and name_of(node.func) in ("get", "setdefault")
            and node.args
        ):
            key = text(node.args[0])
            if key and key.endswith("_policy") and len(node.args) > 1:
                entry(key)[0].add(text(node.args[1]))
        else:
            return None
        if key and key.endswith("_policy"):
            entry(key)
            return key
        return None

    nodes = sorted(
        (n for n in ast.walk(tree) if hasattr(n, "lineno")),
        key=lambda n: (n.lineno, n.col_offset),
    )
    for node in nodes:
        key_of(node)
    for node in nodes:
        if isinstance(node, ast.Assign) and (key := key_of(node.value)):
            named.update({name_of(t): key for t in node.targets if name_of(t)})
        if not isinstance(node, ast.Compare):
            continue
        left, right = node.left, node.comparators[0]
        if (literal := text(left)) and literal.endswith("_policy"):
            entry(literal)
            continue
        name = name_of(left) or ""
        key = key_of(left) or named.get(name)
        if key is None and "policy" in name:
            assert len(reads) == 1, f"cannot tell which policy {name!r} holds"
            key = next(iter(reads))
        if key:
            items = right.elts if isinstance(right, ast.Tuple) else [right]
            entry(key)[1].update(v for v in map(text, items) if v)
    return reads


def _scan(extra: dict[str, str] | None = None) -> dict:
    """``{(estimator, key): (default, values)}`` from each estimator's modules.

    ``extra`` appends source to an estimator's module, to test the scanner.
    """
    trees = [
        ast.parse(path.read_text(encoding="utf-8"))
        for path in (SRC / "estimators").rglob("*.py")
    ]
    constants = {
        node.targets[0].id: node.value.value
        for tree in trees
        for node in tree.body
        if isinstance(node, ast.Assign)
        and isinstance(node.targets[0], ast.Name)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    }
    helpers = {
        node.name: found
        for tree in trees
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and (found := _policy_reads(node, constants, {}))
    }
    result = {}
    for name in EstimatorRegistry.list_names():
        modules = dict.fromkeys(
            inspect.getmodule(cls)
            for cls in EstimatorRegistry.get(name).__mro__
            if cls.__module__.startswith("openfreqbench.estimators.")
            and not cls.__module__.endswith(".base")
        )
        source = "\n".join(inspect.getsource(module) for module in modules)
        source += (extra or {}).get(name, "")
        for key, (defaults, values) in _policy_reads(
            ast.parse(source),
            constants,
            helpers,
        ).items():
            default = next(iter(defaults), None)
            result[name, key] = (default, frozenset(values | defaults))
    return result


def _listed() -> dict:
    """The table above in the shape of ``_scan``."""
    rows: dict[tuple[str, str], tuple[str, set]] = {}
    for name, key, value, default in ESTIMATOR_POLICIES:
        rows.setdefault((name, key), (default, {default}))[1].add(value)
    return {pair: (d, frozenset(v)) for pair, (d, v) in rows.items()}


def test_the_table_lists_every_estimator_policy_in_the_source() -> None:
    """A new estimator, key or value must be added to the table above."""
    assert _scan() == _listed()
    defaults = {pair: default for pair, (default, _) in _listed().items()}
    assert defaults == ESTIMATOR_POLICY_DEFAULTS


@pytest.mark.parametrize(
    ("name", "addition"),
    [
        pytest.param(
            "Hilbert_IF",
            "\ndef f(c):\n    return c.get('validity_policy', 'legacy-v1') == 'in-band-v1'\n",
            id="existing key on another estimator",
        ),
        pytest.param(
            "Hilbert_IF",
            "\ndef f(self):\n    return self._robust_policy == 'median9'\n",
            id="new unversioned value",
        ),
        pytest.param(
            "Hilbert_IF",
            "\ndef f(c):\n    return c['gate_policy']\n",
            id="new key read by subscript",
        ),
        pytest.param(
            "Hilbert_IF",
            "\ndef f(self):\n    return self._config.setdefault('gate_policy', 'off')\n",
            id="new key read by setdefault",
        ),
    ],
)
def test_the_scan_sees_an_unlisted_policy(name: str, addition: str) -> None:
    assert _scan({name: addition}) != _listed()


def test_the_only_other_policy_is_the_smoke_selection_rule() -> None:
    """``output-freshness-v1`` is selected by ``ofb matrix run --freshness``,
    not by a recipe key, and is tested below.
    """
    folders = ("tuning", "core", "application", "cli")
    text = "\n".join(
        path.read_text(encoding="utf-8")
        for folder in folders
        for path in (SRC / folder).rglob("*.py")
    )
    keys = set(re.findall(r"""get\(\s*["'](\w+_policy)["']""", text))
    keys |= set(re.findall(r"^\s*(\w+_policy): Literal", text, re.MULTILINE))
    assert keys == {"selection_policy"}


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
def test_run_hashes_the_recipe_text_and_reports_the_policy(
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


@pytest.mark.parametrize("command", ["run", "smoke"])
@pytest.mark.parametrize("key", ["gate_policy", "interpolation_polcy", "window_siz"])
def test_rejects_a_misspelt_parameter(tmp_path: Path, command: str, key: str) -> None:
    out = tmp_path / "out"
    config = {
        "scenarios": [{"id": SCENARIO, "params": {"T_s": 0.3}}],
        "estimators": [
            {"id": "IpDFT", "params": {key: "hann-v1"}},
        ],
    }
    recipe = tmp_path / "recipe.yaml"
    recipe.write_text(yaml.safe_dump(config), encoding="utf-8")
    result = CliRunner().invoke(app, [command, str(recipe), "-o", str(out)])
    assert result.exit_code == 1
    assert "unknown parameter" in result.output
    assert not (out / ".ofb_checkpoint.json").exists()


def test_resume_recomputes_when_estimator_policy_changes(tmp_path: Path) -> None:
    out = tmp_path / "out"
    recipe = tmp_path / "recipe.yaml"
    outputs = []
    for params, flags in (
        ({}, []),
        ({"interpolation_policy": "hann-v1"}, ["--resume"]),
    ):
        config = {
            "benchmark": {"name": "resume", "n_runs": 1},
            "scenarios": [{"id": SCENARIO, "params": {"T_s": 0.3}}],
            "estimators": [{"id": "IpDFT", "params": params}],
            "metrics": {"fs_hz": 10_000, "f_nom": 60},
        }
        recipe.write_text(yaml.safe_dump(config), encoding="utf-8")
        args = ["run", str(recipe), "-o", str(out), *flags]
        result = CliRunner().invoke(app, args)
        assert result.exit_code == 0, result.output
        outputs.append(result.output)
    assert "changed or unverified pair(s) will rerun" in outputs[1]
    assert "Skipping (checkpoint)" not in outputs[1]
    checkpoint = json.loads((out / ".ofb_checkpoint.json").read_text("utf-8"))
    report = Path(checkpoint["completed"][f"IpDFT::{SCENARIO}"]["result_file"])
    assert (
        json.loads(report.read_text("utf-8"))["method_params"]["interpolation_policy"]
        == "hann-v1"
    )


@pytest.mark.parametrize("command", ["run", "smoke"])
def test_duplicate_estimator_ids_are_rejected_early(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    command: str,
) -> None:
    """Characterization of #358: the paths and keys omit the policy."""
    _one_point_grid(monkeypatch, "Hilbert_IF")
    out = tmp_path / "out"
    config = {
        "benchmark": {
            "name": "twice",
            "n_runs": 1,
            "n_tune_eval": 1,
            "output_dir": str(out),
        },
        "scenarios": [{"id": SCENARIO, "params": {"T_s": 0.6}}],
        "estimators": [
            {"id": "Hilbert_IF", "params": {}},
            {"id": "Hilbert_IF", "params": {"robust_policy": "median5"}},
        ],
        "metrics": {"fs_hz": 10_000, "f_nom": 60},
    }
    recipe = tmp_path / "recipe.yaml"
    recipe.write_text(yaml.safe_dump(config), encoding="utf-8")
    flags = ["--no-plots"] if command == "smoke" else []
    result = CliRunner().invoke(app, [command, str(recipe), *flags])
    assert result.exit_code == 1, result.output
    assert "Estimator IDs must be unique" in result.output
    assert not out.exists()


def test_default_run_identity_is_unchanged(default_runs: dict[str, Any]) -> None:
    """Keys computed with main at 91e2018; 44136fa3 is the hash of an empty block."""
    scenario = "f19f3cb4"
    for name, run in default_runs.items():
        assert run["cache_key"] == f"v1__{SCENARIO}__{scenario}__{name}__44136fa3__0"


def _one_point_grid(patch: pytest.MonkeyPatch, name: str) -> None:
    grid = TuningSpec(
        params=[TuningParam(name="fs", default=10_000.0, type="float", values=[1e4])],
    )
    cls = EstimatorRegistry.get(name)
    patch.setattr(cls, "tuning_spec", classmethod(lambda _: grid))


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
    with pytest.MonkeyPatch.context() as patch:
        _one_point_grid(patch, name)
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


@pytest.mark.parametrize("name", sorted({row[0] for row in ESTIMATOR_POLICIES}))
def test_writing_the_defaults_out_leaves_smoke_reports_alone(name: str) -> None:
    params = {key: default for n, key, _, default in ESTIMATOR_POLICIES if n == name}
    report, summary, _ = _smoke(name, params)
    assert "estimator_policies" not in report
    assert "estimator_policies" not in summary


def test_an_unknown_policy_key_is_not_reported_as_a_policy() -> None:
    report, _, _ = _smoke("IpDFT", {"nonsense_policy": "x"})
    assert "estimator_policies" not in report


def test_example_recipes_name_only_listed_non_default_values() -> None:
    """These are the recipes whose smoke reports gain ``estimator_policies``."""
    named = {}
    for path in sorted((SRC.parents[1] / "examples").rglob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        for item in data.get("estimators") or [] if isinstance(data, dict) else []:
            if not isinstance(item, dict):
                continue
            for key, value in (item.get("params") or {}).items():
                if key.endswith("_policy"):
                    named[path.name, item["id"], key] = value
    assert named == {
        ("hilbert-impulses.yaml", "Hilbert_IF", "robust_policy"): "median5",
    }
    assert ESTIMATOR_POLICY_DEFAULTS["Hilbert_IF", "robust_policy"] == "legacy"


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


def test_matrix_freshness_enters_the_plan_identity_and_the_outputs(
    tmp_path: Path,
) -> None:
    """The plan hash, ``plan.json`` and the columns carry it only on request."""
    default = plan_matrix(["ZeroCrossing"], [SCENARIO], 1, 1)
    opted = plan_matrix(["ZeroCrossing"], [SCENARIO], 1, 1, freshness=True)
    assert "freshness" not in default
    assert opted["freshness"] == "output-freshness-v1"
    assert digest(opted) != digest(default)
    args = ["matrix", "run", "--method", "ZeroCrossing", "--scenario", SCENARIO]
    for folder, flags in (("default", []), ("opted", ["--freshness"])):
        out = tmp_path / folder
        result = CliRunner().invoke(app, [*args, "-o", str(out), *flags])
        assert result.exit_code == 0, result.output
        written = (out / "plan.json").read_text("utf-8")
        header = (out / "rows.csv").read_text("utf-8").splitlines()[0]
        assert ("freshness_declaration" in header) == bool(flags)
        assert ("output-freshness-v1" in written) == bool(flags)


def test_smoke_reports_carry_an_artifact_identity(tmp_path: Path) -> None:
    config = {
        "benchmark": {"name": "identity", "n_runs": 1, "n_tune_eval": 1},
        "scenarios": [{"id": SCENARIO, "params": {"T_s": 0.6}}],
        "estimators": [{"id": "ZeroCrossing", "params": {}}],
        "metrics": {"fs_hz": 10_000, "f_nom": 60},
    }
    recipe = tmp_path / "recipe.yaml"
    recipe.write_text(yaml.safe_dump(config), encoding="utf-8")
    result = CliRunner().invoke(
        app,
        ["smoke", str(recipe), "-o", str(tmp_path / "out"), "--no-plots"],
    )
    assert result.exit_code == 0, result.output
    (path,) = (tmp_path / "out").rglob("report.json")
    report = json.loads(path.read_text("utf-8"))
    assert isinstance(report["artifact_identity"], str)
    assert len(report["artifact_identity"]) == 64
