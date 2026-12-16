"""Traceability gates for normative criteria and research proposals."""

import pytest

from openfreqbench.application.requirements import (
    RequirementCriterion,
    assess_coverage,
)


def proposal(**updates):
    values = {
        "criterion_id": "research.synthetic_tve.v1",
        "status": "research_proposal",
        "test_type": "steady_synthetic_phasor",
        "source_document": "synthetic fixture only",
        "pmu_class": "illustrative",
        "reporting_rate_hz": 50.0,
        "magnitude_value": 1.0,
        "magnitude_unit": "pu on 120 V RMS base",
        "tolerance_value": 1.0,
        "tolerance_unit": "% TVE (illustrative)",
        "evidence": "synthetic-test-fixture",
        "protocol_id": "OFB-PHASOR-SYNTHETIC",
        "protocol_version": "1",
    }
    values.update(updates)
    return RequirementCriterion(**values)


@pytest.mark.parametrize("missing_field", ["edition", "clause"])
def test_normative_rule_cannot_be_enabled_without_exact_source_locator(missing_field):
    values = {
        "criterion_id": "normative.unverified",
        "status": "verified_requirement",
        "test_type": "steady_state",
        "source_document": "authorized source pending verification",
        "edition": "202x",
        "clause": "source clause",
        "pmu_class": "source class",
        "reporting_rate_hz": 50.0,
        "magnitude_value": 1.0,
        "magnitude_unit": "pu",
        "tolerance_value": 1.0,
        "tolerance_unit": "%",
        "evidence": "not-yet-reviewed",
        "protocol_id": "protocol-v1",
        "protocol_version": "1",
        "metrology_reviewed": True,
        "enabled": True,
    }
    values[missing_field] = None
    with pytest.raises(ValueError, match="lacks traceability fields"):
        RequirementCriterion(**values)


def test_proposal_keeps_research_status_when_illustrative_threshold_passes():
    criterion = proposal()
    report = assess_coverage(
        criterion,
        protocol_id="OFB-PHASOR-SYNTHETIC",
        protocol_version="1",
        evidence_available=True,
        software_check_complete=True,
        threshold_met=True,
    )
    assert report.criterion_status == "research_proposal"
    assert report.coverage_status == "illustrative_threshold_met"
    assert report.software_check == "checked_pass"
    assert report.physical_certification == "not_assessed"


def test_protocol_and_evidence_gaps_remain_visible():
    criterion = proposal()
    missing_protocol = assess_coverage(
        criterion,
        protocol_id=None,
        protocol_version=None,
        evidence_available=True,
        software_check_complete=True,
        threshold_met=True,
    )
    assert missing_protocol.coverage_status == "missing_protocol"
    missing_evidence = assess_coverage(
        criterion,
        protocol_id="OFB-PHASOR-SYNTHETIC",
        protocol_version="1",
        evidence_available=False,
        software_check_complete=True,
        threshold_met=True,
    )
    assert missing_evidence.coverage_status == "missing_evidence"
    assert missing_evidence.software_check == "not_checked"


def test_pending_and_not_applicable_are_not_promoted_by_results():
    pending = RequirementCriterion(
        criterion_id="pending.source_review",
        status="pending",
        test_type="not_yet_defined",
    )
    not_applicable = RequirementCriterion(
        criterion_id="na.three_phase",
        status="not_applicable",
        test_type="outside_profile_scope",
    )
    for criterion, expected in (
        (pending, "pending"),
        (not_applicable, "not_applicable"),
    ):
        report = assess_coverage(
            criterion,
            protocol_id="some-protocol",
            protocol_version="1",
            evidence_available=True,
            software_check_complete=True,
            threshold_met=True,
        )
        assert report.coverage_status == expected
        assert report.physical_certification == "not_assessed"


def test_normative_rule_requires_metrology_review():
    with pytest.raises(ValueError, match="metrology review"):
        RequirementCriterion(
            criterion_id="normative.unreviewed",
            status="verified_requirement",
            test_type="steady_state",
            source_document="source",
            edition="edition",
            clause="clause",
            pmu_class="class",
            reporting_rate_hz=50.0,
            magnitude_value=1.0,
            magnitude_unit="pu",
            tolerance_value=1.0,
            tolerance_unit="percent",
            evidence="evidence",
            protocol_id="protocol",
            protocol_version="1",
            enabled=True,
        )
