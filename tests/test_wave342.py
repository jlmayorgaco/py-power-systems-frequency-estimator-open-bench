"""Point-on-wave study of tail errors (#342). No P03 checkout is needed."""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
import math
import shutil

import numpy as np
import pytest
from scripts import (
    excursions280 as ex,
    posthoc342 as posthoc,
    tail280 as tail,
    wave342 as study,
)
from scripts.posthoc280 import record

from openfreqbench.application import panel_signals as frozen
from openfreqbench.estimators.monophasic.f3_recursive.rls import RLSEstimator
from openfreqbench.metrics.frequency import MetricConfig

# The protocol as pushed in 593872c, before the study code.
PROTOCOL = "33cb64385530b04da2f72ee1aebea01ab4c295eb7c090ded9054180a5e6530dc"
# The tables as pushed in 6e0103f, right after the single run.
RUN = {
    "records.csv.gz": "9fb753eb782cc6ad4ad02071605383df9053eaed37f20b1fc0ccda5a9fc962d0",
    "primary.csv": "7887fe84c5769452cb4408cb5560ae6a6fbf9ff993bc618e66c2927a401b718d",
    "paired.csv": "0cde2286bf42dcdada380ce51f7c9e6429776fc2d768c3a20d2c1b5a28c36a77",
    "phases.csv": "ccca5fcc8f8f26b660f5ec7b610575532d29d45c93b6eb6c08270392bbb4999e",
    "shares.csv": "67cb7fac104ea9a3595e288b9714f4d04e99c373fe0ffbfdf8f48062a20a8fc4",
    "starts.csv": "22a39e1b7eee75e8e720ffeadc8e95ab0f2d083b2ec1d2609ba12d41072b8063",
}


@pytest.fixture(scope="module")
def stored():
    return study.read(study.EVIDENCE)


@pytest.fixture(scope="module")
def data(stored):
    return study.Records(stored, study.BLOCKS)


def primary() -> dict[str, dict[str, str]]:
    with (study.EVIDENCE / "primary.csv").open(encoding="utf-8", newline="") as stream:
        return {r["hypothesis"]: r for r in csv.DictReader(stream)}


# ── Registered files ─────────────────────────────────────────────────────────


def test_the_protocol_and_the_tables_of_the_run_are_unchanged():
    assert study.digest(study.PROTOCOL.read_text(encoding="utf-8")) == PROTOCOL
    manifest = json.loads(
        (study.EVIDENCE / "manifest.json").read_text(encoding="utf-8"),
    )
    assert manifest["protocol_sha256"] == PROTOCOL
    assert manifest["sha256_of_uncompressed_text"] == RUN == study.RUN
    for name, expected in RUN.items():
        body = (study.EVIDENCE / name).read_bytes()
        if name.endswith(".gz"):
            body = gzip.decompress(body)
        assert hashlib.sha256(body.replace(b"\r\n", b"\n")).hexdigest() == expected


def test_every_planned_record_is_present(stored, data):
    arms = 5 * len(study.STRATA) + 1 + len(study.SHIFTED_METHODS)
    assert len(stored) == study.BLOCKS * len(study.PHASES) * arms
    assert data.failures() == 0
    assert {r["missing"] for r in stored} == {"0"}
    assert max(float(r["copy_gap_hz"] or 0) for r in stored) < 1e-6


def test_every_table_follows_from_the_records(stored):
    for name, body in study.reduce(stored, study.BLOCKS).items():
        published = (study.EVIDENCE / name).read_text(encoding="utf-8")
        assert ex.close(body, published, 1e-9, 1e-9), name


def test_a_part_of_the_run_is_repeatable(stored):
    phases = (-90, -15, 60)
    job = (study.SEED, 7, "", phases, ("F16", "F34"))
    old = [
        r
        for r in stored
        if r["block"] == "7"
        and int(r["phase_deg"]) in phases
        and r["stratum"] in ("F16", "F34")
    ]
    assert study.same_rows(ex.text(study.block_rows(job)), old, p03=False)
    old[0]["q99_hz"] = str(1.01 * float(old[0]["q99_hz"]))
    assert not study.same_rows(ex.text(study.block_rows(job)), old, p03=False)


@pytest.fixture
def copied(tmp_path):
    folder = tmp_path / "wave342"
    shutil.copytree(study.EVIDENCE, folder)
    return folder


def failed(folder) -> set[str]:
    return {name for name, ok in study.audit(folder).items() if not ok}


def test_the_audit_accepts_the_published_files(copied):
    assert failed(copied) == set()


def test_the_audit_rejects_an_edited_manifest(copied):
    path = copied / "manifest.json"
    original = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**original, "failures": 7}), encoding="utf-8")
    assert failed(copied) == {"manifest counts"}
    digests = {**original["sha256_of_uncompressed_text"], "primary.csv": "0" * 64}
    changed = {**original, "sha256_of_uncompressed_text": digests}
    path.write_text(json.dumps(changed), encoding="utf-8")
    assert failed(copied) == {"manifest digests"}


