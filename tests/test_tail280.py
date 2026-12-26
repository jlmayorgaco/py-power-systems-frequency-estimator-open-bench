"""Frozen P03 excursions and the paired tail study (#280).

Nothing here needs the P03 checkout. The diagnostics were compared with the
pinned source and the stored traces in docs/next/evidencia/tail280/parity.csv.
"""

from __future__ import annotations

import csv
from functools import partial
import gzip
import hashlib
import io
import json
import math
import sys

import numpy as np
import pytest
from scipy.stats import binomtest
from scripts import excursions280 as ex, posthoc280 as posthoc, tail280 as study

from openfreqbench.application import panel_signals as frozen
from openfreqbench.estimators.registry import EstimatorRegistry

RLS_CASE, ZCD_CASE = ("F16", 59), ("F35", 30)

# SHA-256 of the files at origin/main 0cd7608, with LF line ends.
FROZEN = {
    "docs/next/evidencia/identidades-224.json": "ea2cbd1d127b1079c3131ebf6347ea40b812ecc0cd15a26aa525218021aef5a1",
    "docs/next/evidencia/controles-224.csv": "0a564cd82bea4f3674a9838b28519b7a01e967f6864f952ac71d62d260889300",
    "docs/next/evidencia/auditoria-224.csv": "3251a288dd66d4fc59beedcad92ddbad564d8883e12f4c32bfcd18d6a72b62af",
    "docs/next/evidencia/diagnostico-230.csv": "2c5e710e0ba331500b65274e0f4534586c41715d7e3198509ea1a0d87f04e787",
    "docs/next/evidencia/rls-249-250.csv": "7307a391f3ca9fb7d7d5d349c8285f551b78a715cf1f71b4bceb73ec80ced412",
    "docs/next/evidencia/cruces-253-conditions.csv": "5c18b24ce71a590be0180900e73019f361a5b008181066a4abb6d41ae3e6e9bf",
    "docs/next/protocols/catalog238.json": "afbd5c46baa3e705758ac099082a97fbbef133a7cbc58a44be67a330ef6262ad",
    "docs/next/protocols/kalman212.json": "c0b6f819b07ab588eff5e8cc34b596b0b09bd52a69c864e15d1a6c928b6a200b",
    "src/openfreqbench/application/panel_signals.py": "05bd7908199e262121a74cbc97c8616a5a28d556add851486ec3397f1c0fdaf6",
    "src/openfreqbench/application/panel_protocol.py": "a24cb054f8ac343f096812c18eee0f934a15faaa50b1adad4cce150c820b87ad",
}
# The protocol as pushed in 5c83842, before the study code.
PROTOCOL = "3ca3ff16463252ae262ae225d3d0b3b854f7c7624ff13495569e2321962be275"


def digest(path) -> str:
    return hashlib.sha256(path.read_text(encoding="utf-8").encode()).hexdigest()


