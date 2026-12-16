from __future__ import annotations

import os
from pathlib import Path
import re

import pytest

from openfreqbench.scenarios.opendss.ieee13_regtap import run_ieee13_regtap


class _Text:
    def __init__(self) -> None:
        self.commands: list[str] = []

    @property
    def Command(self) -> str:
        return self.commands[-1] if self.commands else ""

    @Command.setter
    def Command(self, value: str) -> None:
        self.commands.append(value)


class _Context:
    def __init__(self) -> None:
        self.Text = _Text()
        self.ActiveCircuit = self
        self.Transformers = self
        self.Solution = self
        self.ActiveBus = self
        self.Nodes = [1, 2, 3]
        self.Converged = True
        self._tap = 1.0

    def Solve(self) -> None:
        command = self.Text.Command
        if command.startswith("edit transformer."):
            match = re.search(r"tap=([0-9.]+)", command)
            assert match is not None
            self._tap = float(match.group(1))

    @property
    def Tap(self) -> float:
        return self._tap

    def SetActiveBus(self, name: str) -> int:
        return 0 if name == "bus671" else -1

    @property
    def puVmagAngle(self) -> list[float]:
        return [self._tap, 0.0, self._tap * 0.99, -120.0, self._tap * 1.01, 120.0]


def test_adapter_returns_two_phasor_snapshots_and_truth_labels(tmp_path: Path) -> None:
    feeder = tmp_path / "master.dss"
    feeder.write_text("! User-provided feeder placeholder\n", encoding="utf-8")
    contexts: list[_Context] = []

    def new_context() -> _Context:
        context = _Context()
        contexts.append(context)
        return context

    signal, truth = run_ieee13_regtap(
        feeder,
        "reg1",
        "bus671",
        1.0,
        1.025,
        context_factory=new_context,
    )
    assert signal["state"].tolist() == ["pre", "pre", "pre", "post", "post", "post"]
    assert signal["phase"].tolist() == [1, 2, 3, 1, 2, 3]
    assert signal.loc[signal["state"] == "pre", "voltage_pu"].tolist() == [
        1,
        0.99,
        1.01,
    ]
    assert signal.loc[
        signal["state"] == "post",
        "voltage_pu",
    ].tolist() == pytest.approx(
        [1.025, 1.01475, 1.03525],
    )
    assert truth["event_order"].tolist() == [0, 1]
    assert truth["tap_ratio_effective"].tolist() == pytest.approx([1.0, 1.025])
    assert truth["expected_effect"].tolist() == [
        "quasi_static_phasor_snapshot",
        "quasi_static_phasor_snapshot",
    ]
    assert all(
        any(command.startswith("compile [") for command in ctx.Text.commands)
        for ctx in contexts
    )


@pytest.mark.parametrize(
    ("master", "transformer", "bus", "before", "after"),
    [
        ("absent.dss", "reg1", "bus671", 1.0, 1.025),
        ("master.txt", "reg1", "bus671", 1.0, 1.025),
        ("master.dss", "bad;command", "bus671", 1.0, 1.025),
        ("master.dss", "reg1", "bus671", float("nan"), 1.025),
    ],
)
def test_adapter_rejects_invalid_inputs(
    tmp_path: Path,
    master: str,
    transformer: str,
    bus: str,
    before: float,
    after: float,
) -> None:
    if master == "master.dss":
        (tmp_path / master).write_text("! placeholder\n", encoding="utf-8")
    with pytest.raises(ValueError):
        run_ieee13_regtap(
            tmp_path / master,
            transformer,
            bus,
            before,
            after,
            context_factory=_Context,
        )


