"""Resume identities reject changed inputs and reuse only committed data."""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from openfreqbench.application.identity import digest
from openfreqbench.application.resume import ResumeIdentity, ResumeLedger, make_identity
from openfreqbench.io.recipes import load_recipe
from openfreqbench.io.trace_store import DirectoryTraceStore
from openfreqbench.runners.paired import run_registered_pairs
from openfreqbench.scenarios.g4.ibr_fault_v1 import IbrFaultV1


def _identity(seed: int, *, protocol: str = "event-v1") -> ResumeIdentity:
    return make_identity(
        {"recipe": "fixture-v1"},
        {"protocol": protocol},
        "method-a",
        {"parameter": 1},
        seed,
        f"input-{seed}",
        12,
    )


def test_schedule_reuses_three_of_five_committed_trials(tmp_path):
    ledger = ResumeLedger(tmp_path / "ledger")
    identities = [_identity(seed) for seed in range(5)]
    for identity in identities[:3]:
        ledger.commit(identity, np.full(12, 60.0), np.ones(12, dtype=bool))

    decisions = ledger.schedule(identities)
    assert sum(item.reusable for item in decisions) == 3
    assert [item.reason for item in decisions[3:]] == [
        "missing_commit_marker",
        "missing_commit_marker",
    ]
    assert all(item.frequency_hz is not None for item in decisions[:3])


def test_truncated_file_and_temporary_file_are_not_confirmed(tmp_path):
    ledger = ResumeLedger(tmp_path / "ledger")
    identity = _identity(2)
    ledger.commit(identity, np.full(12, 60.0), np.ones(12, dtype=bool))
    data_path, marker_path = ledger._paths(identity)
    data_path.write_bytes(data_path.read_bytes()[:17])
    assert ledger.inspect(identity).reason == "data_checksum_mismatch"
    marker_path.unlink()
    (tmp_path / "ledger" / "unfinished.tmp").write_bytes(b"partial")
    assert ledger.inspect(identity).reason == "missing_commit_marker"


def test_protocol_change_invalidates_previous_checkpoint(tmp_path):
    ledger = ResumeLedger(tmp_path / "ledger")
    original = _identity(7)
    ledger.commit(original, np.full(12, 60.0), np.ones(12, dtype=bool))
    changed = _identity(7, protocol="event-v2")
    assert original.key() != changed.key()
    assert ledger.inspect(changed).reason == "missing_commit_marker"


def test_verified_result_cannot_be_overwritten_by_different_output(tmp_path):
    ledger = ResumeLedger(tmp_path / "ledger")
    identity = _identity(8)
    original = np.full(12, 60.0)
    mask = np.ones(12, dtype=bool)
    ledger.commit(identity, original, mask)
    with pytest.raises(ValueError, match="Refusing to replace"):
        ledger.commit(identity, np.full(12, 61.0), mask)
    np.testing.assert_array_equal(ledger.inspect(identity).frequency_hz, original)


def test_import_from_verified_directory_trace_store(tmp_path):
    recipe_path = Path(__file__).resolve().parents[3] / "examples/paired_ibr.yaml"
    plan = load_recipe(recipe_path, runs=1)
    parameters = {**dict(plan.parameters), "duration_s": 0.55}
    plan = replace(plan, parameters=tuple(sorted(parameters.items())))
    trial = next(
        run_registered_pairs(
            IbrFaultV1(**parameters),
            [method.id for method in plan.methods],
            master_seed=plan.master_seed,
            n_runs=1,
        ),
    )
    source = DirectoryTraceStore(tmp_path / "study")
    source.save(plan, [trial], {"code_sha256": "resume-test-code"})

    ledger = ResumeLedger(tmp_path / "ledger")
    imported = ledger.import_trace_store(source)
    assert len(imported) == 2
    assert all(item.reusable for item in imported)
    assert all(
        item.frequency_hz is not None and item.valid is not None for item in imported
    )

    info = source.metadata()
    identity = ResumeIdentity(
        digest(info["plan"]),
        digest(info["plan"]["protocol"]),
        trial.predictions[0].method_id,
        digest(
            {
                "method": info["plan"]["methods"][0],
                "backend": trial.predictions[0].backend,
                "code": "resume-test-code",
            },
        ),
        trial.case.seed,
        trial.signal_sha256,
        trial.case.t_s.size,
    )
    assert ledger.inspect(identity).reusable
