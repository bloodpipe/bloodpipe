# Published JSON schema

`report-1.0.schema.json` is the JSON Schema 2020-12 for the `analyse`
envelope of schema version 1.0, in the full, `--summary` and `--fields` views
and every error variant (spec FR-08.3). It is a copy of
`specs/001-analyse-plain-log/contracts/report.schema.json`;
`tests/contract/test_schema.py` fails if the two differ.

`report-1.1.schema.json` is schema version 1.1, published by slice 002
(`specs/002-rolling-and-compressed/contracts/cli.md`, spec SRC-03): 1.0 with
`source.family` an enum of `spark`, `databricks_classic` and `emr`,
`source.segments` an integer from 1 to 10,000, `source.compacted` a boolean,
and `schema_version` 1.1. The test also fails unless 1.1 differs from 1.0 in
exactly these places. Bloodpipe emits 1.1.

## Fixtures

The documents in `fixtures/` are built from the contracts, never from
Bloodpipe output. They describe the current producer, schema version 1.1:

| File | Source |
| --- | --- |
| `analyse-idle.json` | Brief section 6's idle report in compact form, with the accepted fields of 30 December 2026: `settings` all null, `tasks.speculative` 0 and `unmeasured_attempts` 0 (the oracle's hand-written `idle` expectation). |
| `analyse-summary-baseline-b.json` | `contracts/examples/summary-baseline-b.json`. |
| `error-<CODE>.json` | One per error code of `contracts/registry.md` (and slice 002's `contracts/registry.md`), with its fixed message. |
| `error-strict-<CODE>.json` | One per partial-marking warning code: the `--strict` rejection, with the warning's meaning as its message. |

## Version rules

These rules follow brief section 6:

- `schema_version` is `MAJOR.MINOR`. A minor release may add optional fields,
  codes and enum values; a major release may remove or change them.
- Each minor release republishes the schema with its additions and keeps the
  earlier file, so `report-1.0.schema.json` always describes a 1.0 producer
  exactly (`additionalProperties: false`).
- Consumers ignore fields they do not know, reject an unknown major version,
  and treat an unknown status as inconclusive. Validate a document against the
  schema of the version it declares; do not reject a newer minor version with
  an older schema.
- Warning and error codes are typed by pattern, so a new code is a minor
  change; `contracts/registry.md` is the closed list for this build.
