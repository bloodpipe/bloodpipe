# Research: `check`, the regression policy (slice 005)

Each decision gives what was chosen, why, and what was rejected. Slice 003's research (`specs/003-findings-and-diff/research.md`) stays in force for everything `check` inherits from `diff`.

## R1. No new dependency

**Decision**: The policy uses `Sum` and `Signed` from `metrics/exact.blood` (128-bit checked arithmetic over `uint.U128`) and `delta_of` from `compare/delta.blood`. The recipes use POSIX `sh` and the tools every GitHub-hosted runner has.

**Rationale**: The comparison needs exact products of two 64-bit-scale operands (R4), which `U128` already gives. The CI script must run where the binary runs, with nothing to install.

**Rejected**: requiring `jq` in the CI script. It is on GitHub's runners, but not on every CI image, and the script needs only the exit code and whether the document is complete (R10). The recipes show `jq` for reading fields, as an option.

## R2. Reuse `diff`'s pipeline

**Decision**: Split `cli/run.blood`'s `diff_sides` into `compare_pair`, which runs both sides and returns the `DiffResult` or an error with its side, and the `diff` rendering step. `run_check` calls `compare_pair`, evaluates the policy and renders. The side pipeline, freezing, store release and error precedence are untouched.

**Rationale**: CHK-04 and CHK-08 require `check`'s comparison to be `diff`'s, byte for byte; sharing the code makes that structural, and slice 011's additions reach `check` for free. Memory follows too: `check` holds what `diff` holds, plus the policy (R6).

