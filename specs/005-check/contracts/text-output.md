# Text output contract, slice 005

Slice 001a's and slice 003's text contracts stay canonical for value formats and the `analyse` and `diff` layouts. This file adds the `check` layout (spec CHK-11). Text is plain ASCII with LF line endings and a final LF, with no colour or control sequence, and prints no input text except what `diff` already prints.

## `check` layout

In order:

1. `Check: <verdict>`, the policy verdict (`pass`, `breach` or `inconclusive`).
2. `Comparable workloads: asserted` or `Comparable workloads: not asserted`.
3. `Limits:`, then one line per given limit in `LIMIT_DEFS` order: two spaces, the figure's label, `: `, slice 003's delta text for the figure, `; limit `, the limit text, `: `, the limit's verdict.
4. `Policy reasons: ` and the codes of `policy.reasons` separated by `, `, or `none`.
5. The advisory note, verbatim: `A single pair of runs measures one observed difference; treat the verdict as advisory until run-to-run variance is known.`
6. A blank line.
7. `diff`'s full text for the pair (slice 003 "diff layout"), or under `--summary`, `diff`'s summary text, unchanged.

## Labels and values

The table gives each limit's label, its delta text and its limit text:

| Limit | Label | Delta text | Limit text |
| --- | --- | --- | --- |
| `max_runtime_increase_pct` | `wall time` | Slice 003's delta text for `runtime_ms`. | `<P>%`, two decimals, no sign. |
| `max_stage_covered_increase_pct` | `stage-covered time` | Slice 003's delta text for `stage_covered_ms`. | As above. |
| `max_disk_spill_increase_pct` | `disk spill` | Slice 003's delta text for `disk_spill_bytes`. | As above. |
| `max_disk_spill_increase_bytes` | `disk spill` | As above. | `<N> B`, the exact integer. |
| `max_failed_attempts_increase` | `failed task attempts` | Slice 003's delta text with counts as plain integers (`0 -> 1, +1 (n/a, ZERO_BASELINE)`). | `<N>`, the exact integer. |

An absolute limit's text is exact rather than scaled (`4096 B`, not `4.00 KiB`) because the comparison is exact at the last byte.

## Worked example: B against C, runtime limit 10

`bloodpipe check B C --comparable --max-runtime-increase-pct 10` prints these lines, then slice 003's worked example "B against C" verbatim (`tests/golden/text/diff-b-vs-c.txt`):

```text
Check: breach
Comparable workloads: asserted
Limits:
  wall time: 12.00 s -> 15.00 s, +3.00 s (+25.00%); limit 10.00%: breach
Policy reasons: none
A single pair of runs measures one observed difference; treat the verdict as advisory until run-to-run variance is known.

```

## Worked example: B against C, summary, without `--comparable`, with a stage-covered limit

`bloodpipe check B C --summary --max-runtime-increase-pct 10 --max-stage-covered-increase-pct 0` prints these lines, then slice 003's worked example "B against C summary" verbatim (`tests/golden/text/diff-summary-b-vs-c.txt`):

```text
Check: inconclusive
Comparable workloads: not asserted
Limits:
  wall time: 12.00 s -> 15.00 s, +3.00 s (+25.00%); limit 10.00%: inconclusive
  stage-covered time: 9.00 s -> 9.00 s, 0 ms (0.00%); limit 0.00%: inconclusive
Policy reasons: COMPARABLE_NOT_ASSERTED
A single pair of runs measures one observed difference; treat the verdict as advisory until run-to-run variance is known.

```