def table(name: str) -> list[dict[str, str]]:
    with (ex.EVIDENCE / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


@pytest.fixture(scope="module")
def step():
    return ex.record(*RLS_CASE, strict=False)


@pytest.fixture(scope="module")
def composite():
    return ex.record(*ZCD_CASE, strict=False)


# ── Frozen identities ────────────────────────────────────────────────────────


@pytest.mark.parametrize("name", FROZEN)
def test_frozen_files_are_unchanged(name):
    assert digest(ex.ROOT / name) == FROZEN[name]


def test_the_registered_protocol_is_unchanged():
    assert digest(study.PROTOCOL) == PROTOCOL


@pytest.mark.skipif(
    sys.platform != "win32",
    reason="The recorded bytes come from the Windows sine of NumPy",
)
@pytest.mark.parametrize("key", ex.INPUTS)
def test_inputs_match_the_recorded_digest(key):
    assert frozen.array_hash(ex.record(*key, strict=False)[1]) == ex.INPUTS[key]


@pytest.mark.parametrize(
    ("key", "energy"),
    [(RLS_CASE, 7127.482187278444), (ZCD_CASE, 2916.801105707326)],
)
def test_inputs_match_the_recorded_values(key, energy):
    v = ex.record(*key, strict=False)[1]
    assert float(v @ v) == pytest.approx(energy, rel=1e-12)


def test_a_different_input_stops_the_study(monkeypatch):
    monkeypatch.setitem(ex.INPUTS, RLS_CASE, "0" * 64)
    with pytest.raises(ValueError, match="does not match the recorded input"):
        ex.record(*RLS_CASE)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("RLS", {999: 67.542391834, 3000: 66.269058623, 8000: 63.642310647}),
        ("ZeroCrossing", {999: 59.588800196, 3140: 54.709524083, 8000: 59.019518731}),
    ],
)
def test_published_defaults_keep_their_output(composite, name, expected):
    """Outputs of origin/main 0cd7608 on F35-30, legacy errors included."""
    t, v, _ = composite
    model = EstimatorRegistry.build(name)
    hz = [model.update(x, s).frequency_hz for x, s in zip(v, t, strict=True)]
    for sample, value in expected.items():
        assert hz[sample] == pytest.approx(value, abs=1e-6)


# ── Excursions ───────────────────────────────────────────────────────────────


def test_rls_excursion_raw_and_accepted(step):
    state = ex.rls(step[1])
    assert ex.runs(ex.outside(state["delivered"])) == [(41, 118), (3002, 3608)]
    assert int(np.argmax(state["delivered"])) == 3056
    assert state["raw"][3056] == pytest.approx(3197.975410, abs=1e-4)
    assert state["projected"][3056] == pytest.approx(3264.12209, abs=1e-4)
    assert state["delivered"][3056] == pytest.approx(3169.703912, abs=1e-4)
    # Two real poles right after the step. No frequency is invented for them.
    assert np.isnan(state["raw"][3000:3002]).all()


def test_rls_excursion_is_not_a_rounding_error(step):
    v = step[1]
    state = ex.rls(v)
    np.testing.assert_allclose(ex.rls_exact(v), state["delivered"], rtol=0, atol=1e-6)
    assert state["denominator"].min() > 0.99


def test_rls_excursion_needs_the_event_and_the_accumulated_covariance(step):
    v = step[1]
    clean, noise = ex.split(*RLS_CASE)
    tone = ex.split("F32", 59)[0]

    def peak(hz):
        return np.abs(hz[3001:] - 60).max()

    assert peak(ex.rls(clean)["delivered"]) > 3000
    assert peak(ex.rls(tone + noise)["delivered"]) < 5
    # A second necessary condition. The event alone does not explain the size.
    assert peak(ex.rls(v, reset_covariance=2999)["delivered"]) < 60
    # The startup run is a different fault and it goes with the zero lags.
    started = ex.rls(v[2:], lags=(float(v[1]), float(v[0])))["delivered"]
    assert ex.runs(ex.outside(started)) == [(3000, 3606)]


def test_zcd_excursion_raw_and_accepted(composite):
    _, v, ref = composite
    hz, cross, delivery = ex.zcd(v)
    peak = int(np.argmax(np.abs(hz - ref)))
    assert peak == 7924  # The end of the hold, because the reference falls.
    k = int(np.flatnonzero(delivery == 7757)[0])
    assert delivery[k - 1] == 7755
    assert cross[k] - cross[k - 1] == pytest.approx(1.01395, abs=1e-5)
    assert hz[7757] == pytest.approx(9862.416819, abs=1e-3)
    assert ex.zcd_exact(v, 7755, 7757) == pytest.approx(hz[7757], rel=1e-10)
    flagged = ex.outside(hz)
    assert len(ex.runs(flagged)) == 13
    assert flagged[3001:].sum() == 1417


