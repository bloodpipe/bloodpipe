# JSON field dictionary, slice 005

This file extends the dictionaries of slice 001a (`specs/001-analyse-plain-log/contracts/fields.md`) and slice 003 (`specs/003-findings-and-diff/contracts/fields.md`), whose conventions, types, units and expansion rules apply. It changes the envelope rows, which `analyse --help` and `diff --help` print in their place, and adds the `check` rows, which `check --help` prints. `tests/contract/test_fields.py` fails if the help output, the dictionaries and the 1.4 schema disagree; the schema walker follows the `check` branch of the 1.4 schema's `if` on `command`. Slice 011's `efficiency_deltas` is one of `diff`'s full-result keys, so `<diff result path>` covers it.

New units: `percent` (a decimal string with two places, a percentage of the baseline), and `figure` (the unit of the limit's figure: `ms` for `runtime_ms` and `wall_time.stage_covered_ms`, `bytes` for `metrics.disk_spill_bytes`, `count` for `tasks.failed`).

New expansion placeholders: `<diff result path>` expands to every path of slice 003's "`diff` full result" section with the leading `result.` removed, and `<diff summary result path>` to every path of its "`diff` summary result" section with the leading `result.` removed; both follow any path a later slice adds to those sections. In the summary section, the `result.policy` row stands for every `result.policy` row of the full result.

## Envelope changes

| Path | Type | Unit | Meaning |
| --- | --- | --- | --- |
| `schema_version` | string | text | `1.4` in this build. |
| `command` | string | enum | `analyse`, `diff` or `check`. |
| `status` | string | enum | `complete`, `partial` (analyse), `inconclusive` (diff and check), `breach` (check), or `error`. |
| `warnings[].side` | string | enum | `input` (analyse), or `baseline` or `candidate` (diff and check). |
| `error.side` | string? | enum | Diff and check only: `baseline` or `candidate` for an error raised while reading that input; null for a usage error or an error outside either side. |

## `check` full result

| Path | Type | Unit | Meaning |
| --- | --- | --- | --- |
| `result.<diff result path>` | as diff | as diff | Exactly `diff`'s full result for the same pair, which `bloodpipe diff --help` lists. |
| `result.policy` | object | - | The regression policy and its verdict. |
| `result.policy.comparable` | boolean | - | True when `--comparable` was given: the user's assertion of equivalent workload, data, environment, warm-up and correctness checks. |
| `result.policy.verdict` | string | enum | `pass`, `breach` or `inconclusive`; gives the status (`complete`, `breach`, `inconclusive`) and exit code (0, 5, 4). |
| `result.policy.reasons` | array | enum | Unmet conditions that withhold the verdict, in code order; empty when the check is eligible. |
| `result.policy.max_runtime_increase_pct` | string? | percent | The runtime limit as given, with two decimals; null when not given. |
| `result.policy.limits` | array | - | One object per given limit, in the order of the flags in `check --help`. |
| `result.policy.limits[].name` | string | enum | The limit: its flag without `--`, with `-` written `_`. |
| `result.policy.limits[].figure` | string | enum | The measured figure, as its path within one side's result: `runtime_ms`, `wall_time.stage_covered_ms`, `metrics.disk_spill_bytes` or `tasks.failed`. |
| `result.policy.limits[].limit` | string | percent or figure | The limit as given: two decimals for a percentage, an exact integer otherwise. |
| `result.policy.limits[].before` | string? | figure | The baseline's figure; null when unavailable. |
| `result.policy.limits[].after` | string? | figure | The candidate's figure; null when unavailable. |
| `result.policy.limits[].absolute` | string? | figure | Candidate minus baseline; null under `PARTIAL_INPUT` or `MISSING_METRIC`. |
| `result.policy.limits[].percent` | string? | percent | 100 times `absolute` over `before`, rounded for display only; null when `before` is 0 or `absolute` is null. |
| `result.policy.limits[].verdict` | string | enum | `pass`, `breach` (strictly greater than the limit) or `inconclusive`. |
| `result.policy.limits[].reason` | string? | enum | The figure's delta reason, or null. |

## `check` summary result (`--summary`)

| Path | Type | Unit | Meaning |
| --- | --- | --- | --- |
| `result.<diff summary result path>` | as diff | as diff | Exactly `diff --summary`'s result for the same pair, which `bloodpipe diff --help` lists. |
| `result.policy` | object | - | As in the full result, with every field above. |
