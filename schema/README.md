# Published JSON schema

`report-1.1.schema.json` is the JSON Schema 2020-12 for every document this
build emits: the `analyse` and `diff` envelopes of schema version 1.1, in the
full, `--summary` and `--fields` views, and every error variant (slice 003
spec FR-08.8). It is `report-1.0.schema.json` with the changes of
`specs/003-findings-and-diff/contracts/schema-1.1.md` applied: `command`
`diff` and status `inconclusive`, narrowed per command by an `if` on
`command`; `wall_time`, `task_time`, `counters` and `counter_samples` in the
analysis; `task_time` in each stage row; the new evidence keys and
`SHUFFLE_READ_TAIL`; and the `diff`, `diff_summary`, `diff_selection` and
`diff_error` (with `side`) definitions.

`report-1.0.schema.json` is the JSON Schema 2020-12 for the `analyse`
envelope of schema version 1.0, in the full, `--summary` and `--fields` views
and every error variant (spec FR-08.3). It stays published unchanged and
describes a 1.0 producer exactly. It is a copy of
`specs/001-analyse-plain-log/contracts/report.schema.json`;
`tests/contract/test_schema.py` fails if the two differ.

**Version number (escalation E2).** Slices 002 and 003 both add optional
fields, and whichever merges second takes the next minor version
(`docs/plan.md`, coordination notes). This file is 1.1 because slice 003 is
being merged first; if slice 002 merges first with 1.1, these changes become
1.2 and are applied on top of its schema, and only `schema_version` changes
in the oracle's expectations.

## Fixtures

The documents in `fixtures/` are the 1.0 fixtures, validated against the 1.0
schema; those in `fixtures/1.1/` are the 1.1 fixtures, validated against the
1.1 schema. All are built from the contracts and the oracle's hand-written
expectations, never from Bloodpipe output.

The 1.1 fixtures are listed in this table:

| File | Source |
| --- | --- |
| `1.1/analyse-idle.json` | The oracle's hand-written `idle` expectation, with `schema-1.1.md` section 6's values: `wall_time` 0, 1000, 0, 1000, 0, 1000 and untimed counts 0, `task_time` all null, `counters` all null with 0 samples. |
| `1.1/analyse-summary-baseline-b.json` | `specs/003-findings-and-diff/contracts/examples/summary-baseline-b.json`. |
| `1.1/diff-b-vs-c.json` | The full envelope of `oracle/diffs/b-vs-c.json`. |
| `1.1/diff-summary-b-vs-c.json` | `specs/003-findings-and-diff/contracts/examples/diff-summary-b-vs-c.json`. |
| `1.1/diff-inconclusive.json` | The full envelope of `oracle/diffs/b-vs-truncated.json`. |
| `1.1/diff-error-USAGE.json` | The contract example `diff-usage.json` (side null). |
| `1.1/diff-error-NO_USABLE_EVENTS.json` | The contract example `diff-baseline-no-usable-events.json` (side baseline). |
| `1.1/diff-error-TRUNCATED_RECORD.json` | The contract example `diff-strict-candidate-truncated-record.json` (side candidate). |

An `analyse` error under 1.1 differs from its 1.0 fixture only in
`schema_version`, so the test compares Bloodpipe's errors with the 1.0
fixtures after that one substitution.

The 1.0 fixtures are listed in this table:

| File | Source |
| --- | --- |
| `analyse-idle.json` | Brief section 6's idle report in compact form, with the accepted fields of 30 December 2026: `settings` all null, `tasks.speculative` 0 and `unmeasured_attempts` 0 (the oracle's hand-written `idle` expectation). |
| `analyse-summary-baseline-b.json` | `contracts/examples/summary-baseline-b.json`. |
| `error-<CODE>.json` | One per error code of `contracts/registry.md`, with its fixed message. |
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