def test_zcd_excursions_are_double_detections(composite):
    _, v, _ = composite
    clean, noise = ex.split(*ZCD_CASE)
    assert not ex.outside(ex.zcd(clean)[0]).any()
    assert ex.outside(ex.zcd(ex.split("F32", 30)[0] + noise)[0]).any()
    # Interpolation is not the cause: the runs survive without it.
    assert ex.outside(ex.zcd(v, fraction=0.5)[0]).any()
    assert not ex.outside(ex.zcd(v, arm_pu=0.05)[0]).any()


def test_excursion_tables_are_reproducible(monkeypatch):
    # The exact digest has its own test, because it holds only on Windows.
    monkeypatch.setattr(ex, "record", partial(ex.record, strict=False))
    for name, build in ex.TABLES.items():
        if name == "interventions.csv":  # Covered above, and by --check.
            continue
        stored = (ex.EVIDENCE / name).read_text(encoding="utf-8")
        assert ex.close(ex.text(build()), stored, 1e-5, 1e-5), name


def test_the_comparison_detects_a_changed_number():
    assert ex.close("a\n1.0\n", "a\n1.00000001\n")
    assert not ex.close("a\n1.0\n", "a\n1.1\n")
    assert not ex.close("a\ninf\n", "a\n1.0\n")
    assert not ex.close("a\ntracking\n", "a\ntiming\n")


# ── No clipping ──────────────────────────────────────────────────────────────


def burst(hz: float = 500.0):
    """A 60 Hz tone replaced by a fast tone for 20 ms after the event."""
    t = np.arange(8001) / 10_000
    v = np.sin(2 * np.pi * 60 * t + 0.3)
    v[4000:4200] = np.sin(2 * np.pi * hz * t[4000:4200] + 0.3)
    return t, v, np.full(8001, 60.0)


def test_a_500_hz_excursion_reaches_the_tables():
    t, v, ref = burst()
    row = study.score(study.Output(ex.zcd(v)[0], None), ref)
    assert row["delivered_max_hz"] == pytest.approx(500, abs=5)
    assert row["max_hz"] == pytest.approx(440, abs=5)
    assert row["q99_hz"] > 400
    assert row["flag_0_120_ms"] > 15
    written = next(csv.DictReader(io.StringIO(ex.text([row]))))
    assert float(written["delivered_max_hz"]) == pytest.approx(500, abs=5)
    # The registered method rejects the interval. Its raw value stays visible.
    row = study.score(study.versioned("ZeroCrossing.measured-v1", t, v), ref)
    assert row["raw_max_hz"] > 495
    assert row["limited_updates"] > 10
    assert row["delivered_max_hz"] < 80


def test_the_internal_limit_of_rls_is_counted():
    """RLS clips each fit to 80 Hz. A 90 Hz tone reads 80 and says why."""
    t = np.arange(8001) / 10_000
    out = study.versioned("RLS.measured-joseph", t, np.sin(2 * np.pi * 90 * t))
    row = study.score(out, np.full(8001, 90.0))
    assert row["delivered_max_hz"] == pytest.approx(80)
    assert row["raw_max_hz"] == pytest.approx(90, abs=0.05)
    assert row["limited_updates"] == 100


def test_an_invalid_extreme_is_kept_apart():
    hz, ok = np.full(8001, 60.0), np.ones(8001, bool)
    hz[5000], ok[5000] = 500.0, False
    row = study.score(study.Output(hz, ok), np.full(8001, 60.0))
    assert (row["max_hz"], row["delivered_max_hz"]) == (0.0, 500.0)
    assert (row["finite_invalid"], row["missing_ms"]) == (1, pytest.approx(0.1))


def test_a_failure_keeps_its_label_and_its_earlier_outputs():
    t, v, ref = burst()
    v = v.copy()
    v[6000] = np.nan
    out = study.versioned("ZeroCrossing.measured-v1", t, v)
    row = study.score(out, ref)
    assert row["failure"] == "ValueError@6000"
    assert row["available"] == 2999
    assert math.isinf(row["q95_hz"])


