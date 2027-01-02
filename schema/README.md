# Published JSON schema

`report-1.4.schema.json` is the JSON Schema 2020-12 for every document this
build emits: the `analyse`, `diff` and `check` envelopes of schema version
1.4, in the full, `--summary` and `--fields` views, and every error variant.
It is `report-1.3.schema.json` with slice 005's changes
(`specs/005-check/contracts/schema-1.4.md`): `command` `check`, status
`breach`, narrowing by `command` in three branches, and the `check`,
`check_summary` and `check_selection` results, each `diff`'s result plus
`policy`; `check` refers to `diff`'s definitions, so slice 011's
`efficiency_deltas` is part of a full `check` result. `tests/contract/test_schema.py`
fails unless 1.4 differs from 1.3 in exactly these places. Bloodpipe emits 1.4.

`report-1.3.schema.json` is the JSON Schema 2020-12 for the documents of
schema version 1.3: the `analyse` and `diff` envelopes, in the
full, `--summary` and `--fields` views, and every error variant. It is
`report-1.2.schema.json` with slice 011's changes
(`specs/011-efficiency/contracts/schema-1.3.md`): `efficiency` (six
work-per-input ratios, each a value or a reason) at the end of the full
`analyse` result and `efficiency_deltas` after `deltas` in the full `diff`
result, both selectable with `--fields`, and `schema_version` 1.3.
`tests/contract/test_schema.py` fails unless 1.3 differs from 1.2 in exactly
these places.

**Version number.** Slices 005 (`check`) and 011 were built in parallel and
each added a minor version. Slice 011 merged first with 1.3; slice 005
renumbered to 1.4 on top of it, resolved the code registry and added 011's
fields to its own schema, fixtures and help (coordinator's rule, 1 January
2027).

`report-1.2.schema.json` is the JSON Schema 2020-12 for the documents of
schema version 1.2: the `analyse` and `diff` envelopes, in the
full, `--summary` and `--fields` views, and every error variant. It is
`report-1.1.schema.json` with slice 002's changes
(`specs/002-rolling-and-compressed/contracts/cli.md`, spec SRC-03):
`source.family` an enum of `spark`, `databricks_classic` and `emr`,
`source.segments` an integer from 1 to 10,000, `source.compacted` a boolean,
and `schema_version` 1.2. `tests/contract/test_schema.py` fails unless 1.2
differs from 1.1 in exactly these places.

`report-1.1.schema.json` is the JSON Schema 2020-12 for the documents of
schema version 1.1, published by slice 003: the `analyse` and `diff` envelopes, in the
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
(`docs/plan.md`, coordination notes). Slice 003 merged first with 1.1, so
slice 002's changes are 1.2, applied on top of 1.1; only `schema_version`
changed in the oracle's expectations. The 1.1 fixtures stay as published and
validate against 1.1; the test also validates each with `schema_version` 1.2
against 1.2.

## Fixtures

The documents in `fixtures/` are the 1.0 fixtures, validated against the 1.0
schema; those in `fixtures/1.1/` are the 1.1 fixtures, validated against the
1.1 schema; those in `fixtures/1.2/` are slice 002's 1.2 error fixtures, one
per new error code and per new partial warning code under `--strict`, plus
`UNSUPPORTED_CODEC`, `UNSUPPORTED_INPUT` and `UNSUPPORTED_LAYOUT`, whose
messages slice 002 changed (contracts/registry.md),
validated against the 1.2 schema. Any other `analyse` error under 1.2 is its
1.0 fixture with `schema_version` 1.2. All are built from the contracts and the oracle's hand-written
expectations, never from Bloodpipe output.

The documents in `fixtures/1.3/` are slice 011's 1.3 fixtures, validated
against the 1.3 schema, each the whole tolerant envelope of an oracle
expectation (never Bloodpipe output):

| File | Source |
| --- | --- |
| `1.3/analyse-efficiency-e.json` | `oracle/vectors/efficiency-e/expected.json`: every efficiency value defined. |
| `1.3/analyse-idle.json` | `oracle/vectors/idle/expected.json`: every efficiency value null with `MISSING_INPUT`. |
| `1.3/diff-efficiency-input-doubled.json` | `oracle/diffs/efficiency-input-doubled.json`: `INPUT_BYTES_CHANGED` with every ratio at -50.00%. |
| `1.3/diff-efficiency-partial.json` | `oracle/diffs/efficiency-partial.json`: `PARTIAL_INPUT` on every delta. |

An `analyse` error under 1.3 is its 1.0 or 1.2 fixture with `schema_version`
1.3. The 1.2 fixtures validate against 1.2, and as 1.3 against 1.3.

The 1.4 fixtures in `fixtures/1.4/` are slice 005's `check` documents,
validated against the 1.4 schema; every earlier fixture also validates against
1.4 with `schema_version` 1.4:

| File | Source |
| --- | --- |
| `1.4/check-b-vs-c.json` | The full envelope of `oracle/checks/b-vs-c-10.json` (breach). |
| `1.4/check-pass.json` | The full envelope of `oracle/checks/b-vs-c-25.json` (pass at equality). |
| `1.4/check-not-asserted.json` | The full envelope of `oracle/checks/b-vs-c-not-asserted.json` (inconclusive). |
| `1.4/check-inconclusive-partial.json` | The full envelope of `oracle/checks/b-vs-truncated.json`. |
| `1.4/check-summary-b-vs-c.json` | `specs/005-check/contracts/examples/check-summary-b-vs-c.json`. |
| `1.4/check-fields-policy.json` | `specs/005-check/contracts/examples/check-fields-policy-b-vs-c.json`. |
| `1.4/check-error-USAGE.json` | The contract example `check-usage.json`. |
| `1.4/check-error-NO_USABLE_EVENTS.json` | The contract example `check-baseline-no-usable-events.json`. |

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
