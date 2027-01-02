# Text goldens

These files are the expected text-mode output of `bloodpipe analyse` for five
oracle vectors (spec TXT-01 to TXT-03). They are written by hand, never copied
from Bloodpipe output.

The files and their derivations are:

| File | Derivation |
| --- | --- |
| `idle.txt` | Copied from the worked example "the section 6 idle report" in `specs/001-analyse-plain-log/contracts/text-output.md`. |
| `baseline-b.txt` | Copied from the worked example "baseline B" in the same contract. |
| `variant-r.txt` | Baseline B's layout with the values of `oracle/vectors/variant-r/expected.json`: the killed speculative attempt adds 4,000 ms of executor run time (19.00 s) and 100 B of shuffle read (900 B), makes 9 samples for every metric and 9 measured attempts for `DISK_SPILL`, and shows as `1 killed` and `1 speculative` on both Tasks lines. It is not a winner, so the durations, slowest tasks and `LONG_TASK_TAIL` sentence keep 8 samples. |
| `variant-m.txt` | Baseline B's text with the shuffle read total of `oracle/vectors/variant-m/expected.json`: null, so `n/a`, with 7 samples, at application scope and in the stage line. Every other value is B's. |
| `stage-retry.txt` | The layout rules applied to `oracle/vectors/stage-retry/expected.json`: wall time 8,000 ms is `8.00 s`; executor run time 4,500 ms is `4.50 s`; stage 3 attempt 1 (3,000 ms) ranks before attempt 0 (2,000 ms); attempt 0 failed, so its outcome is the label `FAILED`; each stage has one winner, written `(1 sample)`; the one finding is `FAILED_ATTEMPTS` with 1 failed of 2 task attempts. |

Every duration of 1,000 ms or more is seconds with two decimals, every byte
value below 1,024 is whole bytes and 4,096 bytes is `4.00 KiB`, as the value
formats table of the contract requires.

## Slice 003: `diff` goldens

Each file is the text `bloodpipe diff` prints for one pair, written by hand
from `specs/003-findings-and-diff/contracts/text-output.md` ("diff layout",
"diff summary layout" and their rules) and the values of the pair's
hand-written oracle expectation in `oracle/diffs/`. None was produced by
Bloodpipe.

| File | Pair | Derivation |
| --- | --- | --- |
| `diff-b-vs-c.txt` | `baseline-b`, `candidate-c` | The contract's worked example "B against C", verbatim. |
| `diff-summary-b-vs-c.txt` | the same, `--summary` | The contract's worked example "B against C summary", verbatim. |
| `diff-b-vs-truncated.txt` | `baseline-b`, `truncated-last` | Status `inconclusive`; every change line keeps both operands and prints `n/a (n/a, PARTIAL_INPUT)`, because `absolute` and `percent` are null; the candidate is `partial` with 23 records, 1 invalid; its one warning group is `TRUNCATED_RECORD: 1 (first at line 23)`. Stage and finding sections as B's. |
| `diff-version-changed.txt` | `tested-version`, `untested-version` | Comparability `changed`, reasons `VERSION_CHANGED, WORKLOAD_UNVERIFIED`; versions 4.1.4 and 3.4.1 from the two LogStart records; 23 records each (B's 22 plus the LogStart); every difference is 0, printed `0 ms (0.00%)` or `0 B (0.00%)`, or `(n/a, ZERO_BASELINE)` for a zero baseline; the candidate's `UNTESTED_VERSION` at line 1. |
| `diff-settings-changed.txt` | `settings`, `settings-b2` | `Settings changed: spark.executor.memory 4g -> 8g`; reasons `SETTINGS_CHANGED, VERSION_UNKNOWN, WORKLOAD_UNVERIFIED`; 24 records each (B's 22 plus two environment updates); every difference 0 as above; no warnings. |

## Slice 003: `analyse` additions

The five goldens above were updated by hand for slice 003 with the lines of
`specs/003-findings-and-diff/contracts/text-output.md` "analyse additions":
the wall-time split after `Wall time:`, the application task-time line after
the resource metrics, a `task time:` line in each stage block, and the longer
finding sentences, every value taken from the vector's oracle expectation
(for B, the contract's own worked example).

`derive.py` renders the same contracts from an oracle expectation, in Python,
sharing no code with Bloodpipe. `python3 -I tests/golden/text/derive.py --check`
confirms it reproduces the five hand-written goldens above; it then wrote the
three new ones, `shuffle-read-tail.txt`, `failed-attempts-cost.txt` and
`wall-time-untimed.txt`, from those vectors' hand-written expectations.

## Slice 011: work per unit of input

Every golden above gained the block of
`specs/011-efficiency/contracts/text-output.md`, added by hand: in `analyse`,
six `n/a (ZERO_INPUT)` lines (`n/a (MISSING_INPUT)` for `idle`, which has no
measured attempt), because none of those vectors reads input bytes; in `diff`,
six `n/a -> n/a` lines ending `MISSING_METRIC)`, or `PARTIAL_INPUT)` for
`diff-b-vs-truncated.txt`. The worked examples of `diff-b-vs-c.txt` and
`diff-summary-b-vs-c.txt` are otherwise unchanged; the summary has no block.

| File | Derivation |
| --- | --- |
| `efficiency-e.txt` | Written by `derive.py` from `oracle/vectors/efficiency-e/expected.json`; its block equals the contract's worked example. |
| `diff-efficiency-input-doubled.txt` | By hand: B's layout with E's sizes (2,000,000,000 bytes is `1.86 GiB`, 4,000,000,000 is `3.73 GiB`, 1,200,000,000 is `1.12 GiB`, 400,000,000 is `381.47 MiB`), `INPUT_BYTES_CHANGED`, and the contract's worked example for the block. |
| `diff-efficiency-partial.txt` | By hand: the candidate is E without its application end, `partial` with 21 records; every change line ends `PARTIAL_INPUT)`, with `n/a` for the candidate's wall time and six wall-time figures; its one warning group is `MISSING_APPLICATION_END: 1`, with no location. |
## Slice 005: `check` goldens

Each file is the text `bloodpipe check` prints for one pair, written by hand:
the policy block of `specs/005-check/contracts/text-output.md`'s worked
example, verbatim, then slice 003's `diff` golden for the same pair, verbatim
(`check` prints `diff`'s text unchanged after its block, spec CHK-11). None
was produced by Bloodpipe.

| File | Command | Derivation |
| --- | --- | --- |
| `check-b-vs-c.txt` | `check --comparable --max-runtime-increase-pct 10 B C` | Worked example "B against C, runtime limit 10", then `diff-b-vs-c.txt`. |
| `check-summary-not-asserted.txt` | `check --summary --max-runtime-increase-pct 10 --max-stage-covered-increase-pct 0 B C` | Worked example "B against C, summary, without `--comparable`, with a stage-covered limit", then `diff-summary-b-vs-c.txt`. |