**Rejected**: running `diff` and re-parsing its JSON (wasteful, and section 8's rule against reparsing truncated JSON applies by analogy); a separate `check` pipeline (two copies to keep identical).

## R3. Eligibility: which conditions are global, and their codes

**Decision**: Six global conditions, evaluated on every run and all listed (spec POL-05): `PARTIAL_INPUT`, `COMPARABLE_NOT_ASSERTED`, the four changing reasons, `ZERO_BASELINE` (baseline runtime 0), `NO_SUCCESSFUL_JOB`, `FAILED_JOB`. Per-limit conditions: `MISSING_METRIC`, `UNTIMED_INTERVALS`, and `ZERO_BASELINE` under a percentage.

**Rationale**: Section 7 lists its conditions for the whole check ("Require both reports complete, positive baseline time, candidate time available, at least one successful job per run, no failed or unresolved jobs, and no unresolved stages"). Candidate time unavailable, unresolved jobs and unresolved stages all make a report partial under 001a, so `PARTIAL_INPUT` covers them; listing them again would duplicate warnings the document already carries with locations. The changing reasons are reused rather than wrapped in a new code so the reader sees which change blocked the verdict. Reusing `PARTIAL_INPUT` and `ZERO_BASELINE` in `policy.reasons` keeps the registry small; their meanings ("At least one run is partial, so no difference was computed"; "The baseline value is zero, so no percentage is defined") hold in this use.

**Rejected**: a single `INELIGIBLE` code (hides the cause); side-tagged reasons (the two results in the document already show which side; the codes stay comparable with `result.reasons`).

## R4. Exact comparison

**Decision**: For a percentage limit given as `P` with at most two decimals, hold `l = 100 × P` as an integer (0 to 1,000,000). With `b = before > 0` and `d = after − before` as a signed exact value, breach when `d > 0` and `10000 × d > l × b`. Both products are computed with `Sum.times` in checked `U128`; an overflow fails with `ArithOverflow`, which `check` maps to `ARITHMETIC_OVERFLOW`, exit 6. For an absolute limit `N`, breach when `d > 0` and `d > N`.

**Rationale**: `percent > P` is `100 × d / b > l / 100`, that is `10000 × d > l × b` for positive `b`, with no division and no rounding, as section 7 requires ("checked integer arithmetic in hundredths of a percentage point ... never compare rounded display values"). Bounds: a figure is a sum of at most 10,000,000 64-bit values, below 2^88, so `10000 × d` is below 2^102 and `l × b` below 2^108, far within 2^128; the overflow path exists for correctness and is tested in unit tests only, with a baseline of 2^110 (above 2^108, `limit × before` cannot fit). An increase large enough to overflow `10000 × d` never reaches the policy, because slice 003's `delta_of` already multiplies it by 20000 for the percentage and fails first.

**Rejected**: comparing the delta's rounded `percent` text (forbidden); dividing with a remainder (equivalent but more code and a second rounding path).

## R5. A limit table that slice 013 extends

**Decision**: `compare/policy.blood` holds `LIMIT_DEFS`, one row per limit: `flag`, `name`, `figure`, `kind` (`Percent`, `Absolute`), and the figure's source (a delta key, or the failed-attempt count). Eligibility is a list of `(Code, Blocks)` where `Blocks` is `AllLimits` for every condition in this slice. Evaluation walks `LIMIT_DEFS` in order over the given limits; aggregation is one function over the limit verdicts.

**Rationale**: Slice 013 must add limits and let normalised ones through an input change under `--allow-input-change`, without redefining aggregation. It adds rows, and a `Blocks` value such as `AbsoluteOnly` for `INPUT_BYTES_CHANGED` under its flag. Nothing in this slice uses the distinction, so it costs one enum with one case used.

**Rejected**: a `normalised` field on each row now (speculative; 013 defines what normalised means); a policy plug-in interface (no second implementation exists).

## R6. Memory under an allocator that keeps freed blocks

**Decision**: No new structure grows with the input. The policy holds at most five `LimitResult` values and a `Vec<Code>` of at most nine entries (the nine codes of spec POL-05, four of them changing reasons). The output buffer is bounded by `diff`'s document plus a policy object under 2 KiB. The budget (SO-55) is tested by extending slice 003's memory method to `check` with the physical footprint on macOS (`/usr/bin/time -l`, "peak memory footprint") and the maximum resident set on Linux.

**Rationale**: `docs/blood-upstream.md`: Blood's allocator keeps freed blocks for reuse and never returns them, so the footprint is the sum of peaks of each size class. `check` frees the baseline's store before building the candidate's; the candidate's structures have the same size classes (the store's 128 KiB blocks, the chunked tables), so they reuse the freed blocks rather than adding to the footprint. That is slice 003's SO-23 argument, and its test measured it for `diff`; this slice re-measures through `check` because `check` is the command CI users run.

**Rejected**: calling `std.mem.trim_heap()` between sides (returns `false` on macOS under 0.0.26; `docs/blood-upstream.md`).

## R7. Flag spelling

**Decision**: POL-14's rule. The five flags are `--max-runtime-increase-pct`, `--max-stage-covered-increase-pct`, `--max-disk-spill-increase-pct`, `--max-disk-spill-increase-bytes` and `--max-failed-attempts-increase`.

**Rationale**: The brief fixed `--max-runtime-increase-pct`; the rule generalises it from the JSON names, which agents already read, so a flag is predictable from a field. Slice 013 is bound to it ("flag spelling follows slice 005").

**Rejected**: `--max-spill-increase-pct` (ambiguous between disk and memory spill); `--max-failed-increase` (ambiguous between jobs, stages and tasks).

## R8. Registry and status

**Decision**: Three codes with a new effect `PolicyReason`: `COMPARABLE_NOT_ASSERTED`, `NO_SUCCESSFUL_JOB`, `FAILED_JOB`. `Status` gains `Breach`, named `breach`, exit 5. `PARTIAL_INPUT`, `ZERO_BASELINE` and the changing reasons keep their effects and gain a documented use in `policy.reasons`.

**Rationale**: Brief section 6 already lists status `breach`; section 5 already maps exit 5. The registry test requires every emitted code to be listed with its effect ([contracts/registry.md](./contracts/registry.md)).

## R9. Memory measurements

**Decision**: Recorded here after implementation (tasks T050, T051), with host, build commit, raw `/usr/bin/time` output and the generator seed.

**100,000 attempts (task T035).** `tests/limits/test_check_memory.py` at commit `f0fba60`, 1 January 2027, on the macOS reference host (Darwin 27.2.0, arm64), under `nice -n 10`, while slice 004's native History Server run was also using the machine (load average about 8); footprint does not depend on load. Two generated logs of 100,000 terminal task attempts (seeds 1 and 2, 111,331,918 and 111,332,571 bytes), three runs each, peak physical footprint in bytes from `/usr/bin/time -l`:

| Command | Samples | Median |
| --- | --- | --- |
| `analyse --json` A | 86,295,032; 86,295,032; 87,409,144 | 86,295,032 (82.3 MiB) |
| `analyse --json` B | 86,540,792; 85,590,520; 86,573,560 | 86,540,792 (82.5 MiB) |
| `check --json --comparable` with all five limits, A against B | 89,276,944; 92,258,832; 90,587,640 | 90,587,640 (86.4 MiB) |

The median `check` peak is 4,046,848 bytes (3.9 MiB) above the larger `analyse` median, within the 8 MiB allowance (limit 94,929,400), and well within section 14's 192 MiB. The verdict was inconclusive (`INPUT_BYTES_CHANGED`: the two generated logs read different input bytes), which does not change what is held.

**1,000,000 attempts (task T036).** The first measurement, on #15's head `a14428e`, missed the relative limit: `analyse` A 206.3 MiB, `analyse` B 202.0 MiB, `diff` 219.8 MiB and `check` 220.7 MiB, against a limit of 214.3 MiB (the 256 MiB budget was met). The cause was the task store's sorter buffers. Each grew by doubling, and each side allocated its own, while macOS's allocator kept the baseline's freed buffers resident without reusing them for the candidate. The fix, in ADR 0004's amendment of 2 January 2027, makes each buffer once at full capacity and recycles it through a pool that `diff` and `check` pass from the baseline to the candidate. SO-55 is unchanged.

Measured on the pooled build (`b3af39c`, binary SHA-256 `db87fd99d12c3621bba1b24d34b4c6808b151117b6cdc2a432681e914a4adf8b`), 2 January 2027, on the macOS reference host (Darwin 27.2.0, arm64), on AC power (`pmset -g batt` at start and end: "AC attached; not charging", 80%), under `nice -n 10`, with no other heavy process running (load average 5.0 at the start and 3.6 at the end, from interactive tools). `tests/limits/test_check_memory.py --tasks 1000000`, two runs per command (`--warm 2`; the median of two is the higher sample), seeds 1 and 2, 1,120,178,084 and 1,120,180,969 bytes. Peak physical footprint in bytes from `/usr/bin/time -l`:

| Command | Samples | Median |
| --- | --- | --- |
| `analyse --json` A | 161,464,896; 160,367,144 | 161,464,896 (154.0 MiB) |
| `analyse --json` B | 160,301,608; 160,350,760 | 160,350,760 (152.9 MiB) |
| `check --json --comparable` with all five limits, A against B | 161,481,256; 161,497,640 | 161,497,640 (154.0 MiB) |

The median `check` peak is 32,744 bytes above the larger `analyse` median, within the 8 MiB allowance (limit 169,853,504), and within section 14's 256 MiB. All 10 checks passed, no scratch directory was left, and the verdict was inconclusive (`INPUT_BYTES_CHANGED`), as at 100,000 attempts.

Immediately before, on the same build and host, five interleaved pairs of `analyse --json` B then `diff --json` A B gave footprints of 160,317,992 to 160,383,528 bytes for `analyse` and 161,481,256 to 161,497,640 for `diff`: `diff` 1.1 MiB above `analyse` in every pair. As a control, the same five pairs with macOS's large-block cache disabled (`MallocLargeCache=0`) gave 155,107,808 to 155,156,960 for `analyse` and 155,156,960 to 155,173,344 for `diff`. All 20 runs exited 0.

## R10. CI script design

**Decision**: `recipes/check-gate.sh OUTPUT -- bloodpipe check ... --json ...`: runs the command with stdout redirected to `OUTPUT` (a file, never a pipe, so a broken pipe cannot occur in the script itself), then decides from the exit code and whether `OUTPUT` is non-empty and ends with a line feed. Modes by `BLOODPIPE_GATE_MODE` (`advisory`, the default, or `enforce`). It prints one line naming the outcome and, under GitHub Actions (`GITHUB_STEP_SUMMARY` set), appends it to the job summary. It never echoes paths or the document.

**Rationale**: Section 5: "Consumers must check process status and parse the whole document. Treat broken pipe as output failure, never a successful check." The last byte of a Bloodpipe document is always a line feed, and the document is written in one piece after validation, so a missing line feed means it was cut. Advisory by default follows section 7's "keep the check advisory until the team has characterised variance". In advisory mode, 4 and 5 keep the job green but print `breach` or `inconclusive`, never `pass`; errors still fail the job, because a gate that did not run must not look like one that passed.

**Rejected**: parsing the JSON in `sh` (fragile); treating 4 as a pass in advisory mode without saying so (a false pass); exit-code passthrough (CI systems treat 4 and 5 as generic failures, losing the advisory intent).

## R11. Oracle: `oracle/checks/`

**Decision**: One JSON file per check pair, in `oracle/diffs/`' format with an `args` list for the policy flags, `expect` (the full envelope, whose `result` may be written as `{"$diff": NAME, "policy": {...}}` to reuse a hand-written diff result), the exit code, `strict` and `views`. `oracle/reduce.py` gains `check`, which reuses its `diff` and implements POL-01 to POL-15 independently; `oracle/check.py` compares it with every expectation.

**Rationale**: Constitution IX. Writing `{"$diff": "b-vs-c"}` keeps each expectation short and ties it to the already hand-checked diff, so the new hand work is the policy object, which is where the new rules are.

## R12. Schema 1.4 (first written as 1.3)

**Decision**: `report-1.4.schema.json` is slice 011's 1.3 with: `schema_version` const `1.4`; `command` adds `check`; `status` adds `breach`; the `if` on `command` gains a `check` branch whose `result` is `check`, `check_summary` or `check_selection` and whose `error` is `diff_error`; new definitions `policy`, `limit_result`, `verdict` and the three result shapes, each `allOf` the corresponding `diff` shape plus `policy`. `tests/contract/test_schema.py` fails unless 1.4 differs from 1.3 in exactly these places.

**Rationale**: Section 6's minor-version rule; slice 003's pattern of narrowing per command. Reusing `diff`'s definitions by reference keeps slice 011's additions to `diff` flowing into `check`.

**Renumbering.** This slice was first written as 1.3 on 1.2. Slice 011 merged first with its own 1.3 (`efficiency`, `efficiency_deltas`), so the schema became 1.4 on 011's 1.3. Because `check`, `check_summary` and `check_selection` list `diff`'s properties by reference, regenerating them on 011's 1.3 added `efficiency_deltas` to a full `check` result with no other change.

## R13. Text layout

**Decision**: [contracts/text-output.md](./contracts/text-output.md): the verdict line, one line per limit, the reasons line, the advisory note, a blank line, then `diff`'s text or summary text unchanged.

**Rationale**: A CI log is read from the top; the verdict and the limit that decided it come first. `diff`'s text already carries the "stage IDs are never matched" note and puts the B against C increase outside every stage (V13).
