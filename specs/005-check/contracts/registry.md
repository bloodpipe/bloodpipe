# Code registry additions, slice 005

This file lists the codes and the status slice 005 adds to the one finite registry of brief section 10. The registries of slices 001a, 001b, 001c, 002 and 003 stay canonical for every code they list; nothing there changes except that the `USAGE` message gains a `check` form (below). `tests/contract/test_registry.py` parses every registry file and fails if Bloodpipe emits a code that none lists, or if `report/registry.blood` disagrees with any. Adding a code is a schema minor change.

## Policy reasons

These appear in `result.policy.reasons` of a `check` document, sorted in byte order without repeats (spec POL-05). Each means a condition of brief section 7 is unmet, so no verdict is given: the status is `inconclusive` and the exit code 4. They never appear in `result.reasons`.

| Code | Effect | When | Meaning |
| --- | --- | --- | --- |
| `COMPARABLE_NOT_ASSERTED` | PolicyReason | `--comparable` was not given. | `The comparable-workload assertion was not given, so no verdict is reported.` |
| `NO_SUCCESSFUL_JOB` | PolicyReason | Either run has no job that ended `JobSucceeded`. | `At least one run has no successful job.` |
| `FAILED_JOB` | PolicyReason | Either run has a job that ended `JobFailed`. | `At least one run has a failed job.` |

These existing codes also appear in `result.policy.reasons`, with their registry meanings, which hold in this use:

| Code | Existing effect | When, in `policy.reasons` |
| --- | --- | --- |
| `PARTIAL_INPUT` | DeltaReason | Either report is partial. |
| `ZERO_BASELINE` | DeltaReason | The baseline `runtime_ms` is 0. |
| `INPUT_BYTES_CHANGED`, `VERSION_CHANGED`, `SOURCE_CHANGED`, `SETTINGS_CHANGED` | ChangingReason | The code is in `result.reasons` (brief section 7: `--comparable` "cannot override detected changes"). |

`WORKLOAD_UNVERIFIED`, `INPUT_UNKNOWN` and `VERSION_UNKNOWN` never appear in `policy.reasons`: `--comparable` covers unknown metadata.

## Limit reasons

`result.policy.limits[].reason` is the reason of the limit figure's delta (slice 003's delta reasons: `PARTIAL_INPUT`, `MISSING_METRIC`, `UNTIMED_INTERVALS`, `ZERO_BASELINE`) or null. `MISSING_METRIC`, `UNTIMED_INTERVALS` and `PARTIAL_INPUT` make the limit inconclusive; `ZERO_BASELINE` makes a percentage limit inconclusive and is informational for an absolute limit (spec POL-07, POL-09). No new code.

## Status

| Status | Exit | When |
| --- | --- | --- |
| `breach` | 5 | A `check` whose policy verdict is `breach` (spec POL-11). Only `check` emits it. |

`check` also emits `complete` (verdict `pass`, exit 0), `inconclusive` (exit 4) and `error` (the error's exit).

## `USAGE` message

The message names the command. Slice 003's table gains this row:

| Command | Message |
| --- | --- |
| `check` | `The command line is not valid. Run 'bloodpipe check --help' for usage.` |
