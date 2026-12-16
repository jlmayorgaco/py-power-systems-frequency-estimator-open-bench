"""Plan or execute the versioned six-method, eight-family pilot."""

from __future__ import annotations

from collections.abc import Callable
import hashlib
import json
from pathlib import Path
from typing import Annotated, Any

import numpy as np
import typer
import yaml

from openfreqbench.application.identity import digest
from openfreqbench.core.registry import EstimatorRegistry, ScenarioRegistry

DEFAULT_PILOT = Path(__file__).resolve().parents[2] / "recipes" / "pilot_6x8.yaml"
pilot_app = typer.Typer(
    help="Plan and run the six-method, eight-family pilot.",
    no_args_is_help=True,
)


def load_pilot(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return validate_pilot(data)


def validate_pilot(data: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(data, dict) or data.get("protocol", {}).get("version") != 1:
        raise ValueError("Expected pilot protocol version 1")
    contract = yaml.safe_load(DEFAULT_PILOT.read_text(encoding="utf8"))
    methods = data.get("methods", {})
    scenarios = data.get("scenarios", [])
    matrix = data.get("matrix", {})
    if len(methods) != 6 or len(scenarios) != 8 or len(matrix) != 8:
        raise ValueError(
            "The pilot must declare six methods and eight scenario families",
        )
    seeds = data["protocol"]["seeds"]
    if (
        not seeds
        or any(type(s) is not int or s < 0 for s in seeds)
        or len(set(seeds)) != len(seeds)
    ):
        raise ValueError("Expected distinct seed integers")
    if not 0 < data["protocol"]["coverage_minimum"] <= 1:
        raise ValueError("Invalid coverage minimum")
    if methods.get("RLS", {}).get("config") != {
        "lam": 0.99,
        "win_smooth": 20,
        "decim": 10,
    }:
        raise ValueError(
            "RLS configuration differs from the validated NEXT-048 profile",
        )
    families = {item["family"] for item in scenarios}
    if families != set(matrix):
        raise ValueError("Scenario families and matrix rows must match exactly")
    for method, descriptor in methods.items():
        EstimatorRegistry.get(method)
        if EstimatorRegistry.is_scaffold(method):
            raise ValueError(f"Scaffold estimator is not eligible: {method}")
        if not descriptor.get("validation") or not descriptor.get("implementation"):
            raise ValueError(f"Method lacks validation provenance: {method}")
    if methods.keys() != contract["methods"].keys():
        raise ValueError("Pilot method set differs from the versioned contract")
    if data["protocol"]["package_version"] != contract["protocol"]["package_version"]:
        raise ValueError("Pilot package version mismatch")
    for item in scenarios:
        ScenarioRegistry.get(item["id"])
        if (
            len(item.get("window_s", [])) != 2
            or len(item.get("coverage_window_s", [])) != 2
        ):
            raise ValueError(
                f"Scenario {item['id']} requires explicit score and coverage windows",
            )
        for field in ("window_s", "coverage_window_s"):
            left, right = item[field]
            if not 0 <= left < right <= data["protocol"]["duration_s"]:
                raise ValueError("Window outside declared recording")
    for family, eligible in matrix.items():
        for method in eligible:
            if method not in methods:
                raise ValueError(f"Unknown method {method!r} in family {family!r}")
            if family not in methods[method].get(
                "validated_families",
                [],
            ) or method not in contract["matrix"].get(family, []):
                raise ValueError(
                    f"Unvalidated capability declared: {method} on {family}",
                )
    if methods != contract["methods"] or scenarios != contract["scenarios"]:
        raise ValueError(
            "Frozen methods or scenarios changed. Declare a new pilot version.",
        )
    if {k: v for k, v in data["protocol"].items() if k != "seeds"} != {
        k: v for k, v in contract["protocol"].items() if k != "seeds"
    }:
        raise ValueError("Pilot protocol settings differ from the versioned contract")
    return data


def pilot_plan(data: dict[str, Any]) -> list[dict[str, Any]]:
    matrix = data["matrix"]
    methods = data["methods"]
    reasons = data["exclusion_reason"]
    candidates = []
    for scenario in data["scenarios"]:
        family = scenario["family"]
        for method, descriptor in methods.items():
            included = method in matrix[family]
            reason_key = (
                family if family in reasons and family != "steady_sine" else "default"
            )
            candidates.append(
                {
                    "family": family,
                    "scenario_id": scenario["id"],
                    "method": method,
                    "config": descriptor.get("config", {}),
                    "implementation": descriptor["implementation"],
                    "validation": descriptor["validation"],
                    "status": "eligible" if included else "excluded",
                    "reason": None if included else reasons[reason_key],
                    "expectation": descriptor.get(
                        "expectation",
                        scenario["expectation"],
                    ),
                    "reference": scenario["reference"],
                    "score_window_s": scenario["window_s"],
                    "coverage_window_s": scenario["coverage_window_s"],
                },
            )
    return candidates


def _signal_sha256(waveform: Any) -> str:
    digest = hashlib.sha256()
    for array in (waveform.t, waveform.v, waveform.f_true):
        canonical = np.ascontiguousarray(array, dtype="<f8")
        digest.update(str(canonical.shape).encode("ascii"))
        digest.update(canonical.tobytes())
    return digest.hexdigest()


def _execute(
    data: dict[str, Any],
    *,
    exploratory: bool = False,
    factory: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    from openfreqbench.estimators.common.types import EstimatorOutput

    protocol = data["protocol"]
    output: dict[str, Any] = {
        "protocol": protocol,
        "recipe_sha256": digest(data),
        "mode": "exploratory" if exploratory else "eligible_only",
        "cases": pilot_plan(data),
        "results": [],
    }
    scenarios = {item["family"]: item for item in data["scenarios"]}
    identities: dict[tuple[str, int], set[str]] = {}
    signals: dict[tuple[str, int], Any] = {}
    for case in output["cases"]:
        if case["status"] == "excluded":
            case["missing_reason"] = case["reason"]
            case["provenance"] = case["validation"]
            if not exploratory:
                continue
        spec = scenarios[case["family"]]
        for seed in protocol["seeds"]:
            row: dict[str, Any] = {"case": case, "seed": seed}
            try:
                cache_key = (case["family"], seed)
                if cache_key not in signals:
                    scenario = ScenarioRegistry.build(spec["id"], spec["params"])
                    signals[cache_key] = scenario.configure(seed=int(seed)).build()
                waveform = signals[cache_key]
                identity = _signal_sha256(waveform)
                identities.setdefault((case["scenario_id"], int(seed)), set()).add(
                    identity,
                )
                config = {**case["config"], "fs": float(waveform.fs_hz)}
                estimator = (factory or EstimatorRegistry.build)(
                    case["method"],
                    config=config,
                )
                estimator.reset()
                row["effective_config"] = {**estimator.default_config(), **config}
                estimates = np.full(len(waveform.t), np.nan)
                valid = np.zeros(len(waveform.t), dtype=bool)
                for index, (voltage, timestamp) in enumerate(
                    zip(waveform.v[:, 0], waveform.t),
                ):
                    result = estimator.update(float(voltage), float(timestamp))
                    if isinstance(result, EstimatorOutput):
                        estimates[index] = result.frequency_hz
                        valid[index] = result.valid and np.isfinite(result.frequency_hz)
                lo, hi = spec["window_s"]
                clo, chi = spec["coverage_window_s"]
                score = (waveform.t >= lo) & (waveform.t < hi)
                coverage = (waveform.t >= clo) & (waveform.t < chi)
                selected = score & valid & np.isfinite(waveform.f_true)
                errors = estimates[selected] - waveform.f_true[selected]
                coverage_value = float(
                    (coverage & valid).sum() / max(1, coverage.sum()),
                )
                row["meets_coverage"] = bool(
                    coverage_value >= protocol["coverage_minimum"],
                )
                row["included"] = bool(
                    not exploratory and row["meets_coverage"] and errors.size,
                )
                row.update(
                    {
                        "signal_sha256": identity,
                        "n_score": int(score.sum()),
                        "n_valid_score": int(selected.sum()),
                        "n_coverage": int(coverage.sum()),
                        "n_valid_coverage": int((coverage & valid).sum()),
                        "coverage": coverage_value,
                        "rmse_hz": (
                            float(np.sqrt(np.mean(errors**2))) if errors.size else None
                        ),
                        "bias_hz": float(np.mean(errors)) if errors.size else None,
                        "missing_reason": (
                            None
                            if errors.size
                            else "No valid samples in declared score window"
                        ),
                        "provenance": case["validation"],
                    },
                )
            except (
                Exception
            ) as exc:  # preserve a failed combination as missing evidence
                row.update(
                    {
                        "signal_sha256": None,
                        "rmse_hz": None,
                        "bias_hz": None,
                        "coverage": None,
                        "included": False,
                        "meets_coverage": False,
                        "missing_reason": f"{type(exc).__name__}: {exc}",
                        "provenance": case["validation"],
                    },
                )
            output["results"].append(row)
    if any(len(value) != 1 for value in identities.values()):
        raise RuntimeError(
            "Paired methods did not receive identical signal and reference arrays",
        )
    completed = sum(row.get("rmse_hz") is not None for row in output["results"])
    if output["results"] and completed == 0:
        raise RuntimeError(
            "Every eligible seed failed; inspect per-seed error details before reporting",
        )
    return output


@pilot_app.command("plan")
def plan_cmd(recipe: Annotated[Path, typer.Argument()] = DEFAULT_PILOT) -> None:
    """Validate the recipe and print eligible and excluded candidate counts."""
    try:
        data = load_pilot(recipe)
        cases = pilot_plan(data)
    except (OSError, KeyError, TypeError, ValueError, yaml.YAMLError) as exc:
        typer.echo(f"Pilot recipe error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    eligible = sum(case["status"] == "eligible" for case in cases)
    typer.echo(
        json.dumps(
            {
                "protocol": data["protocol"],
                "candidate_count": len(cases),
                "eligible_count": eligible,
                "excluded_count": len(cases) - eligible,
            },
            indent=2,
        ),
    )


@pilot_app.command("run")
def run_cmd(
    recipe: Annotated[Path, typer.Argument()] = DEFAULT_PILOT,
    output: Annotated[Path, typer.Option("--output", "-o")] = Path(
        "artifacts/pilot_6x8.json",
    ),
    exploratory: Annotated[
        bool,
        typer.Option(
            "--exploratory",
            help="Run all 48 combinations as exploratory diagnostics.",
        ),
    ] = False,
) -> None:
    """Run the frozen pilot. Exploratory mode retains exclusions and cannot confirm rankings."""
    try:
        if output.exists():
            raise FileExistsError(
                f"Refusing to overwrite existing pilot output: {output}",
            )
        result = _execute(load_pilot(recipe), exploratory=exploratory)
        output.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(result, indent=2, allow_nan=False)
        with output.open("x", encoding="utf-8") as stream:
            stream.write(payload)
    except (
        OSError,
        KeyError,
        TypeError,
        ValueError,
        RuntimeError,
        yaml.YAMLError,
    ) as exc:
        typer.echo(f"Pilot run error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    completed = sum(row.get("rmse_hz") is not None for row in result["results"])
    failed = len(result["results"]) - completed
    typer.echo(f"{output} | {completed} per-seed runs with metrics | {failed} missing")


@pilot_app.command("report")
def report_cmd(
    eligible: Annotated[
        Path,
        typer.Argument(help="JSON from the eligibility-restricted pilot."),
    ],
    exploratory: Annotated[
        Path,
        typer.Argument(help="JSON from the matching exploratory pilot."),
    ],
    output: Annotated[Path, typer.Option("--output", "-o")],
) -> None:
    """Compare eligible and exploratory pilot cells without running a method."""
    from openfreqbench.io.trace_store import new_directory
    from openfreqbench.reports.pilot import render_pilot_report

    try:
        data = {
            name: json.loads(path.read_text(encoding="utf8"))
            for name, path in (("eligible", eligible), ("exploratory", exploratory))
        }
        with new_directory(output) as stage:
            directory = stage / "report"
            render_pilot_report(data, directory)
            for item in directory.iterdir():
                item.rename(stage / item.name)
            directory.rmdir()
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        typer.echo(f"Pilot report error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(str(output / "index.html"))