def test_the_audit_rejects_a_consistent_forgery(copied, stored):
    """Records, tables and manifest agree with each other but not with the run."""
    rows = [dict(r) for r in stored]
    target = next(
        r
        for r in rows
        if (r["stratum"], r["method"], r["block"], r["phase_deg"])
        == ("F34", study.NEW_ZCD, "7", "-15")
    )
    target["update_tail_hz"] = "9.5"
    body = ex.text(rows)
    (copied / "records.csv.gz").write_bytes(tail.packed(body))
    digests = {
        "records.csv.gz": study.digest(body),
        **study.write_reduction(copied, study.BLOCKS),
    }
    path = copied / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["sha256_of_uncompressed_text"] = digests
    path.write_text(json.dumps(manifest), encoding="utf-8")
    names = failed(copied)
    assert "manifest digests" in names
    assert "records.csv.gz, as pushed after the run" in names
    assert "primary.csv, as pushed after the run" in names
    assert not any(name.endswith("from the records") for name in names)


# ── Design ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("phase", [-90, 0, 45])
def test_the_registered_phase_is_the_phase_at_the_event(phase):
    v, _ = record("F32", math.radians(phase), np.zeros(8001))
    assert v[frozen.EVENT] == pytest.approx(math.sin(math.radians(phase)), abs=1e-9)
    assert v[0] == pytest.approx(v[frozen.EVENT], abs=1e-9)
    # The shifted record starts 90 degrees earlier in phase.
    start = v[study.LONG - study.SHIFTED]
    assert start == pytest.approx(math.sin(math.radians(phase - 90)), abs=1e-9)


def test_hypothesis_groups_leave_out_the_transition_phases():
    high, low = (set(study.HYPOTHESES[h]["phases"]) for h in ("Z1", "Z2"))
    assert not high & low
    assert set(study.PHASES) - high - low == {-180, -45, 150}


def test_one_error_per_new_reading():
    """A held reading counts once, however long it stays."""
    t = np.arange(8001) / frozen.FS
    v, ref = np.sin(2 * np.pi * 61 * t + 0.3), np.full(8001, 60.0)
    out = tail.Output(ex.zcd(v)[0], None)
    row = study.score("zcd", v, ref, out, 0)
    assert row["readings"] == len(np.unique(np.flatnonzero(np.diff(out.hz[2999:]))))
    assert row["update_tail_hz"] == pytest.approx(1, abs=1e-3)
    row = study.score(
        study.NEW_ZCD,
        v,
        ref,
        tail.versioned(study.NEW_ZCD, t, v),
        0,
    )
    assert row["readings"] == 61
    assert row["update_tail_hz"] == pytest.approx(1, abs=1e-2)


def test_a_rejected_interval_is_not_a_reading_and_silence_is_infinite():
    t = np.arange(8001) / frozen.FS
    v = np.sin(2 * np.pi * 60 * t + 0.3)
    v[2800:] = np.sin(2 * np.pi * 200 * t[2800:])
    out = tail.versioned(study.NEW_ZCD, t, v)
    row = study.score(study.NEW_ZCD, v, np.full(8001, 60.0), out, 0)
    assert row["readings"] == 0
    assert row["rejected"] > 190
    assert math.isinf(row["update_tail_hz"])
    # The held value still has an error. This is why both columns are published.
    assert math.isfinite(row["max_hz"])


# ── Statistics ───────────────────────────────────────────────────────────────


def test_one_failing_phase_fails_the_hypothesis(data, monkeypatch):
    real = study.differences(data)

    def changed(_):
        labels, d = real["Z2"]
        d = d.copy()
        d[:, study.PHASES.index(-90)] = 0.4
        return {**real, "Z2": (labels, d)}

    monkeypatch.setattr(study, "differences", changed)
    row = next(r for r in study.primary(data) if r["hypothesis"] == "Z2")
    assert row["verdict"] == "not supported"
    assert row["failing_phases_deg"] == "-90"
    assert row["contradicted_phases_deg"] == "-90"


def test_an_undefined_difference_counts_against():
    d = np.array([1.0, np.nan, 2.0, 0.5])
    assert study.sign_p(d, 0.5) == (2, tail.binomial_tail(2, 4))


def test_the_shares_recover_a_known_factor():
    phase, block = np.arange(24.0), np.arange(40.0)[:, None]
    assert study.decompose(np.tile(phase, (40, 1))) == pytest.approx((1, 0, 0))
    assert study.decompose(np.tile(block, (1, 24))) == pytest.approx((0, 1, 0))


# ── Results and documentation ────────────────────────────────────────────────


