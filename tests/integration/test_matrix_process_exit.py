"""A torn group in a terminated process cannot become a committed observation."""

import os
from pathlib import Path
import subprocess
import sys

from openfreqbench.application import matrix
from openfreqbench.io.matrix import export_matrix, verify_matrix

_CHILD = """
import os
from pathlib import Path
import sys
from openfreqbench.application import matrix
from openfreqbench.io import matrix_checkpoint

root = Path(sys.argv[1])
real = matrix_checkpoint.write_json
groups = 0

def crash_on_second(path, document):
    global groups
    if path.name == "group.json":
        groups += 1
        if groups == 2:
            with path.open("xb") as stream:
                stream.write(b'{"rows":[')
                stream.flush()
                os.fsync(stream.fileno())
                os._exit(86)
    real(path, document)

matrix_checkpoint.write_json = crash_on_second
plan = matrix.plan_matrix(["ZeroCrossing", "PI_GRU"], ["G1_E2_Gaussian_Noise"], 433, 3)
matrix.evaluate_matrix(plan, checkpoint=root, weights=root.parent/"missing.pt")
"""


def test_process_exit_during_checkpoint_does_not_publish_partial_group(
    tmp_path: Path,
    monkeypatch,
):
    """Exercise real on-disk residue without unwinding Python context managers."""
    root = tmp_path / "restart"
    missing = tmp_path / "missing.pt"
    child = subprocess.run(
        [sys.executable, "-c", _CHILD, str(root)],
        check=False,
        timeout=90,
        capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    assert child.returncode == 86, child.stderr
    published = list(root.glob("*/group.json"))
    assert len(published) == 1
    initial = published[0].read_bytes()
    interrupted = list(root.glob(".ofb-*/pending/group.json"))
    assert len(interrupted) == 1
    assert interrupted[0].read_bytes() == b'{"rows":['
    plan = matrix.plan_matrix(
        ["ZeroCrossing", "PI_GRU"],
        ["G1_E2_Gaussian_Noise"],
        433,
        3,
    )
    expected = matrix.evaluate_matrix(plan, weights=missing)
    submitted = []
    real_submit = matrix.ProcessPoolExecutor.submit

    def record_task(pool, fn, task):
        submitted.append(task.seed)
        return real_submit(pool, fn, task)

    monkeypatch.setattr(matrix.ProcessPoolExecutor, "submit", record_task)
    resumed = matrix.evaluate_matrix(plan, workers=2, checkpoint=root, weights=missing)
    assert submitted == [434, 435]
    assert len(resumed) == 6
    assert resumed == expected
    assert published[0].read_bytes() == initial
    assert len(list(root.glob("*/group.json"))) == 3
    assert [(row["method"], row["status"]) for row in resumed] == [
        ("PI_GRU", "unavailable"),
        ("ZeroCrossing", "scored"),
    ] * 3
    serial = export_matrix(tmp_path / "serial", plan, expected)
    restored = export_matrix(tmp_path / "restored", plan, resumed)
    assert serial == restored == verify_matrix(tmp_path / "restored")