# ── Statistics ───────────────────────────────────────────────────────────────


def test_a_missing_sample_ranks_as_the_worst():
    error, ok = np.arange(100.0), np.ones(100, bool)
    assert study.worst_quantile(error, ok, 0.95) == 94
    ok[-5:] = False
    assert study.worst_quantile(error, ok, 0.95) == 94
    ok[-6:] = False
    assert math.isinf(study.worst_quantile(error, ok, 0.95))


def test_selective_missingness_reverses_the_naive_difference():
    """The control hides its bad tenth. Naive and common support both flip."""
    rng = np.random.default_rng(280)
    truth, everything = np.zeros(1000), np.ones(1000, bool)
    full, hidden = [], []
    for _ in range(20):
        a = rng.normal(0, 0.1, 1000)
        a[:100] += 5
        b = rng.normal(0, 0.2, 1000)
        full.append(study.missing_contrasts(truth, a, everything, b, everything))
        hidden.append(
            study.missing_contrasts(truth, a, np.arange(1000) >= 100, b, everything),
        )
    assert np.mean([r["own_rmse"] for r in full]) > 1
    assert np.mean([r["own_rmse"] for r in hidden]) < 0
    assert np.mean([r["common_rmse"] for r in hidden]) < 0
    assert all(r["worst_q95"] == math.inf for r in hidden)
    assert {r["control_available"] for r in hidden} == {900}
    rows = [
        {
            **dict(stratum="F32", control="a", versioned="b", case="built"),
            **{k: str(v) for k, v in r.items()},
        }
        for r in hidden
    ]
    summary = study.reversals(rows)[0]
    assert summary["naive_own_support_hz"] < 0
    assert summary["reversed_against_worst"]
    assert summary["q95_reversed_by_missing"]


def test_common_support_removes_the_missing_samples_of_both_arms():
    a, b = np.array([10.0, 1.0, 1.0, 1.0]), np.array([2.0, 2.0, 2.0, 20.0])
    has_a, has_b = np.arange(4) != 0, np.arange(4) != 3
    row = study.missing_contrasts(np.zeros(4), a, has_a, b, has_b)
    assert (row["common"], row["common_rmse"]) == (2, -1.0)
    # On its own support each arm hides its worst sample: 1 against 2.
    assert row["own_rmse"] == -1.0
    has_b[:] = True
    row = study.missing_contrasts(np.zeros(4), a, has_a, b, has_b)
    assert row["common"] == 3
    assert row["common_rmse"] == pytest.approx(1 - math.sqrt(408 / 3))
    has_a[:], has_b[3] = True, False
    row = study.missing_contrasts(np.zeros(4), a, has_a, b, has_b)
    assert row["common_rmse"] == pytest.approx(math.sqrt(102 / 3) - 2)


def test_a_failed_control_delivers_nothing(monkeypatch):
    def fail(*_):
        raise np.linalg.LinAlgError("SVD did not converge")

    monkeypatch.setattr("scripts.p03_plain.predict", fail)
    out = study.control(ex.ROOT, "esprit", np.zeros(8001), np.zeros(8001))
    assert out.failure == "LinAlgError"
    assert np.isnan(out.hz).all()
    assert not out.available.any()


def test_the_imposed_case_withholds_the_first_200_samples(monkeypatch):
    def constant(_repo, _name, _t, v):
        return study.Output(np.full(len(v), 61.0), None)

    monkeypatch.setattr(study, "control", constant)
    monkeypatch.setattr(study, "STRATA", ("F32",))
    rows = study.block_tables((study.SEED, 0, "unused"))["missing"]
    cases = {
        r["case"]: (r["control_available"], r["versioned_available"], r["common"])
        for r in rows
        if r["versioned"] == "ZeroCrossing.measured-v1"
    }
    assert cases == {
        "withheld from control": (4800, 5000, 4800),
        "withheld from versioned": (5000, 4800, 4800),
    }


