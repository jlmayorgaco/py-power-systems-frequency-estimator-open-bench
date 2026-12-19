import numpy as np
import pytest
from scripts.andes236 import compare


def test_refinement_interpolation(tmp_path):
    coarse, fine = tmp_path / "coarse", tmp_path / "fine"
    coarse.mkdir()
    fine.mkdir()
    for event in ("control", "load", "trip", "fault"):
        for directory, t in ((coarse, [0, 1, 2]), (fine, [0, 0.5, 1, 1.5, 2])):
            a = np.array(t)
            np.savetxt(
                directory / f"{event}.csv",
                np.column_stack((a, a * 2)),
                delimiter=",",
                header="time_s,voltage",
                comments="",
            )
    assert all(v["voltage"] == 0 for v in compare(coarse, fine).values())
    (fine / "control.csv").write_text("time_s,voltage\n1,2\n2,4\n")
    with pytest.raises(ValueError, match="cover"):
        compare(coarse, fine)


@pytest.mark.parametrize("rows", ["0,1\n1,nan\n2,3", "0,1\n2,3\n1,2"])
def test_refinement_rejects_invalid_solver_data(tmp_path, rows):
    coarse, fine = tmp_path / "coarse", tmp_path / "fine"
    coarse.mkdir()
    fine.mkdir()
    for directory in (coarse, fine):
        (directory / "control.csv").write_text("time_s,voltage\n" + rows)
    with pytest.raises(ValueError, match="Invalid trajectory"):
        compare(coarse, fine)
