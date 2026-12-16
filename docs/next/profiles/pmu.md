# PMU criteria catalog

This catalog is a traceability model for future synthetic PMU profile work. It
does not reproduce a standards document. No normative criterion is enabled in
this profile: the local materials do not provide a source edition and clause
that have passed metrology review. A normative row cannot be enabled without
its source document, edition, clause, test type, PMU class, reporting rate,
magnitude and tolerance with units, evidence, and a versioned protocol.

## Criterion fields

Each record carries:

| Field | Meaning |
| --- | --- |
| `criterion_id` | Stable catalog key. |
| `status` | `verified_requirement`, `research_proposal`, `pending`, or `not_applicable`. |
| `source_document`, `edition`, `clause` | Exact source provenance; mandatory before a normative rule can be enabled. |
| `test_type`, `pmu_class` | Declared test and intended class. |
| `reporting_rate_hz` | Output reporting rate in reports per second. |
| `magnitude_value`, `magnitude_unit` | Test magnitude and its explicit unit. |
| `tolerance_value`, `tolerance_unit` | Acceptance tolerance and its explicit unit. |
| `evidence` | Evidence locator or result identity. |
| `protocol_id`, `protocol_version` | Frozen evaluation protocol identity. |
| `metrology_reviewed`, `enabled` | Gate for executing a sourced normative rule. |

There are no clause numbers or normative limits in the current fixture. The
illustrative proposal below uses synthetic values only; it remains a proposal
even if its software threshold check passes.

## Example proposal

| Criterion | Status | Test | Class | Rate | Magnitude | Tolerance | Source/evidence | Protocol |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `research.synthetic_tve.v1` | research proposal | steady synthetic phasor | illustrative only | 50 reports/s | 1.0 pu on a declared 120 V RMS base | 1.0% TVE | synthetic fixture; no normative source | `OFB-PHASOR-SYNTHETIC` v1 |

The values in this example are chosen to exercise units and reporting, not to
represent a standard limit, equipment requirement, PMU class criterion, or
certification status. The evaluator reports `illustrative_threshold_met` or
`illustrative_threshold_not_met` without changing the criterion's
`research_proposal` status.

## Coverage report

Coverage requires an exact protocol ID/version and available evidence. Reports
distinguish `pending`, `not_applicable`, missing protocol/evidence, incomplete
software checks, and threshold outcomes. Software checks and physical
certification are separate fields: this repository can report a software check
but always sets physical certification to `not_assessed`. No synthetic result
certifies a physical PMU or establishes standards compliance.

Before introducing a normative profile, an authorized copy must supply its
edition and clause; a metrology reviewer must verify units, time alignment,
channel synchronization, class, reporting rate, magnitudes, tolerance, and the
applicable protocol evidence. Until then, the normative profile remains
disabled or pending.