def test_two_infinite_tails_are_undefined():
    d = study.difference(np.array([np.inf, np.inf, 1.0]), np.array([np.inf, 1.0, 3.0]))
    assert np.isnan(d[0])
    assert d[1:].tolist() == [np.inf, -2.0]


def test_overlapping_windows_do_not_add_samples():
    rng = np.random.default_rng(281)
    noise = rng.normal(size=(400, 1000))
    cumulative = np.cumsum(np.c_[np.zeros(400), noise], axis=1)
    disjoint = (cumulative[:, 100::100] - cumulative[:, :-100:100]) / 100
    sliding = (cumulative[:, 100::10] - cumulative[:, :-100:10]) / 100
    assert study.effective_size(disjoint)["effective"] == pytest.approx(4000, rel=0.2)
    result = study.effective_size(sliding)
    assert result["windows"] == 36400
    # A mean of 91 sliding windows is close to the mean of the whole block.
    assert result["effective"] == pytest.approx(3750, rel=0.2)
    assert result["block_se"] > 2.5 * result["naive_se"]
    copies = np.repeat(rng.normal(size=(400, 1)), 7, axis=1)
    assert study.effective_size(copies)["effective"] == pytest.approx(400, rel=0.01)


def test_the_interval_and_the_test_are_exact():
    x = np.arange(1.0, 61.0)
    low, high = study.median_interval(x, 0.9875)
    k = int(low)
    assert high == 61 - k
    assert binomtest(k - 1, 60).pvalue <= 0.0125
    assert binomtest(k, 60).pvalue > 0.0125
    assert study.binomial_tail(38, 60) == pytest.approx(
        binomtest(38, 60, alternative="greater").pvalue,
    )
    assert study.holm([0.01, 0.04, 0.03, 0.5]) == pytest.approx([0.04, 0.09, 0.09, 0.5])


def test_ranks_and_agreement():
    assert study.ranks(np.array([3.0, 1.0, 1.0, 9.0]))[0].tolist() == [3, 1.5, 1.5, 4]
    a = np.arange(5.0)
    assert (study.kendall(a, a), study.kendall(a, -a)) == (1, -1)


# ── Registered run ───────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def stored():
    return study.read(ex.EVIDENCE)


def test_every_table_follows_from_the_block_tables(stored):
    for name, body in study.reduce(stored, study.BLOCKS).items():
        text = (ex.EVIDENCE / name).read_text(encoding="utf-8")
        assert ex.close(body, text, 1e-9, 1e-9), name


def test_all_planned_records_are_present(stored):
    assert len(stored["blocks"]) == 60 * 8 * 25
    assert {r["planned"] for r in stored["blocks"]} == {"5000"}
    digests = {r["input_sha256"] for r in stored["inputs"]}
    assert len(digests) == 480
    assert digests.isdisjoint(ex.INPUTS.values())


