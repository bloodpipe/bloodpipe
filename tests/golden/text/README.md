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
