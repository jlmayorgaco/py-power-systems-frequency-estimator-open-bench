"""Native freshness of IpDFT, FFTPeak and WLS, and its matrix columns (#343)."""

import csv
import hashlib
import json
import shutil
import subprocess

import numpy as np
import pytest
from scripts import freshness343 as study, identity343, posthoc343
from typer.testing import CliRunner

from openfreqbench.adapters.freshness import (
    collect_stream,
    find_declaration,
    native_declaration,
)
from openfreqbench.application import matrix, matrix_freshness
from openfreqbench.application.matrix import evaluate_matrix, plan_matrix
from openfreqbench.application.matrix_freshness import FRESHNESS_COLUMNS
from openfreqbench.cli.app import app
from openfreqbench.estimators.registry import EstimatorRegistry
from openfreqbench.io.matrix import export_matrix, verify_matrix
from openfreqbench.io.trace_store import file_hash
from openfreqbench.metrics import freshness as fm

METHODS = ("IpDFT", "FFTPeak", "WLS")
PROTOCOL_SHA256 = "c8b87e90996df1a496a27e7cfdded1dad8f4080fe327d7ff4c84e9c00afb2c3a"
EVIDENCE = study.base.ROOT / "docs/next/evidencia/freshness343"
RAMP = study.base.signal("ramp", 60, 1)[0]


def variant(method, **options):
    return study.Variant(method, options)


def trace_of(chosen, voltage, **options):
    return study.collect(chosen, np.asarray(voltage, dtype=float), **options)[0].trace


def test_registered_protocol_is_unchanged():
    path = study.base.ROOT / "docs/next/protocols/freshness343.json"
    text = path.read_text(encoding="utf-8").encode()
    assert hashlib.sha256(text).hexdigest() == PROTOCOL_SHA256


# Declarations


@pytest.mark.parametrize("audit", study.AUDITS)
@pytest.mark.parametrize("chosen", study.VARIANTS, ids=lambda v: v.name)
def test_audits_do_not_contradict_the_declarations(chosen, audit):
    """4000 samples at 60 Hz. The script audits whole records at both nominals."""
    assert study.AUDITS[audit](chosen, RAMP[:4000]) is None


@pytest.mark.parametrize("method", METHODS)
def test_every_mutation_is_caught(method):
    assert study.caught(variant(method), RAMP[:4000]) == []
    found = study.mutants(method, RAMP[:4000])
    assert len(found) == (3 if method == "WLS" else 4)
    assert all(found.values()), found
    assert "newest" in found["every output new"]
    assert "reset" in found["no declaration reset"]


@pytest.mark.parametrize("chosen", study.VARIANTS, ids=lambda v: v.name)
def test_startup_is_a_default_until_the_first_frame(chosen):
    method = chosen.build()
    assert method.freshness.event == "default"
    size, hop, first = chosen.frame()
    trace = trace_of(chosen, RAMP[: first + hop + 1])
    assert (trace.state[:first] == "substitute").all()
    assert (trace.frequency_hz[:first] == 60.0).all()
    assert np.isnan(trace.physical_s[:first]).all()
    assert trace.state[first] == "updated"
    assert (trace.state[first + 1 : first + hop] == "retained").all()
    assert trace.state[first + hop] == "updated"
    assert size - 1 <= first


def test_wls_mask_is_valid_before_its_first_search_and_the_state_says_so():
    """Characterizes the published mask with a hop longer than the window."""
    chosen = variant("WLS", window_size=256, hop_size=512)
    result, _ = study.collect(chosen, RAMP[:600])
    assert result.historical_valid[255:511].all()
    assert (result.trace.state[255:511] == "substitute").all()


@pytest.mark.parametrize("method", ["IpDFT", "FFTPeak"])
def test_the_sample_that_completes_a_hann_frame_has_no_weight(method):
    chosen = variant(method)
    _, _, first = chosen.frame()
    changed = RAMP[: first + 1].copy()
    changed[first] += 5.0
    before = trace_of(chosen, RAMP[: first + 1])
    after = trace_of(chosen, changed)
    assert before.frequency_hz[first] == after.frequency_hz[first]
    assert before.physical_s[first] == study.TIMES[first - 1]


