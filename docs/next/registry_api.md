# Proposed registry v1

This is an offline contract. No web service or credentials are required. Preview the proposed fields with `ofb publish private-copy --dry-run`. Only the inner `study.json` object is eligible for a private request. The [schema](registry_schema.json) permits three fields in a study and rejects executable payloads, free text and unknown fields.

## Resources and decisions

A hypothetical `POST /v1/studies` accepts a study and its initial `private` state. The resource identifier is the plan SHA-256, scoped to the submitting researcher. Return 201 and the stored representation. A duplicate under the same account returns 409. A future `GET /v1/studies/{id}` returns approved public fields or 404. Review records are private. The read endpoint never returns a source file, a prediction or a contact address.

A hypothetical `POST /v1/studies/{id}/transitions` compares `previous` with the actual stored state. Stale state or forbidden transition returns 409. Validate the resulting record with JSON Schema draft 2020-12 including date formats. Return 422 for invalid data and 200 for a valid state change. Only a reviewer may approve or reject. Never trust a submitter-supplied reviewer identity. Record a reviewer code and date in the internal audit trail.

| From | Allowed next states |
| --- | --- |
| private | submitted |
| submitted | approved, rejected, withdrawn |
| approved | withdrawn |
| rejected | private |
| withdrawn | none |

## Proposed quotas

Accept at most 16 KiB of UTF-8 JSON per request and 10 submissions per researcher per 24 hours. A study declares 1 to 1,000,000 trials. A future server would reject oversize input with 413 and rate overflow with 429. These limits do not restrict local simulations.

## Examples

```json
{"study":{"plan_sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","scenario":"IBR_Fault_v1","trials":32},"state":"private"}
```

```json
{"study":{"plan_sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","scenario":"IBR_Fault_v1","trials":32},"previous":"submitted","state":"approved","review":{"reviewer":"R01","date":"2026-12-15"}}
```

Direct approval from private is invalid, as is an entry with a source attachment. The examples use an illustrative identifier.