def test_the_raw_tables_are_those_of_the_run():
    manifest = json.loads((ex.EVIDENCE / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["protocol_sha256"] == PROTOCOL
    for name in study.PER_BLOCK:
        body = gzip.decompress((ex.EVIDENCE / f"{name}.csv.gz").read_bytes())
        recorded = manifest["sha256_of_uncompressed_text"][f"{name}.csv.gz"]
        assert hashlib.sha256(body).hexdigest() == recorded, name


def test_a_failed_record_stays_visible_and_ranks_last(stored):
    """ESPRIT returned nothing on N03 block 1. The other blocks are intact."""
    failed = [r for r in stored["blocks"] if r["failure"]]
    assert [(r["stratum"], r["block"], r["method"]) for r in failed] == [
        ("N03", "1", "esprit"),
    ]
    assert (failed[0]["available"], failed[0]["q99_hz"]) == ("0", "inf")
    cell = next(
        r
        for r in table("cells.csv")
        if (r["stratum"], r["method"]) == ("N03", "esprit")
    )
    assert (cell["failures"], cell["failure_labels"]) == ("1", "LinAlgError")
    assert math.isfinite(float(cell["delivered_max_hz"]))
    rank = next(
        r
        for r in table("rankings.csv")
        if (r["stratum"], r["method"]) == ("N03", "esprit")
    )
    assert float(rank["rank_mean_rmse"]) == 16


def test_roles_and_hypotheses_follow_the_protocol():
    rows = table("primary.csv")
    assert [r["hypothesis"] for r in rows] == ["H1", "H2", "H3", "H4"]
    for name in (
        "contrasts.csv",
        "cells.csv",
        "rankings.csv",
        "ranking_agreement.csv",
        "missingness.csv",
        "overlap.csv",
        "held.csv",
    ):
        assert {r["role"] for r in table(name)} == {"exploratory"}, name


@pytest.mark.parametrize("method", ["RLS.measured-joseph", "ZeroCrossing.measured-v1"])
def test_a_registered_record_is_repeatable(stored, method):
    t, v, ref, _ = frozen.generate("F35", 0, study.SEED)
    row = study.score(study.versioned(method, t, v), ref)
    old = next(
        r
        for r in stored["blocks"]
        if (r["stratum"], r["block"], r["method"]) == ("F35", "0", method)
    )
    for key in ("q95_hz", "q99_hz", "max_hz", "bias_hz", "raw_max_hz"):
        assert row[key] == pytest.approx(float(old[key]), rel=1e-6)


# ── Post hoc ─────────────────────────────────────────────────────────────────


def test_phase_and_covariance_set_the_size_in_f16():
    """Noise does not. The phase effect needs the accumulated covariance."""
    phase, noise = frozen._draws(frozen.SEED, 59, "white")
    span = slice(study.FIRST, study.LAST)

    def q99(p, z, reset=None):
        v, ref = posthoc.record("F16", p, z)
        return posthoc.tail(posthoc.rls(v, reset), ref)[0]

    v, _ = posthoc.record("F16", phase, noise)
    np.testing.assert_array_equal(v[span], ex.record(*RLS_CASE, strict=False)[1][span])
    base = q99(phase, noise)
    assert q99(phase, 0 * noise) == pytest.approx(base, rel=0.02)
    assert q99(0.0, noise) < 2
    assert q99(math.pi / 2, noise) > 2400
    assert q99(math.pi / 2, noise, 2999) < 60


def test_post_hoc_tables_are_reproducible(stored):
    data = study.Blocks(stored["blocks"], study.BLOCKS)
    blocks = [
        {k: float(v) if k.endswith("_hz") and v else v for k, v in r.items()}
        for r in table("factors_by_block_posthoc.csv")
    ]
    for r in blocks:
        if r["method"] == "zcd":
            del r["covariance_reset_q99_hz"]
        old = data(r["stratum"], r["method"], "q99_hz")[int(r["block"])]
        assert r["q99_hz"] == pytest.approx(old, rel=1e-8)
    for name, rows in {
        "factors_posthoc.csv": posthoc.factors(blocks),
        "f16_sweep_posthoc.csv": posthoc.sweep(),
        "held_tail_posthoc.csv": posthoc.held_tail(data),
        "separation_posthoc.csv": posthoc.separation(data),
        "h3_posthoc.csv": posthoc.noninferiority(data),
    }.items():
        text = (ex.EVIDENCE / name).read_text(encoding="utf-8")
        assert ex.close(ex.text(rows), text, 1e-5, 1e-5), name
    for path in ex.EVIDENCE.glob("*_posthoc.csv"):
        assert {r["role"] for r in table(path.name)} == {"post hoc"}, path.name
