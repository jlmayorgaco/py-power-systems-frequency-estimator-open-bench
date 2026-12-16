"""Build a fresh six-row illustration from one explicit, trusted P03 checkout."""

from __future__ import annotations

import argparse
import hashlib
import importlib
import inspect
from pathlib import Path
import subprocess
import sys

import numpy as np

from openfreqbench.application.identity import digest
from openfreqbench.application.paired import EventCase, PairedTrial
from openfreqbench.io.trace_store import file_hash, new_directory, write_json
from openfreqbench.plotting.p03_scenarios import P03_FIGURE1_SPECS, plot_p03_scenarios

SOURCES = (
    ("ieee_mag_step", "IEEEMagStepScenario", {}),
    ("ieee_freq_ramp", "IEEEFreqRampScenario", {"rocof_hz_s": 5.0}),
    ("ieee_modulation", "IEEEModulationScenario", {}),
    ("ieee_phase_jump_60", "IEEEPhaseJump60Scenario", {"t_jump_s": 0.5}),
    ("ibr_multi_event", "IBRMultiEventScenario", {"duration_s": 2.0}),
    (
        "ibr_power_imbalance_ringdown",
        "IBRPowerImbalanceRingdownScenario",
        {"duration_s": 2.0},
    ),
)


class Source:
    """An input-only view. No estimator predictions are generated for the overview."""

    def __init__(self, case, identity):
        self.case = case
        self.identity = identity

    def metadata(self):
        return {
            "plan": {
                "scenario": {"id": self.case.scenario_id},
                "seeds": [self.case.seed],
            },
            "plan_sha256": self.identity,
        }

    def read(self):
        yield PairedTrial(self.case, self.case.signal_sha256(), ())


def run(root, output, seed):
    src = (root / "src").resolve(strict=True)
    revision = subprocess.check_output(
        ["git", "-C", str(root), "rev-parse", "HEAD"],
        text=True,
    ).strip()
    sys.path.insert(0, str(src))
    try:
        common = importlib.import_module("estimators.common")
        if Path(common.__file__).resolve() != src / "estimators/common.py":
            raise ValueError("Mismatched P03 module")
        stride = common.RATIO
        if common.FS_PHYSICS / stride != common.FS_DSP:
            raise ValueError("Expected exact integer sampling ratio")
        stores = {}
        manifest = {
            "origin": "resimulated",
            "commit": revision,
            "seed": seed,
            "numpy": np.__version__,
            "display_stride": stride,
            "physics_fs_hz": common.FS_PHYSICS,
            "display_fs_hz": common.FS_DSP,
            "reference_policy": "P03 generator outputs for illustration only. Not a corrected scoring reference.",
            "cases": [],
        }
        for spec, (module, cls, overrides) in zip(
            P03_FIGURE1_SPECS,
            SOURCES,
            strict=True,
        ):
            imported = importlib.import_module("scenarios." + module)
            source = src / "scenarios" / (module + ".py")
            if Path(imported.__file__).resolve() != source:
                raise ValueError("Unexpected generator location")
            generate = getattr(imported, cls).generate
            args = inspect.signature(generate).bind(seed=seed, **overrides)
            args.apply_defaults()
            data = generate(**args.arguments)
            if data.name != spec.scenario_id:
                raise ValueError(f"Expected {spec.scenario_id}, got {data.name}")
            case = EventCase(
                data.name,
                seed,
                common.FS_DSP,
                common.F_NOM,
                None,
                data.t[::stride],
                data.v[::stride],
                data.f_true[::stride],
            )
            del data
            record = {
                "scenario": case.scenario_id,
                "source_sha256": file_hash(source),
                "parameters": args.arguments,
                "signal_sha256": case.signal_sha256(),
                "reference_sha256": hashlib.sha256(
                    case.reference_hz.tobytes(),
                ).hexdigest(),
            }
            manifest["cases"].append(record)
            stores[case.scenario_id] = Source(case, digest(record))
    finally:
        sys.path.remove(str(src))
    with new_directory(output) as folder:
        plot_p03_scenarios(
            stores,
            folder / "overview.svg",
            source_by_scenario=dict.fromkeys(stores, "resimulated"),
        )
        write_json(folder / "generation.json", manifest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--trusted-p03",
        type=Path,
        required=True,
        help="Local Python sources you trust and authorize to run.",
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=20260612)
    options = parser.parse_args()
    run(options.trusted_p03, options.output, options.seed)
