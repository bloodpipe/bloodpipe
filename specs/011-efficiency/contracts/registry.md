# Code registry additions, slice 011

This file lists the codes slice 011 adds to the one finite registry of brief section 10. Slice 001a's and slice 003's registries stay canonical for every code they list. `tests/contract/test_registry.py` parses every slice's file and fails if Bloodpipe emits a code that none lists, or if `report/registry.blood` disagrees with any. Adding a code is a schema minor change.

## Efficiency reasons

These appear in `result.efficiency.<key>.reason` when that value is null. Exactly one applies, the first in this table's order; `MISSING_METRIC` is slice 003's delta reason, used here with the same meaning. They are never warnings and never change the status, the exit code, `comparability` or `reasons`.

| Code | Effect on the entry | When | Meaning |
| --- | --- | --- | --- |
| `MISSING_INPUT` | `value` null. | No measured attempt carried `Input Metrics.Bytes Read` (`samples.input_bytes` is 0). | `No measured task attempt reported input bytes, so no value per unit of input is defined.` |
| `INCOMPLETE_INPUT` | `value` null. | Some but not all measured attempts carried it. | `Some measured task attempts did not report input bytes, so the input total is incomplete.` |
| `ZERO_INPUT` | `value` null. | The measured input total is 0. | `The measured input is zero bytes, so no value per unit of input is defined.` |
| `MISSING_METRIC` | `value` null. | The numerator field is null because no measured attempt carried its counter, or `runtime_ms` is null. | `A value is unavailable for at least one run.` (slice 003's text, unchanged) |
| `INCOMPLETE_METRIC` | `value` null. | Some but not all measured attempts carried the numerator's counter. | `Some measured task attempts did not report this counter, so its total is incomplete.` |

## Efficiency delta reasons

`result.efficiency_deltas.<key>.reason` uses slice 003's `PARTIAL_INPUT`, `MISSING_METRIC` and `ZERO_BASELINE` with their existing meanings and effects, in that order. `ZERO_BASELINE` here means the baseline ratio is exactly zero (a zero numerator over positive input), not that it prints `0.00`. `UNTIMED_INTERVALS` never applies.