def test_live_feeder_smoke_when_explicitly_configured() -> None:
    master = os.environ.get("OFB_IEEE13_MASTER")
    transformer = os.environ.get("OFB_IEEE13_REGULATOR")
    bus = os.environ.get("OFB_IEEE13_BUS")
    if not (master and transformer and bus):
        pytest.skip("Set OFB_IEEE13_MASTER, OFB_IEEE13_REGULATOR, and OFB_IEEE13_BUS")
    pytest.importorskip("dss", reason="Install the optional OpenDSS Python binding")
    initial = Path.cwd()
    signal, truth = run_ieee13_regtap(
        Path(master),
        transformer,
        bus,
        1.0,
        1.025,
    )
    assert initial == Path.cwd()
    assert truth["tap_ratio_effective"].tolist() == pytest.approx([1.0, 1.025])
    if os.environ.get("OFB_IEEE13_PINNED") == "1":
        phase = signal.loc[signal["phase"] == 1, "voltage_pu"].tolist()
        assert phase == pytest.approx([0.925508, 0.949283], abs=1e-4)
    assert len(signal) > 0
    assert truth["state"].tolist() == ["pre", "post"]


def test_real_opendss_snapshot_on_temporary_two_bus_fixture(tmp_path: Path) -> None:
    pytest.importorskip("dss", reason="Install the optional OpenDSS Python binding")
    feeder = tmp_path / "tiny.dss"
    feeder.write_text(
        "\n".join(
            [
                "clear",
                "new circuit.tiny bus1=sourcebus basekv=12.47 pu=1 phases=3 frequency=60",
                "new transformer.reg1 phases=3 windings=2 buses=[sourcebus,midbus] "
                "conns=[wye,wye] kvs=[12.47,12.47] kvas=[5000,5000] xhl=1",
                "new line.l1 bus1=midbus bus2=bus671 phases=3 r1=0.2 x1=0.4 "
                "r0=0.2 x0=0.4 length=1 units=km",
                "new load.load1 bus1=bus671 phases=3 conn=wye kv=12.47 "
                "kw=1000 kvar=300 model=1",
                "new regcontrol.rc1 transformer=reg1 winding=2 vreg=120 "
                "band=2 ptratio=60",
                "set voltagebases=[12.47]",
                "calcvoltagebases",
                "solve",
                "",
            ],
        ),
        encoding="utf-8",
    )
    signal, truth = run_ieee13_regtap(
        feeder,
        "reg1",
        "bus671",
        1.0,
        1.025,
    )
    before = signal.loc[signal["state"] == "pre", "voltage_pu"].to_numpy()
    after = signal.loc[signal["state"] == "post", "voltage_pu"].to_numpy()
    assert before.size == after.size == 3
    assert any(abs(float(left - right)) > 1e-6 for left, right in zip(before, after))
    assert truth["tap_ratio"].tolist() == [1.0, 1.025]
    assert truth["tap_ratio_effective"].tolist() == pytest.approx([1.0, 1.025])


def test_replay_uses_two_phasors_with_undefined_derivatives_at_switch(tmp_path):
    import numpy as np

    from openfreqbench.scenarios.opendss.ieee13_regtap import replay_tap

    master = tmp_path / "example.dss"
    master.write_text("! double", encoding="utf-8")
    frames, _ = run_ieee13_regtap(
        master,
        "reg1",
        "bus671",
        1.0,
        1.025,
        context_factory=_Context,
    )
    signal, truth = replay_tap(frames)
    assert signal.shape == (10000,) and signal[0] == pytest.approx(np.sqrt(2))
    assert truth.event.sum() == 1 and truth.event.iloc[5000]
    assert truth.state.iloc[4999] == "pre" and truth.state.iloc[5000] == "post"
    assert truth.rms_pu.iloc[-1] > truth.rms_pu.iloc[0]
    assert truth["f_true_hz"].isna().sum() == 1 and np.isnan(
        truth.rocof_true_hz_s.iloc[5000],
    )
    assert set(truth.source) == {"synthetic_phasor_step"}
    with pytest.raises(ValueError, match="matched"):
        replay_tap(frames, phase=4)
