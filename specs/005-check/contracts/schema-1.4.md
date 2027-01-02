# Schema 1.4 changes

`schema/report-1.4.schema.json` is `schema/report-1.3.schema.json` (slice 011's) with exactly the changes below (spec CHK-09; research R12). `tests/contract/test_schema.py` fails unless the two differ in exactly these places. Every change is permitted in a minor version by brief section 6: a new command, status value, optional object and registry codes. 1.0 to 1.3 stay published and unchanged.

This slice was first written as 1.3 on 1.2. Slice 011 merged first with its own 1.3, so this slice renumbered to 1.4 and applied these changes on top of 011's schema (spec Clarifications, schema version); because `check` refers to `diff` by reference, 011's `efficiency_deltas` and each side's `efficiency` validate inside `check` with no further change.

Slice 013 widens `limit_result` in its own minor version (after 1.4) by adding values to the `name` and `figure` enums (for example `efficiency.shuffle_read_bytes_per_input_byte`) and allowing a two-place ratio in `limit`, `before`, `after` and `absolute`. The object's keys and their meanings do not change, so no 1.3 consumer breaks.

## Envelope

| Place | 1.3 | 1.4 |
| --- | --- | --- |
| `properties.schema_version` | `{"const": "1.3"}` | `{"const": "1.4"}` |
| `properties.command.enum` | `analyse`, `diff` | `analyse`, `diff`, `check` |
| `properties.status.enum` | `complete`, `partial`, `inconclusive`, `error` | adds `breach` |
| `properties.result.anyOf` | ... `diff_selection` | adds `check`, `check_summary`, `check_selection` |
| `properties.error.oneOf` | `error`, `diff_error` | unchanged: a `check` error uses `diff_error` |
| `allOf` (the `if` on `command`) | one `if command is diff`, `then` diff's narrowing, `else` analyse's | three `if`/`then` branches without `else`, in the order `diff`, `check`, `analyse`: the `diff` and `analyse` branches hold 1.3's `then` and `else` unchanged; the `check` branch is the `diff` branch with `status` in `complete`, `breach`, `inconclusive`, `error` and `result` null or one of the three `check` shapes; its `error` (null or `diff_error`) and warning `side` (`baseline` or `candidate`) are the `diff` branch's |

The `diff` and `analyse` branches keep 1.3's status lists, which do not include `breach`, so only `check` can carry it.

## New definitions

| Definition | Shape |
| --- | --- |
| `verdict` | `{"enum": ["pass", "breach", "inconclusive"]}` |
| `percent_limit` | string, pattern `^(0|[1-9][0-9]{0,4})\.[0-9]{2}$` |
| `limit_result` | object, `additionalProperties: false`, required in order `name`, `figure`, `limit`, `before`, `after`, `absolute`, `percent`, `verdict`, `reason`; `name` enum of the five limit names; `figure` enum `runtime_ms`, `wall_time.stage_covered_ms`, `metrics.disk_spill_bytes`, `tasks.failed`; `limit` `percent_limit` or `exact`; `before`, `after` `exact_or_null`; `absolute` `signed` or null; `percent` `signed_ratio` or null; `verdict` `verdict`; `reason` `code` or null |
| `policy` | object, `additionalProperties: false`, required `comparable` (boolean), `verdict`, `reasons` (array of `code`, at most 9, unique), `max_runtime_increase_pct` (`percent_limit` or null), `limits` (array of `limit_result`, at most 5) |
| `check` | `allOf`: `diff`'s properties by reference, plus `policy`; `additionalProperties: false` over the union, required as `diff` plus `policy` |
| `check_summary` | `diff_summary` plus `policy`, as above |
| `check_selection` | `diff_selection` plus an optional `policy`, at least one key |

`check`, `check_summary` and `check_selection` refer to `diff`, `diff_summary` and `diff_selection` rather than copying them, so a later minor version that adds a key to `diff` adds it to `check`.

## Codes

The `code` definition is a pattern, so the three new codes need no schema change; `contracts/registry.md` is the closed list.

## Fixtures

`schema/fixtures/1.4/` holds, from the oracle's hand-written expectations and this slice's contract examples: `check-b-vs-c.json` (breach), `check-pass.json`, `check-not-asserted.json` (inconclusive), `check-summary-b-vs-c.json`, `check-fields-policy.json`, `check-error-USAGE.json` and `check-error-NO_USABLE_EVENTS.json`. Every earlier fixture validates against 1.4 with `schema_version` replaced.
