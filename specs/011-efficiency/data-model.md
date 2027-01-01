# Data model: work per unit of input (slice 011)

Slice 003's data model (`specs/003-findings-and-diff/data-model.md`) stays in force. This slice adds the entities below; none is stored in the task store or kept between passes.

## Fraction

An exact non-negative rational, internal only.

| Field | Type | Constraint |
| --- | --- | --- |
| `num` | `Sum` (U128) | The numerator with its scale folded in: below 2^118 at the ceilings (research R2). |
| `den` | `Sum` (U128) | Above 0; below 2^88 at the ceilings. |

Operations, all checked, overflow `ArithOverflow` (exit 6):

- `Fraction.round_2dp(f) -> str`: `round(100 × num / den)` half away from zero, written `<whole>.<two digits>`; computed in U256.
- `Fraction.is_zero(f) -> bool`: `num` is 0.
- `diff_2dp(before, after) -> str`: `(after.num × before.den − before.num × after.den) / (before.den × after.den)` to two places, with `-` only when the rounded value is not zero.
- `percent_2dp(before, after) -> str`: `100 × (after.num × before.den − before.num × after.den) / (before.num × after.den)` to two places, with the same sign rule; requires `before.num > 0`.

## Efficiency keys

In this order, which is the order of `result.efficiency` and `result.efficiency_deltas`:

| Key | Numerator (report field) | Scale | Unit |
| --- | --- | --- | --- |
| `wall_ms_per_input_gb` | `runtime_ms` | × 10^9 | ms per GB |
| `executor_run_ms_per_input_gb` | `metrics.executor_run_ms` | × 10^9 | ms per GB |
| `executor_cpu_ms_per_input_gb` | `counters.executor_cpu_ns` | × 10^3 | ms per GB |
| `shuffle_read_bytes_per_input_byte` | `metrics.shuffle_read_bytes` | × 1 | bytes per byte |
| `shuffle_write_bytes_per_input_byte` | `metrics.shuffle_write_bytes` | × 1 | bytes per byte |
| `disk_spill_bytes_per_input_byte` | `metrics.disk_spill_bytes` | × 1 | bytes per byte |

The denominator of every key is `metrics.input_bytes`. GB is 10^9 bytes.

## EfficiencyEntry

| Field | Type | Constraint |
| --- | --- | --- |
| `fraction` | Option `Fraction` | Present exactly when `reason` is absent. |
| `reason` | Option `Code` | The first of the rules below that applies. |

Emitted as `{"value": <fraction rounded, or null>, "reason": <code name or null>}`.

**Reason rules**, with `m = metrics.measured` at application scope:

| Order | Code | When |
| --- | --- | --- |
| 1 | `MISSING_INPUT` | `samples.input_bytes` is 0. |
| 2 | `INCOMPLETE_INPUT` | `samples.input_bytes` is above 0 and below `m`. |
| 3 | `ZERO_INPUT` | The input total is 0. |
| 4 | `MISSING_METRIC` | For `wall_ms_per_input_gb`, `runtime_ms` is null; for the others, the numerator's sample count is 0. |
| 5 | `INCOMPLETE_METRIC` | The numerator's sample count is above 0 and below `m`. |

Rows 1 to 3 together are exactly the cases where slice 003's `metrics.input_bytes` is null or `"0"`; rows 4 and 5 exactly the cases where the numerator field is null. So a value is defined exactly when both report fields are non-null and the input is positive.

## EfficiencyDelta

Slice 003's `Delta` shape with ratio strings:

| Field | Type | Constraint |
| --- | --- | --- |
| `before` | ratio string or null | The baseline entry's value. |
| `after` | ratio string or null | The candidate entry's value. |
| `absolute` | signed ratio string or null | `diff_2dp`; null under `PARTIAL_INPUT` or `MISSING_METRIC`. |
| `percent` | signed ratio string or null | `percent_2dp`; null under `PARTIAL_INPUT`, `MISSING_METRIC` or `ZERO_BASELINE`. |
| `reason` | code or null | First of `PARTIAL_INPUT` (either side partial), `MISSING_METRIC` (either fraction absent), `ZERO_BASELINE` (baseline fraction is zero). |

## DiffResult (extends slice 003)

| Field | Type | Constraint |
| --- | --- | --- |
| `efficiency_deltas` | 6 × `EfficiencyDelta` | In key order; computed in `compare_sides` from both frozen sides. |

`comparability`, `reasons`, `deltas` and `status` are unchanged.

## Registry additions

Four codes with a new effect, `EfficiencyReason` (never a warning, never a change of status or exit): `MISSING_INPUT`, `INCOMPLETE_INPUT`, `ZERO_INPUT`, `INCOMPLETE_METRIC`. `MISSING_METRIC` keeps its slice 003 row and effect (`DeltaReason`) and is also an efficiency reason. Messages are in [contracts/registry.md](./contracts/registry.md).

## Growing structures

None. The section is six fixed-size entries per side, computed from values a `FrozenSide` already holds (slice 003 LIM-05 unchanged).
