# JSON field dictionary, slice 011

This file extends slice 001a's and slice 003's dictionaries, whose conventions, types, units and expansion rules apply. `analyse --help` prints the "Full result additions" rows after slice 003's `counter_samples` row; `diff --help` prints the "`diff` full result additions" rows after slice 003's `result.deltas.<delta>.reason` row. `tests/contract/test_fields.py` fails if the help output, the dictionaries and the 1.3 schema disagree.

New units: `ms per GB` (milliseconds per 10^9 input bytes) and `bytes per byte`, each a ratio string with two places.

New expansion placeholder: `<efficiency>` expands to the six keys of `result.efficiency` in order: `wall_ms_per_input_gb`, `executor_run_ms_per_input_gb`, `executor_cpu_ms_per_input_gb`, `shuffle_read_bytes_per_input_byte`, `shuffle_write_bytes_per_input_byte`, `disk_spill_bytes_per_input_byte`.

## Envelope changes

| Path | Type | Unit | Meaning |
| --- | --- | --- | --- |
| `schema_version` | string | text | `1.3` in this build. |

## Full result additions (`analyse`)

| Path | Type | Unit | Meaning |
| --- | --- | --- | --- |
| `result.efficiency.wall_ms_per_input_gb.value` | string? | ms per GB | `runtime_ms` per 10^9 bytes of `metrics.input_bytes`. Input is bytes read, retries included, not dataset size. |
| `result.efficiency.executor_run_ms_per_input_gb.value` | string? | ms per GB | `metrics.executor_run_ms` per 10^9 input bytes. |
| `result.efficiency.executor_cpu_ms_per_input_gb.value` | string? | ms per GB | `counters.executor_cpu_ns` (task CPU time, not run time), in ms, per 10^9 input bytes. |
| `result.efficiency.shuffle_read_bytes_per_input_byte.value` | string? | bytes per byte | `metrics.shuffle_read_bytes` over `metrics.input_bytes`. |
| `result.efficiency.shuffle_write_bytes_per_input_byte.value` | string? | bytes per byte | `metrics.shuffle_write_bytes` over `metrics.input_bytes`. |
| `result.efficiency.disk_spill_bytes_per_input_byte.value` | string? | bytes per byte | `metrics.disk_spill_bytes` over `metrics.input_bytes`. |
| `result.efficiency.<efficiency>.reason` | string? | enum | Null when `value` is set; otherwise the first of `MISSING_INPUT`, `INCOMPLETE_INPUT`, `ZERO_INPUT`, `MISSING_METRIC`, `INCOMPLETE_METRIC`. Values round to two places; the exact operands are the fields named. |

## `diff` full result additions

| Path | Type | Unit | Meaning |
| --- | --- | --- | --- |
| `result.efficiency_deltas.<efficiency>.before` | string? | as in efficiency | The baseline's value. |
| `result.efficiency_deltas.<efficiency>.after` | string? | as in efficiency | The candidate's value. |
| `result.efficiency_deltas.<efficiency>.absolute` | string? | as in efficiency | Candidate minus baseline from the exact ratios, signed, two places; null under `PARTIAL_INPUT` or `MISSING_METRIC`. |
| `result.efficiency_deltas.<efficiency>.percent` | string? | ratio | 100 times the exact difference over the exact baseline, signed, two places; null when the baseline ratio is exactly 0 or `absolute` is null. Defined even when `before` prints `0.00`. |
| `result.efficiency_deltas.<efficiency>.reason` | string? | enum | `PARTIAL_INPUT`, `MISSING_METRIC`, `ZERO_BASELINE` or null. No ratio changes `comparability`, `reasons` or the status. |
