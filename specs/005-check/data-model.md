# Data model: `check`, the regression policy (slice 005)

Entities are given with their Blood home and fields. Slice 003's `DiffResult`, `FrozenSide`, `Delta` and `Comparability` (`specs/003-findings-and-diff/data-model.md`) are reused unchanged.

## CommandLine additions (`cli/args.blood`)

| Field | Type | Meaning |
| --- | --- | --- |
| `command` | `CommandKind` | Gains `Check` and `CheckHelp`. |
| `comparable` | `bool` | `--comparable` was given. |
| `limits` | `[Option<u64>; 5]` | One slot per row of `LIMIT_DEFS`, in its order: a percentage in hundredths (0 to 1,000,000), or an absolute value (0 to 2^64 - 1). `.None` when not given. |

`Parsed.Usage` gains `check: bool` so the usage outcome names `check --help` and uses the `check` envelope (CHK-03).

**Validation** (contracts/cli.md): the grammars of POL-01; each flag at most once; `--max-runtime-increase-pct` present (E1 default); the path, view and `--fields` rules of `diff` with `policy` added to the key list.

## LimitDef (`compare/policy.blood`)

One row per limit, in evaluation and output order (POL-02):

| # | `flag` | `name` | `figure` | `kind` | Source |
| --- | --- | --- | --- | --- | --- |
| 0 | `--max-runtime-increase-pct` | `max_runtime_increase_pct` | `runtime_ms` | `Percent` | delta key 0 |
| 1 | `--max-stage-covered-increase-pct` | `max_stage_covered_increase_pct` | `wall_time.stage_covered_ms` | `Percent` | delta key 9 |
| 2 | `--max-disk-spill-increase-pct` | `max_disk_spill_increase_pct` | `metrics.disk_spill_bytes` | `Percent` | delta key 6 |
| 3 | `--max-disk-spill-increase-bytes` | `max_disk_spill_increase_bytes` | `metrics.disk_spill_bytes` | `Absolute` | delta key 6 |
| 4 | `--max-failed-attempts-increase` | `max_failed_attempts_increase` | `tasks.failed` | `Absolute` | each side's `tasks.failed` |

The delta keys are slice 003's `DELTA_KEYS` indices. `figure` is the path of the figure within one side's `analyse` result. The source is an enum (`Delta(k)`, `FailedCount`), so slice 013 adds a source for slice 011's exact efficiency fractions (for example `Efficiency(k)`, figure `efficiency.shuffle_read_bytes_per_input_byte`) and rows at the end, with no change to the document's shape (POL-15). A percentage comparison on a fraction cross-multiplies by its denominators, as research R4 does for integers.

## Verdict

`Pass`, `Breach`, `Inconclusive`, named `pass`, `breach`, `inconclusive`.

## LimitResult

| Field | Type | Meaning |
| --- | --- | --- |
| `def` | `u64` | Row of `LIMIT_DEFS`. |
| `value` | `u64` | The limit as parsed (hundredths for `Percent`). |
| `delta` | `Delta` | The figure's delta (slice 003 CMP-03, CMP-04); for row 4, `delta_of` over the two `tasks.failed` counts with the same `partial` flag and no untimed rule. |
| `verdict` | `Verdict` | POL-06 to POL-08. |
| `reason` | `Option<Code>` | The delta's reason (POL-09). |

**Rules** (in order, for one limit):

1. Globally ineligible: `Inconclusive`.
2. `delta.reason` is `PARTIAL_INPUT`, `MISSING_METRIC` or `UNTIMED_INTERVALS`: `Inconclusive`. (`PARTIAL_INPUT` cannot reach here, because partial is a global condition; the rule is kept total.)
3. `Percent` and `delta.reason` is `ZERO_BASELINE`: `Inconclusive`.
4. `absolute` negative or zero: `Pass`.
5. `Percent`: `Breach` if `10000 × absolute > value × before`, else `Pass`.
6. `Absolute`: `Breach` if `absolute > value`, else `Pass`.

## EligibilityReason

| Field | Type | Meaning |
| --- | --- | --- |
| `code` | `Code` | One of POL-05's codes. |
| `blocks` | `Blocks` | `AllLimits` for every condition in this slice (research R5). |

## Policy

| Field | Type | Meaning |
| --- | --- | --- |
| `comparable` | `bool` | From the command line. |
| `reasons` | `Vec<Code>` | POL-05, sorted by name in byte order, without repeats. |
| `results` | `Vec<LimitResult>` | One per given limit, in `LIMIT_DEFS` order. |
| `verdict` | `Verdict` | `Inconclusive` when `reasons` is non-empty; otherwise POL-13 over `results`. |

**Global conditions** (POL-05), each evaluated on every run:

| Code | Condition |
| --- | --- |
| `PARTIAL_INPUT` | `DiffResult.status` is `Inconclusive` (either side partial). |
| `COMPARABLE_NOT_ASSERTED` | `comparable` is false. |
| `INPUT_BYTES_CHANGED`, `VERSION_CHANGED`, `SOURCE_CHANGED`, `SETTINGS_CHANGED` | The code is in `Comparability.reasons`. |
| `ZERO_BASELINE` | The baseline's `runtime` is `.Some(0)`. |
| `NO_SUCCESSFUL_JOB` | Either side's `jobs.succeeded` is 0. |
| `FAILED_JOB` | Either side's `jobs.failed` is above 0. |

## CheckResult (`compare/policy.blood`)

| Field | Type | Meaning |
| --- | --- | --- |
| `diff` | `DiffResult` | Slice 003's comparison, unchanged. |
| `policy` | `Policy` | As above. |
| `status` | `Status` | `Complete`, `Breach` or `Inconclusive` from `policy.verdict` (POL-11). |

## Status addition (`report/registry.blood`)

`Status.Breach`, named `breach`; `exit_for_status(.Breach)` is 5.

## Document shapes

The full result is `diff`'s keys then `policy`; the summary result is `diff --summary`'s keys then `policy`; `--fields` selects from `diff`'s keys and `policy` (bit `DIFF_KEYS.len()`). `policy` is written as POL-10 gives it; each limit object as:

```json
{"name":"max_runtime_increase_pct","figure":"runtime_ms","limit":"10.00","before":"12000","after":"15000","absolute":"3000","percent":"25.00","verdict":"breach","reason":null}
```

`limit` is the percentage with two decimals or the exact integer; `before`, `after` and `absolute` are exact strings or null, as in slice 003's `Delta`; `percent` is slice 003's percentage or null.

## Orderings

- `policy.reasons`: byte order of code names, as `result.reasons`.
- `policy.limits`: `LIMIT_DEFS` order, whatever the command-line order.

## Bounds

At most 5 limit results and 9 reason codes. No field grows with the input (LIM-08).