@pytest.mark.parametrize("chosen", study.VARIANTS, ids=lambda v: v.name)
@pytest.mark.parametrize("bad", [np.nan, np.inf, -np.inf])
def test_a_non_finite_sample_gives_a_default_from_the_method_itself(chosen, bad):
    """The method declares it. The collector rule is only a second barrier."""
    size, hop, first = chosen.frame()
    end = first + hop
    lost = RAMP[: end + 1].copy()
    lost[end - size // 2] = bad
    _, seen = study.collect(chosen, lost)
    assert seen[first].event in ("new", "default")
    assert seen[end].event == "default"


@pytest.mark.parametrize("chosen", study.VARIANTS, ids=lambda v: v.name)
@pytest.mark.parametrize("level", [0.0, 0.7])
def test_a_constant_input_is_never_an_update(chosen, level):
    trace = trace_of(chosen, np.full(3000, level))
    assert (trace.state == "substitute").all()
    assert np.isnan(trace.physical_s).all()


@pytest.mark.parametrize("method", ["IpDFT", "FFTPeak"])
def test_a_fallback_of_60_hz_is_not_an_update(method):
    """The tone leaves the interpolation outside the band. The mask is valid."""
    tone = study.without_information()["100 Hz tone"]
    result, _ = study.collect(variant(method), tone)
    assert result.historical_valid[2000]
    assert (result.trace.frequency_hz == 60.0).all()
    assert (result.trace.state == "substitute").all()


def test_a_measured_60_hz_is_an_update():
    """Unlike the Goertzel declaration, the value itself is not a sentinel."""
    method = EstimatorRegistry.build("IpDFT")
    method._ipdft_frame = lambda frame, fs: setattr(method, "_frame_own", True) or 60.0
    trace = collect_stream(
        method,
        RAMP[:1024],
        study.TIMES[:1024],
        lambda: native_declaration(method),
    ).trace
    assert (trace.frequency_hz[1023], trace.state[1023]) == (60.0, "updated")


def test_an_update_can_be_a_sidelobe():
    """Known limit, not a wanted behaviour: 100 Hz read inside 40 to 80 Hz."""
    tone = study.without_information()["100 Hz tone"]
    for chosen in (variant("WLS"), variant("FFTPeak", window_size=1024)):
        trace = trace_of(chosen, tone)
        updated = trace.state == "updated"
        assert updated.any()
        assert (trace.frequency_hz[updated] < 80).all()


def test_an_estimate_rejected_by_the_validity_policy_is_withdrawn():
    tone = study.without_information()["100 Hz tone"]
    chosen = variant("FFTPeak", window_size=1024, validity_policy="in-band-v1")
    result, seen = study.collect(chosen, tone)
    assert {d.event for d in seen[1023:]} == {"withdrawn"}
    assert (result.trace.state[1023:] == "invalid").all()
    assert not result.historical_valid.any()


def test_fftpeak_keeps_its_value_in_silence_and_resets_on_nan():
    chosen = variant("FFTPeak")
    trace = trace_of(chosen, np.r_[RAMP[:512], np.zeros(1500)])
    updated = np.flatnonzero(trace.state == "updated")
    assert updated.tolist() == [511, 767]
    assert (trace.state[768:] == "retained").all()
    lost = RAMP[:1100].copy()
    lost[520] = np.nan
    trace = trace_of(chosen, lost)
    assert trace.state[519] == "retained"
    assert (trace.state[520 : 520 + 512] == "substitute").all()
    assert trace.state[520 + 512] == "updated"


@pytest.mark.parametrize("method", METHODS)
def test_a_dead_channel_stops_the_updates_with_a_source_clock(method):
    voltage, source = study.base.lose(RAMP, study.base.DEAD, "hold")
    trace = trace_of(variant(method), voltage, source=source)
    assert np.sum(trace.state[5000:] == "updated") <= 1
    assert np.nanmax(trace.physical_s) == study.TIMES[4999]


@pytest.mark.parametrize(
    ("method", "event"),
    [("IpDFT", "same"), ("FFTPeak", "default"), ("WLS", "default")],
)
def test_freshness_after_run_is_not_a_declaration(method, event):
    """Pins what the note says: only IpDFT.run() goes through update()."""
    estimator = EstimatorRegistry.build(method)
    estimator.run(RAMP[:3000])
    assert estimator.freshness.event == event


@pytest.mark.parametrize("policy", ["legacy-v1", "in-band-v1"])
@pytest.mark.parametrize(
    ("method", "state"),
    [("IpDFT", "substitute"), ("FFTPeak", "retained"), ("WLS", "substitute")],
)
def test_state_in_silence_after_a_tone(method, state, policy):
    record = np.r_[RAMP[:3000], np.zeros(3000)]
    result, _ = study.collect(variant(method, validity_policy=policy), record)
    assert set(result.trace.state[4500:].tolist()) == {state}
    expected = policy == "legacy-v1" and method != "FFTPeak"
    assert (result.historical_valid[4500:] == expected).all()


def test_post_hoc_tones_match_the_stored_table():
    assert posthoc343.differences(EVIDENCE / "posthoc") == []


def test_a_150_hz_tone_reads_as_60_hz_in_the_default_fftpeak():
    """Characterizes a known limit of the published default."""
    row = posthoc343.row(variant("FFTPeak"), 150)
    assert row["updates"] == row["frames"] == 38
    assert 59.9 < float(row["updated_min_hz"]) < float(row["updated_max_hz"]) < 60.4
    strict = variant("FFTPeak", validity_policy="in-band-v1")
    assert posthoc343.row(strict, 150)["updates"] == 0


def test_a_method_without_a_declaration_is_refused():
    estimator = EstimatorRegistry.build("SOGI_PLL")
    with pytest.raises(TypeError, match="native"):
        native_declaration(estimator)
    assert find_declaration(estimator) == ("none", None)


# Evidence


def rows(folder, name):
    with (EVIDENCE / folder / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def test_stored_checks_keep_the_failed_expectation():
    name = "freshness-343-checks.csv"
    for folder in ("registrado", "revisado"):
        failed = [r for r in rows(folder, name) if r["result"] == "failed"]
        assert len(failed) == 5
        assert all("WLS" in r["detail"] and "100 Hz" in r["detail"] for r in failed)
    old, new = rows("registrado", name), rows("revisado", name)
    changed = [a["detail"] for a, b in zip(old, new, strict=True) if a != b]
    assert changed == [
        "WLS: every output new",
        "WLS: fallback as new",
        "WLS: no declaration reset",
    ]


@pytest.mark.parametrize("method", METHODS)
def test_stored_states_match_the_code(method):
    """Seed 1, default policies. ``--check`` covers every row."""
    chosen = next(v for v in study.VARIANTS if v.method == method)
    run = study.Study()
    for case in ("intact", "burst_nan"):
        run.case(chosen, 60, 1, case)
    stored = {
        (r["case"], r["variant"]): r
        for r in rows("revisado", "freshness-343-streaming.csv")
        if r["seed"] == "1" and r["nominal_hz"] == "60"
    }
    for row in run.streaming:
        old = stored[row["case"], row["variant"]]
        for key in (f"n_{state}" for state in fm.STATES):
            assert int(old[key]) == row[key]


# Matrix


SCENARIO = "G1_E2_Gaussian_Noise"
SELECTED = ["FFTPeak", "Goertzel", "IpDFT", "PI_GRU", "RDFT", "WLS", "ZeroCrossing"]


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    absent = tmp_path_factory.mktemp("weights") / "absent.pt"
    result = {}
    for freshness in (False, True):
        plan = plan_matrix(SELECTED, [SCENARIO], 40124, 1, freshness=freshness)
        result[freshness] = plan, evaluate_matrix(plan, weights=absent)
    return result


def test_the_option_only_adds_columns(runs):
    (plain_plan, plain), (plan, recorded) = runs[False], runs[True]
    assert plan == {**plain_plan, "freshness": "output-freshness-v1"}
    assert not any(key.startswith("freshness") for row in plain for key in row)
    for before, after in zip(plain, recorded, strict=True):
        added = after.keys() - before.keys()
        assert added == set(FRESHNESS_COLUMNS)
        assert {k: v for k, v in after.items() if k not in added} == before


def test_recorded_states(runs):
    table = {row["method"]: row for row in runs[True][1]}
    kinds = {name: row["freshness_declaration"] for name, row in table.items()}
    assert kinds == {
        "FFTPeak": "native",
        "Goertzel": "adapter",
        "IpDFT": "native",
        "PI_GRU": None,
        "RDFT": "none",
        "WLS": "native",
        "ZeroCrossing": "adapter",
    }
    samples = table["IpDFT"]["samples"]
    assert table["IpDFT"]["freshness_updated"] == (samples - 1024) // 512 + 1
    assert table["IpDFT"]["freshness_first_updated_sample"] == 1023
    # The Hann frame ends one sample before it is delivered.
    assert table["IpDFT"]["freshness_age_max_s"] == pytest.approx(0.0512)
    assert table["WLS"]["freshness_age_max_s"] == pytest.approx(0.0255)
    assert table["RDFT"]["freshness_unknown"] == table["RDFT"]["valid"]
    assert table["RDFT"]["freshness_age_median_s"] is None


def test_export_and_verify(tmp_path, runs):
    for freshness, (plan, matrix_rows) in runs.items():
        folder = tmp_path / str(freshness)
        assert export_matrix(folder, plan, matrix_rows) == verify_matrix(folder)
        header = (folder / "rows.csv").read_text(encoding="utf-8").splitlines()[0]
        assert ("freshness_declaration" in header) is freshness
    # A plan without the key rejects the columns, and the other way round.
    for option in (True, False):
        with pytest.raises(ValueError):
            export_matrix(tmp_path / "mixed", runs[option][0], runs[not option][1])


@pytest.mark.parametrize(
    ("method", "change"),
    [
        ("IpDFT", {"freshness_updated": 0}),
        ("IpDFT", {"freshness_unknown": 1}),
        ("IpDFT", {"freshness_declaration": None}),
        ("IpDFT", {"freshness_declaration": "none"}),
        ("IpDFT", {"freshness_rejection": "clock"}),
        ("IpDFT", {"freshness_first_updated_sample": None}),
        ("IpDFT", {"freshness_age_samples": 0}),
        ("IpDFT", {"freshness_age_median_s": 9.0}),
        ("IpDFT", {"freshness_longest_hold_s": None}),
        ("IpDFT", {"freshness_state_sha256": None}),
        ("RDFT", {"freshness_age_median_s": 0.0}),
        ("PI_GRU", {"freshness_updated": 0}),
    ],
)
def test_reject_inconsistent_freshness(tmp_path, runs, method, change):
    plan, matrix_rows = runs[True]
    changed = [{**r, **change} if r["method"] == method else r for r in matrix_rows]
    with pytest.raises(ValueError):
        export_matrix(tmp_path / "run", plan, changed)


def test_a_rejected_stream_keeps_its_score(tmp_path, monkeypatch):
    def refuse(*_args, **_options):
        raise fm.FreshnessError("clock", "test")

    monkeypatch.setattr(matrix_freshness, "collect_stream", refuse)
    plan = plan_matrix(["WLS"], [SCENARIO], 40124, 1, freshness=True)
    (row,) = result = evaluate_matrix(plan)
    assert row["status"] == "scored"
    assert row["freshness_rejection"] == "clock"
    assert row["freshness_updated"] is None
    export_matrix(tmp_path / "run", plan, result)


def test_the_recorder_reads_every_output_once(monkeypatch):
    calls = 0
    original = EstimatorRegistry.get("WLS").update

    def counted(self, voltage, timestamp=0.0):
        nonlocal calls
        calls += 1
        return original(self, voltage, timestamp)

    monkeypatch.setattr(EstimatorRegistry.get("WLS"), "update", counted)
    settings = ("WLS", study.TIMES[:2000], RAMP[:2000], 10_000.0, 60.0)
    row, _ = matrix._predict(*settings, matrix.DEFAULT_WEIGHTS, freshness=True)
    assert calls == 2000
    assert sum(row[f"freshness_{state}"] for state in fm.STATES) == 2000


def test_cli_and_checkpoint(tmp_path):
    runner = CliRunner()
    options = ["--method", "WLS", "--scenario", SCENARIO, "--freshness"]
    plan = json.loads(runner.invoke(app, ["matrix", "plan", *options]).stdout)
    assert plan["freshness"] == fm.SCHEMA
    saved = str(tmp_path / "saved")
    files = []
    for name in ("first", "second"):
        output = tmp_path / name
        command = ["matrix", "run", *options, "--checkpoint-dir", saved]
        result = runner.invoke(app, [*command, "-o", str(output)])
        assert result.exit_code == 0, result.output
        files.append({p.name: file_hash(p) for p in output.iterdir()})
    assert files[0] == files[1]
    support = runner.invoke(app, ["matrix", "support", str(tmp_path / "first")])
    assert support.exit_code == 0, support.output
    # The plan without the option is another identity and cannot reuse it.
    command = ["matrix", "run", *options[:-1], "--checkpoint-dir", saved]
    result = runner.invoke(app, [*command, "-o", str(tmp_path / "third")])
    assert result.exit_code == 1


def test_outputs_and_matrix_files_equal_the_previous_revision():
    """40 methods, 16 variants and the five files of a run without the option."""
    if not shutil.which("git") or not (study.base.ROOT / ".git").exists():
        pytest.skip("No Git checkout")
    known = subprocess.run(
        ["git", "cat-file", "-e", f"{identity343.BASELINE}^{{commit}}"],
        cwd=study.base.ROOT,
        capture_output=True,
        check=False,
    )
    if known.returncode:
        pytest.skip("The baseline revision is not in this checkout")
    compared = identity343.against(identity343.BASELINE, SELECTED)
    assert compared == {"registry": 40, "variants": 16, "matrix": 5}
