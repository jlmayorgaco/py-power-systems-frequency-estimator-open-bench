# Historical Q1 suite reports

These stored reports are historical artifacts from 2026-03-23. They are not
reproducible as current estimator results: the suite used scenario and
estimator identifiers that have since changed, and its original recipe and
runtime configuration are not retained as a verified run bundle. Do not use
them as output for the current `examples/q1_benchmark.yaml` recipe or compare
them directly with new reports.

The five stored TFT reports are especially affected by the old method
identity/configuration and are marked historical and unreproducible:

- [Pure 60 Hz](G1_E1_Pure_60Hz/TFT/TFT_20260323_023938_report.json)
- [IBR multi-event](IBR_MultiEvent/TFT/TFT_20260323_024230_report.json)
- [IBR nightmare](IBR_Nightmare/TFT/TFT_20260323_024107_report.json)
- [OOBI interference](OOBIInterference/TFT/TFT_20260323_024531_report.json)
- [Unbalanced sag](UnbalancedSag/TFT/TFT_20260323_024358_report.json)

The current recipe writes to `artifacts/q1_suite`, keeping fresh runs separate
from these preserved files.