def test_the_failed_hypothesis_stays_in_the_first_table():
    rows = primary()
    assert list(rows) == ["R1", "R2", "R3", "R4", "R5", "R6", "Z1", "Z2"]
    failed = [k for k, r in rows.items() if r["verdict"] != "supported"]
    assert failed == ["Z1"]
    assert rows["Z1"]["failing_phases_deg"] == "-15"


def test_the_note_shows_the_published_tables():
    note = (study.ROOT / "docs/next/PUNTO342.md").read_text(encoding="utf-8")
    for body in study.note_tables(study.EVIDENCE).values():
        assert body in note


def catalog_entry() -> dict[str, str]:
    path = study.ROOT / "docs/guide/assets/catalog.json"
    catalog = json.loads(path.read_text(encoding="utf-8"))
    return next(m for m in catalog["methods"] if m["id"] == "RLS")


def test_the_warning_uses_the_registered_numbers(data):
    median = np.median(data("F32", "RLS.default"), axis=0)
    far = np.array([30 <= abs(p) <= 150 for p in study.PHASES])
    text = " ".join((RLSEstimator.__doc__ or "").split())
    assert f"{median[far].min():.2f} to {median[far].max():.1f} Hz" in text
    assert f"{median[~far].min():.2f} to {median[~far].max():.2f} Hz" in text
    largest = data("F32", "RLS.measured-joseph").max()
    assert f"at most {largest:.4f} Hz" in text


# ── Post hoc ─────────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def later():
    return posthoc.read(posthoc.EVIDENCE)


def test_the_post_hoc_tables_follow_from_the_seeds(later):
    for name, body in posthoc.reduce(later).items():
        published = (posthoc.EVIDENCE / name).read_text(encoding="utf-8")
        assert ex.close(body, published, 1e-7, 1e-7), name
        assert {r["role"] for r in study.parse(published)} == {"post hoc"}
        assert not (study.EVIDENCE / name).exists()


def test_the_warning_uses_the_post_hoc_numbers(later):
    default = [r for r in later["duration"] if r["method"] == "default"]
    assert {r["first_valid_sample"] for r in default} == {"999"}
    assert {r["invalid_after_first"] for r in default} == {"0"}
    zero, other = (
        [
            float(r["last_above_half_hz_s"])
            for r in default
            if (r["phase_deg"] in ("0", "-180")) is at_zero
        ]
        for at_zero in (True, False)
    )
    text = " ".join((RLSEstimator.__doc__ or "").split())
    entry = catalog_entry()
    for numbers in (zero, other):
        span = f"{min(numbers):.2f} to {max(numbers):.2f} s"
        assert span in text
        assert span in entry["limitation"]
    measured = max(
        float(r["max_hz"])
        for r in later["mechanism"]
        if r["variant"] == "measured-v1 only"
    )
    assert f"at most {measured:.2f} Hz" in text
    assert f"at most {measured:.2f} Hz" in entry["limitation"]
    rows = posthoc.grouped("mechanism", later["mechanism"])
    joseph = [r for r in rows if r["variant"] == "joseph-v1 only"]
    assert sum(r["max_hz_max"] == 20 for r in joseph) == 2
    rows = posthoc.grouped("decimation", later["decimation"])
    for decim in ("10", "100"):
        x = [
            r["q99_hz_median"]
            for r in rows
            if r["decim"] == decim and r["phase_deg"] in ("0", "-180")
        ]
        span = f"{min(x):.1f} to {max(x):.1f} Hz with ``decim = {decim}``"
        assert span in text
    assert (study.ROOT / entry["evidence"]).is_file()


def test_the_default_error_outlives_the_metric_warm_up():
    """Repeats one post hoc record up to 2 s. The mask does not remove it."""
    hz, valid = posthoc.deliver(posthoc.tone(75, posthoc.noise(0, 20_000)), {})
    assert int(np.flatnonzero(valid)[0]) == 999
    assert (
        int(MetricConfig(fs_hz=frozen.FS).warm_up_s * frozen.FS)
        == posthoc.WARM_UP
        == 1000
    )
    assert np.abs(hz[-1] - 60) > 0.5
    fixed, valid = posthoc.deliver(
        posthoc.tone(75, posthoc.noise(0, 20_000)),
        posthoc.CORRECTED,
    )
    assert np.abs(fixed[valid] - 60).max() < 0.5


def test_r6_holds_when_the_decimation_grid_does_not_move(later):
    rows = {(r["method"], r["removed"]): r for r in posthoc.distances(later["shift"])}
    for removed in (50, 100, 150, 200):
        r = rows["RLS.default", removed]
        assert r["same_decimation_grid"]
        assert r["equal_start_distance"] < 0.01 < 0.4 < r["equal_event_distance"]
        assert rows["RLS.measured-joseph", removed]["equal_event_distance"] < 0.03
    assert rows["RLS.measured-joseph", 125]["equal_event_distance"] > 0.4
