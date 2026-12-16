"""Trace requirement records without inferring standards clauses or certification."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

RequirementStatus = Literal[
    "verified_requirement",
    "research_proposal",
    "pending",
    "not_applicable",
]


@dataclass(frozen=True)
class RequirementCriterion:
    """One traceable PMU test criterion with explicit source and protocol."""

    criterion_id: str
    status: RequirementStatus
    test_type: str
    source_document: str | None = None
    edition: str | None = None
    clause: str | None = None
    pmu_class: str | None = None
    reporting_rate_hz: float | None = None
    magnitude_value: float | None = None
    magnitude_unit: str | None = None
    tolerance_value: float | None = None
    tolerance_unit: str | None = None
    evidence: str | None = None
    protocol_id: str | None = None
    protocol_version: str | None = None
    metrology_reviewed: bool = False
    enabled: bool = False

    def __post_init__(self) -> None:
        if not self.criterion_id.strip() or not self.test_type.strip():
            raise ValueError("criterion_id and test_type are required")
        if self.reporting_rate_hz is not None and self.reporting_rate_hz <= 0:
            raise ValueError("reporting_rate_hz must be positive")
        if self.magnitude_value is not None and self.magnitude_value < 0:
            raise ValueError("magnitude_value must be nonnegative")
        if self.tolerance_value is not None and self.tolerance_value < 0:
            raise ValueError("tolerance_value must be nonnegative")
        if self.enabled and self.status != "verified_requirement":
            raise ValueError("Only a verified requirement may be enabled")
        if self.enabled:
            required = {
                "source_document": self.source_document,
                "edition": self.edition,
                "clause": self.clause,
                "pmu_class": self.pmu_class,
                "reporting_rate_hz": self.reporting_rate_hz,
                "magnitude_value": self.magnitude_value,
                "magnitude_unit": self.magnitude_unit,
                "tolerance_value": self.tolerance_value,
                "tolerance_unit": self.tolerance_unit,
                "evidence": self.evidence,
                "protocol_id": self.protocol_id,
                "protocol_version": self.protocol_version,
            }
            missing = sorted(
                key for key, value in required.items() if value is None or value == ""
            )
            if missing:
                raise ValueError(
                    f"Enabled normative criterion lacks traceability fields: {missing}",
                )
            if not self.metrology_reviewed:
                raise ValueError(
                    "Normative profiles require metrology review before enablement",
                )


@dataclass(frozen=True)
class RequirementCoverage:
    criterion_id: str
    criterion_status: RequirementStatus
    coverage_status: str
    software_check: str
    physical_certification: str
    protocol_id: str | None
    protocol_version: str | None


def assess_coverage(
    criterion: RequirementCriterion,
    *,
    protocol_id: str | None,
    protocol_version: str | None,
    evidence_available: bool,
    software_check_complete: bool,
    threshold_met: bool | None,
) -> RequirementCoverage:
    """Report protocol coverage separately from physical certification."""
    if criterion.status == "not_applicable":
        coverage_status = "not_applicable"
    elif criterion.status == "pending":
        coverage_status = "pending"
    elif not protocol_id or not protocol_version:
        coverage_status = "missing_protocol"
    elif (
        protocol_id != criterion.protocol_id
        or protocol_version != criterion.protocol_version
    ):
        coverage_status = "protocol_mismatch"
    elif not evidence_available:
        coverage_status = "missing_evidence"
    elif not software_check_complete:
        coverage_status = "software_check_incomplete"
    elif criterion.status == "research_proposal":
        coverage_status = (
            "illustrative_threshold_met"
            if threshold_met is True
            else (
                "illustrative_threshold_not_met"
                if threshold_met is False
                else "proposal_not_evaluated"
            )
        )
    elif criterion.status == "verified_requirement" and criterion.enabled:
        coverage_status = (
            "requirement_threshold_met"
            if threshold_met
            else "requirement_threshold_not_met"
        )
    else:
        coverage_status = "pending"
    software_status = (
        "checked_pass"
        if coverage_status
        in {"illustrative_threshold_met", "requirement_threshold_met"}
        else (
            "checked_fail"
            if coverage_status
            in {"illustrative_threshold_not_met", "requirement_threshold_not_met"}
            else "not_checked"
        )
    )
    return RequirementCoverage(
        criterion_id=criterion.criterion_id,
        criterion_status=criterion.status,
        coverage_status=coverage_status,
        software_check=software_status,
        physical_certification="not_assessed",
        protocol_id=protocol_id,
        protocol_version=protocol_version,
    )
